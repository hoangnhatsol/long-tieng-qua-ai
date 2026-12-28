"""Lõi xử lý F5-TTS Tiếng Việt dùng chung cho cả app desktop và giao diện web."""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path

import numpy as np
import soundfile as sf

from audio_utils import denoise_and_normalize
from presets import find_preset, load_custom_dict
from text_norm_vi import normalize_vi_text

ROOT_DIR = Path(__file__).resolve().parent
BIN_DIR = ROOT_DIR / "bin"
MODELS_DIR = ROOT_DIR / "models"
OUTPUT_DIR = ROOT_DIR / "outputs"
CACHE_DIR = ROOT_DIR / "cache"
RECORDINGS_DIR = CACHE_DIR / "recordings"

# Mặc định dùng models/ để thống nhất với download_models.py; chỉ dùng ckpts/ nếu có sẵn bố cục cũ
if (ROOT_DIR / "ckpts" / "vi_voice").is_dir() and not (MODELS_DIR / "vi_voice").is_dir():
    VI_VOICE_DIR = ROOT_DIR / "ckpts" / "vi_voice"
    VOCOS_DIR = ROOT_DIR / "ckpts" / "vocos"
    PORTABLE_LAYOUT = False
else:
    VI_VOICE_DIR = MODELS_DIR / "vi_voice"
    VOCOS_DIR = MODELS_DIR / "vocos"
    PORTABLE_LAYOUT = (ROOT_DIR / "python").is_dir()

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

TARGET_SAMPLE_RATE = 24000
HOP_LENGTH = 256
TARGET_RMS = 0.1
CROSS_FADE_DURATION = 0.15
CFG_STRENGTH = 2.0
SWAY_SAMPLING_COEF = -1.0
MAX_LOG_BYTES = 1_048_576  # 1 MB


class TTSError(Exception):
    """Lỗi nghiệp vụ có thông báo tiếng Việt thân thiện cho người dùng."""


class TTSCancelled(Exception):
    """Người dùng đã bấm Hủy trong lúc tạo giọng nói."""


def configure_stdio(log_file: Path | None = None) -> None:
    """Đảm bảo stdout/stderr luôn dùng UTF-8; khi chạy pythonw.exe thì ghi log nối tiếp (tối đa 1 MB)."""
    if sys.stdout is None or sys.stderr is None:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        target = log_file or (CACHE_DIR / "desktop.log")
        if target.is_file() and target.stat().st_size > MAX_LOG_BYTES:
            try:
                old = target.read_text(encoding="utf-8", errors="replace")
                target.write_text(old[-MAX_LOG_BYTES // 2 :], encoding="utf-8")
            except OSError:
                pass
        stream = open(target, "a", encoding="utf-8", errors="replace", buffering=1)
        stream.write(f"\n=== Phiên mới: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===\n")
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

    if PORTABLE_LAYOUT or has_local_vocos():
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("HF_HOME", str(CACHE_DIR))
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")

    return bool(shutil.which("ffmpeg"))


def make_output_path(ext: str = ".wav") -> Path:
    """Sinh tên file có mili-giây và chống trùng khi tạo liên tiếp."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    out_path = OUTPUT_DIR / f"f5tts_vi_{stamp}{ext}"
    counter = 1
    while out_path.exists():
        out_path = OUTPUT_DIR / f"f5tts_vi_{stamp}_{counter}{ext}"
        counter += 1
    return out_path


def make_recording_path() -> Path:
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
    """Đọc file audio thành (float32 array, sample_rate)."""
    path = Path(audio_path)
    if not path.is_file():
        raise TTSError("Không tìm thấy file âm thanh.")
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=False)
        return data, int(sr)
    except Exception:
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
    path = Path(audio_path)
    try:
        return float(sf.info(str(path)).duration)
    except Exception:
        data, sr = load_audio_samples(path)
        return float(len(data)) / float(sr) if sr > 0 else 0.0


def _split_oversized_piece(piece: str, max_bytes: int) -> list[str]:
    """Cắt câu quá dài theo dấu phẩy rồi theo khoảng trắng để tránh hụt hơi / lệch nhịp."""
    if len(piece.encode("utf-8")) <= max_bytes:
        return [piece]

    out: list[str] = []
    sub_parts = re.split(r"(?<=[,;:])\s+", piece)
    buf = ""
    for sp in sub_parts:
        sp = sp.strip()
        if not sp:
            continue
        candidate = f"{buf} {sp}".strip() if buf else sp
        if len(candidate.encode("utf-8")) <= max_bytes:
            buf = candidate
            continue
        if buf:
            out.append(buf)
            buf = ""
        if len(sp.encode("utf-8")) <= max_bytes:
            buf = sp
        else:
            # Cắt theo từng từ
            word_buf = ""
            for word in sp.split():
                cand_w = f"{word_buf} {word}".strip() if word_buf else word
                if len(cand_w.encode("utf-8")) <= max_bytes:
                    word_buf = cand_w
                else:
                    if word_buf:
                        out.append(word_buf)
                    word_buf = word
            if word_buf:
                buf = word_buf
    if buf:
        out.append(buf)
    return out


def chunk_text_vi(text: str, max_bytes: int = 220) -> list[str]:
    """Tách đoạn văn tiếng Việt thành các chunk vừa sức theo độ dài byte UTF-8."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    max_bytes = max(80, min(int(max_bytes), 260))

    sentences = re.split(r"(?<=[.!?…])\s+", cleaned)
    pieces: list[str] = []
    for sent in sentences:
        sent = sent.strip()
        if sent:
            pieces.extend(_split_oversized_piece(sent, max_bytes))

    chunks: list[str] = []
    cur = ""
    for piece in pieces:
        cand = f"{cur} {piece}".strip() if cur else piece
        if len(cand.encode("utf-8")) <= max_bytes:
            cur = cand
        else:
            if cur:
                chunks.append(cur)
            cur = piece
    if cur:
        chunks.append(cur)

    # Gộp đoạn cuối quá ngắn (< 12 byte) vào đoạn trước để giữ nhịp tự nhiên
    if len(chunks) >= 2 and len(chunks[-1].encode("utf-8")) < 12:
        chunks[-2] = f"{chunks[-2]} {chunks[-1]}".strip()
        chunks.pop()
    return chunks


def parse_dialogue_script(text: str) -> list[tuple[str | None, str]]:
    """Tách kịch bản hội thoại dạng `[TênPreset] Lời thoại...` theo từng đoạn/lượt."""
    segments: list[tuple[str | None, str]] = []
    current_speaker: str | None = None
    has_speaker_tag = False

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = re.match(r"^\[([^\]]+)\]\s*(.*)$", line)
        if match:
            has_speaker_tag = True
            current_speaker = match.group(1).strip()
            spoken = match.group(2).strip()
            if spoken:
                segments.append((current_speaker, spoken))
        else:
            segments.append((current_speaker if has_speaker_tag else None, line))

    return segments


def _cross_fade_concat(waves: list[np.ndarray], sr: int, fade_sec: float) -> np.ndarray:
    if not waves:
        return np.zeros(0, dtype=np.float32)
    if len(waves) == 1 or fade_sec <= 0:
        return np.concatenate(waves).astype(np.float32)

    result = waves[0].astype(np.float32)
    fade_samples_base = int(fade_sec * sr)
    for nxt in waves[1:]:
        nxt_arr = nxt.astype(np.float32)
        fade = min(fade_samples_base, len(result), len(nxt_arr))
        if fade <= 0:
            result = np.concatenate([result, nxt_arr])
            continue
        fade_out = np.linspace(1.0, 0.0, fade, dtype=np.float32)
        fade_in = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        overlap = result[-fade:] * fade_out + nxt_arr[:fade] * fade_in
        result = np.concatenate([result[:-fade], overlap, nxt_arr[fade:]])
    return result


def get_system_status(check_whisper: bool = True) -> dict:
    """Kiểm tra trạng thái model, Vocos, FFmpeg và khả năng chạy Whisper ASR."""
    import importlib.util

    ffmpeg_path = shutil.which("ffmpeg")
    whisper_cached = False
    hf_home = Path(os.environ.get("HF_HOME", str(CACHE_DIR)))
    for root in (hf_home / "hub", Path.home() / ".cache" / "huggingface" / "hub"):
        if (root / "models--openai--whisper-large-v3-turbo").is_dir():
            whisper_cached = True
            break

    tf_ok = False
    tf_note = "Chờ nạp mô hình..."
    if check_whisper:
        try:
            import transformers
            import torch

            tf_ver = transformers.__version__
            th_ver = torch.__version__
            if int(tf_ver.split(".")[0]) >= 5 and tuple(int(x) for x in th_ver.split("+")[0].split(".")[:2]) < (2, 6):
                tf_note = f"transformers {tf_ver} yêu cầu torch >= 2.6 (đang dùng {th_ver})"
            else:
                tf_ok = True
                tf_note = f"Sẵn sàng (transformers {tf_ver}, {'có cache Whisper' if whisper_cached else 'cần tải Whisper'})"
        except Exception as exc:
            tf_note = f"Không kiểm tra được: {exc}"

    return {
        "model_6000h": all(p.is_file() for p in MODELS[MODEL_6000H_LABEL]),
        "model_1000h": all(p.is_file() for p in MODELS[MODEL_1000H_LABEL]),
        "vocos_local": has_local_vocos(),
        "ffmpeg": bool(ffmpeg_path),
        "ffmpeg_path": ffmpeg_path or "",
        "whisper_ok": tf_ok and (whisper_cached or os.environ.get("HF_HUB_OFFLINE") != "1"),
        "whisper_note": tf_note,
        "has_gradio": importlib.util.find_spec("gradio") is not None,
    }


def download_missing_models(with_1000h: bool = False, status_cb=None) -> None:
    """Tải model tiếng Việt & Vocos từ Hugging Face (tạm bật chế độ online)."""
    from huggingface_hub import hf_hub_download

    prev_offline = os.environ.get("HF_HUB_OFFLINE")
    os.environ["HF_HUB_OFFLINE"] = "0"
    try:
        targets = [
            ("hynt/F5-TTS-Vietnamese-ViVoice", VI_VOICE_DIR, ["model_last_6000h.pt", "config_6000h.json"]),
            ("charactr/vocos-mel-24khz", VOCOS_DIR, ["config.yaml", "pytorch_model.bin"]),
        ]
        if with_1000h:
            targets[0][2].extend(["model_last.pt", "config.json"])

        for repo_id, dest_dir, files in targets:
            dest_dir.mkdir(parents=True, exist_ok=True)
            for name in files:
                dest_file = dest_dir / name
                if dest_file.is_file() and dest_file.stat().st_size > 0:
                    continue
                if status_cb:
                    status_cb(f"Đang tải {name} từ {repo_id}...")
                hf_hub_download(repo_id=repo_id, filename=name, local_dir=str(dest_dir))
    finally:
        if prev_offline is None:
            os.environ.pop("HF_HUB_OFFLINE", None)
        else:
            os.environ["HF_HUB_OFFLINE"] = prev_offline


class TTSEngine:
    """Bộ máy F5-TTS Tiếng Việt nạp trễ (lazy-load) và an toàn giữa các luồng."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.has_ffmpeg = configure_environment()
        self.ready = False
        self.device = "cpu"
        self.device_label = "Đang khởi tạo..."
        self.default_model = get_default_model()
        self.low_mem_mode = False

        self._torch = None
        self._torchaudio = None
        self._DiT = None
        self._convert_char_to_pinyin = None
        self._load_model = None
        self._preprocess_ref_audio_text = None
        self._remove_silence_for_generated_wav = None
        self._vocoder = None
        self._loaded_models: dict[str, object] = {}

    def initialize(self, status_cb=None, low_mem_mode: bool | None = None) -> str:
        """Nạp PyTorch, Vocos và model mặc định."""
        with self._lock:
            if self.ready:
                if low_mem_mode is not None:
                    self.low_mem_mode = bool(low_mem_mode)
                return self.device_label

            def notify(msg: str) -> None:
                print(f"[F5-TTS-VI] {msg}")
                if status_cb:
                    status_cb(msg)

            self.has_ffmpeg = configure_environment()
            if not self.has_ffmpeg:
                print(
                    "[F5-TTS-VI] CẢNH BÁO: Không tìm thấy FFmpeg. "
                    "Các file .mp3/.m4a có thể không đọc được."
                )

            available = get_available_models()
            if not available:
                raise TTSError(
                    f"Không tìm thấy model tiếng Việt nào trong:\n{VI_VOICE_DIR}\n\n"
                    "Hãy chạy download_models.py hoặc vào tab 'Thiết bị & Cài đặt' → 'Tải model bị thiếu'."
                )
            self.default_model = MODEL_6000H_LABEL if MODEL_6000H_LABEL in available else available[0]

            if PORTABLE_LAYOUT and not has_local_vocos():
                raise TTSError(
                    f"Thiếu file vocoder Vocos tại:\n{VOCOS_DIR}\n\n"
                    "Cần có đủ config.yaml và pytorch_model.bin (charactr/vocos-mel-24khz)."
                )

            notify("Đang nạp PyTorch và thư viện F5-TTS...")
            import torch
            import torchaudio
            from f5_tts.infer.utils_infer import (
                load_model,
                load_vocoder,
                preprocess_ref_audio_text,
                remove_silence_for_generated_wav,
            )
            from f5_tts.model import DiT
            from f5_tts.model.utils import convert_char_to_pinyin

            self._torch = torch
            self._torchaudio = torchaudio
            self._DiT = DiT
            self._convert_char_to_pinyin = convert_char_to_pinyin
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
            # Tự động bật tiết kiệm RAM khi chạy CPU
            self.low_mem_mode = (not has_cuda) if low_mem_mode is None else bool(low_mem_mode)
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

    def set_low_mem_mode(self, enabled: bool) -> None:
        self.low_mem_mode = bool(enabled)

    def free_memory(self, keep_model: str | None = None) -> None:
        """Giải phóng các model không dùng khỏi RAM/VRAM."""
        with self._lock:
            to_drop = [k for k in list(self._loaded_models.keys()) if k != keep_model]
            for k in to_drop:
                del self._loaded_models[k]
            if self._torch is not None and self._torch.cuda.is_available():
                self._torch.cuda.empty_cache()

    def _get_model_unlocked(self, model_key: str):
        if model_key not in MODELS:
            raise TTSError(f"Model không hợp lệ: {model_key}")
        ckpt_path, vocab_path = MODELS[model_key]
        if not (ckpt_path.is_file() and vocab_path.is_file()):
            raise TTSError(
                f"Chưa có file model cho '{model_key}' trong {VI_VOICE_DIR}. "
                "Vui lòng tải đủ file .pt và config*.json trong tab 'Thiết bị & Cài đặt' hoặc README.md."
            )
        if model_key not in self._loaded_models:
            if self.low_mem_mode and self._loaded_models:
                self._loaded_models.clear()
                if self._torch.cuda.is_available():
                    self._torch.cuda.empty_cache()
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

    def _prepare_ref_audio(self, ref_path: Path, ref_text: str, denoise_ref: bool):
        """Tiền xử lý giọng mẫu (tùy chọn lọc ồn < 80Hz). Trả về (temp_wav, ref_text, extra_temps)."""
        temp_files: list[Path] = []
        working_path = ref_path
        if denoise_ref:
            samples, sr = load_audio_samples(ref_path)
            cleaned = denoise_and_normalize(samples, sr)
            with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
                working_path = Path(tmp.name)
                temp_files.append(working_path)
            sf.write(str(working_path), cleaned, sr)

        ref_audio_str, processed_ref_text = self._preprocess_ref_audio_text(
            str(working_path), ref_text.strip().lower()
        )
        ref_audio_path = Path(ref_audio_str)
        if ref_audio_path.resolve() != ref_path.resolve() and ref_audio_path not in temp_files:
            temp_files.append(ref_audio_path)

        ref_info = sf.info(str(ref_audio_path))
        if ref_info.frames <= 0 or ref_info.duration < 0.3:
            for tf in temp_files:
                tf.unlink(missing_ok=True)
            raise TTSError(
                "Đoạn giọng mẫu sau khi lọc khoảng lặng quá ngắn hoặc quá nhỏ (< 0.3 giây). "
                "Vui lòng dùng file mẫu 5–10 giây nói rõ, đủ âm lượng!"
            )

        audio, sr = self._torchaudio.load(str(ref_audio_path))
        if audio.shape[0] > 1:
            audio = self._torch.mean(audio, dim=0, keepdim=True)
        rms = self._torch.sqrt(self._torch.mean(self._torch.square(audio)))
        if rms < TARGET_RMS and rms > 0:
            audio = audio * TARGET_RMS / rms
        if sr != TARGET_SAMPLE_RATE:
            audio = self._torchaudio.transforms.Resample(sr, TARGET_SAMPLE_RATE)(audio)
        audio = audio.to(self.device)

        ref_dur = float(audio.shape[-1]) / float(TARGET_SAMPLE_RATE)
        proc_txt = processed_ref_text.lower()
        if len(proc_txt[-1].encode("utf-8")) == 1:
            proc_txt = proc_txt + " "
        max_bytes = int(len(proc_txt.encode("utf-8")) / max(ref_dur, 0.5) * max(22.0 - ref_dur, 6.0))
        return audio, float(rms), proc_txt, max(80, min(max_bytes, 240)), temp_files

    def _infer_single_chunk(
        self,
        ema_model,
        audio,
        rms: float,
        ref_text: str,
        gen_text: str,
        nfe_step: int,
        speed: float,
    ) -> np.ndarray:
        """Tổng hợp 1 đoạn văn bản tuần tự, an toàn GPU và không bị ép speed=0.3 quá chậm."""
        local_speed = float(speed)
        if len(gen_text.encode("utf-8")) < 10:
            local_speed = min(local_speed, 0.85)

        final_text_list = self._convert_char_to_pinyin([ref_text + gen_text])
        ref_audio_len = audio.shape[-1] // HOP_LENGTH
        ref_text_len = max(1, len(ref_text.encode("utf-8")))
        gen_text_len = max(1, len(gen_text.encode("utf-8")))
        duration = ref_audio_len + max(
            12, int(ref_audio_len / ref_text_len * gen_text_len / max(local_speed, 0.3))
        )

        with self._torch.inference_mode():
            generated, _ = ema_model.sample(
                cond=audio,
                text=final_text_list,
                duration=duration,
                steps=int(nfe_step),
                cfg_strength=CFG_STRENGTH,
                sway_sampling_coef=SWAY_SAMPLING_COEF,
            )
            generated = generated.to(self._torch.float32)
            generated = generated[:, ref_audio_len:, :].permute(0, 2, 1)
            generated_wave = self._vocoder.decode(generated)
            if 0 < rms < TARGET_RMS:
                generated_wave = generated_wave * rms / TARGET_RMS
            return generated_wave.squeeze().cpu().numpy().astype(np.float32)

    def transcribe_ref_audio(self, ref_audio_path: str | Path) -> str:
        """Tự nhận diện chữ từ giọng mẫu bằng Whisper (chỉ khả dụng khi transformers tương thích)."""
        ref_path = Path(ref_audio_path)
        if not ref_path.is_file():
            raise TTSError("Hãy chọn hoặc thu âm giọng mẫu trước khi nhận diện chữ.")

        status = get_system_status()
        if not status["whisper_ok"]:
            raise TTSError(
                f"Tính năng tự nhận diện chữ (Whisper) hiện chưa khả dụng:\n{status['whisper_note']}.\n\n"
                "Hãy gõ trực tiếp câu trong đoạn giọng mẫu vào ô số 2 (để AI đọc chuẩn dấu tiếng Việt nhất)."
            )

        if not self.ready:
            self.initialize()

        with self._lock:
            from f5_tts.infer.utils_infer import transcribe

            try:
                text = transcribe(str(ref_path), language="vi")
                return (text or "").strip()
            except Exception as exc:
                raise TTSError(f"Không nhận diện được chữ từ giọng mẫu: {exc}") from exc

    def synthesize(
        self,
        model_key: str,
        ref_audio_path: str | Path,
        ref_text: str,
        gen_text: str,
        speed: float = 1.0,
        nfe_step: int = 32,
        remove_silence: bool = False,
        normalize_text: bool = True,
        denoise_ref: bool = False,
        pause_ms: int = 250,
        status_cb=None,
        progress_cb=None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[Path, str]:
        """Tổng hợp giọng nói (hỗ trợ cả đơn giọng lẫn hội thoại nhiều preset `[Tên] ...`)."""
        if not gen_text or not gen_text.strip():
            raise TTSError("Bạn chưa nhập kịch bản tiếng Việt cần đọc ở ô số 3!")

        raw_text = gen_text.strip()
        if normalize_text:
            raw_text = normalize_vi_text(raw_text, load_custom_dict())

        segments = parse_dialogue_script(raw_text)
        if not segments:
            raise TTSError("Kịch bản sau khi xử lý bị trống!")

        # Xác thực từng giọng nói được dùng trong kịch bản
        uses_default = any(spk is None for spk, _ in segments)
        if uses_default:
            if not ref_audio_path:
                raise TTSError("Bạn cần chọn hoặc thu âm 1 đoạn giọng mẫu (5–10 giây) trước nhé!")
            if not Path(ref_audio_path).is_file():
                raise TTSError("Không tìm thấy file giọng mẫu vừa chọn. Hãy chọn hoặc thu âm lại nhé!")
            if not ref_text or not ref_text.strip():
                raise TTSError(
                    "Bạn chưa nhập nội dung chữ của giọng mẫu ở ô số 2! "
                    "Hãy gõ chính xác câu trong file mẫu rồi bấm tạo lại nhé."
                )

        speaker_sources: dict[str, tuple[Path, str]] = {}
        for spk, _ in segments:
            if spk is None:
                key = "__default__"
                if key not in speaker_sources:
                    speaker_sources[key] = (Path(ref_audio_path), ref_text.strip())
            else:
                if spk in speaker_sources:
                    continue
                found = find_preset(spk)
                if not found:
                    raise TTSError(
                        f"Không tìm thấy preset giọng mẫu '[{spk}]'. "
                        "Hãy lưu preset với tên đúng như trong ngoặc vuông trước khi tạo hội thoại!"
                    )
                _, info = found
                speaker_sources[spk] = (Path(info["resolved_audio"]), info.get("ref_text", "").strip())

        if not self.ready:
            self.initialize(status_cb=status_cb)

        with self._lock:
            if status_cb and model_key not in self._loaded_models:
                status_cb(f"Đang nạp model: {model_key}...")
            ema_model = self._get_model_unlocked(model_key)

            prepared: dict[str, tuple] = {}
            all_temps: list[Path] = []
            segment_waves: list[np.ndarray] = []

            try:
                # Chuẩn bị giọng mẫu cho từng speaker
                for spk_key, (src_path, src_text) in speaker_sources.items():
                    if cancel_event and cancel_event.is_set():
                        raise TTSCancelled("Đã hủy thao tác.")
                    if status_cb:
                        label = "giọng mẫu mặc định" if spk_key == "__default__" else f"preset '{spk_key}'"
                        status_cb(f"Đang xử lý {label}...")
                    audio, rms, proc_txt, max_bytes, temps = self._prepare_ref_audio(
                        src_path, src_text, denoise_ref=denoise_ref
                    )
                    all_temps.extend(temps)
                    prepared[spk_key] = (audio, rms, proc_txt, max_bytes)

                # Chia chunk toàn bộ kịch bản để biết chính xác tổng số bước
                plan: list[tuple[str, list[str]]] = []
                total_chunks = 0
                for spk, seg_txt in segments:
                    spk_key = "__default__" if spk is None else spk
                    max_bytes = prepared[spk_key][3]
                    chunks = chunk_text_vi(seg_txt.lower(), max_bytes=max_bytes)
                    if chunks:
                        plan.append((spk_key, chunks))
                        total_chunks += len(chunks)

                if total_chunks == 0:
                    raise TTSError("Không tìm thấy nội dung chữ hợp lệ để đọc!")

                done = 0
                for seg_idx, (spk_key, chunks) in enumerate(plan):
                    audio, rms, proc_txt, _ = prepared[spk_key]
                    spk_name = "" if spk_key == "__default__" else f" — Giọng: {spk_key}"
                    chunk_waves: list[np.ndarray] = []

                    for ch in chunks:
                        if cancel_event and cancel_event.is_set():
                            raise TTSCancelled("Đã hủy thao tác.")
                        if status_cb:
                            status_cb(f"Đang tổng hợp đoạn {done + 1}/{total_chunks}{spk_name}...")
                        if progress_cb:
                            progress_cb(done, total_chunks, f"Đoạn {done + 1}/{total_chunks}{spk_name}")

                        wav = self._infer_single_chunk(
                            ema_model=ema_model,
                            audio=audio,
                            rms=rms,
                            ref_text=proc_txt,
                            gen_text=ch,
                            nfe_step=nfe_step,
                            speed=speed,
                        )
                        chunk_waves.append(wav)
                        done += 1
                        if progress_cb:
                            progress_cb(done, total_chunks, f"Hoàn tất {done}/{total_chunks}{spk_name}")

                    seg_wave = _cross_fade_concat(chunk_waves, TARGET_SAMPLE_RATE, CROSS_FADE_DURATION)
                    if seg_idx > 0 and pause_ms > 0:
                        silence_len = int(TARGET_SAMPLE_RATE * (int(pause_ms) / 1000.0))
                        segment_waves.append(np.zeros(silence_len, dtype=np.float32))
                    segment_waves.append(seg_wave)

            except (TTSError, TTSCancelled):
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
                        "GPU bị tràn bộ nhớ (VRAM). Hãy rút ngắn kịch bản, bật tiết kiệm RAM/VRAM hoặc giảm NFE Steps!"
                    ) from exc
                raise
            finally:
                for tf in all_temps:
                    try:
                        tf.unlink(missing_ok=True)
                    except OSError:
                        pass

            final_wave = np.concatenate(segment_waves).astype(np.float32) if segment_waves else np.zeros(0)
            if len(final_wave) == 0:
                raise TTSError("Không tạo được âm thanh. Vui lòng kiểm tra lại giọng mẫu và kịch bản!")

            out_path = make_output_path(".wav")
            sf.write(str(out_path), final_wave, TARGET_SAMPLE_RATE)

            status_msg = f"Đã tạo xong ({total_chunks} đoạn) và lưu tại: {out_path}"
            if remove_silence:
                if not self.safe_remove_silence(out_path):
                    status_msg += " (Giữ nguyên file gốc vì âm thanh nhỏ, tránh cắt rỗng.)"

            return out_path, status_msg
