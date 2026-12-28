"""Tải model F5-TTS Tiếng Việt (ViVoice) và Vocos từ Hugging Face về máy."""

import argparse
from pathlib import Path

from huggingface_hub import hf_hub_download

VIVOICE_REPO = "hynt/F5-TTS-Vietnamese-ViVoice"
VOCOS_REPO = "charactr/vocos-mel-24khz"


def download_files(repo_id: str, filenames: list[str], dest_dir: Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    for name in filenames:
        target = dest_dir / name
        if target.is_file() and target.stat().st_size > 0:
            print(f"[Đã có] {target}")
            continue
        print(f"[Đang tải] {repo_id}/{name} -> {target} ...")
        hf_hub_download(
            repo_id=repo_id,
            filename=name,
            local_dir=str(dest_dir),
        )
    print(f"[Hoàn tất] {dest_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Tải model F5-TTS Tiếng Việt & Vocos.")
    parser.add_argument(
        "--target",
        type=Path,
        default=Path(__file__).resolve().parent / "models",
        help="Thư mục gốc lưu model (mặc định: ./models; hoặc truyền F5-TTS-Vietnamese/ckpts).",
    )
    parser.add_argument(
        "--with-1000h",
        action="store_true",
        help="Tải thêm model ViVoice 1000h (bản gốc, +1.35 GB).",
    )
    args = parser.parse_args()

    vi_files = ["model_last_6000h.pt", "config_6000h.json"]
    if args.with_1000h:
        vi_files.extend(["model_last.pt", "config.json"])

    download_files(VIVOICE_REPO, vi_files, args.target / "vi_voice")
    download_files(VOCOS_REPO, ["config.yaml", "pytorch_model.bin"], args.target / "vocos")
    print("\nXong! Bạn có thể chạy: Thu âm và lồng tiếng AI.exe, Chay-App-Desktop.bat, hoặc python app_desktop.py (web: python app_vi.py)")


if __name__ == "__main__":
    main()
