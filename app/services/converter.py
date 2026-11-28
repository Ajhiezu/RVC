"""
app/services/converter.py — Orchestrator pipeline konversi
===========================================================
Mengkoordinasikan semua tahap:
  1. Validasi input
  2. Preprocessing dengan FFmpeg
  3. Split menjadi chunk
  4. RVC conversion per chunk (sequential, RAM-safe)
  5. Merge hasil
  6. Export WAV + MP3

Memory strategy:
  - Tidak load audio ke RAM
  - Proses satu chunk pada satu waktu
  - Hapus file temp intermediate jika tidak diperlukan
  - gc.collect() setelah setiap chunk
"""

import gc
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from app.config import (
    CHUNK_DURATION, DEVICE, F0_METHOD, FILTER_RADIUS, INDEX_RATE,
    OUTPUT_DIR, OUTPUT_FORMAT, PITCH, PROTECT, RMS_MIX_RATE, TEMP_DIR,
    INDEX_PATH, MODEL_PATH,
)
from app.services.audio_processor import (
    AudioInfo, check_ffmpeg, cleanup_temp_dir, convert_to_mp3,
    get_audio_info, merge_audio, preprocess_audio, split_audio,
)
from app.services.model_manager import ModelInfo, validate_model
from app.services.progress_manager import JobStatus, progress_manager
from app.services.rvc_adapter import ConversionSettings, RVCAdapter
from app.utils.errors import ConversionError, HuTaoError
from app.utils.logger import log


@dataclass
class ConversionJob:
    """Parameter lengkap untuk satu job conversion."""
    input_path: Path
    output_name: str = ""           # Auto-generated jika kosong
    job_id: Optional[str] = None   # None = CLI mode (no tracking)

    # Model (jika None, gunakan config)
    model_path:  Optional[Path] = None
    index_path:  Optional[Path] = None

    # Audio params
    chunk_duration: int = CHUNK_DURATION

    # Conversion params
    f0method:      str   = F0_METHOD
    pitch:         int   = PITCH
    index_rate:    float = INDEX_RATE
    filter_radius: int   = FILTER_RADIUS
    rms_mix_rate:  float = RMS_MIX_RATE
    protect:       float = PROTECT

    # Output
    output_format: str = OUTPUT_FORMAT  # wav, mp3, both
    device:        str = DEVICE


@dataclass
class ConversionResult:
    """Hasil dari satu job conversion."""
    success:     bool
    output_wav:  Optional[Path] = None
    output_mp3:  Optional[Path] = None
    duration_s:  float = 0.0
    elapsed_s:   float = 0.0
    error:       Optional[str] = None
    chunks_done: int = 0
    chunks_total: int = 0


class ConversionPipeline:
    """
    Pipeline utama untuk voice conversion.
    Satu instance dapat digunakan berulang kali.
    """

    def __init__(self):
        self._adapter: Optional[RVCAdapter] = None

    def run(
        self,
        job: ConversionJob,
        progress_callback: Optional[Callable[[str, int, int, float], None]] = None,
    ) -> ConversionResult:
        """
        Jalankan pipeline konversi lengkap.

        Args:
            job:               Parameter konversi
            progress_callback: fn(stage, current_chunk, total_chunks, percent)

        Returns:
            ConversionResult
        """
        start_time = time.time()
        job_id = job.job_id

        # Tentukan direktori temp khusus untuk job ini
        temp_job_dir = TEMP_DIR / (job_id or f"cli_{int(start_time)}")
        temp_job_dir.mkdir(parents=True, exist_ok=True)

        def _update_progress(stage: str, chunk: int, total: int, pct: float):
            """Update progress via callback dan/atau progress_manager."""
            if progress_callback:
                progress_callback(stage, chunk, total, pct)
            if job_id:
                progress_manager.update(
                    job_id,
                    stage=stage,
                    current_chunk=chunk,
                    total_chunks=total,
                    percent=pct,
                )

        def _check_cancelled() -> bool:
            if job_id and progress_manager.is_cancelled(job_id):
                log.info(f"Job {job_id} dibatalkan")
                return True
            return False

        try:
            # ── PHASE 0: Inisialisasi ─────────────────────────────────────
            if job_id:
                progress_manager.update(
                    job_id, status=JobStatus.PREPARING, stage="Menyiapkan"
                )
            _update_progress("Menyiapkan", 0, 0, 0.0)

            # Verifikasi FFmpeg
            check_ffmpeg()

            # Resolve model paths
            model_p = job.model_path or MODEL_PATH
            index_p = job.index_path or INDEX_PATH

            # Validasi model
            model_info = validate_model(model_p, index_p)
            log.info(f"Model: {model_info.model_name} | index: {model_info.has_index}")

            # ── PHASE 1: Validasi & preprocess audio ─────────────────────
            if job_id:
                progress_manager.update(job_id, status=JobStatus.PREPARING)

            log.info(f"Input: {job.input_path}")
            audio_info = get_audio_info(job.input_path)
            log.info(f"Durasi input: {audio_info.duration_str}")

            preprocessed = temp_job_dir / "preprocessed.wav"
            preprocess_audio(job.input_path, preprocessed)

            if _check_cancelled():
                return ConversionResult(success=False, error="Dibatalkan", elapsed_s=time.time()-start_time)

            # ── PHASE 2: Split audio ──────────────────────────────────────
            if job_id:
                progress_manager.update(job_id, status=JobStatus.SPLITTING, stage="Membagi audio")
            _update_progress("Membagi audio", 0, 0, 5.0)

            chunk_input_dir  = temp_job_dir / "chunks_in"
            chunk_output_dir = temp_job_dir / "chunks_out"
            chunk_output_dir.mkdir(parents=True, exist_ok=True)

            input_chunks = split_audio(
                preprocessed,
                chunk_input_dir,
                chunk_duration=job.chunk_duration,
            )
            total_chunks = len(input_chunks)
            log.info(f"Total chunks: {total_chunks} (masing-masing ~{job.chunk_duration}s)")

            # Hapus preprocessed setelah split untuk hemat disk
            preprocessed.unlink(missing_ok=True)

            if _check_cancelled():
                return ConversionResult(success=False, error="Dibatalkan", elapsed_s=time.time()-start_time)

            # ── PHASE 3: Load model ───────────────────────────────────────
            self._adapter = RVCAdapter(device=job.device)
            self._adapter.load_model(
                model_info.model_path,
                model_info.index_path,
            )

            settings = ConversionSettings(
                f0method      = job.f0method,
                f0up_key      = job.pitch,
                index_rate    = job.index_rate,
                filter_radius = job.filter_radius,
                rms_mix_rate  = job.rms_mix_rate,
                protect       = job.protect,
            )

            # ── PHASE 4: Convert per chunk ────────────────────────────────
            if job_id:
                progress_manager.update(job_id, status=JobStatus.CONVERTING)

            converted_chunks: list[Path] = []
            failed_chunks:    list[int]  = []

            for i, chunk_path in enumerate(input_chunks, 1):
                if _check_cancelled():
                    self._adapter.unload_model()
                    return ConversionResult(
                        success=False, error="Dibatalkan",
                        chunks_done=i-1, chunks_total=total_chunks,
                        elapsed_s=time.time()-start_time
                    )

                # Progress: 10% (preparing) + 80% (converting) prorated
                pct = 10.0 + (i / total_chunks) * 80.0
                _update_progress(f"Converting audio", i, total_chunks, pct)

                out_chunk = chunk_output_dir / f"converted_{i:04d}.wav"

                try:
                    self._adapter.convert(
                        input_audio  = chunk_path,
                        output_audio = out_chunk,
                        settings     = settings,
                        chunk_num    = i,
                    )
                    converted_chunks.append(out_chunk)
                    log.info(f"[{i}/{total_chunks}] Chunk selesai")

                except ConversionError as e:
                    # Jika satu chunk gagal, log dan lanjutkan
                    log.error(f"Chunk {i} gagal: {e}")
                    failed_chunks.append(i)

                # Hapus chunk input yang sudah diproses untuk hemat disk
                try:
                    chunk_path.unlink()
                except Exception:
                    pass

                # Force GC setelah setiap chunk
                gc.collect()

            # Unload model — bebaskan RAM
            self._adapter.unload_model()
            self._adapter = None
            gc.collect()

            if not converted_chunks:
                raise ConversionError(detail="Semua chunk gagal diconvert")

            if failed_chunks:
                log.warning(
                    f"{len(failed_chunks)} chunk gagal: {failed_chunks}. "
                    f"Hasil mungkin ada bagian yang hilang."
                )

            # ── PHASE 5: Merge ────────────────────────────────────────────
            if job_id:
                progress_manager.update(job_id, status=JobStatus.MERGING, stage="Menggabungkan")
            _update_progress("Menggabungkan chunk", total_chunks, total_chunks, 92.0)

            # Tentukan nama output
            stem = job.output_name or f"hutao_{job.input_path.stem}"
            output_wav = OUTPUT_DIR / f"{stem}.wav"
            output_mp3: Optional[Path] = None

            merge_audio(converted_chunks, output_wav)
            _update_progress("Menyimpan output", total_chunks, total_chunks, 97.0)

            # ── PHASE 6: MP3 conversion ───────────────────────────────────
            if job.output_format in ("mp3", "both"):
                mp3_path = OUTPUT_DIR / f"{stem}.mp3"
                convert_to_mp3(output_wav, mp3_path)
                output_mp3 = mp3_path

            if job.output_format == "mp3":
                # Hapus WAV jika hanya butuh MP3
                output_wav.unlink(missing_ok=True)
                output_wav = None  # type: ignore

            # ── PHASE 7: Cleanup ──────────────────────────────────────────
            cleanup_temp_dir(temp_job_dir)

            elapsed = time.time() - start_time
            log.info(
                f"Conversion selesai! Waktu: {elapsed:.0f}s | "
                f"Output: {output_wav or output_mp3}"
            )

            result = ConversionResult(
                success      = True,
                output_wav   = output_wav if job.output_format in ("wav", "both") else None,
                output_mp3   = output_mp3,
                duration_s   = audio_info.duration_seconds,
                elapsed_s    = elapsed,
                chunks_done  = len(converted_chunks),
                chunks_total = total_chunks,
            )

            if job_id:
                progress_manager.set_completed(
                    job_id,
                    output_wav=str(output_wav) if output_wav else None,
                    output_mp3=str(output_mp3) if output_mp3 else None,
                )

            return result

        except HuTaoError as e:
            elapsed = time.time() - start_time
            log.error(f"Error (user-friendly): {e}")
            cleanup_temp_dir(temp_job_dir)
            if job_id:
                progress_manager.set_failed(job_id, str(e))
            if self._adapter:
                self._adapter.unload_model()
                self._adapter = None
            return ConversionResult(success=False, error=str(e), elapsed_s=elapsed)

        except MemoryError:
            from app.utils.errors import MemoryError_
            err = str(MemoryError_())
            elapsed = time.time() - start_time
            log.error("MemoryError saat processing")
            cleanup_temp_dir(temp_job_dir)
            if job_id:
                progress_manager.set_failed(job_id, err)
            if self._adapter:
                self._adapter.unload_model()
                self._adapter = None
            return ConversionResult(success=False, error=err, elapsed_s=elapsed)

        except Exception as e:
            tb = traceback.format_exc()
            elapsed = time.time() - start_time
            log.error(f"Unexpected error:\n{tb}")
            cleanup_temp_dir(temp_job_dir)
            user_msg = (
                f"Terjadi error yang tidak terduga: {type(e).__name__}\n"
                f"Detail lengkap tersimpan di logs/app.log"
            )
            if job_id:
                progress_manager.set_failed(job_id, user_msg)
            if self._adapter:
                self._adapter.unload_model()
                self._adapter = None
            return ConversionResult(success=False, error=user_msg, elapsed_s=elapsed)
