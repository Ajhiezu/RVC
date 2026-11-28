"""
app/config.py — Konfigurasi terpusat dari .env
=============================================
Semua konfigurasi aplikasi dibaca dari file .env di root project.
Ubah .env untuk menyesuaikan tanpa mengubah source code.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# ─── Load .env ────────────────────────────────────────────────────────────────

# Cari .env dari root project (dua level di atas app/)
_ROOT = Path(__file__).parent.parent
_ENV_FILE = _ROOT / ".env"

load_dotenv(_ENV_FILE, override=False)

# ─── Helper ────────────────────────────────────────────────────────────────────

def _path(key: str, default: str) -> Path:
    """Ambil path dari env, resolve relatif ke root project."""
    val = os.getenv(key, default)
    p = Path(val)
    if not p.is_absolute():
        p = _ROOT / p
    return p

def _float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, str(default)))
    except (ValueError, TypeError):
        return default

def _int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except (ValueError, TypeError):
        return default

# ─── Project Root ──────────────────────────────────────────────────────────────

ROOT_DIR: Path = _ROOT

# ─── Model Paths ───────────────────────────────────────────────────────────────

MODEL_PATH: Path = _path(
    "MODEL_PATH",
    "Hu_Tao_V2_48000Hz_Magio_Crepe/HuTao48000_e399_s12369 L28.pth"
)

INDEX_PATH: Path = _path(
    "INDEX_PATH",
    "Hu_Tao_V2_48000Hz_Magio_Crepe/added_IVF1826_Flat_nprobe_1_HuTao48000_v2.index"
)

# ─── Directories ───────────────────────────────────────────────────────────────

INPUT_DIR:  Path = _path("INPUT_DIR",  "input")
OUTPUT_DIR: Path = _path("OUTPUT_DIR", "output")
TEMP_DIR:   Path = _path("TEMP_DIR",   "temp")
LOG_DIR:    Path = _path("LOG_DIR",    "logs")

# Pastikan direktori ada
for _d in [INPUT_DIR, OUTPUT_DIR, TEMP_DIR, LOG_DIR]:
    _d.mkdir(parents=True, exist_ok=True)

# ─── Audio Processing ──────────────────────────────────────────────────────────

CHUNK_DURATION: int = _int("CHUNK_DURATION", 30)  # detik

# ─── Conversion Defaults ───────────────────────────────────────────────────────

PITCH:         int   = _int("PITCH", 0)
F0_METHOD:     str   = os.getenv("F0_METHOD", "rmvpe")
INDEX_RATE:    float = _float("INDEX_RATE", 0.75)
FILTER_RADIUS: int   = _int("FILTER_RADIUS", 3)
RMS_MIX_RATE:  float = _float("RMS_MIX_RATE", 0.25)
PROTECT:       float = _float("PROTECT", 0.33)

# ─── Processing ────────────────────────────────────────────────────────────────

MAX_WORKERS: int = _int("MAX_WORKERS", 1)
DEVICE:      str = os.getenv("DEVICE", "cpu")

# ─── API Server ────────────────────────────────────────────────────────────────

API_HOST: str = os.getenv("API_HOST", "127.0.0.1")
API_PORT: int = _int("API_PORT", 8000)

# ─── Output ────────────────────────────────────────────────────────────────────

OUTPUT_FORMAT: str = os.getenv("OUTPUT_FORMAT", "both").lower()  # wav, mp3, both

# ─── Valid F0 Methods ──────────────────────────────────────────────────────────

VALID_F0_METHODS = ["rmvpe", "harvest", "crepe", "pm"]

# ─── Debug Info ────────────────────────────────────────────────────────────────

def print_config() -> None:
    """Tampilkan konfigurasi aktif (untuk debugging)."""
    print("=" * 60)
    print("  Hu Tao Voice Converter — Konfigurasi")
    print("=" * 60)
    print(f"  ROOT:          {ROOT_DIR}")
    print(f"  MODEL_PATH:    {MODEL_PATH}")
    print(f"  INDEX_PATH:    {INDEX_PATH}")
    print(f"  DEVICE:        {DEVICE}")
    print(f"  CHUNK_DURATION:{CHUNK_DURATION}s")
    print(f"  F0_METHOD:     {F0_METHOD}")
    print(f"  PITCH:         {PITCH}")
    print(f"  INDEX_RATE:    {INDEX_RATE}")
    print(f"  FILTER_RADIUS: {FILTER_RADIUS}")
    print(f"  RMS_MIX_RATE:  {RMS_MIX_RATE}")
    print(f"  PROTECT:       {PROTECT}")
    print(f"  OUTPUT_FORMAT: {OUTPUT_FORMAT}")
    print("=" * 60)


if __name__ == "__main__":
    print_config()
