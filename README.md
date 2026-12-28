# Thu âm và lồng tiếng AI

Ứng dụng **nhân bản giọng nói tiếng Việt** và **lồng tiếng từ văn bản** chỉ bằng một đoạn ghi âm giọng mẫu dài **5–10 giây**, sử dụng mô hình **F5-TTS Tiếng Việt (ViVoice 6000h / 1000h)**.

Ứng dụng có **2 giao diện dùng chung lõi xử lý (`tts_core.py`)**:
- **Ứng dụng Desktop Windows (`app_desktop.py` — Khuyên dùng):** cửa sổ native bằng `CustomTkinter` + `sounddevice`, **không cần trình duyệt**, mở lên tức thì (nạp model ở luồng nền), thu âm/nghe lại trực tiếp, ẩn cửa sổ đen CMD khi chạy bằng `Chay-App-Desktop.bat`.
- **Giao diện Web Gradio (`app_vi.py` — Dự phòng):** chạy cục bộ tại `http://127.0.0.1:7860` qua `Chay-App.bat`.

> **Lưu ý về GitHub:** Vì giới hạn **100 MB/file** của GitHub, các file model nặng (`model_last_6000h.pt`, `model_last.pt` ~1.35 GB/file), vocoder (`pytorch_model.bin` ~54 MB), FFmpeg (`ffmpeg.exe`, `ffprobe.exe` ~231 MB/file), môi trường Python (`python/`, `.venv/`), file đầu ra (`outputs/`) và file ghi âm giọng mẫu cá nhân **không được đẩy lên GitHub**. Bạn có thể tải lại model nhanh bằng script `download_models.py` đi kèm.

---

## Tính năng chính

- **Ứng dụng Desktop Windows (`Thu âm và lồng tiếng AI.exe` / `Chay-App-Desktop.bat`)** không cần trình duyệt, có icon riêng (`assets/app_icon.ico`), mở lên tức thì và nạp model ở luồng nền.
- **Lưu & chọn nhanh Preset giọng mẫu** (tự sao chép audio vào `presets/audio/`), hỗ trợ **hội thoại nhiều giọng** bằng cú pháp `[TênPreset] Lời thoại...` kèm thanh chỉnh **khoảng nghỉ giữa các đoạn / lượt thoại (`0–1000 ms`)**.
- **Chuẩn hóa văn bản tiếng Việt** (bật/tắt + xem trước): tự đổi số nguyên/thập phân/số âm, ngày tháng, giờ, tiền tệ (`50.000đ`, `50k`, `$100`), `%`, đơn vị (`km`, `kg`, `°C`, `GB`...), từ viết tắt phân biệt hoa/thường (`AI` → `ây ai`, giữ nguyên chữ `"ai"` thường!) + **từ điển viết tắt tùy chỉnh**.
- **Cắt đoạn (chunking) tối ưu cho tiếng Việt** chạy tuần tự an toàn GPU: có **thanh tiến trình thực (%)**, **nút Hủy** giữa chừng, khắc phục lỗi kéo dài bất thường trên từ ngắn `< 10 byte`.
- **Trình phát tích hợp** hỗ trợ **Phát / Tạm dừng / Dừng / Thanh tua (seek)**, **Lưu WAV**, **Xuất MP3** (qua FFmpeg).
- **Tab Lịch sử (`outputs/`)** nghe lại, xuất MP3 hoặc xoá các file đã tạo ngay trong app.
- **Chọn thiết bị Micro / Loa** (hỗ trợ cả `WASAPI`, `MME`, `DirectSound`, `WDM-KS`, tự chuyển stereo→mono khi thu), **lọc ồn nhẹ (< 80Hz)** cho giọng mẫu, ghi âm tối đa 30s.
- **Quản lý bộ nhớ** (`Chỉ giữ 1 model` tự bật trên CPU + nút giải phóng RAM/VRAM), **log nối tiếp giới hạn 1 MB**, kiểm tra trạng thái model & **tải model bị thiếu** ngay trong app.
- **Tự nhận diện chữ giọng mẫu (Whisper):** có nút gọi sẵn và tự kiểm tra tương thích `transformers`/`torch`.
- Vẫn giữ **giao diện web Gradio (`app_vi.py` / `Chay-App.bat`)** dùng chung lõi `tts_core.py`.

---

## Cấu trúc thư mục

```text
thu âm và lồng tiếng/
├── app_desktop.py             # Ứng dụng Desktop Windows (CustomTkinter + sounddevice, 3 tab)
├── app_vi.py                  # Giao diện web Gradio (dự phòng)
├── tts_core.py                # Lõi F5-TTS dùng chung (chunking tiếng Việt, hội thoại, hủy, tiến trình)
├── text_norm_vi.py            # Chuẩn hóa số, ngày, giờ, tiền tệ, đơn vị & viết tắt tiếng Việt
├── presets.py                 # Quản lý preset giọng mẫu, cấu hình & từ điển tùy chỉnh
├── audio_utils.py             # Lọc ồn < 80Hz, xuất MP3, danh sách thiết bị & trình phát có tua
├── assets/app_icon.ico        # Icon ứng dụng Desktop (đa độ phân giải 16–256px)
├── launcher_src/Launcher.cs   # Mã nguồn C# tạo launcher "Thu âm và lồng tiếng AI.exe" (~25 KB)
├── build_launcher.bat         # Biên dịch "Thu âm và lồng tiếng AI.exe" bằng csc.exe trên Windows
├── Cai-Dat-Tu-Dong.bat        # Cài đặt 1 chạm cho máy mới (tạo .venv, cài thư viện, tải model, build .exe)
├── Chay-App-Desktop.bat       # Mở app Desktop ẩn cửa sổ đen CMD (pythonw.exe)
├── Chay-App.bat               # Mở giao diện web Gradio tại 127.0.0.1:7860
├── download_models.py         # Script tự tải model tiếng Việt & Vocos từ Hugging Face
├── requirements.txt           # Danh sách thư viện (ghim gradio<6 + transformers<5 cho torch 2.5.x)
├── HUONG-DAN-SU-DUNG.txt      # Hướng dẫn nhanh bản offline
├── README.md                  # Tài liệu đầy đủ (file này)
├── .gitignore                 # Loại bỏ model nặng, ffmpeg, python, outputs, presets, audio, .exe
├── bin/                       # (Không lên Git) ffmpeg.exe, ffprobe.exe
├── python/                    # (Không lên Git) Python 3.10 portable + thư viện
├── cache/                     # (Tự tạo) Cache Hugging Face cục bộ
├── outputs/                   # (Tự tạo) File .wav kết quả được lưu tại đây
└── models/                    # (Không lên Git) Tải bằng download_models.py
    ├── vi_voice/
    │   ├── model_last_6000h.pt
    │   ├── config_6000h.json
    │   ├── model_last.pt      # (tùy chọn)
    │   └── config.json        # (tùy chọn)
    └── vocos/
        ├── config.yaml
        └── pytorch_model.bin
```

---

## Yêu cầu cấu hình

- **Hệ điều hành:** Windows 10 / 11 (64-bit).
- **Khuyên dùng (nhanh):** Card rời NVIDIA có VRAM từ **4–6 GB** trở lên (đo thực tế trên RTX 4050 Laptop 6 GB: ~732 MB VRAM cho 1 model, ~1.4 GB khi nạp cả 2 model; tốc độ ~2–5 giây/câu).
- **Tối thiểu (chậm hơn):** CPU đa nhân + RAM ≥ 8 GB (~30–60 giây/câu).
- **Ổ cứng trống:** khoảng 5–9 GB (tùy tải 1 hay cả 2 model và gói portable).

---

## Hướng dẫn cài đặt

### Cách 1: Cài đặt tự động 1 chạm cho người mới tải từ GitHub (Khuyên dùng)

1. Nhấn nút xanh **Code → Download ZIP** (hoặc tải ở mục **Releases**), rồi giải nén vào ổ cứng (ví dụ `D:\thu-am-va-long-tieng`).
2. Bấm đúp **`Cai-Dat-Tu-Dong.bat`** — script sẽ tự động:
   - Kiểm tra/cài Python 3.10, Git và FFmpeg (qua `winget`).
   - Tạo môi trường ảo `.venv` và tự chọn PyTorch **CUDA 12.4** (nếu có card NVIDIA) hoặc **CPU**.
   - Tải thư viện, mã nguồn `F5-TTS-Vietnamese`, và model tiếng Việt **ViVoice 6000h + Vocos** (~1.4 GB; có hỏi nếu muốn tải thêm bản `1000h`).
   - Tạo file chạy **`Thu âm và lồng tiếng AI.exe`** có icon riêng ngay trong thư mục.
3. Từ lần sau, chỉ cần bấm đúp **`Thu âm và lồng tiếng AI.exe`** (hoặc `Chay-App-Desktop.bat`) để dùng!

### Cách 2: Chạy bản Portable Offline (nếu bạn đã có sẵn gói đầy đủ)

1. Copy toàn bộ thư mục `thu âm và lồng tiếng` vào ổ cứng (ví dụ `D:\thu âm và lồng tiếng`). Không nên chạy trực tiếp trên USB chậm.
2. Đảm bảo đã có `bin/ffmpeg.exe`, `bin/ffprobe.exe`, `python/`, `models/vi_voice/` và `models/vocos/`.
3. Bấm đúp **`Thu âm và lồng tiếng AI.exe`** (launcher có icon riêng, ghim được lên Taskbar, không nháy CMD; tự biên dịch lại được bằng `build_launcher.bat`) hoặc **`Chay-App-Desktop.bat`**. Log phiên chạy ghi nối tiếp (tối đa 1 MB) tại `cache/desktop.log`.
4. *(Tùy chọn)* Nếu muốn dùng giao diện web Gradio như cũ, bấm đúp **`Chay-App.bat`** → trình duyệt mở tại `http://127.0.0.1:7860`.

### Cách 3: Cài đặt thủ công từ mã nguồn

1. **Cài Python 3.10 (64-bit)** và **Git**, sau đó clone repo này và mở terminal tại thư mục dự án.
2. **Tạo và kích hoạt môi trường ảo:**

   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   ```

3. **Cài PyTorch** (chọn đúng CUDA trên máy; ví dụ CUDA 12.4 cho GPU NVIDIA):

   ```powershell
   pip install torch==2.5.1+cu124 torchaudio==2.5.1+cu124 --index-url https://download.pytorch.org/whl/cu124
   ```

   *(Nếu không có card NVIDIA, dùng bản CPU: `pip install torch==2.5.1 torchaudio==2.5.1`)*

4. **Cài `f5-tts` (từ mã nguồn F5-TTS-Vietnamese) và các thư viện cần thiết:**

   ```powershell
   git clone https://github.com/nguyenthienhy/F5-TTS-Vietnamese.git _f5_src
   pip install -e _f5_src
   pip install -r requirements.txt
   ```

   > **Quan trọng:** `requirements.txt` ghim `transformers>=4.40,<5` cùng `gradio>=5.0,<6` và `huggingface_hub>=0.25,<1.0` để tương thích sạch với PyTorch 2.5.x (tránh xung đột `huggingface-hub` giữa `gradio 6` và `transformers 4.x`, cũng như tránh lỗi `transformers 5.x` yêu cầu PyTorch ≥ 2.6).

5. **Cài FFmpeg** (cần để đọc `.mp3`, `.m4a` và thu âm micro trên trình duyệt):

   ```powershell
   winget install Gyan.FFmpeg
   ```

   Hoặc tải `ffmpeg.exe` và `ffprobe.exe` đặt vào thư mục `bin/` ngay cạnh `app_vi.py`.

6. **Tải model tiếng Việt & Vocos:**

   ```powershell
   # Chỉ tải bản khuyên dùng ViVoice 6000h + Vocos (~1.4 GB)
   python download_models.py

   # Hoặc tải thêm bản ViVoice 1000h (+1.35 GB)
   python download_models.py --with-1000h
   ```

   > **Lưu ý:** Nếu dùng chung với thư mục `F5-TTS-Vietnamese/ckpts/`, chạy:
   > `python download_models.py --target F5-TTS-Vietnamese/ckpts`

7. **Chạy ứng dụng:**

   ```powershell
   # Chạy app Desktop (khuyên dùng, không cần trình duyệt)
   python app_desktop.py

   # Hoặc chạy giao diện web Gradio
   python app_vi.py
   ```

   Hoặc đặt biến môi trường `PORT` nếu muốn dùng cổng khác:

   ```powershell
   $env:PORT = "7861"
   python app_vi.py
   ```

---

## Hướng dẫn sử dụng để giọng đọc chuẩn nhất

1. **Bước 1 — Giọng mẫu (ô số 1):** Tải lên file `.wav`/`.mp3` hoặc nhấn biểu tượng micro để thu âm đoạn giọng **5–10 giây**, nói rõ ràng, phòng yên tĩnh, không nhạc nền.
2. **Bước 2 — Nội dung chữ của giọng mẫu (ô số 2):** Gõ **CHÍNH XÁC từng chữ** trong đoạn giọng mẫu (bắt buộc nhập để AI đọc đúng dấu tiếng Việt và không phải gọi Whisper).
3. **Bước 3 — Kịch bản tiếng Việt (ô số 3):** Dán văn bản cần AI đọc. Nên **viết số thành chữ** (ví dụ: `"tháng chín"` thay vì `"tháng 9"`, `"hai mươi nghìn đồng"` thay vì `"20k"`).
4. **Tùy chọn nâng cao:**
   - **Tốc độ đọc:** mặc định `1.0`. Giảm xuống `0.85–0.95` nếu muốn đọc chậm rãi kiểu thuyết minh.
   - **Độ mượt (NFE Steps):** mặc định `32`. Tăng lên `48–64` cho mượt hơn (chậm hơn), giảm `16–24` để thử nhanh.
   - **Tự động cắt bớt khoảng lặng dài:** chỉ bật khi kết quả bị ngừng nghỉ quá lâu; ứng dụng sẽ giữ nguyên file gốc nếu âm thanh quá nhỏ để tránh bị cắt rỗng.
5. Bấm **🔊 Tạo giọng nói**. Nghe trực tiếp trên trình duyệt hoặc lấy file `.wav` trong thư mục `outputs/`.

---

## Xử lý sự cố thường gặp

| Hiện tượng | Cách khắc phục |
| --- | --- |
| Lỗi thiếu `model_last_6000h.pt` / `config_6000h.json` hoặc `vocos` | Chạy `python download_models.py` hoặc kiểm tra cấu trúc thư mục `models/`. |
| Không đọc được file `.mp3`/`.m4a` hoặc file ghi âm micro | Đảm bảo có `bin/ffmpeg.exe` & `bin/ffprobe.exe` hoặc cài FFmpeg (`winget install Gyan.FFmpeg`) rồi khởi động lại. |
| Cảnh báo `"Đoạn giọng mẫu sau khi lọc khoảng lặng quá ngắn hoặc quá nhỏ"` | Thu/cắt lại đoạn giọng mẫu rõ tiếng, âm lượng đủ lớn, dài 5–10 giây. |
| Cổng `7860` đang được dùng | Ứng dụng tự động chuyển sang cổng trống khác (xem URL in trong cửa sổ CMD) hoặc tự đặt biến `PORT`. |
| Lỗi tràn bộ nhớ GPU (VRAM OOM) | Đóng ứng dụng nặng dùng GPU, rút ngắn kịch bản hoặc giảm `NFE Steps`. |
| Cảnh báo `[transformers] Disabling PyTorch because PyTorch >= 2.6...` | Do môi trường cũ có `transformers 5.x` đi kèm `torch 2.5.1`. Ứng dụng `app_vi.py` vẫn hoạt động bình thường (vì không dùng Whisper); nếu muốn dùng tự động nhận diện giọng nói hoặc hết cảnh báo, cài `pip install "transformers>=4.40,<5"`. |

---

## Ghi nhận các lỗi đã kiểm tra và khắc phục

Trong quá trình rà soát trước khi đưa lên GitHub, các lỗi sau đã được phát hiện và sửa:

- Thêm giao diện **Desktop native (`app_desktop.py` + `Chay-App-Desktop.bat`)** dùng `CustomTkinter` + `sounddevice`, tách lõi xử lý dùng chung vào **`tts_core.py`** để nạp model ở luồng nền, không cần trình duyệt và chuyển hướng `stdout`/`stderr` an toàn khi chạy `pythonw.exe`.
- Sửa lỗi **ghi đè file rỗng (`0.0s`)** khi bật tùy chọn cắt khoảng lặng trên audio âm lượng thấp.
- Sửa lỗi **rò rỉ file tạm `tmp*.wav`** sinh ra sau mỗi lần gọi `preprocess_ref_audio_text()`.
- Thêm kiểm tra **giọng mẫu bị im lặng / quá ngắn (< 0.3 giây)** sau khi lọc khoảng lặng.
- Sửa lỗi **trùng tên file đầu ra** khi tạo hai lần trong cùng một giây (thêm mili-giây & chống trùng).
- Sửa lỗi **`UnicodeEncodeError`** khi chạy `app_vi.py` trực tiếp trên console Windows dùng bảng mã `cp1252`/`cp1258`.
- Loại bỏ **đường dẫn cứng** (`C:\Users\<user>\...`, `C:\AI-Voice\...`) và tên GPU cố định (`RTX 4050`) ở bản chạy `.venv`, thay bằng tự dò FFmpeg, đường dẫn tương đối và hiển thị đúng thiết bị thực tế.
- Bổ sung **kiểm tra file model / Vocos / FFmpeg**, **bắt lỗi GPU OOM**, **tự đổi cổng khi `7860` bận**, và ưu tiên nạp `vocos` offline nếu có sẵn.
- Ghim `transformers>=4.40,<5` trong `requirements.txt` để tránh xung đột với `torch 2.5.1+cu124`.

---

## Bản quyền, Nguồn gốc & Đạo đức sử dụng

- **Mã nguồn gốc F5-TTS:** [SWivid/F5-TTS](https://github.com/SWivid/F5-TTS) (MIT License).
- **Bản fine-tune tiếng Việt:** [nguyenthienhy/F5-TTS-Vietnamese](https://github.com/nguyenthienhy/F5-TTS-Vietnamese) (MIT License).
- **Mô hình ViVoice (`model_last_6000h.pt`, `model_last.pt`):** [hynt/F5-TTS-Vietnamese-ViVoice](https://huggingface.co/hynt/F5-TTS-Vietnamese-ViVoice) — giấy phép **[CC-BY-NC-SA-4.0](https://spdx.org/licenses/CC-BY-NC-SA-4.0)** (chỉ sử dụng cho mục đích cá nhân / nghiên cứu, **phi thương mại**).
- **Vocoder Vocos:** [charactr/vocos-mel-24khz](https://huggingface.co/charactr/vocos-mel-24khz).

> **Lưu ý trách nhiệm:** Không sử dụng ứng dụng để giả mạo danh tính, nhân bản giọng nói người khác khi chưa có sự đồng ý hợp pháp, lừa đảo hoặc phát tán nội dung gây hiểu nhầm. Nên ghi rõ khi nội dung âm thanh được tạo bằng AI.
