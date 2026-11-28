"""
app/utils/errors.py — Custom exception classes
================================================
Semua error memiliki pesan user-friendly.
Traceback lengkap disimpan ke log, tidak ditampilkan ke user.
"""


class HuTaoError(Exception):
    """Base exception untuk semua error aplikasi."""
    pass


class ModelNotFoundError(HuTaoError):
    """Model .pth tidak ditemukan."""
    def __init__(self, model_path: str):
        super().__init__(
            f"Model tidak ditemukan: {model_path}\n\n"
            f"Pastikan file .pth tersedia.\n"
            f"Letakkan model di folder models/hu_tao/ atau\n"
            f"ubah MODEL_PATH di file .env"
        )
        self.model_path = model_path


class ModelIncompatibleError(HuTaoError):
    """Model tidak kompatibel dengan RVC engine."""
    def __init__(self, detail: str = ""):
        msg = "Model tidak kompatibel dengan RVC engine yang digunakan."
        if detail:
            msg += f"\nDetail: {detail}"
        super().__init__(msg)


class IndexNotFoundWarning(UserWarning):
    """Index file tidak ditemukan — bukan error, hanya warning."""
    pass


class FFmpegNotFoundError(HuTaoError):
    """FFmpeg tidak tersedia di PATH."""
    def __init__(self):
        super().__init__(
            "FFmpeg tidak ditemukan.\n\n"
            "Silakan install FFmpeg:\n"
            "  1. Download dari https://ffmpeg.org/download.html\n"
            "  2. Ekstrak dan tambahkan folder bin/ ke PATH\n"
            "  3. Verifikasi: jalankan 'ffmpeg -version' di terminal"
        )


class AudioValidationError(HuTaoError):
    """File audio tidak valid atau tidak dapat dibaca."""
    def __init__(self, file_path: str, detail: str = ""):
        msg = f"File audio tidak valid: {file_path}"
        if detail:
            msg += f"\nDetail: {detail}"
        super().__init__(msg)


class MemoryError_(HuTaoError):
    """Kelebihan memori saat processing."""
    def __init__(self):
        super().__init__(
            "MemoryError: Kehabisan RAM saat memproses audio.\n\n"
            "Solusi:\n"
            "  1. Kurangi CHUNK_DURATION menjadi 15-20 detik di file .env\n"
            "  2. Tutup aplikasi lain yang sedang berjalan\n"
            "  3. Restart komputer jika RAM masih penuh"
        )


class ConversionError(HuTaoError):
    """Error umum saat proses voice conversion."""
    def __init__(self, chunk: int | None = None, detail: str = ""):
        if chunk is not None:
            msg = f"Gagal melakukan conversion pada chunk {chunk}."
        else:
            msg = "Gagal melakukan voice conversion."
        if detail:
            msg += f"\nDetail: {detail}"
        super().__init__(msg)


class JobNotFoundError(HuTaoError):
    """Job ID tidak ditemukan."""
    def __init__(self, job_id: str):
        super().__init__(f"Job tidak ditemukan: {job_id}")
        self.job_id = job_id


class JobCancelledError(HuTaoError):
    """Job dibatalkan oleh user."""
    def __init__(self, job_id: str):
        super().__init__(f"Job dibatalkan: {job_id}")
        self.job_id = job_id
