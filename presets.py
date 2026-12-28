"""Quản lý preset giọng mẫu, cấu hình người dùng và từ điển viết tắt tùy chỉnh."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
CACHE_DIR = ROOT_DIR / "cache"
PRESETS_DIR = ROOT_DIR / "presets"
PRESET_AUDIO_DIR = PRESETS_DIR / "audio"
PRESETS_FILE = PRESETS_DIR / "presets.json"
SETTINGS_FILE = CACHE_DIR / "settings.json"
CUSTOM_DICT_FILE = CACHE_DIR / "custom_dict.json"

DEFAULT_SETTINGS: dict = {
    "model": "",
    "speed": 1.0,
    "nfe_step": 32,
    "pause_ms": 250,
    "remove_silence": False,
    "normalize_text": True,
    "denoise_ref": False,
    "low_mem_mode": None,  # None = tự động (bật nếu CPU, tắt nếu GPU)
    "input_device": "",
    "output_device": "",
    "last_preset": "",
}


def _safe_filename(name: str) -> str:
    slug = re.sub(r"[^\w\-]+", "_", name.strip(), flags=re.UNICODE).strip("_")
    return slug or "voice"


def _read_json(path: Path, default):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# --- Presets ---

def list_presets() -> dict[str, dict]:
    data = _read_json(PRESETS_FILE, {})
    return data if isinstance(data, dict) else {}


def find_preset(name: str) -> tuple[str, dict] | None:
    presets = list_presets()
    target = name.strip().lower()
    for key, info in presets.items():
        if key.strip().lower() == target:
            audio_path = _resolve_preset_audio(info.get("audio", ""))
            if audio_path and audio_path.is_file():
                return key, {**info, "resolved_audio": str(audio_path)}
    return None


def _resolve_preset_audio(audio_rel_or_abs: str) -> Path | None:
    if not audio_rel_or_abs:
        return None
    p = Path(audio_rel_or_abs)
    if p.is_absolute():
        return p
    return PRESETS_DIR / p


def save_preset(name: str, audio_path: str | Path, ref_text: str) -> dict:
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Tên preset không được để trống.")
    src = Path(audio_path)
    if not src.is_file():
        raise ValueError("Không tìm thấy file giọng mẫu để lưu preset.")
    if not ref_text.strip():
        raise ValueError("Cần nhập nội dung chữ của giọng mẫu trước khi lưu preset.")

    PRESET_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    ext = src.suffix.lower() or ".wav"
    dest_name = f"{_safe_filename(clean_name)}{ext}"
    dest = PRESET_AUDIO_DIR / dest_name
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)

    presets = list_presets()
    entry = {
        "audio": f"audio/{dest_name}",
        "ref_text": ref_text.strip(),
    }
    presets[clean_name] = entry
    _write_json(PRESETS_FILE, presets)
    return {**entry, "resolved_audio": str(dest)}


def delete_preset(name: str) -> bool:
    presets = list_presets()
    if name not in presets:
        return False
    info = presets.pop(name)
    _write_json(PRESETS_FILE, presets)
    audio_path = _resolve_preset_audio(info.get("audio", ""))
    if audio_path and audio_path.is_file():
        try:
            if PRESET_AUDIO_DIR.resolve() in audio_path.resolve().parents:
                audio_path.unlink(missing_ok=True)
        except OSError:
            pass
    return True


def get_preset_audio_path(name: str) -> Path | None:
    found = find_preset(name)
    if not found:
        return None
    return Path(found[1]["resolved_audio"])


# --- Settings ---

def load_settings() -> dict:
    merged = dict(DEFAULT_SETTINGS)
    saved = _read_json(SETTINGS_FILE, {})
    if isinstance(saved, dict):
        merged.update(saved)
    return merged


def save_settings(settings: dict) -> None:
    _write_json(SETTINGS_FILE, settings)


# --- Custom Abbreviation Dictionary ---

def load_custom_dict() -> dict[str, str]:
    data = _read_json(CUSTOM_DICT_FILE, {})
    return data if isinstance(data, dict) else {}


def save_custom_dict(custom_dict: dict[str, str]) -> None:
    _write_json(CUSTOM_DICT_FILE, custom_dict)
