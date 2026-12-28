"""Lõi xử lý F5-TTS Tiếng Việt dùng chung cho cả app desktop và giao diện web."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT_DIR = Path(__file__).resolve().parent
BIN_DIR = ROOT_DIR / "bin"
MODELS_DIR = ROOT_DIR / "models"
OUTPUT_DIR = ROOT_DIR / "outputs"
CACHE_DIR = ROOT_DIR / "cache"
RECORDINGS_DIR = CACHE_DIR / "recordings"

# Tự nhận diện cấu trúc Portable (models/) hoặc mã nguồn (ckpts/)
if (MODELS_DIR / "vi_voice").is_dir():
    VI_VOICE_DIR = MODELS_DIR / "vi_voice"
    VOCOS_DIR = MODELS_DIR / "vocos"
    PORTABLE_LAYOUT = True
else:
    VI_VOICE_DIR = ROOT_DIR / "ckpts" / "vi_voice"
    VOCOS_DIR = ROOT_DIR / "ckpts" / "vocos"
    PORTABLE_LAYOUT = False

MODEL_CFG = dict(
    dim=1024,
    depth=22,
    heads=16,
    ff_mult=2,
    text_dim=512,
    text_mask_padding=False,
    conv_layers=4,
    pe_attn_head=1,
)

MODEL_6000H_LABEL = "ViVoice 6000h (Khuyên dùng - đọc mượt nhất)"
MODEL_1000H_LABEL = "ViVoice 1000h (Bản gốc)"

MODELS: dict[str, tuple[Path, Path]] = {
    MODEL_6000H_LABEL: (
        VI_VOICE_DIR / "model_last_6000h.pt",
        VI_VOICE_DIR / "config_6000h.json",
    ),
    MODEL_1000H_LABEL: (
        VI_VOICE_DIR / "model_last.pt",
        VI_VOICE_DIR / "config.json",
    ),
}


class TTSError(Exception):
    """Lỗi nghiệp vụ có thông báo tiếng Việt thân thiện cho người dùng."""


def configure_stdio(log_file: Path | None = None) -> None:
    """Đảm bảo stdout/stderr luôn dùng UTF-8 và không bị None khi chạy pythonw.exe."""
    if sys.stdout is None or sys.stderr is None:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        target = log_file or (CACHE_DIR / "desktop.log")
        stream = open(target, "w", encoding="utf-8", errors="replace", buffering=1)
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream
        return

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _find_ffmpeg_bin() -> str | None:
    if BIN_DIR.is_dir() and (BIN_DIR / "ffmpeg.exe").is_file():
        return str(BIN_DIR)
    if shutil.which("ffmpeg"):
        return None
    candidates = [Path(r"C:\ffmpeg\bin")]
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        winget_dir = Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
        if winget_dir.is_dir():
            for match in winget_dir.glob("*FFmpeg*/**/ffmpeg.exe"):
                candidates.insert(0, match.parent)
                break
    for folder in candidates:
        if (folder / "ffmpeg.exe").is_file():
            return str(folder)
    return None


def configure_environment() -> bool:
    """Thiết lập thư mục, FFmpeg và chế độ offline. Trả về True nếu có FFmpeg."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    ffmpeg_bin = _find_ffmpeg_bin()
    if ffmpeg_bin and ffmpeg_bin not in os.environ.get("PATH", ""):
        os.environ["PATH"] = ffmpeg_bin + os.pathsep + os.environ.get("PATH", "")

    if PORTABLE_LAYOUT or ((VOCOS_DIR / "config.yaml").is_file() and (VOCOS_DIR / "pytorch_model.bin").is_file()):
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("HF_HOME", str(CACHE_DIR))
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")

    return bool(shutil.which("ffmpeg"))


def make_output_path() -> Path:
    """Sinh tên file .wav có mili-giây và chống trùng khi tạo liên tiếp."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    out_path = OUTPUT_DIR / f"f5tts_vi_{stamp}.wav"
    counter = 1
    while out_path.exists():
        out_path = OUTPUT_DIR / f"f5tts_vi_{stamp}_{counter}.wav"
        counter += 1
    return out_path


def make_recording_path() -> Path:
    """Sinh đường dẫn lưu giọng mẫu vừa thu âm trong cache/recordings."""
    RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    return RECORDINGS_DIR / f"mau_thu_{stamp}.wav"


def has_local_vocos() -> bool:
    return (VOCOS_DIR / "config.yaml").is_file() and (VOCOS_DIR / "pytorch_model.bin").is_file()


def get_available_models() -> list[str]:
    return [k for k, (ckpt, vocab) in MODELS.items() if ckpt.is_file() and vocab.is_file()]


def get_default_model() -> str:
    available = get_available_models()
    if MODEL_6000H_LABEL in available:
        return MODEL_6000H_LABEL
    if available:
        return available[0]
    return MODEL_6000H_LABEL


def load_audio_samples(audio_path: str | Path) -> tuple[np.ndarray, int]:
    """Đọc file audio thành (float32 array, sample_rate) để phát lại bằng sounddevice."""
    path = Path(audio_path)
    if not path.is_file():
        raise TTSError("Không tìm thấy file âm thanh.")
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=False)
        return data, int(sr)
    except Exception:
        # Fallback qua pydub/FFmpeg cho .mp3, .m4a, .webm...
        try:
            from pydub import AudioSegment

            seg = AudioSegment.from_file(str(path))
            samples = np.array(seg.get_array_of_samples(), dtype=np.float32)
            max_val = float(1 << (8 * seg.sample_width - 1))
            if max_val > 0:
                samples /= max_val
            if seg.channels > 1:
                samples = samples.reshape((-1, seg.channels))
            return samples, int(seg.frame_rate)
        except FileNotFoundError as exc:
            raise TTSError(
                "Thiếu FFmpeg nên không đọc/phát được file audio này. "
                "Hãy đặt ffmpeg.exe và ffprobe.exe vào thư mục bin/ hoặc dùng file .wav."
            ) from exc
        except Exception as exc:
            raise TTSError(f"Không đọc được file âm thanh: {exc}") from exc


def get_audio_duration(audio_path: str | Path) -> float:
    """Lấy thời lượng (giây) của file audio."""
    path = Path(audio_path)
    try:
        return float(sf.info(str(path)).duration)
    except Exception:
        data, sr = load_audio_samples(path)
        return float(len(data)) / float(sr) if sr > 0 else 0.0


class TTSEngine:
    """Bộ máy F5-TTS Tiếng Việt nạp trễ (lazy-load) và an toàn giữa các luồng."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.has_ffmpeg = configure_environment()
        self.ready = False
        self.device = "cpu"
        self.device_label = "Đang khởi tạo..."
        self.default_model = get_default_model()

        self._torch = None
        self._DiT = None
        self._infer_process = None
        self._load_model = None
        self._preprocess_ref_audio_text = None
        self._remove_silence_for_generated_wav = None
        self._vocoder = None
        self._loaded_models: dict[str, object] = {}

    def initialize(self, status_cb=None) -> str:
        """Nạp PyTorch, Vocos và model mặc định. Gọi từ luồng nền để không treo UI."""
        with self._lock:
            if self.ready:
                return self.device_label

            def notify(msg: str) -> None:
                print(f"[F5-TTS-VI] {msg}")
                if status_cb:
                    status_cb(msg)

            if not self.has_ffmpeg:
                print(
                    "[F5-TTS-VI] CẢNH BÁO: Không tìm thấy FFmpeg. "
                    "Các file .mp3/.m4a có thể không đọc được."
                )

            available = get_available_models()
            if not available:
                raise TTSError(
                    f"Không tìm thấy model tiếng Việt nào trong:\n{VI_VOICE_DIR}\n\n"
                    "Hãy chạy download_models.py hoặc tải model từ "
                    "hynt/F5-TTS-Vietnamese-ViVoice theo hướng dẫn trong README.md."
                )
            self.default_model = MODEL_6000H_LABEL if MODEL_6000H_LABEL in available else available[0]

            if PORTABLE_LAYOUT and not has_local_vocos():
                raise TTSError(
                    f"Thiếu file vocoder Vocos tại:\n{VOCOS_DIR}\n\n"
                    "Cần có đủ config.yaml và pytorch_model.bin (charactr/vocos-mel-24khz)."
                )

            notify("Đang nạp PyTorch và thư viện F5-TTS...")
            import torch
            from f5_tts.infer.utils_infer import (
                infer_process,
                load_model,
                load_vocoder,
                preprocess_ref_audio_text,
                remove_silence_for_generated_wav,
            )
            from f5_tts.model import DiT

            self._torch = torch
            self._DiT = DiT
            self._infer_process = infer_process
            self._load_model = load_model
            self._preprocess_ref_audio_text = preprocess_ref_audio_text
            self._remove_silence_for_generated_wav = remove_silence_for_generated_wav

            has_cuda = torch.cuda.is_available()
            self.device = "cuda" if has_cuda else "cpu"
            self.device_label = (
                f"GPU NVIDIA ({torch.cuda.get_device_name(0)})"
                if has_cuda
                else "CPU (không có card NVIDIA - chạy chậm hơn)"
            )
            notify(f"Thiết bị: {self.device_label} — đang nạp Vocos...")

            if has_local_vocos():
                self._vocoder = load_vocoder(
                    vocoder_name="vocos",
                    is_local=True,
                    local_path=str(VOCOS_DIR),
                    device=self.device,
                )
            else:
                self._vocoder = load_vocoder(vocoder_name="vocos", is_local=False, device=self.device)

            notify(f"Đang nạp model: {self.default_model}...")
            self._get_model_unlocked(self.default_model)
            self.ready = True
            return self.device_label

    def _get_model_unlocked(self, model_key: str):
        if model_key not in MODELS:
            raise TTSError(f"Model không hợp lệ: {model_key}")
        ckpt_path, vocab_path = MODELS[model_key]
        if not (ckpt_path.is_file() and vocab_path.is_file()):
            raise TTSError(
                f"Chưa có file model cho '{model_key}' trong {VI_VOICE_DIR}. "
                "Vui lòng tải đủ file .pt và config*.json theo hướng dẫn trong README.md."
            )
        if model_key not in self._loaded_models:
            print(f"[F5-TTS-VI] Đang nạp model: {model_key} ...")
            self._loaded_models[model_key] = self._load_model(
                self._DiT,
                MODEL_CFG,
                str(ckpt_path),
                mel_spec_type="vocos",
                vocab_file=str(vocab_path),
                device=self.device,
            )
        return self._loaded_models[model_key]

    def safe_remove_silence(self, wav_path: Path) -> bool:
        """Cắt khoảng lặng dài an toàn: không ghi đè file gốc nếu kết quả bị rỗng."""
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
            tmp_path = Path(tmp.name)
        try:
            shutil.copy2(wav_path, tmp_path)
            self._remove_silence_for_generated_wav(str(tmp_path))
            info = sf.info(str(tmp_path))
            if info.frames > 0 and info.duration >= 0.05:
                shutil.move(str(tmp_path), str(wav_path))
                return True
            return False
        finally:
            tmp_path.unlink(missing_ok=True)

    def synthesize(
        self,
        model_key: str,
        ref_audio_path: str | Path,
        ref_text: str,
        gen_text: str,
        speed: float = 1.0,
        nfe_step: int = 32,
        remove_silence: bool = False,
        status_cb=None,
    ) -> tuple[Path, str]:
        """Tổng hợp giọng nói tiếng Việt và trả về (đường dẫn file wav, thông báo)."""
        if not ref_audio_path:
            raise TTSError("Bạn cần chọn hoặc thu âm 1 đoạn giọng mẫu (5–10 giây) trước nhé!")
        ref_path = Path(ref_audio_path)
        if not ref_path.is_file():
            raise TTSError("Không tìm thấy file giọng mẫu vừa chọn. Hãy chọn hoặc thu âm lại nhé!")
        if not ref_text or not ref_text.strip():
            raise TTSError(
                "Bạn chưa nhập nội dung chữ của giọng mẫu ở ô số 2! "
                "Hãy gõ chính xác câu trong file mẫu rồi bấm tạo lại nhé."
            )
        if not gen_text or not gen_text.strip():
            raise TTSError("Bạn chưa nhập kịch bản tiếng Việt cần đọc ở ô số 3!")

        if not self.ready:
            self.initialize(status_cb=status_cb)

        with self._lock:
            if status_cb and model_key not in self._loaded_models:
                status_cb(f"Đang nạp model: {model_key}...")
            ema_model = self._get_model_unlocked(model_key)

            ref_text_clean = ref_text.strip().lower()
            gen_text_clean = gen_text.strip().lower()

            if status_cb:
                status_cb("Đang xử lý giọng mẫu và tổng hợp giọng nói...")

            ref_audio = None
            try:
                ref_audio, processed_ref_text = self._preprocess_ref_audio_text(
                    str(ref_path), ref_text_clean
                )
                ref_info = sf.info(ref_audio)
                if ref_info.frames <= 0 or ref_info.duration < 0.3:
                    raise TTSError(
                        "Đoạn giọng mẫu sau khi lọc khoảng lặng quá ngắn hoặc quá nhỏ (< 0.3 giây). "
                        "Vui lòng dùng file mẫu 5–10 giây nói rõ, đủ âm lượng!"
                    )

                final_wave, final_sample_rate, _ = self._infer_process(
                    ref_audio,
                    processed_ref_text.lower(),
                    gen_text_clean,
                    ema_model,
                    self._vocoder,
                    mel_spec_type="vocos",
                    nfe_step=int(nfe_step),
                    speed=float(speed),
                    device=self.device,
                )
            except TTSError:
                raise
            except FileNotFoundError as exc:
                if "ffmpeg" in str(exc).lower() or "ffprobe" in str(exc).lower() or not shutil.which("ffmpeg"):
                    raise TTSError(
                        "Thiếu FFmpeg nên không đọc được file audio này. "
                        "Hãy đặt ffmpeg.exe và ffprobe.exe vào thư mục bin/ hoặc dùng file .wav chuẩn PCM."
                    ) from exc
                raise
            except RuntimeError as exc:
                if "out of memory" in str(exc).lower() and self._torch.cuda.is_available():
                    self._torch.cuda.empty_cache()
                    raise TTSError(
                        "GPU bị tràn bộ nhớ (VRAM). Hãy rút ngắn kịch bản, đóng bớt ứng dụng dùng GPU rồi thử lại!"
                    ) from exc
                raise
            finally:
                if ref_audio:
                    try:
                        if Path(ref_audio).resolve() != ref_path.resolve():
                            Path(ref_audio).unlink(missing_ok=True)
                    except OSError:
                        pass

            if final_wave is None or len(final_wave) == 0:
                raise TTSError("Không tạo được âm thanh. Vui lòng kiểm tra lại giọng mẫu và kịch bản!")

            out_path = make_output_path()
            sf.write(str(out_path), final_wave, final_sample_rate)

            status_msg = f"Đã tạo xong và lưu tại: {out_path}"
            if remove_silence:
                if not self.safe_remove_silence(out_path):
                    status_msg += " (Giữ nguyên file gốc vì âm thanh nhỏ, tránh cắt rỗng.)"

            return out_path, status_msg
