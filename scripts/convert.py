#!/usr/bin/env python
"""
scripts/convert.py — CLI untuk Hu Tao Voice Converter
=======================================================

USAGE:
    python scripts/convert.py input/audio.mp3
    python scripts/convert.py input/audio.wav --pitch -2 --f0-method rmvpe
    python scripts/convert.py input/audio.wav --model path/to/model.pth --index path/to/model.index

EXAMPLES:
    # Konversi dengan setting default
    python scripts/convert.py input/test.wav

    # Konversi dengan pitch adjustment
    python scripts/convert.py input/test.wav --pitch -3

    # Konversi tanpa index
    python scripts/convert.py input/test.wav --no-index

    # Chunk 15 detik (lebih hemat RAM)
    python scripts/convert.py input/test.wav --chunk-duration 15

    # Output MP3 saja
    python scripts/convert.py input/test.wav --format mp3
"""

import argparse
import os
import sys
import time
import traceback
from pathlib import Path

# ── Force UTF-8 on Windows Console ───────────────────────────────────────────
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    os.system("")

# ── Pastikan root project ada di sys.path ──────────────────────────────────────
_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_ROOT))

from app.config import (
    CHUNK_DURATION, DEVICE, F0_METHOD, FILTER_RADIUS, INDEX_PATH,
    INDEX_RATE, MODEL_PATH, OUTPUT_FORMAT, PITCH, PROTECT, RMS_MIX_RATE,
    VALID_F0_METHODS, print_config,
)
from app.services.audio_processor import get_audio_info
from app.services.converter import ConversionJob, ConversionPipeline
from app.utils.errors import HuTaoError
from app.utils.logger import log


# ─── ANSI colors (Windows-compatible) ─────────────────────────────────────────

def _bold(s: str) -> str:
    return f"\033[1m{s}\033[0m"

def _green(s: str) -> str:
    return f"\033[92m{s}\033[0m"

def _yellow(s: str) -> str:
    return f"\033[93m{s}\033[0m"

def _red(s: str) -> str:
    return f"\033[91m{s}\033[0m"

def _cyan(s: str) -> str:
    return f"\033[96m{s}\033[0m"


# ─── Progress display ──────────────────────────────────────────────────────────

_LAST_LINE_LEN = 0

def _progress_callback(stage: str, chunk: int, total: int, percent: float) -> None:
    """Tampilkan progress di terminal dengan overwrite baris."""
    global _LAST_LINE_LEN

    if total > 0:
        bar_len = 30
        filled  = int(bar_len * percent / 100)
        bar     = "█" * filled + "░" * (bar_len - filled)
        line    = f"\r  [{bar}] {percent:5.1f}%  {stage}  [{chunk}/{total}]"
    else:
        line = f"\r  {stage}..."

    # Hapus baris sebelumnya
    spaces = " " * max(0, _LAST_LINE_LEN - len(line))
    print(f"{line}{spaces}", end="", flush=True)
    _LAST_LINE_LEN = len(line)


def _print_separator(char: str = "─", width: int = 60) -> None:
    print(char * width)


# ─── CLI Parser ───────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="convert.py",
        description="🎵 Hu Tao Voice Converter — Local AI Voice Conversion",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
F0 METHODS:
  rmvpe   Recommended untuk CPU — kualitas baik, tidak terlalu lambat
  harvest Lambat tapi stabil
  pm      Cepat tapi kualitas lebih rendah
  crepe   Kualitas tinggi tapi memerlukan GPU

EXAMPLES:
  python scripts/convert.py input/audio.mp3
  python scripts/convert.py input/audio.wav --pitch -3 --chunk-duration 15
  python scripts/convert.py input/audio.wav --model models/hu_tao/model.pth
        """
    )

    # ── Positional ─────────────────────────────────────────────────────────
    parser.add_argument(
        "input",
        type=str,
        nargs="?",
        default=None,
        help="Path ke file audio input (wav, mp3, m4a, ogg, flac)",
    )

    # ── Model ──────────────────────────────────────────────────────────────
    model_grp = parser.add_argument_group("Model")
    model_grp.add_argument(
        "--model", "-m",
        type=str,
        default=None,
        metavar="PATH",
        help=f"Path ke file model .pth (default: dari .env → {MODEL_PATH.name})",
    )
    model_grp.add_argument(
        "--index", "-idx",
        type=str,
        default=None,
        metavar="PATH",
        help="Path ke file index .index (opsional)",
    )
    model_grp.add_argument(
        "--no-index",
        action="store_true",
        help="Paksa konversi tanpa index meskipun tersedia",
    )

    # ── Conversion params ──────────────────────────────────────────────────
    conv_grp = parser.add_argument_group("Conversion Parameters")
    conv_grp.add_argument(
        "--pitch", "-p",
        type=int,
        default=PITCH,
        metavar="N",
        help=f"Transpose semitones [-12..+12] (default: {PITCH})",
    )
    conv_grp.add_argument(
        "--f0-method", "-f",
        type=str,
        choices=VALID_F0_METHODS,
        default=F0_METHOD,
        metavar="METHOD",
        help=f"Metode ekstraksi pitch (default: {F0_METHOD})",
    )
    conv_grp.add_argument(
        "--index-rate", "-ir",
        type=float,
        default=INDEX_RATE,
        metavar="FLOAT",
        help=f"Index rate 0.0-1.0 (default: {INDEX_RATE})",
    )
    conv_grp.add_argument(
        "--filter-radius", "-fr",
        type=int,
        default=FILTER_RADIUS,
        metavar="N",
        help=f"Filter radius 1-7 (default: {FILTER_RADIUS})",
    )
    conv_grp.add_argument(
        "--rms-mix-rate", "-rmr",
        type=float,
        default=RMS_MIX_RATE,
        metavar="FLOAT",
        help=f"RMS mix rate 0.0-1.0 (default: {RMS_MIX_RATE})",
    )
    conv_grp.add_argument(
        "--protect", "-pr",
        type=float,
        default=PROTECT,
        metavar="FLOAT",
        help=f"Consonant protection 0.0-0.5 (default: {PROTECT})",
    )

    # ── Audio processing ───────────────────────────────────────────────────
    audio_grp = parser.add_argument_group("Audio Processing")
    audio_grp.add_argument(
        "--chunk-duration", "-c",
        type=int,
        default=CHUNK_DURATION,
        metavar="SECONDS",
        help=f"Durasi chunk dalam detik (default: {CHUNK_DURATION}). Kurangi jika RAM tidak cukup.",
    )
    audio_grp.add_argument(
        "--format", "-fmt",
        type=str,
        choices=["wav", "mp3", "both"],
        default=OUTPUT_FORMAT,
        help=f"Format output (default: {OUTPUT_FORMAT})",
    )
    audio_grp.add_argument(
        "--output-name", "-o",
        type=str,
        default=None,
        metavar="NAME",
        help="Nama file output (tanpa ekstensi). Default: hutao_<input_name>",
    )

    # ── Debug ──────────────────────────────────────────────────────────────
    parser.add_argument(
        "--show-config",
        action="store_true",
        help="Tampilkan konfigurasi aktif dan keluar",
    )
    parser.add_argument(
        "--device",
        type=str,
        default=DEVICE,
        choices=["cpu", "cuda:0", "cuda:1"],
        help=f"Device untuk inference (default: {DEVICE})",
    )

    return parser


# ─── Main ─────────────────────────────────────────────────────────────────────

def main() -> int:
    """
    Entry point CLI.
    Returns exit code: 0 = sukses, 1 = error.
    """
    # Enable ANSI di Windows
    import os
    if sys.platform == "win32":
        os.system("")

    parser = build_parser()
    args   = parser.parse_args()

    # ── Show config ────────────────────────────────────────────────────────
    if args.show_config:
        print_config()
        return 0

    if not args.input:
        parser.print_help()
        return 1

    # ── Header ─────────────────────────────────────────────────────────────
    print()
    _print_separator("═")
    print(_bold("  🎵 Hu Tao Voice Converter"))
    print("     Local AI Voice Conversion — CPU Mode")
    _print_separator("═")
    print()

    # ── Resolve paths ──────────────────────────────────────────────────────
    input_path = Path(args.input)
    if not input_path.is_absolute():
        input_path = _ROOT / input_path

    if not input_path.exists():
        print(_red(f"✗ File input tidak ditemukan: {input_path}"))
        return 1

    # Model path
    model_path = Path(args.model) if args.model else None
    if model_path and not model_path.is_absolute():
        model_path = _ROOT / model_path

    # Index path
    if args.no_index:
        index_path = None
    elif args.index:
        index_path = Path(args.index)
        if not index_path.is_absolute():
            index_path = _ROOT / index_path
    else:
        index_path = None  # Akan digunakan default dari config

    # ── Audio info ─────────────────────────────────────────────────────────
    try:
        print(f"  {_cyan('Input:')} {input_path.name}")
        audio_info = get_audio_info(input_path)
        print(f"  {_cyan('Durasi:')} {audio_info.duration_str}")
        print(f"  {_cyan('Format:')} {audio_info.format} | {audio_info.sample_rate}Hz")
        estimated_chunks = max(1, int(audio_info.duration_seconds / args.chunk_duration))
        print(f"  {_cyan('Chunks:')} ~{estimated_chunks} (masing-masing {args.chunk_duration}s)")
        print(f"  {_cyan('Device:')} {args.device}")
        print(f"  {_cyan('F0 Method:')} {args.f0_method}")
        print(f"  {_cyan('Pitch:')} {args.pitch:+d} semitones")
        print()
    except HuTaoError as e:
        print(_red(f"✗ {e}"))
        return 1

    # ── Build job ──────────────────────────────────────────────────────────
    job = ConversionJob(
        input_path     = input_path,
        output_name    = args.output_name or "",
        model_path     = model_path,
        index_path     = index_path,
        chunk_duration = args.chunk_duration,
        f0method       = args.f0_method,
        pitch          = args.pitch,
        index_rate     = args.index_rate,
        filter_radius  = args.filter_radius,
        rms_mix_rate   = args.rms_mix_rate,
        protect        = args.protect,
        output_format  = args.format,
        device         = args.device,
    )

    # ── Konfirmasi sebelum mulai ───────────────────────────────────────────
    print(_bold("  Mulai conversion..."))
    print()

    # ── Run pipeline ──────────────────────────────────────────────────────
    pipeline = ConversionPipeline()
    start = time.time()

    try:
        result = pipeline.run(job, progress_callback=_progress_callback)
    except KeyboardInterrupt:
        print()
        print(_yellow("\n  ⚠ Conversion dibatalkan oleh user (Ctrl+C)"))
        return 1

    # Newline setelah progress bar
    print()
    print()

    # ── Result ────────────────────────────────────────────────────────────
    elapsed = time.time() - start

    if result.success:
        _print_separator("─")
        print(_green("  ✓ CONVERSION BERHASIL!"))
        _print_separator("─")

        if result.output_wav:
            print(f"  WAV: {result.output_wav}")
        if result.output_mp3:
            print(f"  MP3: {result.output_mp3}")

        print(f"  Chunks: {result.chunks_done}/{result.chunks_total}")

        total_s = int(elapsed)
        h, rem  = divmod(total_s, 3600)
        m, s    = divmod(rem, 60)
        time_str = f"{m:02d}:{s:02d}" if not h else f"{h:02d}:{m:02d}:{s:02d}"
        print(f"  Waktu proses: {time_str}")

        if result.chunks_done < result.chunks_total:
            failed = result.chunks_total - result.chunks_done
            print(_yellow(f"\n  ⚠ Peringatan: {failed} chunk gagal — hasil mungkin tidak lengkap"))
            print(  "    Lihat logs/app.log untuk detail")

        print()
        return 0

    else:
        _print_separator("─")
        print(_red("  ✗ CONVERSION GAGAL"))
        _print_separator("─")
        print()
        print(f"  Error: {result.error}")
        print()
        print("  Lihat logs/app.log untuk detail lengkap")
        print()
        return 1


if __name__ == "__main__":
    sys.exit(main())
