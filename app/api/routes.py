"""
app/api/routes.py — FastAPI route definitions
==============================================
Semua endpoint API untuk voice conversion.

Endpoints:
    POST /api/convert              → Upload audio, buat job
    GET  /api/jobs/{job_id}        → Detail job status
    GET  /api/jobs/{job_id}/progress  → Progress polling (lightweight)
    GET  /api/jobs/{job_id}/download  → Download hasil
    POST /api/jobs/{job_id}/cancel    → Cancel job
    GET  /api/models               → Info model yang dimuat
    GET  /api/health               → Health check
"""

import json
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from app.api.schemas import (
    ConversionRequest, ErrorResponse, JobResponse, ProgressResponse,
)
from app.config import (
    CHUNK_DURATION, DEVICE, F0_METHOD, FILTER_RADIUS, INDEX_PATH,
    INDEX_RATE, INPUT_DIR, MODEL_PATH, OUTPUT_DIR, OUTPUT_FORMAT,
    PITCH, PROTECT, RMS_MIX_RATE,
)
from app.services.converter import ConversionJob, ConversionPipeline
from app.services.model_manager import validate_model
from app.services.progress_manager import JobStatus, progress_manager
from app.utils.errors import HuTaoError
from app.utils.logger import log


router = APIRouter()

# Thread pool untuk background processing (1 worker = RAM aman)
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rvc-worker")


# ─── Helper ────────────────────────────────────────────────────────────────────

def _job_or_404(job_id: str):
    """Dapatkan job atau raise 404."""
    job = progress_manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job tidak ditemukan: {job_id}")
    return job


# ─── Background worker ─────────────────────────────────────────────────────────

def _run_conversion_bg(job_id: str, audio_path: Path, params: ConversionRequest) -> None:
    """Jalankan konversi di background thread."""
    try:
        log.info(f"Job {job_id}: memulai background conversion")

        conv_job = ConversionJob(
            input_path     = audio_path,
            job_id         = job_id,
            chunk_duration = params.chunk_duration,
            f0method       = params.f0_method.value,
            pitch          = params.pitch,
            index_rate     = params.index_rate,
            filter_radius  = params.filter_radius,
            rms_mix_rate   = params.rms_mix_rate,
            protect        = params.protect,
            output_format  = params.output_format.value,
            output_name    = params.output_name or f"hutao_{audio_path.stem}",
            device         = DEVICE,
        )

        pipeline = ConversionPipeline()
        result   = pipeline.run(conv_job)

        if not result.success:
            log.error(f"Job {job_id} failed: {result.error}")

    except Exception as e:
        tb = traceback.format_exc()
        log.error(f"Job {job_id} unexpected error:\n{tb}")
        progress_manager.set_failed(job_id, f"Error tidak terduga: {type(e).__name__}")
    finally:
        # Bersihkan file upload input
        try:
            if audio_path.exists():
                audio_path.unlink()
        except Exception:
            pass


# ─── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "ok",
        "device": DEVICE,
        "model":  MODEL_PATH.name if MODEL_PATH.exists() else "not found",
        "index":  INDEX_PATH.name if INDEX_PATH.exists() else "not found",
    }


@router.get("/models")
async def get_model_info():
    """Info tentang model yang dikonfigurasi."""
    return {
        "model_path":    str(MODEL_PATH),
        "model_name":    MODEL_PATH.name,
        "model_exists":  MODEL_PATH.exists(),
        "index_path":    str(INDEX_PATH),
        "index_name":    INDEX_PATH.name,
        "index_exists":  INDEX_PATH.exists(),
        "device":        DEVICE,
    }


@router.post("/convert", response_model=JobResponse)
async def create_conversion_job(
    audio: UploadFile = File(..., description="File audio (wav/mp3/m4a/ogg/flac)"),
    # Conversion params via Form fields
    pitch:          int   = Form(default=PITCH),
    f0_method:      str   = Form(default=F0_METHOD),
    index_rate:     float = Form(default=INDEX_RATE),
    filter_radius:  int   = Form(default=FILTER_RADIUS),
    rms_mix_rate:   float = Form(default=RMS_MIX_RATE),
    protect:        float = Form(default=PROTECT),
    chunk_duration: int   = Form(default=CHUNK_DURATION),
    output_format:  str   = Form(default=OUTPUT_FORMAT),
    output_name:    str   = Form(default=""),
):
    """
    Upload audio dan mulai conversion job.
    Return job_id untuk polling progress.
    """
    # Validasi model dulu
    try:
        validate_model(MODEL_PATH, INDEX_PATH)
    except HuTaoError as e:
        raise HTTPException(status_code=503, detail=str(e))

    # Validasi format
    allowed_formats = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac"}
    suffix = Path(audio.filename or "").suffix.lower()
    if suffix not in allowed_formats:
        raise HTTPException(
            status_code=400,
            detail=f"Format tidak didukung: {suffix}. Gunakan: {', '.join(allowed_formats)}"
        )

    # Simpan file upload
    job_id = str(uuid.uuid4())
    save_path = INPUT_DIR / f"upload_{job_id}{suffix}"
    INPUT_DIR.mkdir(parents=True, exist_ok=True)

    try:
        content = await audio.read()
        if len(content) == 0:
            raise HTTPException(status_code=400, detail="File audio kosong")

        with open(save_path, "wb") as f:
            f.write(content)

        log.info(f"Upload diterima: {audio.filename} ({len(content) / 1024:.0f} KB) → job {job_id}")

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gagal menyimpan file: {e}")

    # Buat job
    pm_job_id = progress_manager.create_job()
    # Override dengan job_id yang sudah kita buat
    # (hapus yang auto-generated, buat ulang dengan ID custom)
    # Karena create_job() generate UUID sendiri, kita pakai hasilnya
    actual_job_id = pm_job_id

    # Build params
    from app.api.schemas import F0Method, OutputFormat
    try:
        params = ConversionRequest(
            pitch          = pitch,
            f0_method      = F0Method(f0_method),
            index_rate     = index_rate,
            filter_radius  = filter_radius,
            rms_mix_rate   = rms_mix_rate,
            protect        = protect,
            chunk_duration = chunk_duration,
            output_format  = OutputFormat(output_format),
            output_name    = output_name or None,
        )
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Parameter tidak valid: {e}")

    # Submit ke background thread
    _executor.submit(_run_conversion_bg, actual_job_id, save_path, params)

    return JobResponse(
        job_id  = actual_job_id,
        message = "Job conversion dimulai. Gunakan /api/jobs/{job_id}/progress untuk memantau."
    )


@router.get("/jobs/{job_id}")
async def get_job_status(job_id: str):
    """Dapatkan status lengkap job."""
    job = _job_or_404(job_id)
    return job.to_dict()


@router.get("/jobs/{job_id}/progress", response_model=ProgressResponse)
async def get_job_progress(job_id: str):
    """
    Lightweight polling endpoint untuk progress bar.
    Dipanggil setiap 2-3 detik oleh frontend.
    """
    job = _job_or_404(job_id)
    return ProgressResponse(**{
        "job_id":        job.job_id,
        "status":        job.status.value,
        "percent":       round(job.percent, 1),
        "stage":         job.stage,
        "current_chunk": job.current_chunk,
        "total_chunks":  job.total_chunks,
        "elapsed":       job.elapsed_str,
        "eta":           job.eta_str,
        "error":         job.error_message,
        "output_wav":    job.output_wav,
        "output_mp3":    job.output_mp3,
    })


@router.get("/jobs/{job_id}/download/{format}")
async def download_result(job_id: str, format: str):
    """
    Download hasil conversion.
    format: 'wav' atau 'mp3'
    """
    job = _job_or_404(job_id)

    if job.status != JobStatus.COMPLETED:
        raise HTTPException(
            status_code=409,
            detail=f"Job belum selesai. Status: {job.status.value}"
        )

    if format == "wav":
        file_path = Path(job.output_wav) if job.output_wav else None
    elif format == "mp3":
        file_path = Path(job.output_mp3) if job.output_mp3 else None
    else:
        raise HTTPException(status_code=400, detail="Format harus 'wav' atau 'mp3'")

    if file_path is None or not file_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"File {format.upper()} tidak tersedia"
        )

    return FileResponse(
        path        = str(file_path),
        filename    = file_path.name,
        media_type  = "audio/wav" if format == "wav" else "audio/mpeg",
    )


@router.post("/jobs/{job_id}/cancel")
async def cancel_job(job_id: str):
    """Request cancel untuk job yang sedang berjalan."""
    job = _job_or_404(job_id)
    cancelled = progress_manager.cancel(job_id)

    if cancelled:
        return {"message": f"Job {job_id} sedang dibatalkan"}
    else:
        return {"message": f"Job {job_id} tidak dapat dibatalkan (status: {job.status.value})"}
