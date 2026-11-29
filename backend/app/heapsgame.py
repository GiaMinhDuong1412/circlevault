"""Game làm bằng Heaps / HashLink (Dead Cells, Wartales, Northgard…): Việt hóa chữ gettext (.mo/.po) trong res.pak.

Định dạng .pak của Heaps (hxd/fmt/pak/Reader.hx + Writer.hx, ModDocCE "PAK files"):
  "PAK" · version (u8) · headerSize (i32) · dataSize (i32) · [stamp 64 byte ASCII – Dead Cells v35+, pak version 1]
  · cây thư mục (Entry đệ quy) · "DATA" (4 byte ngay trước vị trí headerSize) · dữ liệu.
  Entry = tên (u8 độ dài + ASCII) · cờ (u8: 1 = thư mục, 2 = vị trí 64 bit) · thư mục: i32 số mục + mục con /
  file: vị trí (i32 hoặc double) tính từ headerSize · kích thước i32 · Adler32 i32.
Game nạp res.pak rồi res1.pak, res2.pak… chồng lên nhau; trùng đường dẫn thì pak sau thắng. Áp dụng = THÊM pak kế tiếp
(resN.pak) chỉ chứa file .mo đã dịch, không sửa res.pak gốc; Khôi phục = xóa file đó.

Chữ: gettext – lang/*.mo (msgid = câu tiếng Anh gốc, msgstr = bản dịch của ngôn ngữ đó). Không có ngôn ngữ "vi" sẵn trong game
nên bản tiếng Việt được ghi VÀO CHỖ một ngôn ngữ có sẵn (`slot`, mặc định tiếng Pháp) – trong game chọn ngôn ngữ đó.
Chưa thử trên game thật; font chữ có dấu của game (font bitmap trong pak) chưa xử lý.
"""
from __future__ import annotations

import re
import struct
import zlib
from pathlib import Path

PAK_MAGIC = b"PAK"
MO_MAGIC = 0x950412DE
MARK_FILE = "circlevault-vi.txt"          # file nhỏ trong pak của app – nhận ra để gỡ / không đọc nhầm làm bản gốc
LANG_FILE = re.compile(r"(?i)(?:^|/)lang/[^/]*?([a-z]{2}(?:[-_][a-z]{2,4})?)\.(mo|po)$")


class HeapsError(RuntimeError):
    pass


# ------------------------------------------------------------------ pak
def _read_tree(b: bytes, p: int, prefix: str, out: dict, base: int) -> int:
    n = b[p]
    name = b[p + 1:p + 1 + n].decode("latin-1")
    p += 1 + n
    flags = b[p]
    p += 1
    path = f"{prefix}/{name}" if prefix else name
    if flags & 1:
        cnt = struct.unpack_from("<i", b, p)[0]
        p += 4
        if not 0 <= cnt < 1_000_000:
            raise HeapsError("Cây thư mục pak hỏng.")
        for _ in range(cnt):
            p = _read_tree(b, p, path, out, base)
    else:
        if flags & 2:
            pos = struct.unpack_from("<d", b, p)[0]
            p += 8
        else:
            pos = struct.unpack_from("<i", b, p)[0]
            p += 4
        size, chk = struct.unpack_from("<ii", b, p)
        p += 8
        out[path] = (base + int(pos), size, chk)
    return p


def read_pak(path: Path) -> dict:
    """{version, header_size, stamp, root_name, files: {đường_dẫn: (vị_trí_tuyệt_đối, kích_thước, adler)}} – đường dẫn bỏ tên gốc."""
    with open(path, "rb") as f:
        head = f.read(12)
        if head[:3] != PAK_MAGIC:
            raise HeapsError(f"{Path(path).name} không phải pak của Heaps.")
        ver = head[3]
        hsize, dsize = struct.unpack_from("<ii", head, 4)
        if hsize < 16 or hsize > 512 * 1024 * 1024:
            raise HeapsError("Đầu pak hỏng.")
        f.seek(0)
        hb = f.read(hsize)
    if hb[hsize - 4:hsize] != b"DATA":
        raise HeapsError("Pak thiếu dấu DATA.")
    last = None
    for stamp_len in ((64, 0) if ver >= 1 else (0, 64)):       # Dead Cells v35+ có "stamp" 64 byte sau đầu pak
        files: dict = {}
        try:
            start = 12 + stamp_len
            n = hb[start]
            root_name = hb[start + 1:start + 1 + n].decode("latin-1")
            end = _read_tree(hb, start, "", files, hsize)
            if end > hsize - 4:
                raise HeapsError("Cây thư mục vượt quá đầu pak.")
            pre = root_name + "/" if root_name else ""
            clean = {k[len(pre):] if pre and k.startswith(pre) else k: v for k, v in files.items()}
            return {"version": ver, "header_size": hsize, "data_size": dsize, "stamp": hb[12:12 + stamp_len],
                    "root_name": root_name, "files": clean}
        except (IndexError, struct.error, HeapsError, UnicodeDecodeError) as e:
            last = e
    raise HeapsError(f"Không đọc được cây thư mục của {Path(path).name}: {last}")


def read_file(pak_path: Path, entry: tuple) -> bytes:
    pos, size, _ = entry
    with open(pak_path, "rb") as f:
        f.seek(pos)
        return f.read(size)


def write_pak(files: dict[str, bytes], version: int, stamp: bytes) -> bytes:
    """Pak mới (cùng phiên bản + stamp của res.pak gốc), gốc tên rỗng như PAKTool tạo."""
    tree: dict = {}
    for path, data in files.items():
        node = tree
        parts = path.split("/")
        for d in parts[:-1]:
            node = node.setdefault(d, {})
        node[parts[-1]] = data
    blobs: list[bytes] = []
    pos = [0]

    def entry(name: str, node) -> bytes:
        nb = name.encode("latin-1")
        if isinstance(node, dict):
            out = bytes([len(nb)]) + nb + b"\x01" + struct.pack("<i", len(node))
            for k in sorted(node):
                out += entry(k, node[k])
            return out
        p = pos[0]
        blobs.append(node)
        pos[0] += len(node)
        chk = zlib.adler32(node) & 0xFFFFFFFF
        return bytes([len(nb)]) + nb + b"\x00" + struct.pack("<iiI", p, len(node), chk)

    tree_b = entry("", tree)
    head_len = 12 + len(stamp) + len(tree_b) + 4
    data = b"".join(blobs)
    return b"PAK" + bytes([version]) + struct.pack("<ii", head_len, len(data)) + stamp + tree_b + b"DATA" + data


def pak_stack(root: Path) -> list[Path]:
    """res.pak, res1.pak, res2.pak… theo thứ tự game nạp (dừng ở số đầu tiên bị thiếu)."""
    out = []
    if (root / "res.pak").is_file():
        out.append(root / "res.pak")
        i = 1
        while (root / f"res{i}.pak").is_file():
            out.append(root / f"res{i}.pak")
            i += 1
    return out


def is_heaps(root: Path) -> bool:
    p = Path(root) / "res.pak"
    try:
        with open(p, "rb") as f:
            return f.read(3) == PAK_MAGIC
    except OSError:
        return False


def _ours(pak: Path) -> bool:
    try:
        return MARK_FILE in read_pak(pak)["files"]
    except (OSError, HeapsError):
        return False


# ------------------------------------------------------------------ gettext .mo / .po
def mo_read(b: bytes) -> dict[str, str]:
    if len(b) < 28:
        raise HeapsError("File .mo quá ngắn.")
    magic = struct.unpack_from("<I", b, 0)[0]
    e = "<" if magic == MO_MAGIC else ">" if struct.unpack_from(">I", b, 0)[0] == MO_MAGIC else None
    if not e:
        raise HeapsError("Không phải file .mo.")
    _, n, oo, to = struct.unpack_from(e + "4I", b, 4)
    out = {}
    for i in range(n):
        ol, op = struct.unpack_from(e + "2I", b, oo + 8 * i)
        tl, tp = struct.unpack_from(e + "2I", b, to + 8 * i)
        out[b[op:op + ol].decode("utf-8", "replace")] = b[tp:tp + tl].decode("utf-8", "replace")
    return out


def mo_write(cat: dict[str, str]) -> bytes:
    keys = sorted(cat, key=lambda k: k.encode("utf-8"))
    ids = [k.encode("utf-8") for k in keys]
    strs = [cat[k].encode("utf-8") for k in keys]
    n = len(keys)
    oo, to = 28, 28 + 8 * n
    p = to + 8 * n
    otab, ttab, blob = b"", b"", b""
    for s in ids:
        otab += struct.pack("<2I", len(s), p + len(blob))
        blob += s + b"\x00"
    for s in strs:
        ttab += struct.pack("<2I", len(s), p + len(blob))
        blob += s + b"\x00"
    return struct.pack("<7I", MO_MAGIC, 0, n, oo, to, 0, p) + otab + ttab + blob


def _po_unq(s: str) -> str:
    return s.encode("latin-1", "backslashreplace").decode("unicode_escape").encode("latin-1").decode("utf-8", "replace") \
        if "\\" in s else s


def po_read(text: str) -> dict[str, str]:
    """Đọc .po/.pot đơn giản: {msgctxt\\x04msgid: msgstr}."""
    out, cur, key = {}, {"msgctxt": None, "msgid": None, "msgstr": None}, None
    def flush():
        if cur["msgid"] is not None and cur["msgid"] != "":
            k = (cur["msgctxt"] + "\x04" if cur["msgctxt"] else "") + cur["msgid"]
            out[k] = cur["msgstr"] or ""
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r'^(msgctxt|msgid|msgstr)(?:\[0\])?\s+"(.*)"$', line)
        if m:
            if m.group(1) in ("msgctxt",) or (m.group(1) == "msgid" and cur["msgid"] is not None and cur["msgstr"] is not None):
                flush()
                cur = {"msgctxt": None, "msgid": None, "msgstr": None}
            key = m.group(1)
            cur[key] = _po_unq(m.group(2))
        elif line.startswith('"') and line.endswith('"') and key:
            cur[key] = (cur[key] or "") + _po_unq(line[1:-1])
    flush()
    return out


# ------------------------------------------------------------------ quét / áp dụng
def find_sources(root: Path) -> tuple[list[dict], list[str]]:
    """Mọi file ngôn ngữ gettext: trong pak (lớp cao nhất thắng) + thư mục lang/ để rời. [{where, pak, name, lang, n}]"""
    root = Path(root)
    found: dict[str, dict] = {}
    warns: list[str] = []
    for pak in pak_stack(root):
        if _ours(pak):
            continue
        try:
            info = read_pak(pak)
        except (OSError, HeapsError) as e:
            warns.append(str(e))
            continue
        for name in info["files"]:
            m = LANG_FILE.search(name)
            if m:
                found[name] = {"where": "pak", "pak": pak.name, "name": name, "lang": m.group(1).lower().replace("_", "-"),
                               "fmt": m.group(2).lower()}
    for f in sorted((root / "lang").glob("*")) if (root / "lang").is_dir() else []:
        if f.suffix.lower() in (".mo", ".po", ".pot"):
            m = LANG_FILE.search("lang/" + f.name)
            found["loose:" + f.name] = {"where": "loose", "name": "lang/" + f.name,
                                        "lang": (m.group(1).lower() if m else "en") if f.suffix.lower() != ".pot" else "en",
                                        "fmt": f.suffix.lower().lstrip(".")}
    return list(found.values()), warns


def read_catalog(root: Path, src: dict) -> dict[str, str]:
    if src["where"] == "pak":
        info = read_pak(Path(root) / src["pak"])
        b = read_file(Path(root) / src["pak"], info["files"][src["name"]])
    else:
        b = (Path(root) / src["name"]).read_bytes()
    return mo_read(b) if src["fmt"] == "mo" else po_read(b.decode("utf-8-sig", "replace"))


def scan(root: Path) -> tuple[list[dict], dict]:
    """Câu gốc = msgid (tiếng Anh) gộp từ mọi file ngôn ngữ. Trả (raw items, info)."""
    srcs, warns = find_sources(root)
    if not srcs:
        raise HeapsError("Game Heaps nhưng không thấy file ngôn ngữ (lang/*.mo, *.po) trong res.pak." + (" " + "; ".join(warns) if warns else ""))
    keys: dict[str, None] = {}
    used = []
    for s in sorted(srcs, key=lambda x: (x["fmt"] != "pot", x["lang"] != "fr")):
        try:
            cat = read_catalog(root, s)
        except (OSError, HeapsError, struct.error) as e:
            warns.append(f"{s['name']}: {e}")
            continue
        used.append({**s, "n": len(cat)})
        for k in cat:
            if k:
                keys.setdefault(k, None)
    raw = []
    for k in keys:
        ctx, _, t = k.rpartition("\x04")
        if t.strip():
            raw.append({"t": t, "kind": "ui" if len(t) < 30 and " " not in t.strip() else "say", "ctx": ctx[:80], "key": k})
    langs = sorted({s["lang"] for s in used if s["fmt"] == "mo"})
    slot = "fr" if "fr" in langs else (langs[0] if langs else "fr")
    return raw, {"heaps": {"sources": used, "langs": langs, "slot": slot, "warnings": warns[:6]}}


def apply(root: Path, items: list[dict], info: dict, slot: str | None = None) -> dict:
    """Ghi bản dịch vào chỗ ngôn ngữ `slot` trong một pak mới chồng lên trên (resN.pak)."""
    root = Path(root)
    h = info.get("heaps") or {}
    slot = slot or h.get("slot") or "fr"
    stack = [p for p in pak_stack(root) if not _ours(p)]
    if not stack:
        raise HeapsError("Không thấy res.pak.")
    base = read_pak(stack[0])
    src = next((s for s in h.get("sources") or [] if s["where"] == "pak" and s["fmt"] == "mo" and s["lang"] == slot), None)
    if not src:
        raise HeapsError(f"Game không có file ngôn ngữ '{slot}' để ghi tiếng Việt vào chỗ đó.")
    cat = read_catalog(root, src)
    tr = {it["t"]: it["final"] for it in items if it.get("final") and it["final"] != it["t"]}
    n = 0
    for k in list(cat):
        msgid = k.rpartition("\x04")[2]
        if not k or "\x00" in msgid:                       # tiêu đề .mo / mục số nhiều (msgid\0msgid_plural): giữ nguyên
            continue
        if msgid in tr:
            cat[k] = tr[msgid]
            n += 1
        else:
            cat[k] = msgid          # câu chưa dịch hiện tiếng Anh gốc, không lẫn ngôn ngữ của chỗ ghi đè
    files = {src["name"]: mo_write(cat), MARK_FILE: "Ban Viet hoa tao boi Viet Hoa Studio. Xoa file pak nay = ve ban goc.\n".encode()}
    restore(root)
    out = root / f"res{len(stack)}.pak" if len(stack) else root / "res1.pak"
    out.write_bytes(write_pak(files, base["version"], base["stamp"]))
    return {"texts": n, "files": 1, "pak": out.name, "slot": slot}


def restore(root: Path) -> int:
    n = 0
    for p in pak_stack(Path(root))[1:]:
        if _ours(p):
            p.unlink()
            n += 1
    return n
