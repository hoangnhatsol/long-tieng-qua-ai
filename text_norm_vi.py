"""Chuẩn hóa văn bản tiếng Việt (số, ngày, giờ, tiền tệ, đơn vị, từ viết tắt)."""

from __future__ import annotations

import re

_DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
_SCALES = ["", "nghìn", "triệu", "tỷ", "nghìn tỷ"]

DEFAULT_ABBREVIATIONS: dict[str, str] = {
    "AI": "ây ai",
    "A.I.": "ây ai",
    "TP.HCM": "thành phố hồ chí minh",
    "TPHCM": "thành phố hồ chí minh",
    "TP.HN": "thành phố hà nội",
    "TP.": "thành phố ",
    "HCM": "hồ chí minh",
    "HN": "hà nội",
    "VN": "việt nam",
    "UBND": "ủy ban nhân dân",
    "HĐND": "hội đồng nhân dân",
    "THPT": "trung học phổ thông",
    "THCS": "trung học cơ sở",
    "ĐH": "đại học",
    "CĐ": "cao đẳng",
    "GV": "giáo viên",
    "SV": "sinh viên",
    "HS": "học sinh",
    "NXB": "nhà xuất bản",
    "SĐT": "số điện thoại",
    "KTX": "ký túc xá",
    "CLB": "câu lạc bộ",
    "BTC": "ban tổ chức",
    "BGD": "bộ giáo dục",
    "VD": "ví dụ",
    "VND": "việt nam đồng",
    "VNĐ": "việt nam đồng",
    "USD": "đô la mỹ",
    "CEO": "xi i ô",
    "GPU": "gi pi iu",
    "CPU": "xi pi iu",
    "RAM": "ram",
    "PC": "pi xi",
    "TV": "ti vi",
    "USB": "iu ét bi",
    "PDF": "pi đi ép",
    "URL": "iu a eo",
    "ID": "ai đi",
    "OK": "ô kê",
}

_UNITS: list[tuple[str, str]] = [
    ("km/h", "ki lô mét trên giờ"),
    ("m/s", "mét trên giây"),
    ("kHz", "ki lô héc"),
    ("MHz", "mê ga héc"),
    ("GHz", "gi ga héc"),
    ("Hz", "héc"),
    ("°C", "độ xê"),
    ("°F", "độ ép"),
    ("cm", "xăng ti mét"),
    ("mm", "mi li mét"),
    ("km", "ki lô mét"),
    ("kg", "ki lô gam"),
    ("mg", "mi li gam"),
    ("ml", "mi li lít"),
    ("GB", "ghi ga bai"),
    ("MB", "mê ga bai"),
    ("TB", "tê ra bai"),
    ("KB", "ki lô bai"),
    ("m²", "mét vuông"),
    ("m2", "mét vuông"),
    ("m³", "mét khối"),
    ("m3", "mét khối"),
    ("m", "mét"),
    ("g", "gam"),
    ("l", "lít"),
    ("L", "lít"),
]


def _read_three_digits(num: int, full: bool) -> str:
    hundreds = num // 100
    tens = (num % 100) // 10
    ones = num % 10
    parts: list[str] = []

    if hundreds > 0 or full:
        parts.append(f"{_DIGITS[hundreds]} trăm")
        if tens == 0 and ones > 0:
            parts.append("lẻ")

    if tens > 1:
        parts.append(f"{_DIGITS[tens]} mươi")
        if ones == 1:
            parts.append("mốt")
        elif ones == 4:
            parts.append("tư")
        elif ones == 5:
            parts.append("lăm")
        elif ones > 0:
            parts.append(_DIGITS[ones])
    elif tens == 1:
        parts.append("mười")
        if ones == 5:
            parts.append("lăm")
        elif ones > 0:
            parts.append(_DIGITS[ones])
    elif ones > 0:
        parts.append(_DIGITS[ones])

    return " ".join(parts)


def int_to_vi(n: int) -> str:
    """Đọc số nguyên tiếng Việt (hỗ trợ âm và đến hàng nghìn tỷ)."""
    if n == 0:
        return "không"
    if n < 0:
        return "âm " + int_to_vi(-n)

    groups: list[int] = []
    temp = n
    while temp > 0:
        groups.append(temp % 1000)
        temp //= 1000

    if len(groups) > len(_SCALES):
        return " ".join(_DIGITS[int(ch)] for ch in str(n))

    parts: list[str] = []
    for i in range(len(groups) - 1, -1, -1):
        val = groups[i]
        if val == 0:
            continue
        need_full = len(parts) > 0 and val < 100
        chunk = _read_three_digits(val, full=need_full)
        scale = _SCALES[i]
        parts.append(f"{chunk} {scale}".strip())
    return " ".join(parts)


def _read_decimal_str(raw: str) -> str:
    """Đọc chuỗi số thập phân (hỗ trợ dấu phẩy hoặc chấm kiểu Việt/Anh)."""
    raw = raw.strip()
    if raw.startswith("-"):
        return "âm " + _read_decimal_str(raw[1:])

    # Dạng ngăn cách hàng nghìn: 1.000.000 hoặc 1,000,000 hoặc 1.500
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw):
        return int_to_vi(int(raw.replace(".", "")))
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+", raw):
        return int_to_vi(int(raw.replace(",", "")))

    sep = "," if "," in raw else ("." if "." in raw else None)
    if sep:
        left, right = raw.split(sep, 1)
        left_words = int_to_vi(int(left)) if left else "không"
        if right and right.startswith("0") and len(right) > 1:
            right_words = " ".join(_DIGITS[int(ch)] for ch in right)
        elif right:
            right_words = int_to_vi(int(right))
        else:
            right_words = ""
        return f"{left_words} phẩy {right_words}".strip()

    if len(raw) > 1 and raw.startswith("0"):
        return " ".join(_DIGITS[int(ch)] for ch in raw)
    return int_to_vi(int(raw))


def _normalize_line(line: str, abbr_map: dict[str, str]) -> str:
    # Giữ nguyên tag hội thoại [TênPreset] ở đầu dòng
    speaker_prefix = ""
    match_spk = re.match(r"^(\s*\[[^\]]+\]\s*)(.*)$", line)
    if match_spk:
        speaker_prefix = match_spk.group(1).strip() + " "
        line = match_spk.group(2)

    if not line.strip():
        return speaker_prefix.strip()

    # Chuẩn hóa dấu câu lạ
    line = line.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    line = re.sub(r"\s*[–—]\s*", ", ", line)

    # Từ viết tắt tùy chỉnh + mặc định (phân biệt hoa/thường để không sửa chữ 'ai' thường!)
    for key in sorted(abbr_map.keys(), key=len, reverse=True):
        val = abbr_map[key]
        if not key.strip():
            continue
        escaped = re.escape(key)
        # Không dùng \b ở cuối nếu key kết thúc bằng dấu chấm (vd TP.)
        prefix = r"(?<!\w)"
        suffix = r"" if key.endswith(".") else r"(?!\w)"
        line = re.sub(f"{prefix}{escaped}{suffix}", val, line)

    # Ngày tháng: 12/03/2026 hoặc 12-03-2026 (không lặp từ "ngày" nếu phía trước đã có)
    def repl_full_date(m: re.Match) -> str:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= d <= 31 and 1 <= mo <= 12:
            prefix_txt = line[: m.start()].rstrip().lower()
            lead = "" if prefix_txt.endswith("ngày") else "ngày "
            return f"{lead}{int_to_vi(d)} tháng {int_to_vi(mo)} năm {int_to_vi(y)}"
        return m.group(0)

    line = re.sub(r"(?<!\d)(\d{1,2})[/-](\d{1,2})[/-](\d{4})(?!\d)", repl_full_date, line)

    # Ngày/tháng ngắn: 12/3
    def repl_short_date(m: re.Match) -> str:
        d, mo = int(m.group(1)), int(m.group(2))
        if 1 <= d <= 31 and 1 <= mo <= 12:
            return f"{int_to_vi(d)} tháng {int_to_vi(mo)}"
        return m.group(0)

    line = re.sub(r"(?<!\d)(\d{1,2})/(\d{1,2})(?!\d)", repl_short_date, line)

    # Giờ: 14:30 hoặc 8h15 hoặc 8h
    def repl_time_colon(m: re.Match) -> str:
        h, mi = int(m.group(1)), int(m.group(2))
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return f"{int_to_vi(h)} giờ" + (f" {int_to_vi(mi)} phút" if mi > 0 else "")
        return m.group(0)

    line = re.sub(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)", repl_time_colon, line)

    def repl_time_h(m: re.Match) -> str:
        h = int(m.group(1))
        mi = int(m.group(2)) if m.group(2) else 0
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return f"{int_to_vi(h)} giờ" + (f" {int_to_vi(mi)} phút" if mi > 0 else "")
        return m.group(0)

    line = re.sub(r"(?<!\d)(\d{1,2})[hH](\d{2})?(?!\w)", repl_time_h, line)

    # Tiền tệ: $100, 50.000đ, 50k
    line = re.sub(
        r"\$\s*(-?\d[\d.,]*)",
        lambda m: f"{_read_decimal_str(m.group(1))} đô la",
        line,
    )
    line = re.sub(
        r"(-?\d[\d.,]*)\s*(?:đ|₫|vnđ|vnd)(?!\w)",
        lambda m: f"{_read_decimal_str(m.group(1))} đồng",
        line,
        flags=re.IGNORECASE,
    )
    line = re.sub(
        r"(?<!\w)(\d[\d.,]*)[kK](?!\w)",
        lambda m: f"{_read_decimal_str(m.group(1))} nghìn",
        line,
    )

    # Phần trăm: 50%, 3,5%
    line = re.sub(
        r"(-?\d[\d.,]*)\s*%",
        lambda m: f"{_read_decimal_str(m.group(1))} phần trăm",
        line,
    )

    # Đơn vị đi liền/sau số: 3,5 km, 100kg, 25°C
    num_pat = r"(-?\d[\d.,]*)"
    for unit, word in _UNITS:
        if unit in ("m", "g", "l", "L"):
            pat = rf"(?<!\w){num_pat}\s?{re.escape(unit)}(?!\w)"
            line = re.sub(pat, lambda m, w=word: f"{_read_decimal_str(m.group(1))} {w}", line)
        else:
            pat = rf"(?<!\w){num_pat}\s?{re.escape(unit)}(?!\w)"
            flags = 0 if unit in ("kHz", "MHz", "GHz", "Hz", "GB", "MB", "TB", "KB") else re.IGNORECASE
            line = re.sub(pat, lambda m, w=word: f"{_read_decimal_str(m.group(1))} {w}", line, flags=flags)

    # Các con số còn lại
    line = re.sub(
        r"(?<!\w)(-?\d+(?:[.,]\d+)*)(?!\w)",
        lambda m: _read_decimal_str(m.group(1)),
        line,
    )

    # Gom khoảng trắng thừa
    line = re.sub(r"[ \t]+", " ", line).strip()
    return f"{speaker_prefix}{line}".strip()


def normalize_vi_text(text: str, custom_dict: dict[str, str] | None = None) -> str:
    """Chuẩn hóa toàn bộ văn bản tiếng Việt theo từng dòng (giữ nguyên xuống dòng và tag [Tên])."""
    if not text:
        return ""
    abbr_map = dict(DEFAULT_ABBREVIATIONS)
    if custom_dict:
        for k, v in custom_dict.items():
            if k.strip():
                abbr_map[k.strip()] = v.strip()

    lines = text.splitlines()
    normalized = [_normalize_line(ln, abbr_map) for ln in lines]
    return "\n".join(normalized)


def format_custom_dict(custom_dict: dict[str, str]) -> str:
    return "\n".join(f"{k}={v}" for k, v in custom_dict.items())


def parse_custom_dict(raw_text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in raw_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip()
        if k:
            result[k] = v
    return result
