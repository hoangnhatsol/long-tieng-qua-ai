import os
import sys

from tts_core import (
    MODELS,
    OUTPUT_DIR,
    TTSEngine,
    TTSError,
    configure_stdio,
)

configure_stdio()
engine = TTSEngine()

import gradio as gr

try:
    DEVICE_LABEL = engine.initialize()
except TTSError as exc:
    print(f"[F5-TTS-VI] LỖI: {exc}")
    sys.exit(1)

DEFAULT_MODEL = engine.default_model


def synthesize(
    model_key: str,
    ref_audio_path: str,
    ref_text: str,
    gen_text: str,
    speed: float,
    nfe_step: int,
    pause_ms: int,
    normalize_text: bool,
    denoise_ref: bool,
    remove_silence: bool,
):
    try:
        out_path, status_msg = engine.synthesize(
            model_key=model_key,
            ref_audio_path=ref_audio_path,
            ref_text=ref_text,
            gen_text=gen_text,
            speed=speed,
            nfe_step=nfe_step,
            pause_ms=pause_ms,
            normalize_text=normalize_text,
            denoise_ref=denoise_ref,
            remove_silence=remove_silence,
        )
        return str(out_path), status_msg
    except TTSError as exc:
        raise gr.Error(str(exc)) from exc


with gr.Blocks(title="F5-TTS Tiếng Việt — Nhân bản giọng nói AI") as demo:
    gr.Markdown(
        f"# 🎙️ F5-TTS Tiếng Việt (Giao diện Web)\n"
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
            pause_slider = gr.Slider(
                minimum=0,
                maximum=1000,
                value=250,
                step=50,
                label="Nghỉ giữa các đoạn / câu (ms)",
            )
            with gr.Row():
                normalize_chk = gr.Checkbox(value=True, label="Tự chuẩn hóa số & viết tắt")
                denoise_chk = gr.Checkbox(value=False, label="Lọc ồn nhẹ giọng mẫu")
                remove_silence_chk = gr.Checkbox(value=False, label="Cắt khoảng lặng dài")

        with gr.Column(scale=1):
            gen_text_input = gr.Textbox(
                label="3. Kịch bản tiếng Việt cần AI đọc (hỗ trợ [TênPreset] đầu dòng)",
                placeholder="Nhập đoạn văn bản tiếng Việt bạn muốn AI đọc...",
                lines=9,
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
            pause_slider,
            normalize_chk,
            denoise_chk,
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
        print(f"[F5-TTS-VI] Cổng {port} đang bận, tự động mở trên cổng trống khác...")
        demo.launch(
            server_name="127.0.0.1",
            server_port=None,
            inbrowser=True,
            allowed_paths=[str(OUTPUT_DIR)],
        )
