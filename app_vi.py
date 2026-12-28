import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

# Đảm bảo in tiếng Việt/UTF-8 không lỗi trên console Windows (cp1252/cp1258)
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

ROOT_DIR = Path(__file__).resolve().parent
BIN_DIR = ROOT_DIR / "bin"
MODELS_DIR = ROOT_DIR / "models"
VI_VOICE_DIR = MODELS_DIR / "vi_voice"
VOCOS_DIR = MODELS_DIR / "vocos"
OUTPUT_DIR = ROOT_DIR / "outputs"
CACHE_DIR = ROOT_DIR / "cache"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# 100% Portable & Offline: ưu tiên FFmpeg và cache đi kèm trong thư mục này
if BIN_DIR.is_dir():
    os.environ["PATH"] = str(BIN_DIR) + os.pathsep + os.environ.get("PATH", "")
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HOME"] = str(CACHE_DIR)
os.environ["GRADIO_ANALYTICS_ENABLED"] = "False"

if not shutil.which("ffmpeg"):
    print(
        "[F5-TTS-VI Portable] CẢNH BÁO: Không tìm thấy FFmpeg (bin/ffmpeg.exe). "
        "Các file .mp3/.m4a hoặc thu âm micro trên trình duyệt có thể không đọc được."
    )

import gradio as gr
import soundfile as sf
import torch

from f5_tts.infer.utils_infer import (
    infer_process,
    load_model,
    load_vocoder,
    preprocess_ref_audio_text,
    remove_silence_for_generated_wav,
)
from f5_tts.model import DiT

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

MODELS = {
    "ViVoice 6000h (Khuyên dùng - đọc mượt nhất)": (
        VI_VOICE_DIR / "model_last_6000h.pt",
        VI_VOICE_DIR / "config_6000h.json",
    ),
    "ViVoice 1000h (Bản gốc)": (
        VI_VOICE_DIR / "model_last.pt",
        VI_VOICE_DIR / "config.json",
    ),
}

HAS_CUDA = torch.cuda.is_available()
DEVICE = "cuda" if HAS_CUDA else "cpu"
DEVICE_LABEL = f"GPU NVIDIA ({torch.cuda.get_device_name(0)})" if HAS_CUDA else "CPU (không có card NVIDIA - chạy chậm hơn)"
print(f"[F5-TTS-VI Portable] Thiết bị đang dùng: {DEVICE_LABEL}")

# Nạp Vocos hoàn toàn offline từ thư mục models/vocos đi kèm
if not ((VOCOS_DIR / "config.yaml").is_file() and (VOCOS_DIR / "pytorch_model.bin").is_file()):
    print(
        f"[F5-TTS-VI Portable] LỖI: Thiếu file vocoder Vocos tại: {VOCOS_DIR}\n"
        "Cần có đủ config.yaml và pytorch_model.bin (tải từ charactr/vocos-mel-24khz). Xem README.md."
    )
    sys.exit(1)

AVAILABLE_MODELS = [k for k, (ckpt, vocab) in MODELS.items() if ckpt.is_file() and vocab.is_file()]
if not AVAILABLE_MODELS:
    print(
        f"[F5-TTS-VI Portable] LỖI: Không tìm thấy model tiếng Việt nào trong: {VI_VOICE_DIR}\n"
        "Hãy tải model từ hynt/F5-TTS-Vietnamese-ViVoice (model_last_6000h.pt & config_6000h.json). Xem README.md."
    )
    sys.exit(1)

vocoder = load_vocoder(vocoder_name="vocos", is_local=True, local_path=str(VOCOS_DIR), device=DEVICE)
loaded_models = {}


def get_model(model_key: str):
    if model_key not in MODELS:
        raise gr.Error(f"Model không hợp lệ: {model_key}")
    ckpt_path, vocab_path = MODELS[model_key]
    if not (ckpt_path.is_file() and vocab_path.is_file()):
        raise gr.Error(
            f"Chưa có file model cho '{model_key}' trong {VI_VOICE_DIR}. "
            "Vui lòng tải đủ file .pt và config*.json theo hướng dẫn trong README.md."
        )
    if model_key not in loaded_models:
        print(f"[F5-TTS-VI Portable] Đang nạp model: {model_key} ...")
        loaded_models[model_key] = load_model(
            DiT,
            MODEL_CFG,
            str(ckpt_path),
            mel_spec_type="vocos",
            vocab_file=str(vocab_path),
            device=DEVICE,
        )
    return loaded_models[model_key]


DEFAULT_MODEL = (
    "ViVoice 6000h (Khuyên dùng - đọc mượt nhất)"
    if "ViVoice 6000h (Khuyên dùng - đọc mượt nhất)" in AVAILABLE_MODELS
    else AVAILABLE_MODELS[0]
)
get_model(DEFAULT_MODEL)


def make_output_path() -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    out_path = OUTPUT_DIR / f"f5tts_vi_{stamp}.wav"
    counter = 1
    while out_path.exists():
        out_path = OUTPUT_DIR / f"f5tts_vi_{stamp}_{counter}.wav"
        counter += 1
    return out_path


def safe_remove_silence(wav_path: Path) -> bool:
    """Cắt khoảng lặng dài an toàn: không ghi đè file gốc nếu kết quả bị rỗng."""
    with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
        tmp_path = Path(tmp.name)
    try:
        shutil.copy2(wav_path, tmp_path)
        remove_silence_for_generated_wav(str(tmp_path))
        info = sf.info(str(tmp_path))
        if info.frames > 0 and info.duration >= 0.05:
            shutil.move(str(tmp_path), str(wav_path))
            return True
        return False
    finally:
        tmp_path.unlink(missing_ok=True)


def synthesize(
    model_key: str,
    ref_audio_path: str,
    ref_text: str,
    gen_text: str,
    speed: float,
    nfe_step: int,
    remove_silence: bool,
):
    if not ref_audio_path:
        raise gr.Error("Bạn cần tải lên hoặc thu âm 1 đoạn giọng mẫu (5–10 giây) ở ô số 1 trước nhé!")
    if not Path(ref_audio_path).is_file():
        raise gr.Error("Không tìm thấy file giọng mẫu vừa chọn. Hãy tải lên hoặc thu âm lại nhé!")
    if not ref_text or not ref_text.strip():
        raise gr.Error("Bạn chưa nhập nội dung chữ của giọng mẫu vào ô số 2! Hãy gõ chính xác câu trong file mẫu rồi bấm tạo lại nhé.")
    if not gen_text or not gen_text.strip():
        raise gr.Error("Bạn chưa nhập kịch bản tiếng Việt cần đọc ở ô số 3!")

    ema_model = get_model(model_key)

    ref_text_clean = ref_text.strip().lower()
    gen_text_clean = gen_text.strip().lower()

    ref_audio = None
    try:
        ref_audio, processed_ref_text = preprocess_ref_audio_text(ref_audio_path, ref_text_clean)
        ref_info = sf.info(ref_audio)
        if ref_info.frames <= 0 or ref_info.duration < 0.3:
            raise gr.Error(
                "Đoạn giọng mẫu sau khi lọc khoảng lặng quá ngắn hoặc quá nhỏ (< 0.3 giây). "
                "Vui lòng dùng file mẫu 5–10 giây nói rõ, đủ âm lượng!"
            )

        final_wave, final_sample_rate, _ = infer_process(
            ref_audio,
            processed_ref_text.lower(),
            gen_text_clean,
            ema_model,
            vocoder,
            mel_spec_type="vocos",
            nfe_step=int(nfe_step),
            speed=float(speed),
            device=DEVICE,
        )
    except FileNotFoundError as exc:
        if "ffmpeg" in str(exc).lower() or "ffprobe" in str(exc).lower() or not shutil.which("ffmpeg"):
            raise gr.Error(
                "Thiếu FFmpeg nên không đọc được file audio này. "
                "Hãy đặt ffmpeg.exe và ffprobe.exe vào thư mục bin/ hoặc dùng file .wav chuẩn PCM."
            ) from exc
        raise
    except RuntimeError as exc:
        if "out of memory" in str(exc).lower() and torch.cuda.is_available():
            torch.cuda.empty_cache()
            raise gr.Error(
                "GPU bị tràn bộ nhớ (VRAM). Hãy rút ngắn kịch bản, đóng bớt ứng dụng dùng GPU rồi thử lại!"
            ) from exc
        raise
    finally:
        # Dọn file tạm sinh bởi preprocess_ref_audio_text để tránh đầy ổ đĩa
        if ref_audio:
            try:
                if Path(ref_audio).resolve() != Path(ref_audio_path).resolve():
                    Path(ref_audio).unlink(missing_ok=True)
            except OSError:
                pass

    if final_wave is None or len(final_wave) == 0:
        raise gr.Error("Không tạo được âm thanh. Vui lòng kiểm tra lại giọng mẫu và kịch bản!")

    out_path = make_output_path()
    sf.write(str(out_path), final_wave, final_sample_rate)

    status_msg = f"Đã tạo xong và lưu tại: {out_path}"
    if remove_silence:
        if not safe_remove_silence(out_path):
            status_msg += " (Giữ nguyên file gốc vì âm thanh nhỏ, tránh cắt rỗng.)"

    return str(out_path), status_msg


with gr.Blocks(title="F5-TTS Tiếng Việt Portable — Nhân bản giọng nói AI") as demo:
    gr.Markdown(
        f"# 🎙️ F5-TTS Tiếng Việt (Bản Portable Offline)\n"
        f"**Thiết bị đang chạy:** `{DEVICE_LABEL}`\n\n"
        "Tải lên hoặc thu âm **1 đoạn giọng mẫu rõ tiếng dài 5–10 giây**, nhập chính xác chữ của đoạn mẫu đó vào ô số 2, "
        "rồi dán kịch bản tiếng Việt cần đọc vào ô số 3."
    )

    with gr.Row():
        with gr.Column(scale=1):
            model_dropdown = gr.Dropdown(
                choices=list(MODELS.keys()),
                value=DEFAULT_MODEL,
                label="Chọn model tiếng Việt",
            )
            ref_audio_input = gr.Audio(
                label="1. Giọng mẫu (5–10 giây, rõ tiếng, không nhạc nền)",
                type="filepath",
                sources=["upload", "microphone"],
            )
            ref_text_input = gr.Textbox(
                label="2. Nội dung chữ của giọng mẫu (bắt buộc gõ chính xác để chuẩn dấu)",
                placeholder="Ví dụ: xin chào mọi người, hôm nay mình sẽ giới thiệu về sản phẩm này...",
                lines=2,
            )
            with gr.Row():
                speed_slider = gr.Slider(
                    minimum=0.7,
                    maximum=1.4,
                    value=1.0,
                    step=0.05,
                    label="Tốc độ đọc",
                )
                nfe_slider = gr.Slider(
                    minimum=16,
                    maximum=64,
                    value=32,
                    step=4,
                    label="Độ mượt (NFE Steps - 32 là chuẩn)",
                )
            remove_silence_chk = gr.Checkbox(
                value=False,
                label="Tự động cắt bớt khoảng lặng dài",
            )

        with gr.Column(scale=1):
            gen_text_input = gr.Textbox(
                label="3. Kịch bản tiếng Việt cần AI đọc (nên viết chữ cho số, ví dụ: 'tháng chín' thay vì 'tháng 9')",
                placeholder="Nhập đoạn văn bản tiếng Việt bạn muốn AI đọc...",
                lines=8,
            )
            run_btn = gr.Button("🔊 Tạo giọng nói", variant="primary")
            audio_output = gr.Audio(label="Kết quả giọng nói AI", type="filepath")
            status_box = gr.Textbox(label="Trạng thái & thư mục lưu file", interactive=False)

    run_btn.click(
        fn=synthesize,
        inputs=[
            model_dropdown,
            ref_audio_input,
            ref_text_input,
            gen_text_input,
            speed_slider,
            nfe_slider,
            remove_silence_chk,
        ],
        outputs=[audio_output, status_box],
    )

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "7860"))
    try:
        demo.launch(
            server_name="127.0.0.1",
            server_port=port,
            inbrowser=True,
            allowed_paths=[str(OUTPUT_DIR)],
        )
    except OSError:
        print(f"[F5-TTS-VI Portable] Cổng {port} đang bận, tự động mở trên cổng trống khác...")
        demo.launch(
            server_name="127.0.0.1",
            server_port=None,
            inbrowser=True,
            allowed_paths=[str(OUTPUT_DIR)],
        )
