"""Bản dịch tham khảo (Việt Hóa Studio): đọc bản Việt hóa cộng đồng mà người dùng TỰ tải về (file / thư mục / .zip), ghép với câu
gốc của dự án → mỗi câu có `ref` (bản cộng đồng) để người dùng xem, bấm "Dùng" mới áp dụng. App không tự tải gói của nhóm dịch.

Đọc được:
- XUnity.AutoTranslator (`gốc=dịch`, thoát \\= \\n, dòng // là ghi chú) và file .txt dạng `gốc=dịch`
- gettext .po / .mo (msgid → msgstr)
- CSV / TSV hai cột (hoặc cột có tiêu đề gốc/source/en… và dịch/vi/translation…)
- JSON {"gốc": "dịch"} phẳng
- Unreal .locres và .pak (lấy .locres + StringTable bên trong) → ghép theo KHÓA "namespace/khóa" (cùng ctx của dự án)
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import zipfile
from pathlib import Path

from . import heapsgame, unreal, xunity

EXTS = {".txt", ".po", ".mo", ".csv", ".tsv", ".json", ".locres", ".pak"}
MAX_FILES = 3000
MAX_FILE = 300 * 1024 * 1024
MAX_TOTAL = 1024 * 1024 * 1024
SRC_COL = re.compile(r"(?i)^(source|src|original|gốc|goc|câu gốc|cau_goc|en|english|key|text)$")
DST_COL = re.compile(r"(?i)^(target|dst|translation|translated|vi|vietnamese|tiếng việt|dịch|dich|bản dịch|ban_dich.*|vi_vn)$")


class RefError(RuntimeError):
    pass


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().casefold()


def _vi(s: str) -> bool:
    return bool(re.search(r"[ăâđêôơưĂÂĐÊÔƠƯẠ-ỹàáảãạèéẻẽẹìíỉĩịòóỏõọùúủũụỳýỷỹỵ]", s))


def _pairs_text(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        got = xunity.dec_line(line)
        if got and got[0] and got[1] and got[0] != got[1]:
            out[got[0]] = got[1]
    return out


def _pairs_csv(text: str) -> dict[str, str]:
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel_tab if "\t" in text[:4096] else csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    if not rows:
        return {}
    head = [h.strip() for h in rows[0]]
    si = next((k for k, h in enumerate(head) if SRC_COL.match(h)), None)
    di = next((k for k, h in enumerate(head) if DST_COL.match(h)), None)
    body = rows[1:] if si is not None or di is not None else rows
    si = 0 if si is None else si
    di = 1 if di is None else di
    return {r[si]: r[di] for r in body if len(r) > max(si, di) and r[si].strip() and r[di].strip() and r[si] != r[di]}


def _pairs_json(text: str) -> dict[str, str]:
    try:
        d = json.loads(text)
    except ValueError:
        return {}
    if isinstance(d, dict):
        return {k: v for k, v in d.items() if isinstance(v, str) and v.strip() and k != v}
    return {}


def parse_bytes(name: str, b: bytes, by_text: dict, by_key: dict) -> int:
    """Thêm cặp (gốc → dịch) của một file vào hai bảng. Trả số cặp đọc được."""
    ext = Path(name).suffix.lower()
    n0 = len(by_text) + len(by_key)
    try:
        if ext == ".mo":
            for k, v in heapsgame.mo_read(b).items():
                msgid = k.rpartition("\x04")[2]
                if msgid and v and "\x00" not in msgid and msgid != v:
                    by_text[msgid] = v
        elif ext == ".po":
            for k, v in heapsgame.po_read(b.decode("utf-8-sig", "replace")).items():
                msgid = k.rpartition("\x04")[2]
                if msgid and v and msgid != v:
                    by_text[msgid] = v
        elif ext == ".locres":
            for ns, key, text, _ in unreal.locres_read(b)["rows"]:
                if text:
                    by_key[f"{ns}/{key}" if ns else key] = text
        elif ext in (".csv", ".tsv"):
            by_text.update(_pairs_csv(b.decode("utf-8-sig", "replace")))
        elif ext == ".json":
            by_text.update(_pairs_json(b.decode("utf-8-sig", "replace")))
        elif ext == ".txt":
            by_text.update(_pairs_text(b.decode("utf-8-sig", "replace")))
    except Exception:       # file lạ / hỏng: bỏ qua, đọc file khác
        return 0
    return len(by_text) + len(by_key) - n0


def _parse_pak(path: Path, by_text: dict, by_key: dict) -> int:
    n = 0
    try:
        pak = unreal.Pak(path, None)
    except Exception:
        return 0
    for name in list(pak.entries):
        try:
            if name.endswith(".locres"):
                n += parse_bytes(name, pak.read(name), by_text, by_key)
            elif name.endswith(".uasset") and name[:-7] + ".uexp" in pak.entries and unreal.ST_HINT.search(name):
                info = unreal.st_read(pak.read(name), pak.read(name[:-7] + ".uexp"))
                for k, v in (info or {}).get("rows", []):
                    if v:
                        by_key[f"{info['ns']}/{k}"] = v
                        n += 1
        except Exception:
            continue
    return n


def collect(path: str) -> dict:
    """Đọc mọi file dịch trong file / thư mục / .zip → {by_text, by_key, files}."""
    p = Path(path.strip().strip('"'))
    if not p.exists():
        raise RefError("Không thấy file hoặc thư mục này.")
    by_text: dict[str, str] = {}
    by_key: dict[str, str] = {}
    files: list[str] = []
    total = 0

    def one(name: str, data: bytes):
        if parse_bytes(name, data, by_text, by_key):
            files.append(name)

    def zip_(zp, label: str):
        nonlocal total
        with zipfile.ZipFile(zp) as z:
            for m in z.infolist()[:MAX_FILES * 4]:
                ext = Path(m.filename).suffix.lower()
                if m.is_dir() or ext not in EXTS or ext == ".pak" or m.file_size > MAX_FILE:
                    continue
                total += m.file_size
                if total > MAX_TOTAL or len(files) >= MAX_FILES:
                    break
                one(f"{label}/{m.filename}", z.read(m))

    if p.is_file():
        if p.suffix.lower() == ".zip":
            zip_(p, p.name)
        elif p.suffix.lower() == ".pak":
            if _parse_pak(p, by_text, by_key):
                files.append(p.name)
        elif p.stat().st_size <= MAX_FILE:
            one(p.name, p.read_bytes())
    else:
        seen = 0
        for dp, dn, fn in os.walk(p):
            dn[:] = [d for d in dn if not d.startswith(".")]
            for f in fn:
                fp = Path(dp) / f
                ext = fp.suffix.lower()
                if ext not in EXTS and ext != ".zip":
                    continue
                seen += 1
                if seen > MAX_FILES:
                    break
                try:
                    size = fp.stat().st_size
                except OSError:
                    continue
                if size > MAX_FILE:
                    continue
                total += size
                if total > MAX_TOTAL:
                    break
                rel = str(fp.relative_to(p)).replace("\\", "/")
                if ext == ".zip":
                    try:
                        zip_(fp, rel)
                    except zipfile.BadZipFile:
                        pass
                elif ext == ".pak":
                    if _parse_pak(fp, by_text, by_key):
                        files.append(rel)
                else:
                    one(rel, fp.read_bytes())
    # chỉ giữ cặp có bản dịch tiếng Việt thật (gói nhiều ngôn ngữ / file gốc tiếng Anh lẫn vào)
    by_text = {k: v for k, v in by_text.items() if _vi(v) or not _vi(k) and len(v) <= 3}
    by_key = {k: v for k, v in by_key.items() if _vi(v)}
    return {"by_text": by_text, "by_key": by_key, "files": files}


def match(items: list[dict], ref: dict) -> int:
    """Gắn `ref` vào từng câu: theo khóa (ctx) trước, rồi theo câu gốc, rồi câu gốc đã chuẩn hóa khoảng trắng/hoa thường."""
    by_text, by_key = ref["by_text"], ref["by_key"]
    norm = {_norm(k): v for k, v in by_text.items()}
    n = 0
    for it in items:
        it.pop("ref", None)
        v = by_key.get(it.get("ctx") or "") or by_text.get(it["t"]) or norm.get(_norm(it["t"]))
        if v and v.strip() and v != it["t"]:
            it["ref"] = v[:5000]
            n += 1
    return n
