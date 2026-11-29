# -*- coding: utf-8 -*-
"""Kiểm tra nhanh trước khi commit / merge (GitHub Actions cũng chạy):

    python tools/kiem_tra.py

- cú pháp Python backend (py_compile)
- cú pháp JS frontend + desktop (node --check, nếu máy có node)
- index.html chỉ trỏ tới file có thật trong frontend/
- desktop/package.json hợp lệ, có icon
Chỉ thư viện chuẩn.
"""
import json
import py_compile
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
loi = []


def kiem_python():
    for p in sorted((ROOT / "backend").rglob("*.py")) + sorted((ROOT / "tools").glob("*.py")):
        try:
            py_compile.compile(str(p), doraise=True, cfile=str(p) + ".kt")
        except py_compile.PyCompileError as e:
            loi.append(f"Python: {e.msg}")
        finally:
            Path(str(p) + ".kt").unlink(missing_ok=True)


def kiem_js():
    node = shutil.which("node")
    files = sorted((ROOT / "frontend" / "js").glob("*.js")) + sorted((ROOT / "desktop" / "src").glob("*.js")) + sorted((ROOT / "backend" / "extension").glob("*.js")) \
        + sorted((ROOT / "studio" / "src").glob("*.js")) + sorted((ROOT / "studio" / "web").rglob("*.js"))
    if not node:
        print("(bỏ qua kiểm tra JS: không có node)")
        return
    for f in files:
        r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
        if r.returncode:
            loi.append(f"JS {f.relative_to(ROOT)}: {r.stderr.strip().splitlines()[-1] if r.stderr else 'lỗi'}")


def kiem_html():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    for ref in re.findall(r'(?:src|href)="/static/([^"]+)"', html):
        if not (ROOT / "frontend" / ref).exists():
            loi.append(f"index.html trỏ tới /static/{ref} nhưng không có frontend/{ref}")
    dt = (ROOT / "frontend" / "dt.html").read_text(encoding="utf-8")       # trang Mang theo điện thoại
    for ref in re.findall(r'(?:src|href)="/static/([^"]+)"', dt):
        if not (ROOT / "frontend" / ref).exists():
            loi.append(f"dt.html trỏ tới /static/{ref} nhưng không có frontend/{ref}")
    party = (ROOT / "frontend" / "party.html").read_text(encoding="utf-8")   # trang phòng xem chung: /p/ = frontend/
    for ref in re.findall(r'(?:src|href)="/p/([^"]+)"', party):
        if not (ROOT / "frontend" / ref).exists():
            loi.append(f"party.html trỏ tới /p/{ref} nhưng không có frontend/{ref}")
    for page in ("browser.html", "mini.html", "splash.html"):     # cửa sổ riêng của app desktop
        shell = (ROOT / "desktop" / "src" / page).read_text(encoding="utf-8")
        for ref in re.findall(r'src="([\w.-]+\.js)"', shell):
            if not (ROOT / "desktop" / "src" / ref).exists():
                loi.append(f"desktop/src/{page} trỏ tới {ref} nhưng không có file")
    for page in ("screen.html", "region.html", "splash.html"):                                 # cửa sổ riêng của Việt Hóa Studio
        shell = (ROOT / "studio" / "src" / page).read_text(encoding="utf-8")
        for ref in re.findall(r'src="([\w.-]+\.js)"', shell):
            if not (ROOT / "studio" / "src" / ref).exists():
                loi.append(f"studio/src/{page} trỏ tới {ref} nhưng không có file")
    sw = (ROOT / "studio" / "web" / "index.html").read_text(encoding="utf-8")            # giao diện Việt Hóa Studio
    for ref in re.findall(r'(?:src|href)="/static/([^"]+)"', sw):
        if ref != "css/base.css" and not (ROOT / "studio" / "web" / ref).exists():   # base.css = frontend/css/app.css lúc đóng gói
            loi.append(f"studio/web/index.html trỏ tới /static/{ref} nhưng không có studio/web/{ref}")
    ids = re.findall(r'id="([^"]+)"', html)
    trung = {i for i in ids if ids.count(i) > 1}
    if trung:
        loi.append("index.html có id trùng: " + ", ".join(sorted(trung)))


def kiem_desktop():
    try:
        pkg = json.loads((ROOT / "desktop" / "package.json").read_text(encoding="utf-8"))
        pub = pkg["build"]["publish"][0]
        if pub["repo"] != "circlevault-releases":
            loi.append("package.json: publish.repo phải là circlevault-releases")
    except (OSError, ValueError, KeyError) as e:
        loi.append(f"desktop/package.json: {e}")
    if not (ROOT / "desktop" / "build" / "icon.ico").exists():
        loi.append("Thiếu desktop/build/icon.ico")
    try:                                    # Việt Hóa Studio: chung Release với CircleVault, kênh cập nhật riêng "studio"
        pkg = json.loads((ROOT / "studio" / "package.json").read_text(encoding="utf-8"))
        pub = pkg["build"]["publish"][0]
        if pub["repo"] != "circlevault-releases" or pub.get("channel") != "studio":
            loi.append("studio/package.json: publish phải là circlevault-releases, channel studio")
    except (OSError, ValueError, KeyError) as e:
        loi.append(f"studio/package.json: {e}")
    if not (ROOT / "studio" / "build" / "icon.ico").exists():
        loi.append("Thiếu studio/build/icon.ico")


def kiem_url_la():
    """Đường dẫn API phải tương đối (/api/…); bắt lỗi công cụ soạn mã tự đổi '/api/…' thành địa chỉ ngoài."""
    for f in [*ROOT.joinpath("frontend").rglob("*.js"), *ROOT.joinpath("frontend").rglob("*.html"),
              *ROOT.joinpath("backend", "app").rglob("*.py"), *ROOT.joinpath("desktop", "src").rglob("*.js"),
              *ROOT.joinpath("studio", "src").rglob("*.js"), *ROOT.joinpath("studio", "web").rglob("*.*")]:
        if "vendor" in f.parts:
            continue
        txt = f.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"https?://[\w.-]*alfred\d*\.\w+/", txt):
            loi.append(f"{f.relative_to(ROOT)}: có địa chỉ lạ thay cho đường dẫn /api/… (sửa về đường dẫn tương đối)")


def main():
    kiem_python()
    kiem_js()
    kiem_html()
    kiem_desktop()
    kiem_url_la()
    if loi:
        print("KIỂM TRA LỖI:")
        for x in loi:
            print(" -", x)
        return 1
    print("Kiểm tra: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
