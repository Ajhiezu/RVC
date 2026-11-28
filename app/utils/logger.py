"""
app/utils/logger.py — Structured logging
=========================================
Log ke file logs/app.log + console.
Traceback lengkap selalu tersimpan ke log file.
Pesan user-facing tidak mengandung traceback mentah.
"""

import logging
import sys
from pathlib import Path


def setup_logger(name: str = "hutao", log_dir: Path | None = None) -> logging.Logger:
    """
    Setup logger dengan dual handler:
    - FileHandler  → logs/app.log (DEBUG level, full traceback)
    - StreamHandler → console    (INFO level, user-friendly)
    """
    if log_dir is None:
        # Default ke logs/ relatif terhadap root project
        log_dir = Path(__file__).parent.parent.parent / "logs"

    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "app.log"

    logger = logging.getLogger(name)

    # Hindari duplikasi handler jika logger sudah dikonfigurasi
    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)

    # ── File Handler (full detail) ──────────────────────────────────────────
    file_fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(filename)s:%(lineno)d | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(file_fmt)
    logger.addHandler(fh)

    # ── Console Handler (user-friendly) ────────────────────────────────────
    console_fmt = logging.Formatter(
        fmt="%(levelname)s  %(message)s"
    )
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(console_fmt)
    logger.addHandler(ch)

    return logger


# Singleton logger untuk seluruh aplikasi
log = setup_logger()
