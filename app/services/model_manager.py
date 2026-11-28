"""
app/services/model_manager.py — Validasi dan penemuan model
============================================================
Bertanggung jawab untuk:
- Mencari file .pth dan .index di direktori model
- Memvalidasi keberadaan file
- Memberikan error yang jelas jika model tidak ditemukan
"""

import warnings
from dataclasses import dataclass
from pathlib import Path

from app.utils.errors import ModelNotFoundError, IndexNotFoundWarning
from app.utils.logger import log


@dataclass
class ModelInfo:
    """Informasi model yang sudah divalidasi."""
    model_path: Path
    index_path: Path | None
    model_name: str
    has_index: bool


def validate_model(
    model_path: str | Path,
    index_path: str | Path | None = None
) -> ModelInfo:
    """
    Validasi bahwa model .pth ada dan dapat diakses.
    Index .index bersifat opsional — warning jika tidak ada.

    Args:
        model_path: Path ke file .pth
        index_path: Path ke file .index (opsional)

    Returns:
        ModelInfo dengan informasi model yang sudah divalidasi

    Raises:
        ModelNotFoundError: Jika file .pth tidak ditemukan
    """
    model_path = Path(model_path)
    log.debug(f"Memvalidasi model: {model_path}")

    # ── Validasi model .pth (wajib) ────────────────────────────────────────
    if not model_path.exists():
        raise ModelNotFoundError(str(model_path))

    if not model_path.is_file():
        raise ModelNotFoundError(str(model_path))

    if model_path.suffix.lower() != ".pth":
        log.warning(f"File model bukan .pth: {model_path.suffix} — tetap dicoba")

    log.info(f"Model ditemukan: {model_path.name} ({_human_size(model_path.stat().st_size)})")

    # ── Validasi index .index (opsional) ───────────────────────────────────
    has_index = False
    resolved_index: Path | None = None

    if index_path is not None:
        resolved_index = Path(index_path)
        if resolved_index.exists() and resolved_index.is_file():
            has_index = True
            log.info(f"Index ditemukan: {resolved_index.name} ({_human_size(resolved_index.stat().st_size)})")
        else:
            warnings.warn(
                f"Index file tidak ditemukan: {resolved_index}\n"
                f"Conversion akan dilanjutkan tanpa index.\n"
                f"Kualitas voice similarity mungkin berkurang.",
                IndexNotFoundWarning,
                stacklevel=2
            )
            log.warning(f"Index tidak ditemukan di: {resolved_index} — lanjut tanpa index")
            resolved_index = None
    else:
        log.info("Tidak ada index path — conversion tanpa index retrieval")

    return ModelInfo(
        model_path=model_path,
        index_path=resolved_index,
        model_name=model_path.stem,
        has_index=has_index,
    )


def find_model_files(model_dir: str | Path) -> tuple[Path | None, Path | None]:
    """
    Cari file .pth dan .index di dalam direktori model.
    Berguna jika user tidak tahu nama file exak.

    Args:
        model_dir: Direktori yang berisi file model

    Returns:
        Tuple (pth_path, index_path) — index_path bisa None
    """
    model_dir = Path(model_dir)

    if not model_dir.exists():
        log.warning(f"Direktori model tidak ditemukan: {model_dir}")
        return None, None

    pth_files = list(model_dir.glob("*.pth"))
    index_files = list(model_dir.glob("*.index"))

    pth = pth_files[0] if pth_files else None
    index = index_files[0] if index_files else None

    if len(pth_files) > 1:
        log.warning(
            f"Ditemukan {len(pth_files)} file .pth di {model_dir}. "
            f"Menggunakan: {pth}"
        )

    return pth, index


def _human_size(size_bytes: int) -> str:
    """Convert bytes ke format yang mudah dibaca."""
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"
