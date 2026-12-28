"""Ứng dụng Desktop Windows (CustomTkinter + sounddevice) cho F5-TTS Tiếng Việt."""

from __future__ import annotations

import os
import shutil
import sys
import threading
import time
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox

from tts_core import (
    CACHE_DIR,
    MODELS,
    OUTPUT_DIR,
    TTSEngine,
    TTSError,
    configure_stdio,
    get_audio_duration,
    load_audio_samples,
    make_recording_path,
)

configure_stdio(CACHE_DIR / "desktop.log")

import customtkinter as ctk
import numpy as np
import sounddevice as sd
import soundfile as sf

MAX_RECORD_SECONDS = 30
COLOR_MUTED = ("#4b5563", "#9ca3af")
COLOR_OK = ("#15803d", "#4ade80")
COLOR_WARN = ("#b45309", "#fbbf24")
COLOR_ERR = ("#b91c1c", "#f87171")


def _format_duration(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    mins, secs = divmod(total, 60)
    return f"{mins:02d}:{secs:02d}"


class F5TTSDesktopApp(ctk.CTk):
    def __init__(self, check_mode: bool = False) -> None:
        super().__init__()
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.check_mode = check_mode
        self.engine = TTSEngine()

        self.ref_audio_path: Path | None = None
        self.output_audio_path: Path | None = None
        self.is_busy = False
        self.is_recording = False
        self.is_playing = False
        self._play_end_time = 0.0
        self._record_start_time = 0.0
        self._record_stream: sd.InputStream | None = None
        self._record_chunks: list[np.ndarray] = []
        self._record_samplerate = 24000
        self._closing = False

        self.title("F5-TTS Tiếng Việt — Lồng tiếng AI")
        self.geometry("980x690")
        self.minsize(860, 610)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_ui()
        self._center_window(980, 690)

        if not self.check_mode:
            self._start_model_init()

    def _center_window(self, w: int, h: int) -> None:
        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Header
        header = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 8))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="F5-TTS Tiếng Việt — Lồng tiếng AI",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).grid(row=0, column=0, sticky="w")

        self.device_label_widget = ctk.CTkLabel(
            header,
            text="Đang chuẩn bị nạp mô hình AI...",
            font=ctk.CTkFont(size=12),
            text_color=COLOR_MUTED,
        )
        self.device_label_widget.grid(row=1, column=0, sticky="w", pady=(2, 0))

        # Main 2-column body
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=20, pady=6)
        body.grid_columnconfigure(0, weight=5, uniform="cols")
        body.grid_columnconfigure(1, weight=6, uniform="cols")
        body.grid_rowconfigure(0, weight=1)

        # Left column: voice sample & settings
        left = ctk.CTkFrame(body, corner_radius=12)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            left, text="Chọn model tiếng Việt", font=ctk.CTkFont(size=13, weight="bold")
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 4))

        self.model_var = ctk.StringVar(value=self.engine.default_model)
        self.model_menu = ctk.CTkOptionMenu(
            left,
            values=list(MODELS.keys()),
            variable=self.model_var,
        )
        self.model_menu.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 12))

        # Sample audio card
        sample_card = ctk.CTkFrame(left, corner_radius=10)
        sample_card.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 12))
        sample_card.grid_columnconfigure((0, 1, 2, 3), weight=1)

        ctk.CTkLabel(
            sample_card,
            text="1. Giọng mẫu (5–10 giây, rõ tiếng, không nhạc nền)",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, columnspan=4, sticky="w", padx=12, pady=(10, 6))

        self.pick_btn = ctk.CTkButton(sample_card, text="Chọn file...", command=self._pick_ref_file)
        self.pick_btn.grid(row=1, column=0, padx=(12, 4), pady=4, sticky="ew")

        self.record_btn = ctk.CTkButton(
            sample_card,
            text="Thu âm",
            fg_color=("#dc2626", "#b91c1c"),
            hover_color=("#b91c1c", "#991b1b"),
            command=self._toggle_recording,
        )
        self.record_btn.grid(row=1, column=1, padx=4, pady=4, sticky="ew")

        self.play_ref_btn = ctk.CTkButton(
            sample_card,
            text="Nghe mẫu",
            fg_color=("#4b5563", "#374151"),
            hover_color=("#374151", "#1f2937"),
            state="disabled",
            command=self._play_ref_audio,
        )
        self.play_ref_btn.grid(row=1, column=2, padx=4, pady=4, sticky="ew")

        self.stop_ref_btn = ctk.CTkButton(
            sample_card,
            text="Dừng",
            fg_color=("#6b7280", "#4b5563"),
            hover_color=("#4b5563", "#374151"),
            command=self._stop_playback,
        )
        self.stop_ref_btn.grid(row=1, column=3, padx=(4, 12), pady=4, sticky="ew")

        self.ref_info_label = ctk.CTkLabel(
            sample_card,
            text="Chưa có giọng mẫu.",
            font=ctk.CTkFont(size=12),
            text_color=COLOR_MUTED,
            anchor="w",
            wraplength=360,
            justify="left",
        )
        self.ref_info_label.grid(row=2, column=0, columnspan=4, sticky="ew", padx=12, pady=(4, 10))

        # Reference text
        ctk.CTkLabel(
            left,
            text="2. Nội dung chữ của giọng mẫu (bắt buộc gõ chính xác)",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=3, column=0, sticky="w", padx=16, pady=(0, 4))

        self.ref_text_box = ctk.CTkTextbox(left, height=92, wrap="word", font=ctk.CTkFont(size=13))
        self.ref_text_box.grid(row=4, column=0, sticky="ew", padx=16, pady=(0, 12))

        # Speed slider
        speed_hdr = ctk.CTkFrame(left, fg_color="transparent")
        speed_hdr.grid(row=5, column=0, sticky="ew", padx=16)
        speed_hdr.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(speed_hdr, text="Tốc độ đọc", font=ctk.CTkFont(size=13)).grid(row=0, column=0, sticky="w")
        self.speed_value_label = ctk.CTkLabel(
            speed_hdr, text="1.00x", font=ctk.CTkFont(size=13, weight="bold")
        )
        self.speed_value_label.grid(row=0, column=1, sticky="e")

        self.speed_slider = ctk.CTkSlider(
            left, from_=0.7, to=1.4, number_of_steps=14, command=self._on_speed_change
        )
        self.speed_slider.set(1.0)
        self.speed_slider.grid(row=6, column=0, sticky="ew", padx=16, pady=(4, 10))

        # NFE slider
        nfe_hdr = ctk.CTkFrame(left, fg_color="transparent")
        nfe_hdr.grid(row=7, column=0, sticky="ew", padx=16)
        nfe_hdr.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            nfe_hdr, text="Độ mượt (NFE Steps — 32 là chuẩn)", font=ctk.CTkFont(size=13)
        ).grid(row=0, column=0, sticky="w")
        self.nfe_value_label = ctk.CTkLabel(
            nfe_hdr, text="32", font=ctk.CTkFont(size=13, weight="bold")
        )
        self.nfe_value_label.grid(row=0, column=1, sticky="e")

        self.nfe_slider = ctk.CTkSlider(
            left, from_=16, to=64, number_of_steps=12, command=self._on_nfe_change
        )
        self.nfe_slider.set(32)
        self.nfe_slider.grid(row=8, column=0, sticky="ew", padx=16, pady=(4, 12))

        self.remove_silence_var = ctk.BooleanVar(value=False)
        self.remove_silence_chk = ctk.CTkCheckBox(
            left,
            text="Tự động cắt bớt khoảng lặng dài",
            variable=self.remove_silence_var,
            font=ctk.CTkFont(size=13),
        )
        self.remove_silence_chk.grid(row=9, column=0, sticky="w", padx=16, pady=(0, 14))

        # Right column: script & output
        right = ctk.CTkFrame(body, corner_radius=12)
        right.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            right,
            text="3. Kịch bản tiếng Việt cần AI đọc (nên viết chữ cho số)",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 4))

        self.gen_text_box = ctk.CTkTextbox(right, wrap="word", font=ctk.CTkFont(size=13))
        self.gen_text_box.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 12))

        self.generate_btn = ctk.CTkButton(
            right,
            text="Đang nạp mô hình...",
            height=44,
            font=ctk.CTkFont(size=15, weight="bold"),
            state="disabled",
            command=self._start_synthesize,
        )
        self.generate_btn.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 8))

        self.progress_bar = ctk.CTkProgressBar(right, mode="indeterminate")
        self.progress_bar.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 6))
        self.progress_bar.set(0)

        self.status_label = ctk.CTkLabel(
            right,
            text="Đang khởi động ứng dụng...",
            font=ctk.CTkFont(size=12),
            text_color=COLOR_MUTED,
            anchor="w",
            wraplength=460,
            justify="left",
        )
        self.status_label.grid(row=4, column=0, sticky="ew", padx=16, pady=(0, 10))

        # Result card
        result_card = ctk.CTkFrame(right, corner_radius=10)
        result_card.grid(row=5, column=0, sticky="ew", padx=16, pady=(0, 16))
        result_card.grid_columnconfigure((0, 1, 2, 3), weight=1)

        ctk.CTkLabel(
            result_card, text="Kết quả giọng nói AI", font=ctk.CTkFont(size=13, weight="bold")
        ).grid(row=0, column=0, columnspan=4, sticky="w", padx=12, pady=(10, 4))

        self.result_info_label = ctk.CTkLabel(
            result_card,
            text="Chưa có file kết quả.",
            font=ctk.CTkFont(size=12),
            text_color=COLOR_MUTED,
            anchor="w",
            wraplength=440,
            justify="left",
        )
        self.result_info_label.grid(row=1, column=0, columnspan=4, sticky="ew", padx=12, pady=(0, 6))

        self.play_out_btn = ctk.CTkButton(
            result_card, text="Nghe kết quả", state="disabled", command=self._play_output_audio
        )
        self.play_out_btn.grid(row=2, column=0, padx=(12, 4), pady=(0, 12), sticky="ew")

        self.stop_out_btn = ctk.CTkButton(
            result_card,
            text="Dừng",
            fg_color=("#6b7280", "#4b5563"),
            hover_color=("#4b5563", "#374151"),
            command=self._stop_playback,
        )
        self.stop_out_btn.grid(row=2, column=1, padx=4, pady=(0, 12), sticky="ew")

        self.save_copy_btn = ctk.CTkButton(
            result_card,
            text="Lưu bản sao...",
            fg_color=("#4b5563", "#374151"),
            hover_color=("#374151", "#1f2937"),
            state="disabled",
            command=self._save_output_copy,
        )
        self.save_copy_btn.grid(row=2, column=2, padx=4, pady=(0, 12), sticky="ew")

        self.open_out_btn = ctk.CTkButton(
            result_card,
            text="Mở outputs",
            fg_color=("#4b5563", "#374151"),
            hover_color=("#374151", "#1f2937"),
            command=self._open_outputs_dir,
        )
        self.open_out_btn.grid(row=2, column=3, padx=(4, 12), pady=(0, 12), sticky="ew")

        # Footer
        ctk.CTkLabel(
            self,
            text="Model ViVoice: giấy phép CC-BY-NC-SA-4.0 (phi thương mại)  •  Không cần trình duyệt, chạy trực tiếp trên máy",
            font=ctk.CTkFont(size=11),
            text_color=COLOR_MUTED,
        ).grid(row=2, column=0, sticky="w", padx=20, pady=(0, 10))

    # --- UI helpers ---

    def _ui(self, fn, *args, **kwargs) -> None:
        if not self._closing:
            self.after(0, lambda: fn(*args, **kwargs))

    def _set_status(self, text: str, color=COLOR_MUTED) -> None:
        self.status_label.configure(text=text, text_color=color)

    def _set_busy(self, busy: bool, button_text: str | None = None) -> None:
        self.is_busy = busy
        if busy:
            self.progress_bar.start()
            self.generate_btn.configure(
                state="disabled", text=button_text or "Đang xử lý..."
            )
            self.model_menu.configure(state="disabled")
            self.record_btn.configure(state="disabled")
            self.pick_btn.configure(state="disabled")
        else:
            self.progress_bar.stop()
            self.progress_bar.set(0)
            ready = self.engine.ready
            self.generate_btn.configure(
                state="normal" if (ready and not self.is_recording) else "disabled",
                text="Tạo giọng nói" if ready else "Chưa nạp được mô hình",
            )
            self.model_menu.configure(state="normal" if ready else "disabled")
            self.record_btn.configure(state="normal")
            self.pick_btn.configure(state="normal")

    def _on_speed_change(self, val: float) -> None:
        self.speed_value_label.configure(text=f"{round(val * 20) / 20:.2f}x")

    def _on_nfe_change(self, val: float) -> None:
        self.nfe_value_label.configure(text=str(int(round(val / 4) * 4)))

    # --- Background model loading ---

    def _start_model_init(self) -> None:
        self._set_busy(True, "Đang nạp mô hình...")

        def worker() -> None:
            try:
                device_label = self.engine.initialize(
                    status_cb=lambda msg: self._ui(self._set_status, msg, COLOR_MUTED)
                )
                self._ui(self._on_model_ready, device_label)
            except TTSError as exc:
                self._ui(self._on_model_failed, str(exc))
            except Exception as exc:
                traceback.print_exc()
                self._ui(self._on_model_failed, f"Lỗi khởi tạo mô hình: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_model_ready(self, device_label: str) -> None:
        self.device_label_widget.configure(text=f"Thiết bị: {device_label}", text_color=COLOR_OK)
        self.model_var.set(self.engine.default_model)
        self._set_busy(False)
        warn = "" if self.engine.has_ffmpeg else " (Lưu ý: thiếu FFmpeg, chỉ đọc tốt file .wav.)"
        self._set_status(f"Sẵn sàng! Chọn hoặc thu âm giọng mẫu rồi bấm Tạo giọng nói.{warn}", COLOR_OK)

    def _on_model_failed(self, err_msg: str) -> None:
        self.device_label_widget.configure(text="Không nạp được mô hình AI", text_color=COLOR_ERR)
        self._set_busy(False)
        self._set_status(err_msg, COLOR_ERR)
        messagebox.showerror("Lỗi nạp mô hình", err_msg)

    # --- Reference audio pick & record ---

    def _set_ref_audio(self, path: Path) -> None:
        self.ref_audio_path = path
        self.play_ref_btn.configure(state="normal")
        try:
            dur = get_audio_duration(path)
            note = f"{path.name} ({dur:.1f}s)"
            color = COLOR_OK
            if dur < 2.0:
                note += " — hơi ngắn, nên dùng 5–10 giây."
                color = COLOR_WARN
            elif dur > 15.0:
                note += " — hơi dài, hệ thống sẽ tự cắt ngắn."
                color = COLOR_WARN
            self.ref_info_label.configure(text=note, text_color=color)
        except TTSError as exc:
            self.ref_info_label.configure(text=f"{path.name} ({exc})", text_color=COLOR_WARN)

    def _pick_ref_file(self) -> None:
        selected = filedialog.askopenfilename(
            title="Chọn file giọng mẫu (5–10 giây)",
            filetypes=[
                ("File âm thanh", "*.wav *.mp3 *.m4a *.ogg *.flac *.webm"),
                ("Tất cả file", "*.*"),
            ],
        )
        if selected:
            self._set_ref_audio(Path(selected))

    def _toggle_recording(self) -> None:
        if self.is_recording:
            self._stop_recording()
        else:
            self._start_recording()

    def _start_recording(self) -> None:
        self._stop_playback()
        try:
            dev_info = sd.query_devices(kind="input")
            sr = int(dev_info.get("default_samplerate") or 24000)
        except Exception:
            messagebox.showwarning(
                "Không tìm thấy micro",
                "Không phát hiện micro trên máy.\n\n"
                "Hãy cắm micro / bật quyền truy cập micro trong Windows Settings, "
                "hoặc bấm 'Chọn file...' để tải file giọng mẫu có sẵn.",
            )
            return

        self._record_samplerate = sr
        self._record_chunks = []
        self._record_start_time = time.monotonic()

        def callback(indata, frames, time_info, status) -> None:
            if self.is_recording:
                self._record_chunks.append(indata.copy())

        try:
            self._record_stream = sd.InputStream(
                samplerate=sr,
                channels=1,
                dtype="float32",
                callback=callback,
            )
            self._record_stream.start()
        except Exception as exc:
            self._record_stream = None
            messagebox.showerror("Không mở được micro", f"Chi tiết: {exc}")
            return

        self.is_recording = True
        self.record_btn.configure(text="Dừng thu")
        self.pick_btn.configure(state="disabled")
        self.generate_btn.configure(state="disabled")
        self.ref_info_label.configure(
            text=f"Đang thu âm: 00:00 / 00:{MAX_RECORD_SECONDS} (khuyên 5–10 giây)",
            text_color=COLOR_ERR,
        )
        self._tick_recording_timer()

    def _tick_recording_timer(self) -> None:
        if not self.is_recording or self._closing:
            return
        elapsed = time.monotonic() - self._record_start_time
        self.ref_info_label.configure(
            text=f"Đang thu âm: {_format_duration(elapsed)} / 00:{MAX_RECORD_SECONDS} (khuyên 5–10 giây)",
            text_color=COLOR_ERR,
        )
        if elapsed >= MAX_RECORD_SECONDS:
            self._stop_recording()
            return
        self.after(200, self._tick_recording_timer)

    def _stop_recording(self) -> None:
        if not self.is_recording:
            return
        self.is_recording = False
        if self._record_stream is not None:
            try:
                self._record_stream.stop()
                self._record_stream.close()
            except Exception:
                pass
            self._record_stream = None

        self.record_btn.configure(text="Thu âm")
        self.pick_btn.configure(state="normal")
        if self.engine.ready and not self.is_busy:
            self.generate_btn.configure(state="normal")

        if not self._record_chunks:
            self.ref_info_label.configure(text="Không thu được dữ liệu âm thanh.", text_color=COLOR_WARN)
            return

        audio = np.concatenate(self._record_chunks, axis=0).reshape(-1)
        out_path = make_recording_path()
        sf.write(str(out_path), audio, self._record_samplerate)
        self._set_ref_audio(out_path)
        self._set_status("Đã lưu đoạn thu âm giọng mẫu. Nhớ gõ chính xác nội dung vào ô số 2!", COLOR_OK)

    # --- Audio playback ---

    def _play_path(self, path: Path | None) -> None:
        if not path:
            return
        self._stop_playback()
        try:
            data, sr = load_audio_samples(path)
            sd.play(data, sr)
            self.is_playing = True
            self._play_end_time = time.monotonic() + (len(data) / float(sr))
            self._set_status(f"Đang phát: {path.name}", COLOR_MUTED)
            self.after(200, self._check_playback_done)
        except TTSError as exc:
            self._set_status(str(exc), COLOR_ERR)
        except Exception as exc:
            self._set_status(f"Không phát được âm thanh (kiểm tra loa/thiết bị xuất): {exc}", COLOR_ERR)

    def _check_playback_done(self) -> None:
        if not self.is_playing or self._closing:
            return
        if time.monotonic() >= self._play_end_time:
            self.is_playing = False
            return
        self.after(200, self._check_playback_done)

    def _play_ref_audio(self) -> None:
        self._play_path(self.ref_audio_path)

    def _play_output_audio(self) -> None:
        self._play_path(self.output_audio_path)

    def _stop_playback(self) -> None:
        try:
            sd.stop()
        except Exception:
            pass
        self.is_playing = False

    # --- Synthesis ---

    def _start_synthesize(self) -> None:
        if self.is_busy or self.is_recording:
            return
        self._stop_playback()

        model_key = self.model_var.get()
        ref_path = str(self.ref_audio_path) if self.ref_audio_path else ""
        ref_text = self.ref_text_box.get("1.0", "end").strip()
        gen_text = self.gen_text_box.get("1.0", "end").strip()
        speed = round(float(self.speed_slider.get()) * 20) / 20
        nfe_step = int(round(float(self.nfe_slider.get()) / 4) * 4)
        remove_silence = bool(self.remove_silence_var.get())

        self._set_busy(True, "Đang tạo giọng nói...")
        self._set_status("Đang chuẩn bị tạo giọng nói...", COLOR_MUTED)

        def worker() -> None:
            try:
                out_path, msg = self.engine.synthesize(
                    model_key=model_key,
                    ref_audio_path=ref_path,
                    ref_text=ref_text,
                    gen_text=gen_text,
                    speed=speed,
                    nfe_step=nfe_step,
                    remove_silence=remove_silence,
                    status_cb=lambda m: self._ui(self._set_status, m, COLOR_MUTED),
                )
                dur = get_audio_duration(out_path)
                self._ui(self._on_synth_done, out_path, dur, msg)
            except TTSError as exc:
                self._ui(self._on_synth_error, str(exc))
            except Exception as exc:
                traceback.print_exc()
                self._ui(self._on_synth_error, f"Lỗi khi tạo giọng nói: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_synth_done(self, out_path: Path, dur: float, msg: str) -> None:
        self.output_audio_path = out_path
        self.result_info_label.configure(
            text=f"{out_path.name} ({dur:.2f}s) — lưu tại thư mục outputs/",
            text_color=COLOR_OK,
        )
        self.play_out_btn.configure(state="normal")
        self.save_copy_btn.configure(state="normal")
        self._set_busy(False)
        self._set_status(msg, COLOR_OK)

    def _on_synth_error(self, err_msg: str) -> None:
        self._set_busy(False)
        self._set_status(err_msg, COLOR_ERR)
        messagebox.showwarning("Chưa thể tạo giọng nói", err_msg)

    # --- File actions ---

    def _save_output_copy(self) -> None:
        if not self.output_audio_path or not self.output_audio_path.is_file():
            return
        dest = filedialog.asksaveasfilename(
            title="Lưu bản sao file giọng nói",
            defaultextension=".wav",
            initialfile=self.output_audio_path.name,
            filetypes=[("WAV audio", "*.wav")],
        )
        if dest:
            shutil.copy2(self.output_audio_path, dest)
            self._set_status(f"Đã lưu bản sao tại: {dest}", COLOR_OK)

    def _open_outputs_dir(self) -> None:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(OUTPUT_DIR))
        except Exception as exc:
            messagebox.showerror("Không mở được thư mục", f"{OUTPUT_DIR}\n{exc}")

    def _on_close(self) -> None:
        self._closing = True
        self._stop_playback()
        if self.is_recording and self._record_stream is not None:
            self.is_recording = False
            try:
                self._record_stream.stop()
                self._record_stream.close()
            except Exception:
                pass
        self.destroy()


def main() -> None:
    check_mode = "--check" in sys.argv
    app = F5TTSDesktopApp(check_mode=check_mode)
    if check_mode:
        app.update_idletasks()
        print("DESKTOP_UI_CHECK_OK", app.geometry())
        app.destroy()
        return
    app.mainloop()


if __name__ == "__main__":
    main()
