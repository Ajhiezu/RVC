"""
app/services/progress_manager.py — Job tracking dan progress
=============================================================
In-memory state machine untuk tracking job.
Digunakan oleh CLI (print) dan API (JSON endpoint).

Status lifecycle:
    queued → preparing → splitting → converting → merging → completed
                                                           → failed
                                                           → cancelled
"""

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from threading import Lock
from typing import Optional


class JobStatus(str, Enum):
    QUEUED     = "queued"
    PREPARING  = "preparing"
    SPLITTING  = "splitting"
    CONVERTING = "converting"
    MERGING    = "merging"
    COMPLETED  = "completed"
    FAILED     = "failed"
    CANCELLED  = "cancelled"


@dataclass
class JobProgress:
    """State progress untuk satu job."""
    job_id:        str
    status:        JobStatus = JobStatus.QUEUED
    current_chunk: int       = 0
    total_chunks:  int       = 0
    percent:       float     = 0.0
    stage:         str       = "Menunggu"
    error_message: Optional[str] = None

    # Timing
    started_at:   float = field(default_factory=time.time)
    completed_at: Optional[float] = None

    # Output
    output_wav: Optional[str] = None
    output_mp3: Optional[str] = None

    @property
    def elapsed_seconds(self) -> float:
        return time.time() - self.started_at

    @property
    def elapsed_str(self) -> str:
        return _format_time(self.elapsed_seconds)

    @property
    def eta_seconds(self) -> Optional[float]:
        """Estimasi waktu tersisa berdasarkan progress."""
        if self.percent <= 0 or self.percent >= 100:
            return None
        elapsed = self.elapsed_seconds
        # Estimasi berdasarkan kecepatan rata-rata
        total_estimated = elapsed / (self.percent / 100.0)
        remaining = total_estimated - elapsed
        return max(0, remaining)

    @property
    def eta_str(self) -> str:
        eta = self.eta_seconds
        if eta is None:
            return "--:--"
        return _format_time(eta)

    def to_dict(self) -> dict:
        """Serialize ke dict (untuk JSON API response)."""
        return {
            "job_id":        self.job_id,
            "status":        self.status.value,
            "percent":       round(self.percent, 1),
            "stage":         self.stage,
            "current_chunk": self.current_chunk,
            "total_chunks":  self.total_chunks,
            "elapsed":       self.elapsed_str,
            "eta":           self.eta_str,
            "error":         self.error_message,
            "output_wav":    self.output_wav,
            "output_mp3":    self.output_mp3,
        }


class ProgressManager:
    """
    Thread-safe manager untuk semua jobs.
    Singleton — gunakan instance global `progress_manager`.
    """

    def __init__(self):
        self._jobs: dict[str, JobProgress] = {}
        self._lock = Lock()

    def create_job(self) -> str:
        """Buat job baru dan kembalikan job_id."""
        job_id = str(uuid.uuid4())
        with self._lock:
            self._jobs[job_id] = JobProgress(job_id=job_id)
        return job_id

    def get(self, job_id: str) -> Optional[JobProgress]:
        """Dapatkan progress job. Return None jika tidak ada."""
        with self._lock:
            return self._jobs.get(job_id)

    def update(self, job_id: str, **kwargs) -> None:
        """
        Update field-field job secara aman.

        Contoh:
            manager.update(job_id, status=JobStatus.CONVERTING, percent=45.0)
        """
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            for key, val in kwargs.items():
                if hasattr(job, key):
                    setattr(job, key, val)

    def set_converting(self, job_id: str, chunk: int, total: int) -> None:
        """Update status ke converting dengan info chunk."""
        percent = (chunk / total * 100) if total > 0 else 0
        self.update(
            job_id,
            status=JobStatus.CONVERTING,
            stage=f"Converting audio",
            current_chunk=chunk,
            total_chunks=total,
            percent=percent,
        )

    def set_completed(
        self,
        job_id: str,
        output_wav: Optional[str] = None,
        output_mp3: Optional[str] = None,
    ) -> None:
        """Mark job sebagai selesai."""
        self.update(
            job_id,
            status=JobStatus.COMPLETED,
            stage="Selesai",
            percent=100.0,
            completed_at=time.time(),
            output_wav=output_wav,
            output_mp3=output_mp3,
        )

    def set_failed(self, job_id: str, error: str) -> None:
        """Mark job sebagai gagal."""
        self.update(
            job_id,
            status=JobStatus.FAILED,
            stage="Gagal",
            error_message=error,
            completed_at=time.time(),
        )

    def is_cancelled(self, job_id: str) -> bool:
        """Cek apakah job dibatalkan."""
        with self._lock:
            job = self._jobs.get(job_id)
            return job is not None and job.status == JobStatus.CANCELLED

    def cancel(self, job_id: str) -> bool:
        """
        Request cancel untuk job.
        Return True jika berhasil di-cancel, False jika sudah selesai.
        """
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return False
            if job.status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
                return False
            job.status = JobStatus.CANCELLED
            job.stage = "Dibatalkan"
            job.completed_at = time.time()
            return True

    def cleanup_old_jobs(self, max_age_seconds: int = 3600) -> int:
        """Hapus job yang sudah lebih dari max_age_seconds. Return jumlah dihapus."""
        now = time.time()
        to_delete = []
        with self._lock:
            for job_id, job in self._jobs.items():
                if job.completed_at and (now - job.completed_at) > max_age_seconds:
                    to_delete.append(job_id)
            for job_id in to_delete:
                del self._jobs[job_id]
        return len(to_delete)


def _format_time(seconds: float) -> str:
    """Format detik ke MM:SS atau HH:MM:SS."""
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


# ─── Singleton global ──────────────────────────────────────────────────────────
progress_manager = ProgressManager()
