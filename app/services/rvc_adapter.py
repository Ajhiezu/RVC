"""
app/services/rvc_adapter.py — Wrapper tipis untuk rvc-python
=============================================================
Adapter Pattern: mengisolasi dependency rvc-python dari sisa aplikasi.
Jika library rvc-python berganti API, hanya file ini yang perlu diubah.

Engine: rvc-python (pip install rvc-python)
Repo:   https://github.com/daswer123/rvc-python
"""

import gc
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

# ── Patch PyTorch 2.6+ weights_only for Fairseq checkpoint loading ────────────
try:
    import torch
    _orig_torch_load = torch.load
    def _patched_torch_load(*args, **kwargs):
        if "weights_only" not in kwargs:
            kwargs["weights_only"] = False
        return _orig_torch_load(*args, **kwargs)
    torch.load = _patched_torch_load
except Exception:
    pass

from app.utils.errors import ConversionError, ModelIncompatibleError
from app.utils.logger import log


@dataclass
class ConversionSettings:
    """
    Parameter untuk voice conversion.
    Semua nilai memiliki default yang aman untuk CPU inference.
    """
    f0method:     str   = "rmvpe"   # rmvpe, harvest, pm, crepe
    f0up_key:     int   = 0         # transpose semitones (-12 ~ +12)
    index_rate:   float = 0.75      # 0.0 ~ 1.0
    filter_radius: int  = 3         # 1 ~ 7
    resample_sr:  int   = 0         # 0 = tidak resample
    rms_mix_rate: float = 0.25      # 0.0 ~ 1.0
    protect:      float = 0.33      # 0.0 ~ 0.5


class RVCAdapter:
    """
    Adapter untuk rvc-python library.

    Gunakan class ini untuk semua operasi voice conversion.
    Jangan import rvc_python.infer langsung di luar file ini.

    Usage:
        adapter = RVCAdapter(device="cpu")
        adapter.load_model("model.pth", "model.index")
        adapter.convert("input.wav", "output.wav", ConversionSettings())
        adapter.unload_model()
    """

    def __init__(self, device: str = "cpu"):
        """
        Inisialisasi adapter.

        Args:
            device: "cpu" untuk CPU inference, "cuda:0" untuk GPU
        """
        self._device = device
        self._rvc = None          # Instance RVCInference
        self._model_loaded = False
        self._current_model: Optional[Path] = None
        self._current_index: Optional[Path] = None
        log.debug(f"RVCAdapter diinisialisasi dengan device: {device}")

    def load_model(
        self,
        model_path: str | Path,
        index_path: Optional[str | Path] = None
    ) -> None:
        """
        Load model RVC ke memory.

        Args:
            model_path: Path ke file .pth
            index_path: Path ke file .index (opsional)

        Raises:
            ModelIncompatibleError: Jika model tidak dapat dimuat
        """
        model_path = Path(model_path)
        index_path = Path(index_path) if index_path else None

        log.info(f"Loading model: {model_path.name}")

        # Unload model sebelumnya jika ada
        if self._model_loaded:
            self.unload_model()

        try:
            from rvc_python.infer import RVCInference  # type: ignore

            self._rvc = RVCInference(device=self._device)
            index_str = str(index_path) if index_path and index_path.exists() else ""
            self._rvc.load_model(str(model_path), version="v2", index_path=index_str)

            self._model_loaded = True
            self._current_model = model_path
            self._current_index = index_path

            log.info(f"Model berhasil dimuat: {model_path.name}")
            if index_path and index_path.exists():
                log.info(f"Index siap digunakan: {index_path.name}")

        except ImportError:
            raise ModelIncompatibleError(
                "Library rvc-python tidak terinstall.\n"
                "Jalankan: pip install rvc-python"
            )
        except MemoryError:
            from app.utils.errors import MemoryError_
            raise MemoryError_()
        except Exception as e:
            tb = traceback.format_exc()
            log.error(f"Gagal memuat model:\n{tb}")
            raise ModelIncompatibleError(
                f"Tidak dapat memuat model '{model_path.name}'.\n"
                f"Pastikan file .pth adalah model RVC v2 yang valid.\n"
                f"Error: {type(e).__name__}"
            )

    def convert(
        self,
        input_audio: str | Path,
        output_audio: str | Path,
        settings: ConversionSettings,
        chunk_num: Optional[int] = None
    ) -> None:
        """
        Jalankan voice conversion pada satu file audio.

        Args:
            input_audio:  Path ke file input (WAV, 44100Hz mono)
            output_audio: Path ke file output yang akan dibuat
            settings:     Parameter conversion
            chunk_num:    Nomor chunk (untuk logging/error)

        Raises:
            ConversionError: Jika conversion gagal
            RuntimeError:    Jika model belum dimuat
        """
        if not self._model_loaded or self._rvc is None:
            raise RuntimeError(
                "Model belum dimuat. Panggil load_model() terlebih dahulu."
            )

        input_audio  = Path(input_audio)
        output_audio = Path(output_audio)

        label = f"chunk {chunk_num}" if chunk_num is not None else "audio"
        log.debug(f"Converting {label}: {input_audio.name} → {output_audio.name}")

        try:
            # ── Set parameter via set_params ─────────────────────────────
            self._rvc.set_params(
                f0method      = settings.f0method,
                f0up_key      = settings.f0up_key,
                index_rate    = settings.index_rate if (self._current_index and self._current_index.exists()) else 0.0,
                filter_radius = settings.filter_radius,
                resample_sr   = settings.resample_sr,
                rms_mix_rate  = settings.rms_mix_rate,
                protect       = settings.protect,
            )

            # ── Jalankan inferensi ─────────────────────────────────────────
            self._rvc.infer_file(
                input_path  = str(input_audio),
                output_path = str(output_audio)
            )

            log.debug(f"Selesai converting {label}")

        except MemoryError:
            from app.utils.errors import MemoryError_
            raise MemoryError_()
        except Exception as e:
            tb = traceback.format_exc()
            log.error(f"Gagal converting {label}:\n{tb}")
            raise ConversionError(
                chunk=chunk_num,
                detail=f"{type(e).__name__}: {str(e)[:200]}"
            )

    def unload_model(self) -> None:
        """
        Unload model dari memory dan jalankan garbage collection.
        Panggil ini setelah selesai untuk membebaskan RAM.
        """
        if self._rvc is not None:
            try:
                # rvc-python tidak punya metode unload eksplisit,
                # tapi kita bisa hapus referensinya
                del self._rvc
                self._rvc = None
            except Exception:
                pass

        self._model_loaded = False
        self._current_model = None
        self._current_index = None

        # Force garbage collection untuk bebaskan RAM
        gc.collect()
        log.debug("Model diunload dan memory dibersihkan")

    @property
    def is_loaded(self) -> bool:
        return self._model_loaded

    @property
    def device(self) -> str:
        return self._device

    def __del__(self):
        """Pastikan model diunload saat objek dihapus."""
        try:
            self.unload_model()
        except Exception:
            pass
