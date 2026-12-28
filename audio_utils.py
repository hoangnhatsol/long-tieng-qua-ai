"""Tiện ích âm thanh: lọc ồn nhẹ, xuất MP3, liệt kê thiết bị và trình phát có tua/tạm dừng."""

from __future__ import annotations

import shutil
import subprocess
import threading
from pathlib import Path

import numpy as np
import sounddevice as sd
from scipy.signal import butter, sosfiltfilt


def denoise_and_normalize(audio: np.ndarray, sr: int, cutoff_hz: float = 80.0) -> np.ndarray:
    """Lọc ồn tần số thấp (tiếng quạt, rung bàn < 80Hz) và chuẩn hóa biên độ an toàn."""
    arr = np.asarray(audio, dtype=np.float32)
    if arr.ndim > 1:
        arr = arr.mean(axis=1)
    if len(arr) == 0:
        return arr

    # Loại bỏ DC offset
    arr = arr - float(np.mean(arr))

    # High-pass Butterworth bậc 4 (chỉ chạy nếu clip đủ dài cho sosfiltfilt)
    if sr > cutoff_hz * 4 and len(arr) >= 64:
        try:
            sos = butter(4, cutoff_hz / (sr / 2.0), btype="highpass", output="sos")
            arr = sosfiltfilt(sos, arr).astype(np.float32)
        except Exception:
            pass

    # Chuẩn hóa nhẹ về đỉnh <= 0.90 (không khuếch đại quá mức đoạn im lặng)
    peak = float(np.max(np.abs(arr)))
    if peak > 0.005:
        gain = min(0.90 / peak, 6.0)
        arr = np.clip(arr * gain, -0.99, 0.99)
    return arr.astype(np.float32)


def export_to_mp3(wav_path: str | Path, mp3_path: str | Path, bitrate: str = "192k") -> Path:
    """Chuyển đổi file .wav sang .mp3 bằng FFmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise FileNotFoundError(
            "Không tìm thấy FFmpeg để xuất MP3. Hãy đặt ffmpeg.exe vào thư mục bin/ hoặc cài FFmpeg."
        )
    src = Path(wav_path)
    dest = Path(mp3_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-codec:a", "libmp3lame", "-b:a", bitrate, str(dest)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Lỗi FFmpeg khi xuất MP3: {proc.stderr.strip() or proc.stdout.strip()}")
    return dest


def list_audio_devices() -> tuple[list[dict], list[dict]]:
    """Liệt kê thiết bị thu (input) và phát (output), ưu tiên WASAPI/MME/DirectSound."""
    hostapis = sd.query_hostapis()
    api_order = {"Windows WASAPI": 0, "MME": 1, "Windows DirectSound": 2, "Windows WDM-KS": 3}

    inputs: list[dict] = []
    outputs: list[dict] = []

    for idx, dev in enumerate(sd.query_devices()):
        api_name = hostapis[dev["hostapi"]]["name"] if dev["hostapi"] < len(hostapis) else str(dev["hostapi"])
        short_api = api_name.replace("Windows ", "")
        label = f"[{short_api}] {dev['name']}"
        entry = {
            "index": idx,
            "name": dev["name"],
            "label": label,
            "api": api_name,
            "order": api_order.get(api_name, 9),
            "sr": int(dev.get("default_samplerate") or 44100),
            "max_in": int(dev.get("max_input_channels") or 0),
            "max_out": int(dev.get("max_output_channels") or 0),
        }
        if entry["max_in"] > 0:
            inputs.append(entry)
        if entry["max_out"] > 0:
            outputs.append(entry)

    inputs.sort(key=lambda d: (d["order"], d["index"]))
    outputs.sort(key=lambda d: (d["order"], d["index"]))
    return inputs, outputs


class AudioPlayer:
    """Trình phát âm thanh dùng OutputStream hỗ trợ Phát / Tạm dừng / Tua / Dừng."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stream: sd.OutputStream | None = None
        self._audio: np.ndarray | None = None
        self._sr = 24000
        self._pos = 0
        self._channels = 1
        self.playing = False
        self.paused = False
        self.current_path: Path | None = None

    @property
    def duration(self) -> float:
        with self._lock:
            if self._audio is None or self._sr <= 0:
                return 0.0
            return float(len(self._audio)) / float(self._sr)

    @property
    def position(self) -> float:
        with self._lock:
            if self._sr <= 0:
                return 0.0
            return float(self._pos) / float(self._sr)

    def _close_stream(self) -> None:
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    def load(self, audio: np.ndarray, sr: int, path: Path | None = None) -> None:
        """Nạp sẵn file vào trình phát (chưa phát ngay) để người dùng bấm Phát hoặc tua."""
        self.stop()
        arr = np.asarray(audio, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr[:, None]
        with self._lock:
            self._audio = np.ascontiguousarray(arr, dtype=np.float32)
            self._sr = int(sr)
            self._pos = 0
            self._channels = arr.shape[1] if arr.ndim > 1 else 1
            self.current_path = path

    def load_and_play(
        self,
        audio: np.ndarray,
        sr: int,
        path: Path | None = None,
        device: int | None = None,
    ) -> None:
        self.stop()
        arr = np.asarray(audio, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr[:, None]
        if len(arr) == 0:
            return

        # Tự điều chỉnh số kênh theo thiết bị xuất nếu cần
        channels = arr.shape[1]
        if device is not None:
            try:
                dev_info = sd.query_devices(device)
                max_out = int(dev_info.get("max_output_channels") or channels)
                if channels > max_out and max_out == 1:
                    arr = arr.mean(axis=1, keepdims=True)
                    channels = 1
            except Exception:
                pass

        with self._lock:
            self._audio = np.ascontiguousarray(arr, dtype=np.float32)
            self._sr = int(sr)
            self._pos = 0
            self._channels = channels
            self.current_path = path
            self.paused = False
            self.playing = True

        def callback(outdata, frames, time_info, status) -> None:
            with self._lock:
                if not self.playing or self.paused or self._audio is None:
                    outdata.fill(0)
                    return
                remaining = len(self._audio) - self._pos
                if remaining <= 0:
                    outdata.fill(0)
                    self.playing = False
                    self.paused = False
                    return
                take = min(frames, remaining)
                outdata[:take] = self._audio[self._pos : self._pos + take]
                if take < frames:
                    outdata[take:] = 0
                    self._pos = len(self._audio)
                    self.playing = False
                    self.paused = False
                else:
                    self._pos += take

        try:
            self._stream = sd.OutputStream(
                samplerate=self._sr,
                channels=self._channels,
                dtype="float32",
                device=device,
                callback=callback,
            )
            self._stream.start()
        except Exception:
            self.stop()
            raise

    def pause(self) -> None:
        with self._lock:
            if self.playing:
                self.paused = True

    def resume(self) -> None:
        with self._lock:
            if self._audio is not None and self.paused:
                self.paused = False
                self.playing = True

    def toggle_pause(self) -> bool:
        """Trả về True nếu đang phát sau khi chuyển trạng thái."""
        with self._lock:
            if self._audio is None:
                return False
            if self.playing and not self.paused:
                self.paused = True
                return False
            if self.paused:
                self.paused = False
                self.playing = True
                return True
            return False

    def seek(self, seconds: float) -> None:
        with self._lock:
            if self._audio is None or self._sr <= 0:
                return
            frame = int(max(0.0, min(seconds, len(self._audio) / float(self._sr))) * self._sr)
            self._pos = min(frame, len(self._audio))

    def stop(self) -> None:
        with self._lock:
            self.playing = False
            self.paused = False
            self._pos = 0
        self._close_stream()
