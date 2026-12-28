"""Ứng dụng Desktop Windows (CustomTkinter + sounddevice) cho F5-TTS Tiếng Việt."""

from __future__ import annotations

import os
import shutil
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

from audio_utils import AudioPlayer, denoise_and_normalize, export_to_mp3, list_audio_devices
from presets import (
    delete_preset,
    find_preset,
    list_presets,
    load_custom_dict,
    load_settings,
    save_custom_dict,
    save_preset,
    save_settings,
)
from text_norm_vi import format_custom_dict, normalize_vi_text, parse_custom_dict
from tts_core import (
    CACHE_DIR,
    MODELS,
    OUTPUT_DIR,
    ROOT_DIR,
    TTSCancelled,
    TTSEngine,
    TTSError,
    configure_stdio,
    download_missing_models,
    get_audio_duration,
    get_system_status,
    load_audio_samples,
    make_recording_path,
)

configure_stdio(CACHE_DIR / "desktop.log")

import customtkinter as ctk
import numpy as np
import sounddevice as sd
import soundfile as sf

MAX_RECORD_SECONDS = 30
NO_PRESET_LABEL = "-- Chọn preset đã lưu --"
DEFAULT_DEV_LABEL = "Mặc định hệ thống"
NO_MIC_LABEL = "Không tìm thấy micro"

COLOR_MUTED = ("#4b5563", "#9ca3af")
COLOR_OK = ("#15803d", "#4ade80")
COLOR_WARN = ("#b45309", "#fbbf24")
COLOR_ERR = ("#b91c1c", "#f87171")


def _fmt_time(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    mins, secs = divmod(total, 60)
    return f"{mins:02d}:{secs:02d}"


def _fmt_size(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.1f} MB"
    return f"{max(1, num_bytes // 1024)} KB"


class F5TTSDesktopApp(ctk.CTk):
    def __init__(self, check_mode: bool = False) -> None:
        super().__init__()
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.check_mode = check_mode
        self.engine = TTSEngine()
        self.player = AudioPlayer()
        self.settings = load_settings()

        self.ref_audio_path: Path | None = None
        self.output_audio_path: Path | None = None
        self.is_busy = False
        self.is_recording = False
        self._cancel_event = threading.Event()
        self._dragging_seek = False
        self._record_start_time = 0.0
        self._record_stream: sd.InputStream | None = None
        self._record_chunks: list[np.ndarray] = []
        self._record_samplerate = 24000
        self._closing = False

        self._input_devices: list[dict] = []
        self._output_devices: list[dict] = []

        self.title("F5-TTS Tiếng Việt — Lồng tiếng AI")
        self.minsize(940, 660)
        icon_path = ROOT_DIR / "assets" / "app_icon.ico"
        if icon_path.is_file():
            try:
                self.iconbitmap(str(icon_path))
            except Exception:
                pass
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_ui()
        self._refresh_audio_devices(apply_saved=True)
        self._refresh_presets(select_name=self.settings.get("last_preset", ""))
        self._refresh_history()
        self._refresh_system_status(check_whisper=False)
        self._center_window(1080, 760)
        self._poll_player()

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
        header.grid(row=0, column=0, sticky="ew", padx=18, pady=(12, 4))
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
        self.device_label_widget.grid(row=1, column=0, sticky="w", pady=(1, 0))

        # Body 2 columns
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=18, pady=6)
        body.grid_columnconfigure(0, weight=48, uniform="cols")
        body.grid_columnconfigure(1, weight=58, uniform="cols")
        body.grid_rowconfigure(0, weight=1)

        self._build_left_panel(body)
        self._build_right_panel(body)

        # Footer
        ctk.CTkLabel(
            self,
            text="Model ViVoice: CC-BY-NC-SA-4.0 (phi thương mại)  •  Hội thoại nhiều giọng: [TênPreset] lời thoại",
            font=ctk.CTkFont(size=11),
            text_color=COLOR_MUTED,
        ).grid(row=2, column=0, sticky="w", padx=18, pady=(0, 8))

    def _build_left_panel(self, parent) -> None:
        left = ctk.CTkScrollableFrame(parent, corner_radius=12)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.grid_columnconfigure(0, weight=1)

        # Preset row
        ctk.CTkLabel(
            left, text="Preset giọng mẫu (dùng cho hội thoại [TênPreset])", font=ctk.CTkFont(size=12, weight="bold")
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(8, 4))

        preset_row = ctk.CTkFrame(left, fg_color="transparent")
        preset_row.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 10))
        preset_row.grid_columnconfigure(0, weight=1)

        self.preset_var = ctk.StringVar(value=NO_PRESET_LABEL)
        self.preset_menu = ctk.CTkOptionMenu(
            preset_row,
            values=[NO_PRESET_LABEL],
            variable=self.preset_var,
            command=self._on_preset_selected,
        )
        self.preset_menu.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        ctk.CTkButton(preset_row, text="Lưu", width=56, command=self._save_current_preset).grid(
            row=0, column=1, padx=(0, 4)
        )
        ctk.CTkButton(
            preset_row,
            text="Xoá",
            width=56,
            fg_color=("#6b7280", "#4b5563"),
            hover_color=("#b91c1c", "#991b1b"),
            command=self._delete_current_preset,
        ).grid(row=0, column=2)

        # Model dropdown
        ctk.CTkLabel(
            left, text="Model tiếng Việt", font=ctk.CTkFont(size=12, weight="bold")
        ).grid(row=2, column=0, sticky="w", padx=12, pady=(0, 4))

        saved_model = self.settings.get("model", "")
        initial_model = saved_model if saved_model in MODELS else self.engine.default_model
        self.model_var = ctk.StringVar(value=initial_model)
        self.model_menu = ctk.CTkOptionMenu(left, values=list(MODELS.keys()), variable=self.model_var)
        self.model_menu.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 10))

        # Sample audio card
        sample_card = ctk.CTkFrame(left, corner_radius=10)
        sample_card.grid(row=4, column=0, sticky="ew", padx=12, pady=(0, 10))
        sample_card.grid_columnconfigure((0, 1, 2), weight=1)

        ctk.CTkLabel(
            sample_card,
            text="1. Giọng mẫu (5–10 giây, rõ tiếng)",
            font=ctk.CTkFont(size=12, weight="bold"),
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=10, pady=(8, 4))

        self.pick_btn = ctk.CTkButton(sample_card, text="Chọn file...", command=self._pick_ref_file)
        self.pick_btn.grid(row=1, column=0, padx=(10, 4), pady=3, sticky="ew")

        self.record_btn = ctk.CTkButton(
            sample_card,
            text="Thu âm",
            fg_color=("#dc2626", "#b91c1c"),
            hover_color=("#b91c1c", "#991b1b"),
            command=self._toggle_recording,
        )
        self.record_btn.grid(row=1, column=1, padx=4, pady=3, sticky="ew")

        self.asr_btn = ctk.CTkButton(
            sample_card,
            text="Nhận diện chữ",
            fg_color=("#4b5563", "#374151"),
            hover_color=("#374151", "#1f2937"),
            command=self._start_transcribe_ref,
        )
        self.asr_btn.grid(row=1, column=2, padx=(4, 10), pady=3, sticky="ew")

        self.play_ref_btn = ctk.CTkButton(
            sample_card,
            text="Nghe mẫu",
            fg_color=("#4b5563", "#374151"),
            hover_color=("#374151", "#1f2937"),
            state="disabled",
            command=lambda: self._play_file(self.ref_audio_path),
        )
        self.play_ref_btn.grid(row=2, column=0, columnspan=2, padx=(10, 4), pady=(3, 4), sticky="ew")

        ctk.CTkButton(
            sample_card,
            text="Dừng",
            fg_color=("#6b7280", "#4b5563"),
            hover_color=("#4b5563", "#374151"),
            command=self._stop_playback,
        ).grid(row=2, column=2, padx=(4, 10), pady=(3, 4), sticky="ew")

        self.ref_info_label = ctk.CTkLabel(
            sample_card,
            text="Chưa có giọng mẫu.",
            font=ctk.CTkFont(size=12),
            text_color=COLOR_MUTED,
            anchor="w",
            wraplength=360,
            justify="left",
        )
        self.ref_info_label.grid(row=3, column=0, columnspan=3, sticky="ew", padx=10, pady=(2, 8))

        # Reference text
        ctk.CTkLabel(
            left,
            text="2. Nội dung chữ của giọng mẫu (gõ chính xác để chuẩn dấu)",
            font=ctk.CTkFont(size=12, weight="bold"),
        ).grid(row=5, column=0, sticky="w", padx=12, pady=(0, 4))

        self.ref_text_box = ctk.CTkTextbox(left, height=78, wrap="word", font=ctk.CTkFont(size=13))
        self.ref_text_box.grid(row=6, column=0, sticky="ew", padx=12, pady=(0, 10))

        # Speed slider
        speed_val = float(self.settings.get("speed", 1.0))
        sp_hdr = ctk.CTkFrame(left, fg_color="transparent")
        sp_hdr.grid(row=7, column=0, sticky="ew", padx=12)
        sp_hdr.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(sp_hdr, text="Tốc độ đọc", font=ctk.CTkFont(size=12)).grid(row=0, column=0, sticky="w")
        self.speed_value_label = ctk.CTkLabel(sp_hdr, text=f"{speed_val:.2f}x", font=ctk.CTkFont(size=12, weight="bold"))
        self.speed_value_label.grid(row=0, column=1, sticky="e")

        self.speed_slider = ctk.CTkSlider(
            left, from_=0.7, to=1.4, number_of_steps=14, command=self._on_speed_change
        )
        self.speed_slider.set(speed_val)
        self.speed_slider.grid(row=8, column=0, sticky="ew", padx=12, pady=(2, 8))

        # NFE slider
        nfe_val = int(self.settings.get("nfe_step", 32))
        nfe_hdr = ctk.CTkFrame(left, fg_color="transparent")
        nfe_hdr.grid(row=9, column=0, sticky="ew", padx=12)
        nfe_hdr.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(nfe_hdr, text="Độ mượt (NFE Steps — 32 là chuẩn)", font=ctk.CTkFont(size=12)).grid(
            row=0, column=0, sticky="w"
        )
        self.nfe_value_label = ctk.CTkLabel(nfe_hdr, text=str(nfe_val), font=ctk.CTkFont(size=12, weight="bold"))
        self.nfe_value_label.grid(row=0, column=1, sticky="e")

        self.nfe_slider = ctk.CTkSlider(
            left, from_=16, to=64, number_of_steps=12, command=self._on_nfe_change
        )
        self.nfe_slider.set(nfe_val)
        self.nfe_slider.grid(row=10, column=0, sticky="ew", padx=12, pady=(2, 8))

        # Pause slider
        pause_val = int(self.settings.get("pause_ms", 250))
        pa_hdr = ctk.CTkFrame(left, fg_color="transparent")
        pa_hdr.grid(row=11, column=0, sticky="ew", padx=12)
        pa_hdr.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(pa_hdr, text="Nghỉ giữa các đoạn / lượt thoại", font=ctk.CTkFont(size=12)).grid(
            row=0, column=0, sticky="w"
        )
        self.pause_value_label = ctk.CTkLabel(pa_hdr, text=f"{pause_val} ms", font=ctk.CTkFont(size=12, weight="bold"))
        self.pause_value_label.grid(row=0, column=1, sticky="e")

        self.pause_slider = ctk.CTkSlider(
            left, from_=0, to=1000, number_of_steps=20, command=self._on_pause_change
        )
        self.pause_slider.set(pause_val)
        self.pause_slider.grid(row=12, column=0, sticky="ew", padx=12, pady=(2, 10))

        # Checkboxes
        self.normalize_var = ctk.BooleanVar(value=bool(self.settings.get("normalize_text", True)))
        ctk.CTkCheckBox(
            left,
            text="Tự chuẩn hóa số, ngày tháng & viết tắt (AI, TP.HCM...)",
            variable=self.normalize_var,
            font=ctk.CTkFont(size=12),
        ).grid(row=13, column=0, sticky="w", padx=12, pady=(0, 6))

        self.denoise_var = ctk.BooleanVar(value=bool(self.settings.get("denoise_ref", False)))
        ctk.CTkCheckBox(
            left,
            text="Lọc ồn nhẹ cho giọng mẫu (giảm tiếng quạt / ù < 80Hz)",
            variable=self.denoise_var,
            font=ctk.CTkFont(size=12),
        ).grid(row=14, column=0, sticky="w", padx=12, pady=(0, 6))

        self.remove_silence_var = ctk.BooleanVar(value=bool(self.settings.get("remove_silence", False)))
        ctk.CTkCheckBox(
            left,
            text="Tự động cắt bớt khoảng lặng dài ở kết quả",
            variable=self.remove_silence_var,
            font=ctk.CTkFont(size=12),
        ).grid(row=15, column=0, sticky="w", padx=12, pady=(0, 12))

    def _build_right_panel(self, parent) -> None:
        self.tabs = ctk.CTkTabview(parent, corner_radius=12)
        self.tabs.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        tab_main = self.tabs.add("Kịch bản & Kết quả")
        tab_hist = self.tabs.add("Lịch sử")
        tab_cfg = self.tabs.add("Thiết bị & Cài đặt")

        self._build_main_tab(tab_main)
        self._build_history_tab(tab_hist)
        self._build_settings_tab(tab_cfg)

    def _build_main_tab(self, tab) -> None:
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(1, weight=1)

        top_bar = ctk.CTkFrame(tab, fg_color="transparent")
        top_bar.grid(row=0, column=0, sticky="ew", padx=8, pady=(4, 4))
        top_bar.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            top_bar,
            text="3. Kịch bản tiếng Việt (hỗ trợ [TênPreset] đầu dòng)",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(
            top_bar,
            text="Xem trước chuẩn hóa",
            width=145,
            height=28,
            fg_color=("#4b5563", "#374151"),
            hover_color=("#374151", "#1f2937"),
            command=self._preview_normalized_text,
        ).grid(row=0, column=1, sticky="e")

        self.gen_text_box = ctk.CTkTextbox(tab, wrap="word", font=ctk.CTkFont(size=13))
        self.gen_text_box.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

        btn_row = ctk.CTkFrame(tab, fg_color="transparent")
        btn_row.grid(row=2, column=0, sticky="ew", padx=8, pady=(0, 6))
        btn_row.grid_columnconfigure(0, weight=3)
        btn_row.grid_columnconfigure(1, weight=1)

        self.generate_btn = ctk.CTkButton(
            btn_row,
            text="Đang nạp mô hình...",
            height=42,
            font=ctk.CTkFont(size=15, weight="bold"),
            state="disabled",
            command=self._start_synthesize,
        )
        self.generate_btn.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.cancel_btn = ctk.CTkButton(
            btn_row,
            text="Hủy",
            height=42,
            fg_color=("#6b7280", "#4b5563"),
            hover_color=("#dc2626", "#b91c1c"),
            state="disabled",
            command=self._cancel_synthesize,
        )
        self.cancel_btn.grid(row=0, column=1, sticky="ew")

        self.progress_bar = ctk.CTkProgressBar(tab, mode="indeterminate")
        self.progress_bar.grid(row=3, column=0, sticky="ew", padx=8, pady=(0, 4))
        self.progress_bar.set(0)

        self.status_label = ctk.CTkLabel(
            tab,
            text="Đang khởi động ứng dụng...",
            font=ctk.CTkFont(size=12),
            text_color=COLOR_MUTED,
            anchor="w",
            wraplength=510,
            justify="left",
        )
        self.status_label.grid(row=4, column=0, sticky="ew", padx=8, pady=(0, 8))

        # Built-in player card
        player_card = ctk.CTkFrame(tab, corner_radius=10)
        player_card.grid(row=5, column=0, sticky="ew", padx=8, pady=(0, 8))
        player_card.grid_columnconfigure(0, weight=1)

        info_row = ctk.CTkFrame(player_card, fg_color="transparent")
        info_row.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 2))
        info_row.grid_columnconfigure(0, weight=1)
        self.player_file_label = ctk.CTkLabel(
            info_row,
            text="Chưa có file đang phát.",
            font=ctk.CTkFont(size=12, weight="bold"),
            anchor="w",
        )
        self.player_file_label.grid(row=0, column=0, sticky="w")
        self.player_time_label = ctk.CTkLabel(
            info_row, text="00:00 / 00:00", font=ctk.CTkFont(size=12), text_color=COLOR_MUTED
        )
        self.player_time_label.grid(row=0, column=1, sticky="e")

        self.seek_slider = ctk.CTkSlider(player_card, from_=0.0, to=1.0, command=self._on_seek_drag)
        self.seek_slider.set(0.0)
        self.seek_slider.grid(row=1, column=0, sticky="ew", padx=12, pady=(2, 6))
        self.seek_slider.bind("<ButtonPress-1>", lambda e: setattr(self, "_dragging_seek", True))
        self.seek_slider.bind("<ButtonRelease-1>", self._on_seek_release)

        ctl_row = ctk.CTkFrame(player_card, fg_color="transparent")
        ctl_row.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 10))
        ctl_row.grid_columnconfigure((0, 1, 2, 3, 4), weight=1)

        self.play_pause_btn = ctk.CTkButton(
            ctl_row, text="Phát", state="disabled", command=self._toggle_play_pause
        )
        self.play_pause_btn.grid(row=0, column=0, padx=(0, 3), sticky="ew")

        ctk.CTkButton(
            ctl_row,
            text="Dừng",
            fg_color=("#6b7280", "#4b5563"),
            hover_color=("#4b5563", "#374151"),
            command=self._stop_playback,
        ).grid(row=0, column=1, padx=3, sticky="ew")

        self.save_wav_btn = ctk.CTkButton(
            ctl_row,
            text="Lưu WAV",
            fg_color=("#4b5563", "#374151"),
            hover_color=("#374151", "#1f2937"),
            state="disabled",
            command=self._save_output_copy,
        )
        self.save_wav_btn.grid(row=0, column=2, padx=3, sticky="ew")

        self.export_mp3_btn = ctk.CTkButton(
            ctl_row,
            text="Xuất MP3",
            fg_color=("#4b5563", "#374151"),
            hover_color=("#374151", "#1f2937"),
            state="disabled",
            command=lambda: self._export_mp3(self.output_audio_path),
        )
        self.export_mp3_btn.grid(row=0, column=3, padx=3, sticky="ew")

        ctk.CTkButton(
            ctl_row,
            text="Mở outputs",
            fg_color=("#4b5563", "#374151"),
            hover_color=("#374151", "#1f2937"),
            command=self._open_outputs_dir,
        ).grid(row=0, column=4, padx=(3, 0), sticky="ew")

    def _build_history_tab(self, tab) -> None:
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(1, weight=1)

        hdr = ctk.CTkFrame(tab, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=8, pady=(4, 6))
        hdr.grid_columnconfigure(0, weight=1)
        self.history_count_label = ctk.CTkLabel(
            hdr, text="Lịch sử file trong outputs/", font=ctk.CTkFont(size=13, weight="bold")
        )
        self.history_count_label.grid(row=0, column=0, sticky="w")
        ctk.CTkButton(hdr, text="Làm mới", width=80, command=self._refresh_history).grid(row=0, column=1, padx=(0, 6))
        ctk.CTkButton(
            hdr,
            text="Mở thư mục",
            width=96,
            fg_color=("#4b5563", "#374151"),
            command=self._open_outputs_dir,
        ).grid(row=0, column=2)

        self.history_scroll = ctk.CTkScrollableFrame(tab, corner_radius=8)
        self.history_scroll.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self.history_scroll.grid_columnconfigure(0, weight=1)

    def _build_settings_tab(self, tab) -> None:
        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=4, pady=4)
        scroll.grid_columnconfigure(0, weight=1)

        # Devices
        dev_card = ctk.CTkFrame(scroll, corner_radius=10)
        dev_card.grid(row=0, column=0, sticky="ew", padx=4, pady=(0, 10))
        dev_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(dev_card, text="Thiết bị âm thanh", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 4)
        )
        ctk.CTkLabel(dev_card, text="Micro thu âm:", font=ctk.CTkFont(size=12)).grid(
            row=1, column=0, sticky="w", padx=12
        )
        self.in_dev_var = ctk.StringVar(value=DEFAULT_DEV_LABEL)
        self.in_dev_menu = ctk.CTkOptionMenu(dev_card, values=[DEFAULT_DEV_LABEL], variable=self.in_dev_var)
        self.in_dev_menu.grid(row=2, column=0, sticky="ew", padx=12, pady=(2, 6))

        ctk.CTkLabel(dev_card, text="Loa / Tai nghe:", font=ctk.CTkFont(size=12)).grid(
            row=3, column=0, sticky="w", padx=12
        )
        self.out_dev_var = ctk.StringVar(value=DEFAULT_DEV_LABEL)
        self.out_dev_menu = ctk.CTkOptionMenu(dev_card, values=[DEFAULT_DEV_LABEL], variable=self.out_dev_var)
        self.out_dev_menu.grid(row=4, column=0, sticky="ew", padx=12, pady=(2, 8))

        ctk.CTkButton(
            dev_card,
            text="Làm mới danh sách thiết bị",
            fg_color=("#4b5563", "#374151"),
            command=lambda: self._refresh_audio_devices(apply_saved=False),
        ).grid(row=5, column=0, sticky="w", padx=12, pady=(0, 10))

        # Memory card
        mem_card = ctk.CTkFrame(scroll, corner_radius=10)
        mem_card.grid(row=1, column=0, sticky="ew", padx=4, pady=(0, 10))
        mem_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(mem_card, text="Quản lý bộ nhớ", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 4)
        )
        saved_low_mem = self.settings.get("low_mem_mode")
        self.low_mem_var = ctk.BooleanVar(value=bool(saved_low_mem) if saved_low_mem is not None else False)
        ctk.CTkCheckBox(
            mem_card,
            text="Chỉ giữ 1 model trong RAM/VRAM khi chuyển đổi (tiết kiệm bộ nhớ)",
            variable=self.low_mem_var,
            command=lambda: self.engine.set_low_mem_mode(bool(self.low_mem_var.get())),
            font=ctk.CTkFont(size=12),
        ).grid(row=1, column=0, sticky="w", padx=12, pady=(0, 6))

        ctk.CTkButton(
            mem_card,
            text="Giải phóng model không dùng",
            fg_color=("#4b5563", "#374151"),
            command=self._free_memory_now,
        ).grid(row=2, column=0, sticky="w", padx=12, pady=(0, 10))

        # Custom abbreviation dictionary
        dict_card = ctk.CTkFrame(scroll, corner_radius=10)
        dict_card.grid(row=2, column=0, sticky="ew", padx=4, pady=(0, 10))
        dict_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            dict_card, text="Từ điển viết tắt tùy chỉnh (mỗi dòng: VIẾT_TẮT=cách đọc)", font=ctk.CTkFont(size=13, weight="bold")
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(10, 4))
        self.dict_box = ctk.CTkTextbox(dict_card, height=84, font=ctk.CTkFont(size=12))
        self.dict_box.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 6))
        existing_dict = load_custom_dict()
        self.dict_box.insert("1.0", format_custom_dict(existing_dict) if existing_dict else "# Ví dụ:\n# AI=ây ai\n# ĐHQG=đại học quốc gia")
        ctk.CTkButton(dict_card, text="Lưu từ điển", command=self._save_custom_dict_ui).grid(
            row=2, column=0, sticky="w", padx=12, pady=(0, 10)
        )

        # System status card
        sys_card = ctk.CTkFrame(scroll, corner_radius=10)
        sys_card.grid(row=3, column=0, sticky="ew", padx=4, pady=(0, 6))
        sys_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(sys_card, text="Trạng thái hệ thống & Model", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 4)
        )
        self.sys_status_label = ctk.CTkLabel(
            sys_card,
            text="Đang kiểm tra...",
            font=ctk.CTkFont(size=12),
            justify="left",
            anchor="w",
            wraplength=460,
        )
        self.sys_status_label.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 6))

        sys_btns = ctk.CTkFrame(sys_card, fg_color="transparent")
        sys_btns.grid(row=2, column=0, sticky="w", padx=12, pady=(0, 10))
        ctk.CTkButton(sys_btns, text="Kiểm tra lại", width=110, fg_color=("#4b5563", "#374151"), command=self._refresh_system_status).grid(
            row=0, column=0, padx=(0, 6)
        )
        self.download_btn = ctk.CTkButton(
            sys_btns, text="Tải model bị thiếu", width=150, command=self._start_download_models
        )
        self.download_btn.grid(row=0, column=1)

    # --- UI helpers ---

    def _ui(self, fn, *args, **kwargs) -> None:
        if not self._closing:
            self.after(0, lambda: fn(*args, **kwargs))

    def _set_status(self, text: str, color=COLOR_MUTED) -> None:
        self.status_label.configure(text=text, text_color=color)

    def _set_busy(self, busy: bool, button_text: str | None = None, determinate: bool = False) -> None:
        self.is_busy = busy
        if busy:
            if determinate:
                self.progress_bar.stop()
                self.progress_bar.configure(mode="determinate")
                self.progress_bar.set(0)
            else:
                self.progress_bar.configure(mode="indeterminate")
                self.progress_bar.start()
            self.generate_btn.configure(state="disabled", text=button_text or "Đang xử lý...")
            self.model_menu.configure(state="disabled")
            self.record_btn.configure(state="disabled")
            self.pick_btn.configure(state="disabled")
            self.asr_btn.configure(state="disabled")
        else:
            self.progress_bar.stop()
            self.progress_bar.configure(mode="determinate")
            self.progress_bar.set(0)
            ready = self.engine.ready
            self.generate_btn.configure(
                state="normal" if (ready and not self.is_recording) else "disabled",
                text="Tạo giọng nói" if ready else "Chưa nạp được mô hình",
            )
            self.cancel_btn.configure(state="disabled")
            self.model_menu.configure(state="normal" if ready else "disabled")
            self.record_btn.configure(state="normal")
            self.pick_btn.configure(state="normal")
            self.asr_btn.configure(state="normal")

    def _on_speed_change(self, val: float) -> None:
        self.speed_value_label.configure(text=f"{round(val * 20) / 20:.2f}x")

    def _on_nfe_change(self, val: float) -> None:
        self.nfe_value_label.configure(text=str(int(round(val / 4) * 4)))

    def _on_pause_change(self, val: float) -> None:
        self.pause_value_label.configure(text=f"{int(round(val / 50) * 50)} ms")

    # --- Settings ---

    def _save_current_settings(self) -> None:
        save_settings(
            {
                "model": self.model_var.get(),
                "speed": round(float(self.speed_slider.get()) * 20) / 20,
                "nfe_step": int(round(float(self.nfe_slider.get()) / 4) * 4),
                "pause_ms": int(round(float(self.pause_slider.get()) / 50) * 50),
                "remove_silence": bool(self.remove_silence_var.get()),
                "normalize_text": bool(self.normalize_var.get()),
                "denoise_ref": bool(self.denoise_var.get()),
                "low_mem_mode": bool(self.low_mem_var.get()),
                "input_device": self.in_dev_var.get(),
                "output_device": self.out_dev_var.get(),
                "last_preset": "" if self.preset_var.get() == NO_PRESET_LABEL else self.preset_var.get(),
            }
        )

    def _refresh_audio_devices(self, apply_saved: bool = False) -> None:
        try:
            inputs, outputs = list_audio_devices()
        except Exception:
            inputs, outputs = [], []
        self._input_devices = inputs
        self._output_devices = outputs

        in_labels = [d["label"] for d in inputs] if inputs else [NO_MIC_LABEL]
        out_labels = [DEFAULT_DEV_LABEL] + [d["label"] for d in outputs]
        self.in_dev_menu.configure(values=in_labels)
        self.out_dev_menu.configure(values=out_labels)

        if apply_saved:
            saved_in = self.settings.get("input_device", "")
            saved_out = self.settings.get("output_device", "")
            self.in_dev_var.set(saved_in if saved_in in in_labels else in_labels[0])
            self.out_dev_var.set(saved_out if saved_out in out_labels else DEFAULT_DEV_LABEL)
        else:
            if self.in_dev_var.get() not in in_labels:
                self.in_dev_var.set(in_labels[0])
            if self.out_dev_var.get() not in out_labels:
                self.out_dev_var.set(DEFAULT_DEV_LABEL)

    def _selected_input_device(self) -> dict | None:
        label = self.in_dev_var.get()
        for dev in self._input_devices:
            if dev["label"] == label:
                return dev
        return self._input_devices[0] if self._input_devices else None

    def _selected_output_device_index(self) -> int | None:
        label = self.out_dev_var.get()
        if label == DEFAULT_DEV_LABEL:
            return None
        for dev in self._output_devices:
            if dev["label"] == label:
                return dev["index"]
        return None

    # --- Presets ---

    def _refresh_presets(self, select_name: str = "") -> None:
        presets = list_presets()
        names = [NO_PRESET_LABEL] + sorted(presets.keys(), key=str.lower)
        self.preset_menu.configure(values=names)
        if select_name and select_name in presets:
            self.preset_var.set(select_name)
            self._on_preset_selected(select_name)
        else:
            self.preset_var.set(NO_PRESET_LABEL)

    def _on_preset_selected(self, choice: str) -> None:
        if choice == NO_PRESET_LABEL:
            return
        found = find_preset(choice)
        if not found:
            messagebox.showwarning("Preset lỗi", f"Không tìm thấy file giọng mẫu của preset '{choice}'.")
            return
        _, info = found
        self._set_ref_audio(Path(info["resolved_audio"]))
        self.ref_text_box.delete("1.0", "end")
        self.ref_text_box.insert("1.0", info.get("ref_text", ""))
        self._set_status(f"Đã nạp preset giọng mẫu: {choice}", COLOR_OK)

    def _save_current_preset(self) -> None:
        if not self.ref_audio_path or not self.ref_audio_path.is_file():
            messagebox.showwarning("Thiếu giọng mẫu", "Hãy chọn hoặc thu âm giọng mẫu trước khi lưu preset.")
            return
        ref_text = self.ref_text_box.get("1.0", "end").strip()
        if not ref_text:
            messagebox.showwarning("Thiếu nội dung mẫu", "Hãy nhập nội dung chữ của giọng mẫu ở ô số 2 trước.")
            return
        dialog = ctk.CTkInputDialog(
            text="Đặt tên preset (không dấu càng dễ gõ hội thoại, ví dụ: Nam_MC, Nu_Review):",
            title="Lưu preset giọng mẫu",
        )
        name = (dialog.get_input() or "").strip()
        if not name:
            return
        try:
            save_preset(name, self.ref_audio_path, ref_text)
            self._refresh_presets(select_name=name)
            self._set_status(f"Đã lưu preset '{name}'. Dùng [{name}] đầu dòng để tạo hội thoại!", COLOR_OK)
        except Exception as exc:
            messagebox.showerror("Không lưu được preset", str(exc))

    def _delete_current_preset(self) -> None:
        name = self.preset_var.get()
        if name == NO_PRESET_LABEL:
            return
        if not messagebox.askyesno("Xác nhận xoá", f"Bạn có chắc muốn xoá preset '{name}'?"):
            return
        delete_preset(name)
        self._refresh_presets()
        self._set_status(f"Đã xoá preset '{name}'.", COLOR_MUTED)

    # --- Background model loading ---

    def _start_model_init(self) -> None:
        self._set_busy(True, "Đang nạp mô hình...", determinate=False)
        saved_low_mem = self.settings.get("low_mem_mode")

        def worker() -> None:
            try:
                device_label = self.engine.initialize(
                    status_cb=lambda msg: self._ui(self._set_status, msg, COLOR_MUTED),
                    low_mem_mode=saved_low_mem,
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
        self.low_mem_var.set(self.engine.low_mem_mode)
        if self.model_var.get() not in MODELS:
            self.model_var.set(self.engine.default_model)
        self._set_busy(False)
        self._refresh_system_status()
        warn = "" if self.engine.has_ffmpeg else " (Lưu ý: thiếu FFmpeg, chỉ đọc tốt file .wav.)"
        self._set_status(f"Sẵn sàng! Chọn giọng mẫu/preset rồi bấm Tạo giọng nói.{warn}", COLOR_OK)

    def _on_model_failed(self, err_msg: str) -> None:
        self.device_label_widget.configure(text="Chưa nạp được mô hình AI", text_color=COLOR_ERR)
        self._set_busy(False)
        self._set_status(err_msg, COLOR_ERR)
        messagebox.showerror("Lỗi nạp mô hình", err_msg)

    # --- Reference audio pick, record, transcribe ---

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
            self.preset_var.set(NO_PRESET_LABEL)
            self._set_ref_audio(Path(selected))

    def _toggle_recording(self) -> None:
        if self.is_recording:
            self._stop_recording()
        else:
            self._start_recording()

    def _start_recording(self) -> None:
        self._stop_playback()
        dev = self._selected_input_device()
        if not dev:
            messagebox.showwarning(
                "Không tìm thấy micro",
                "Không phát hiện micro nào trên máy.\n\n"
                "Hãy cắm micro / bật quyền micro trong Windows Settings, bấm 'Làm mới danh sách thiết bị' "
                "trong tab Cài đặt, hoặc bấm 'Chọn file...'.",
            )
            return

        sr = int(dev.get("sr") or 44100)
        dev_idx = dev["index"]
        max_in = int(dev.get("max_in") or 1)
        self._record_samplerate = sr
        self._record_chunks = []
        self._record_start_time = time.monotonic()

        def callback(indata, frames, time_info, status) -> None:
            if self.is_recording:
                self._record_chunks.append(indata.copy())

        last_err = None
        for ch in ([1, min(2, max_in)] if max_in > 1 else [1]):
            try:
                stream = sd.InputStream(
                    samplerate=sr,
                    channels=ch,
                    dtype="float32",
                    device=dev_idx,
                    callback=callback,
                )
                stream.start()
                self._record_stream = stream
                last_err = None
                break
            except Exception as exc:
                last_err = exc

        if last_err is not None or self._record_stream is None:
            messagebox.showerror(
                "Không mở được micro",
                f"Thiết bị: {dev['label']}\nChi tiết: {last_err}\n\n"
                "Thử đổi thiết bị micro khác trong tab 'Thiết bị & Cài đặt'.",
            )
            return

        self.is_recording = True
        self.record_btn.configure(text="Dừng thu")
        self.pick_btn.configure(state="disabled")
        self.generate_btn.configure(state="disabled")
        self.ref_info_label.configure(
            text=f"Đang thu ({dev['name'][:28]}): 00:00 / 00:{MAX_RECORD_SECONDS}",
            text_color=COLOR_ERR,
        )
        self._tick_recording_timer()

    def _tick_recording_timer(self) -> None:
        if not self.is_recording or self._closing:
            return
        elapsed = time.monotonic() - self._record_start_time
        self.ref_info_label.configure(
            text=f"Đang thu âm: {_fmt_time(elapsed)} / 00:{MAX_RECORD_SECONDS} (khuyên 5–10 giây)",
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

        audio = np.concatenate(self._record_chunks, axis=0)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        audio = audio.reshape(-1).astype(np.float32)
        if self.denoise_var.get():
            audio = denoise_and_normalize(audio, self._record_samplerate)

        out_path = make_recording_path()
        sf.write(str(out_path), audio, self._record_samplerate)
        self.preset_var.set(NO_PRESET_LABEL)
        self._set_ref_audio(out_path)
        self._set_status("Đã lưu bản thu giọng mẫu. Nhớ gõ chính xác nội dung vào ô số 2!", COLOR_OK)

    def _start_transcribe_ref(self) -> None:
        if not self.ref_audio_path or not self.ref_audio_path.is_file():
            messagebox.showwarning("Chưa có giọng mẫu", "Hãy chọn hoặc thu âm giọng mẫu trước.")
            return
        self._set_busy(True, "Đang nhận diện chữ...", determinate=False)
        ref_path = self.ref_audio_path

        def worker() -> None:
            try:
                text = self.engine.transcribe_ref_audio(ref_path)
                self._ui(self._on_transcribe_done, text)
            except TTSError as exc:
                self._ui(self._on_synth_error, str(exc))
            except Exception as exc:
                self._ui(self._on_synth_error, f"Lỗi nhận diện chữ: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_transcribe_done(self, text: str) -> None:
        self._set_busy(False)
        if text:
            self.ref_text_box.delete("1.0", "end")
            self.ref_text_box.insert("1.0", text)
            self._set_status("Đã nhận diện xong chữ giọng mẫu — hãy đọc lại và sửa dấu nếu cần!", COLOR_OK)
        else:
            self._set_status("Không nghe rõ nội dung chữ trong file mẫu.", COLOR_WARN)

    # --- Preview normalized text ---

    def _preview_normalized_text(self) -> None:
        raw = self.gen_text_box.get("1.0", "end").strip()
        if not raw:
            messagebox.showinfo("Xem trước chuẩn hóa", "Ô kịch bản đang trống.")
            return
        norm = normalize_vi_text(raw, load_custom_dict())
        win = ctk.CTkToplevel(self)
        win.title("Xem trước văn bản sau chuẩn hóa")
        win.geometry("620x360")
        win.transient(self)
        win.grab_set()
        ctk.CTkLabel(
            win, text="Văn bản AI sẽ thực sự đọc khi bật chuẩn hóa:", font=ctk.CTkFont(size=13, weight="bold")
        ).pack(anchor="w", padx=14, pady=(12, 4))
        tb = ctk.CTkTextbox(win, wrap="word", font=ctk.CTkFont(size=13))
        tb.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        tb.insert("1.0", norm)
        tb.configure(state="disabled")
        ctk.CTkButton(win, text="Đóng", width=90, command=win.destroy).pack(pady=(0, 12))

    # --- Audio player with Pause/Resume/Seek ---

    def _play_file(self, path: Path | None) -> None:
        if not path or not Path(path).is_file():
            self._set_status("Không tìm thấy file âm thanh.", COLOR_ERR)
            return
        try:
            data, sr = load_audio_samples(path)
            dev_idx = self._selected_output_device_index()
            self.player.load_and_play(data, sr, path=Path(path), device=dev_idx)
            self.player_file_label.configure(text=Path(path).name)
            self.play_pause_btn.configure(state="normal", text="Tạm dừng")
            self.seek_slider.set(0.0)
            dur = self.player.duration
            self.player_time_label.configure(text=f"00:00 / {_fmt_time(dur)}")
            self._set_status(f"Đang phát: {Path(path).name}", COLOR_MUTED)
        except TTSError as exc:
            self._set_status(str(exc), COLOR_ERR)
        except Exception as exc:
            self._set_status(f"Không phát được âm thanh (kiểm tra loa/tai nghe): {exc}", COLOR_ERR)

    def _toggle_play_pause(self) -> None:
        if self.player.playing and not self.player.paused:
            self.player.pause()
            self.play_pause_btn.configure(text="Tiếp tục")
        elif self.player.paused:
            self.player.resume()
            self.play_pause_btn.configure(text="Tạm dừng")
        elif self.player.current_path and self.player.current_path.is_file():
            self._play_file(self.player.current_path)
        elif self.output_audio_path and self.output_audio_path.is_file():
            self._play_file(self.output_audio_path)

    def _stop_playback(self) -> None:
        self.player.stop()
        self.play_pause_btn.configure(text="Phát")
        self.seek_slider.set(0.0)
        dur = self.player.duration
        self.player_time_label.configure(text=f"00:00 / {_fmt_time(dur)}")

    def _on_seek_drag(self, val: float) -> None:
        if self._dragging_seek:
            dur = self.player.duration
            self.player_time_label.configure(text=f"{_fmt_time(val * dur)} / {_fmt_time(dur)}")

    def _on_seek_release(self, _event=None) -> None:
        val = float(self.seek_slider.get())
        dur = self.player.duration
        if dur > 0:
            self.player.seek(val * dur)
        self._dragging_seek = False

    def _poll_player(self) -> None:
        if self._closing:
            return
        dur = self.player.duration
        if dur > 0 and not self._dragging_seek:
            pos = self.player.position
            self.seek_slider.set(min(1.0, max(0.0, pos / dur)))
            self.player_time_label.configure(text=f"{_fmt_time(pos)} / {_fmt_time(dur)}")
            if not self.player.playing and not self.player.paused:
                self.play_pause_btn.configure(text="Phát")
        self.after(150, self._poll_player)

    # --- Synthesis ---

    def _start_synthesize(self) -> None:
        if self.is_busy or self.is_recording:
            return
        self._stop_playback()
        self._cancel_event.clear()

        model_key = self.model_var.get()
        ref_path = str(self.ref_audio_path) if self.ref_audio_path else ""
        ref_text = self.ref_text_box.get("1.0", "end").strip()
        gen_text = self.gen_text_box.get("1.0", "end").strip()
        speed = round(float(self.speed_slider.get()) * 20) / 20
        nfe_step = int(round(float(self.nfe_slider.get()) / 4) * 4)
        pause_ms = int(round(float(self.pause_slider.get()) / 50) * 50)
        normalize_text = bool(self.normalize_var.get())
        denoise_ref = bool(self.denoise_var.get())
        remove_silence = bool(self.remove_silence_var.get())

        self._save_current_settings()
        self._set_busy(True, "Đang tạo giọng nói...", determinate=True)
        self.cancel_btn.configure(state="normal")
        self._set_status("Đang chuẩn bị tổng hợp giọng nói...", COLOR_MUTED)

        def on_progress(done: int, total: int, label: str) -> None:
            frac = float(done) / float(max(1, total))
            self._ui(self._update_progress, frac, f"{label} ({int(round(frac * 100))}%)")

        def worker() -> None:
            try:
                out_path, msg = self.engine.synthesize(
                    model_key=model_key,
                    ref_audio_path=ref_path,
                    ref_text=ref_text,
                    gen_text=gen_text,
                    speed=speed,
                    nfe_step=nfe_step,
                    pause_ms=pause_ms,
                    normalize_text=normalize_text,
                    denoise_ref=denoise_ref,
                    remove_silence=remove_silence,
                    status_cb=lambda m: self._ui(self._set_status, m, COLOR_MUTED),
                    progress_cb=on_progress,
                    cancel_event=self._cancel_event,
                )
                dur = get_audio_duration(out_path)
                self._ui(self._on_synth_done, out_path, dur, msg)
            except TTSCancelled:
                self._ui(self._on_synth_cancelled)
            except TTSError as exc:
                self._ui(self._on_synth_error, str(exc))
            except Exception as exc:
                traceback.print_exc()
                self._ui(self._on_synth_error, f"Lỗi khi tạo giọng nói: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _update_progress(self, frac: float, label: str) -> None:
        self.progress_bar.set(max(0.0, min(1.0, frac)))
        self.status_label.configure(text=label, text_color=COLOR_MUTED)

    def _cancel_synthesize(self) -> None:
        self._cancel_event.set()
        self.cancel_btn.configure(state="disabled")
        self._set_status("Đang hủy sau khi hoàn tất đoạn hiện tại...", COLOR_WARN)

    def _on_synth_cancelled(self) -> None:
        self._set_busy(False)
        self._set_status("Đã hủy tạo giọng nói.", COLOR_WARN)

    def _on_synth_done(self, out_path: Path, dur: float, msg: str) -> None:
        self.output_audio_path = out_path
        self.player_file_label.configure(text=f"{out_path.name} ({dur:.2f}s)")
        self.player_time_label.configure(text=f"00:00 / {_fmt_time(dur)}")
        self.play_pause_btn.configure(state="normal", text="Phát")
        self.save_wav_btn.configure(state="normal")
        self.export_mp3_btn.configure(state="normal")
        self._set_busy(False)
        self.progress_bar.set(1.0)
        self._set_status(msg, COLOR_OK)
        self._refresh_history()
        try:
            data, sr = load_audio_samples(out_path)
            self.player.load(data, sr, path=out_path)
        except Exception:
            pass

    def _on_synth_error(self, err_msg: str) -> None:
        self._set_busy(False)
        self._set_status(err_msg, COLOR_ERR)
        messagebox.showwarning("Chưa thể tạo giọng nói", err_msg)

    # --- File actions & History ---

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

    def _export_mp3(self, wav_path: Path | None) -> None:
        if not wav_path or not Path(wav_path).is_file():
            return
        src = Path(wav_path)
        dest = filedialog.asksaveasfilename(
            title="Xuất file MP3",
            defaultextension=".mp3",
            initialfile=src.with_suffix(".mp3").name,
            initialdir=str(OUTPUT_DIR),
            filetypes=[("MP3 audio", "*.mp3")],
        )
        if not dest:
            return
        try:
            export_to_mp3(src, dest)
            self._set_status(f"Đã xuất MP3: {dest}", COLOR_OK)
            self._refresh_history()
        except Exception as exc:
            messagebox.showerror("Không xuất được MP3", str(exc))

    def _refresh_history(self) -> None:
        for child in self.history_scroll.winfo_children():
            child.destroy()

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        files = sorted(
            [p for p in OUTPUT_DIR.iterdir() if p.is_file() and p.suffix.lower() in (".wav", ".mp3")],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        self.history_count_label.configure(text=f"Lịch sử file trong outputs/ ({len(files)} file)")

        if not files:
            ctk.CTkLabel(
                self.history_scroll,
                text="Chưa có file nào được tạo.",
                text_color=COLOR_MUTED,
            ).grid(row=0, column=0, padx=12, pady=16)
            return

        for idx, path in enumerate(files[:100]):
            row = ctk.CTkFrame(self.history_scroll, corner_radius=8)
            row.grid(row=idx, column=0, sticky="ew", padx=4, pady=3)
            row.grid_columnconfigure(0, weight=1)

            st = path.stat()
            when = datetime.fromtimestamp(st.st_mtime).strftime("%d/%m %H:%M")
            dur_str = ""
            if path.suffix.lower() == ".wav":
                try:
                    dur_str = f" • {sf.info(str(path)).duration:.1f}s"
                except Exception:
                    pass
            meta = f"{when} • {_fmt_size(st.st_size)}{dur_str}"

            ctk.CTkLabel(row, text=path.name, font=ctk.CTkFont(size=12, weight="bold"), anchor="w").grid(
                row=0, column=0, sticky="w", padx=10, pady=(6, 0)
            )
            ctk.CTkLabel(row, text=meta, font=ctk.CTkFont(size=11), text_color=COLOR_MUTED, anchor="w").grid(
                row=1, column=0, sticky="w", padx=10, pady=(0, 6)
            )

            btns = ctk.CTkFrame(row, fg_color="transparent")
            btns.grid(row=0, column=1, rowspan=2, padx=8, pady=6)
            ctk.CTkButton(btns, text="Phát", width=54, height=28, command=lambda p=path: self._play_file(p)).grid(
                row=0, column=0, padx=2
            )
            if path.suffix.lower() == ".wav":
                ctk.CTkButton(
                    btns,
                    text="MP3",
                    width=50,
                    height=28,
                    fg_color=("#4b5563", "#374151"),
                    command=lambda p=path: self._export_mp3(p),
                ).grid(row=0, column=1, padx=2)
            ctk.CTkButton(
                btns,
                text="Xoá",
                width=48,
                height=28,
                fg_color=("#6b7280", "#4b5563"),
                hover_color=("#b91c1c", "#991b1b"),
                command=lambda p=path: self._delete_history_file(p),
            ).grid(row=0, column=2, padx=2)

    def _delete_history_file(self, path: Path) -> None:
        if not messagebox.askyesno("Xác nhận xoá", f"Xoá vĩnh viễn file '{path.name}'?"):
            return
        if self.player.current_path and self.player.current_path.resolve() == path.resolve():
            self._stop_playback()
        try:
            path.unlink(missing_ok=True)
            self._refresh_history()
        except OSError as exc:
            messagebox.showerror("Không xoá được file", str(exc))

    def _open_outputs_dir(self) -> None:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(OUTPUT_DIR))
        except Exception as exc:
            messagebox.showerror("Không mở được thư mục", f"{OUTPUT_DIR}\n{exc}")

    # --- Settings actions ---

    def _save_custom_dict_ui(self) -> None:
        raw = self.dict_box.get("1.0", "end")
        parsed = parse_custom_dict(raw)
        save_custom_dict(parsed)
        self._set_status(f"Đã lưu từ điển viết tắt tùy chỉnh ({len(parsed)} mục).", COLOR_OK)
        messagebox.showinfo("Đã lưu", f"Đã lưu {len(parsed)} từ viết tắt tùy chỉnh.")

    def _free_memory_now(self) -> None:
        keep = self.model_var.get()
        self.engine.free_memory(keep_model=keep)
        self._set_status("Đã giải phóng model không dùng khỏi RAM/VRAM.", COLOR_OK)

    def _refresh_system_status(self, check_whisper: bool = True) -> None:
        st = get_system_status(check_whisper=check_whisper)
        lines = [
            f"• ViVoice 6000h: {'Đã có' if st['model_6000h'] else 'Chưa tải'}",
            f"• ViVoice 1000h: {'Đã có' if st['model_1000h'] else 'Chưa tải'}",
            f"• Vocos (offline): {'Đã có' if st['vocos_local'] else 'Chưa tải'}",
            f"• FFmpeg (MP3/m4a): {'Đã có' if st['ffmpeg'] else 'Thiếu'}",
            f"• Whisper ASR: {'Sẵn sàng' if st['whisper_ok'] else 'Chưa khả dụng'} — {st['whisper_note']}",
        ]
        self.sys_status_label.configure(text="\n".join(lines))

    def _start_download_models(self) -> None:
        if self.is_busy:
            return
        with_1000h = messagebox.askyesno(
            "Tải model từ Hugging Face",
            "Sẽ tải model ViVoice 6000h + Vocos nếu còn thiếu (~1.4 GB).\n\n"
            "Bạn có muốn tải thêm bản ViVoice 1000h (+1.35 GB) không?",
        )
        self.download_btn.configure(state="disabled", text="Đang tải...")
        self._set_status("Đang kết nối Hugging Face để tải model...", COLOR_MUTED)

        def worker() -> None:
            try:
                download_missing_models(
                    with_1000h=with_1000h,
                    status_cb=lambda m: self._ui(self._set_status, m, COLOR_MUTED),
                )
                self._ui(self._on_download_done, None)
            except Exception as exc:
                self._ui(self._on_download_done, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_download_done(self, err: str | None) -> None:
        self.download_btn.configure(state="normal", text="Tải model bị thiếu")
        self._refresh_system_status()
        if err:
            self._set_status(f"Tải model thất bại: {err}", COLOR_ERR)
            messagebox.showerror("Tải model thất bại", err)
        else:
            self._set_status("Đã tải xong model! Khởi động lại nếu trước đó chưa nạp được.", COLOR_OK)
            if not self.engine.ready:
                self._start_model_init()

    # --- Shutdown ---

    def _on_close(self) -> None:
        self._closing = True
        try:
            self._save_current_settings()
        except Exception:
            pass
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
