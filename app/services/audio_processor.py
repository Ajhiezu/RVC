"""
app/services/audio_processor.py — FFmpeg audio processing
===========================================================
Semua operasi audio menggunakan FFmpeg via subprocess.
Tidak ada audio yang di-load ke RAM secara utuh — semua operasi
menggunakan file-to-file untuk menjaga penggunaan RAM rendah.

Pipeline:
  Input (wav/mp3/m4a/ogg/flac)
    → validate
    → preprocess (normalisasi ke WAV 44100Hz mono)
    → split (chunk_duration detik per file)
    → [RVC per chunk]
    → merge
    → optional MP3
"""

import gc
import os
import re
import shutil
import subprocess
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from app.utils.errors import AudioValidationError, FFmpegNotFoundError
from app.utils.logger import log


# ─── Internal: Sample rate untuk RVC v2 model 48000Hz ─────────────────────────
# Model Hu Tao ini adalah 48000Hz. RVC v2 biasanya bekerja dengan 40000 atau 48000.
# rvc-python akan handle resampling internal, tapi kita normalize ke 44100 dulu
# untuk kompatibilitas luas, lalu biarkan RVC melakukan resampling ke 48000.
_INTERNAL_SR = 44100  # Hz
_INTERNAL_CHANNELS = 1  # mono


@dataclass
class AudioInfo:
    """Informasi file audio."""
    path: Path
    duration_seconds: float
    sample_rate: int
    channels: int
    format: str
    size_bytes: int

    @property
    def duration_str(self) -> str:
        """Format durasi sebagai HH:MM:SS."""
        total = int(self.duration_seconds)
        h, rem = divmod(total, 3600)
        m, s = divmod(rem, 60)
        if h:
            return f"{h:02d}:{m:02d}:{s:02d}"
        return f"{m:02d}:{s:02d}"


# ─── FFmpeg check ──────────────────────────────────────────────────────────────

def check_ffmpeg() -> str:
    """
    Verifikasi FFmpeg tersedia di PATH.

    Returns:
        Path ke executable ffmpeg

    Raises:
        FFmpegNotFoundError: Jika ffmpeg tidak ditemukan
    """
    ffmpeg_path = shutil.which("ffmpeg")
    if ffmpeg_path is None:
        raise FFmpegNotFoundError()
    log.debug(f"FFmpeg ditemukan: {ffmpeg_path}")
    return ffmpeg_path


def _run_ffmpeg(args: list[str], description: str = "") -> subprocess.CompletedProcess:
    """
    Jalankan perintah FFmpeg.
    Stdout/stderr ditekan kecuali ada error.

    Args:
        args: Argumen FFmpeg (tanpa "ffmpeg" di depan)
        description: Deskripsi untuk logging

    Returns:
        CompletedProcess result

    Raises:
        AudioValidationError: Jika FFmpeg mengembalikan error
    """
    cmd = ["ffmpeg"] + args
    log.debug(f"FFmpeg: {' '.join(cmd[:8])}...")  # Potong agar tidak terlalu panjang

    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=300,  # 5 menit timeout per operasi
        )

        if result.returncode != 0:
            stderr = result.stderr.decode("utf-8", errors="replace")
            log.error(f"FFmpeg error ({description}):\n{stderr}")
            raise AudioValidationError(
                description or "unknown",
                f"FFmpeg gagal (code {result.returncode})"
            )

        return result

    except subprocess.TimeoutExpired:
        raise AudioValidationError(description, "FFmpeg timeout (>5 menit)")
    except FileNotFoundError:
        raise FFmpegNotFoundError()


# ─── Audio Info ────────────────────────────────────────────────────────────────

def get_audio_info(file_path: str | Path) -> AudioInfo:
    """
    Dapatkan informasi audio menggunakan ffprobe.

    Args:
        file_path: Path ke file audio

    Returns:
        AudioInfo

    Raises:
        AudioValidationError: Jika file tidak valid
    """
    file_path = Path(file_path)

    if not file_path.exists():
        raise AudioValidationError(str(file_path), "File tidak ditemukan")

    if file_path.stat().st_size == 0:
        raise AudioValidationError(str(file_path), "File kosong (0 bytes)")

    # Gunakan ffprobe untuk membaca metadata
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration,format_name,size:stream=sample_rate,channels",
        "-of", "default=noprint_wrappers=1:nokey=0",
        str(file_path)
    ]

    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )

        if result.returncode != 0:
            stderr = result.stderr.decode("utf-8", errors="replace")
            raise AudioValidationError(str(file_path), f"Tidak dapat membaca file audio: {stderr[:200]}")

        output = result.stdout.decode("utf-8", errors="replace")

        # Parse output
        duration = 0.0
        sample_rate = 0
        channels = 0
        fmt = "unknown"
        size_bytes = file_path.stat().st_size

        for line in output.splitlines():
            if "=" in line:
                key, _, val = line.partition("=")
                key = key.strip()
                val = val.strip()
                try:
                    if key == "duration":
                        duration = float(val)
                    elif key == "sample_rate":
                        sample_rate = int(val)
                    elif key == "channels":
                        channels = int(val)
                    elif key == "format_name":
                        fmt = val.split(",")[0]  # Ambil format pertama
                except (ValueError, TypeError):
                    pass

        if duration <= 0:
            raise AudioValidationError(str(file_path), "Durasi audio tidak valid atau nol")

        log.info(
            f"Audio info: {file_path.name} | "
            f"{duration:.1f}s | {sample_rate}Hz | "
            f"{'stereo' if channels == 2 else 'mono'} | {fmt}"
        )

        return AudioInfo(
            path=file_path,
            duration_seconds=duration,
            sample_rate=sample_rate,
            channels=channels,
            format=fmt,
            size_bytes=size_bytes,
        )

    except FileNotFoundError:
        raise FFmpegNotFoundError()


# ─── Preprocessing ─────────────────────────────────────────────────────────────

def preprocess_audio(
    input_path: str | Path,
    output_path: str | Path,
) -> Path:
    """
    Normalisasi audio input ke format internal yang cocok untuk RVC:
    - Format: WAV
    - Sample rate: 44100 Hz
    - Channels: mono (1)
    - Codec: PCM 16-bit

    Input bisa berupa: wav, mp3, m4a, ogg, flac, dll.

    Args:
        input_path:  Path ke file audio input
        output_path: Path ke file WAV output yang akan dibuat

    Returns:
        Path ke file output
    """
    input_path  = Path(input_path)
    output_path = Path(output_path)

    log.info(f"Preprocessing audio: {input_path.name}")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    _run_ffmpeg([
        "-y",                       # Overwrite output jika ada
        "-i", str(input_path),
        "-ar", str(_INTERNAL_SR),   # Sample rate
        "-ac", str(_INTERNAL_CHANNELS),  # Mono
        "-c:a", "pcm_s16le",        # PCM 16-bit LE
        "-vn",                      # Hapus video stream jika ada
        str(output_path),
    ], description=f"preprocess {input_path.name}")

    log.info(f"Preprocessing selesai: {output_path.name}")
    return output_path


# ─── Splitting ─────────────────────────────────────────────────────────────────

def split_audio(
    input_path: str | Path,
    chunk_dir: str | Path,
    chunk_duration: int = 30,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> list[Path]:
    """
    Split audio menjadi chunk-chunk berdasarkan durasi.
    Menggunakan FFmpeg segment filter — tidak load seluruh audio ke RAM.

    Args:
        input_path:        Path ke file audio (sudah di-preprocess)
        chunk_dir:         Direktori untuk menyimpan chunk
        chunk_duration:    Durasi setiap chunk dalam detik
        progress_callback: Callback (chunk_index, total_estimated) untuk progress

    Returns:
        List path chunk yang sudah dibuat, terurut
    """
    input_path = Path(input_path)
    chunk_dir  = Path(chunk_dir)
    chunk_dir.mkdir(parents=True, exist_ok=True)

    # Template nama chunk: chunk_0001.wav, chunk_0002.wav, ...
    chunk_pattern = chunk_dir / "chunk_%04d.wav"

    log.info(f"Splitting audio: {input_path.name} → chunk {chunk_duration}s")

    _run_ffmpeg([
        "-y",
        "-i", str(input_path),
        "-f", "segment",
        "-segment_time", str(chunk_duration),
        "-c:a", "pcm_s16le",
        "-ar", str(_INTERNAL_SR),
        "-ac", str(_INTERNAL_CHANNELS),
        "-reset_timestamps", "1",
        str(chunk_pattern),
    ], description=f"split {input_path.name}")

    # Kumpulkan dan sortir semua chunk yang dibuat
    chunks = sorted(chunk_dir.glob("chunk_*.wav"))

    if not chunks:
        raise AudioValidationError(
            str(input_path),
            "Tidak ada chunk yang dihasilkan setelah split"
        )

    log.info(f"Audio berhasil dibagi menjadi {len(chunks)} chunk")
    return chunks


# ─── Merging ───────────────────────────────────────────────────────────────────

def merge_audio(
    chunk_paths: list[str | Path],
    output_path: str | Path,
) -> Path:
    """
    Gabungkan chunk-chunk menjadi satu file audio.
    Menggunakan FFmpeg concat demuxer — urutan dijaga.

    Args:
        chunk_paths: List path chunk yang sudah diconvert (HARUS terurut)
        output_path: Path ke file output final

    Returns:
        Path ke file output
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if not chunk_paths:
        raise ValueError("Tidak ada chunk untuk digabungkan")

    chunk_paths = [Path(p) for p in chunk_paths]

    # Validasi semua chunk ada
    missing = [p for p in chunk_paths if not p.exists()]
    if missing:
        raise AudioValidationError(
            str(missing[0]),
            f"{len(missing)} chunk tidak ditemukan"
        )

    log.info(f"Menggabungkan {len(chunk_paths)} chunk → {output_path.name}")

    # Buat file list untuk FFmpeg concat
    concat_list = output_path.parent / "_concat_list.txt"
    try:
        with open(concat_list, "w", encoding="utf-8") as f:
            for chunk in chunk_paths:
                # FFmpeg concat memerlukan path dengan escape
                escaped = str(chunk.resolve()).replace("\\", "/").replace("'", "'\\''")
                f.write(f"file '{escaped}'\n")

        _run_ffmpeg([
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list),
            "-c:a", "pcm_s16le",
            "-ar", str(_INTERNAL_SR),
            str(output_path),
        ], description="merge chunks")

    finally:
        if concat_list.exists():
            concat_list.unlink()

    log.info(f"Merge selesai: {output_path.name}")
    return output_path


# ─── MP3 Conversion ────────────────────────────────────────────────────────────

def convert_to_mp3(
    wav_path: str | Path,
    mp3_path: str | Path,
    bitrate: str = "192k",
) -> Path:
    """
    Konversi file WAV ke MP3.

    Args:
        wav_path:  Path ke file WAV input
        mp3_path:  Path ke file MP3 output
        bitrate:   Bitrate MP3 (default: 192k)

    Returns:
        Path ke file MP3
    """
    wav_path = Path(wav_path)
    mp3_path = Path(mp3_path)
    mp3_path.parent.mkdir(parents=True, exist_ok=True)

    log.info(f"Konversi ke MP3: {wav_path.name} → {mp3_path.name}")

    _run_ffmpeg([
        "-y",
        "-i", str(wav_path),
        "-codec:a", "libmp3lame",
        "-q:a", "2",      # VBR quality ~190kbps
        "-ar", "44100",
        str(mp3_path),
    ], description="wav_to_mp3")

    log.info(f"MP3 selesai: {mp3_path.name} ({_file_size_str(mp3_path)})")
    return mp3_path


# ─── Cleanup ───────────────────────────────────────────────────────────────────

def cleanup_temp_dir(temp_dir: str | Path) -> None:
    """
    Hapus semua file temporary di direktori.
    Aman dipanggil meski direktori tidak ada.

    Args:
        temp_dir: Direktori temporary yang akan dibersihkan
    """
    temp_dir = Path(temp_dir)
    if temp_dir.exists():
        try:
            shutil.rmtree(temp_dir)
            log.debug(f"Temp dir dibersihkan: {temp_dir}")
        except Exception as e:
            log.warning(f"Gagal membersihkan temp dir {temp_dir}: {e}")
    gc.collect()


# ─── Helpers ───────────────────────────────────────────────────────────────────

def _file_size_str(path: Path) -> str:
    """Format ukuran file."""
    try:
        size = path.stat().st_size
        if size < 1024 * 1024:
            return f"{size / 1024:.0f} KB"
        return f"{size / (1024 * 1024):.1f} MB"
    except Exception:
        return "?"
