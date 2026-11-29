"""Công cụ Việt hóa (Việt Hóa Studio → mục Công cụ): tải các phần mềm cộng đồng Việt hóa hay dùng từ bản phát hành chính thức
trên GitHub vào DATA/tools/<mã>/ rồi mở bằng một nút. App không sửa các công cụ này; chỉ chạy trên Windows.

Nguồn (theo bài hướng dẫn của diễn đàn Việt hóa + README từng dự án):
- retoc (trumank/retoc): giải / đóng gói IoStore (.utoc/.ucas) của game Unreal 5 – `retoc to-legacy <Paks> legacy_P.pak`,
  `retoc to-zen legacy_P.pak mod.utoc --version UE5_x`.
- UE4LocalizationsTool (amrshaheen61): xuất/nhập chữ trong .uasset/.umap/.locres – `exportall <thư mục> <txt> -NoName [-method2]`.
- FModel (4sval): xem/xuất file trong pak Unreal, tìm .locres / .ufont.
- UnrealLocres (akintos): đọc/ghi .locres dòng lệnh.
- UABEA (nesrak1): mở .assets/.bundle Unity, Export/Import Dump, TextAsset, font.
- AssetStudioMod (aelurum): xem nhanh tài nguyên Unity (font, TextAsset, MonoBehaviour).
- dnSpyEx: sửa chữ nằm trong Assembly-CSharp.dll (game Unity Mono).
BepInEx + XUnity.AutoTranslator do app tự cài vào game khi đưa bản dịch Unity vào game (xunity.py), không nằm ở đây.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import applog, config, translate

TOOLS_DIR = config.DATA / "tools"
STATE = TOOLS_DIR / "tools.json"
UA = {"User-Agent": "viet-hoa-studio", "Accept": "application/vnd.github+json"}

# mã, tên, repo, mẫu tên file tải (bản Windows), mẫu file chạy, engine, việc làm, cách dùng ngắn
TOOLS = [
    {"id": "retoc", "name": "retoc", "repo": "trumank/retoc", "asset": r"retoc_cli-x86_64-pc-windows-msvc\.zip$", "exe": r"^retoc\.exe$",
     "engine": "Unreal 5", "cli": True,
     "what": "Giải gói IoStore (.utoc/.ucas) của game Unreal 5 ra pak thường để đọc chữ, và đóng gói bản dịch lại thành mod IoStore.",
     "how": "Dòng lệnh: retoc to-legacy \"<game>\\Content\\Paks\" legacy_P.pak · retoc to-zen mod_P.pak mod.utoc --version UE5_4"},
    {"id": "ue4loc", "name": "UE4LocalizationsTool", "repo": "amrshaheen61/UE4LocalizationsTool", "asset": r"UE4localizationsTool.*\.zip$",
     "exe": r"(?i)^UE4localizationsTool\.exe$", "engine": "Unreal 4/5",
     "what": "Xuất / nhập chữ trong .uasset (DataTable, StringTable – kiểu Palworld), .umap và .locres ra file txt để dịch.",
     "how": "Mở file đã xuất bằng FModel → Tool → Export All Text (No Names) → dịch → Import. Dòng lệnh: exportall <thư mục> text.txt -NoName"},
    {"id": "fmodel", "name": "FModel", "repo": "4sval/FModel", "asset": r"^FModel\.zip$", "exe": r"(?i)^FModel\.exe$", "engine": "Unreal 4/5",
     "what": "Mở thư mục game Unreal, xem cây file trong pak, xuất .locres / .uasset / .ufont (font) để dịch.",
     "how": "Chọn thư mục game → Localization → file của ngôn ngữ EN → Export Raw Data. Tìm font: Search “ufont”."},
    {"id": "unreallocres", "name": "UnrealLocres", "repo": "akintos/UnrealLocres", "asset": r"^UnrealLocres\.exe$", "exe": r"(?i)^UnrealLocres\.exe$",
     "engine": "Unreal 4/5", "cli": True,
     "what": "Đọc / ghi file .locres bằng dòng lệnh (app đã tự đọc .locres; dùng khi muốn kiểm tra tay).",
     "how": "UnrealLocres export Game.locres -f csv · UnrealLocres import Game.locres Game.csv"},
    {"id": "uabea", "name": "UABEA", "repo": "nesrak1/UABEA", "asset": r"uabea-windows\.zip$", "exe": r"(?i)^uabea.*\.exe$", "engine": "Unity",
     "what": "Mở resources.assets / sharedassets / .bundle của game Unity: lọc TextAsset, MonoBehaviour (Export/Import Dump), font.",
     "how": "File → Open → <Game>_Data/resources.assets → Filter TextAsset → Plugins → Export .txt → dịch → Import .txt → Save."},
    {"id": "assetstudio", "name": "AssetStudioMod", "repo": "aelurum/AssetStudioMod", "asset": r"AssetStudioModGUI_net472_win32_64\.zip$",
     "exe": r"(?i)^AssetStudioModGUI\.exe$", "engine": "Unity",
     "what": "Xem nhanh mọi tài nguyên của game Unity (font, ảnh chữ, TextAsset, MonoBehaviour) để biết chữ nằm ở file nào.",
     "how": "File → Load folder → chọn <Game>_Data → tab Asset List, lọc theo Font / TextAsset / MonoBehaviour."},
    {"id": "dnspy", "name": "dnSpyEx", "repo": "dnSpyEx/dnSpy", "asset": r"^dnSpy-netframework\.zip$", "exe": r"(?i)^dnSpy\.exe$", "engine": "Unity (Mono)",
     "what": "Sửa chữ viết thẳng trong mã game (Managed/Assembly-CSharp.dll) – khi không tìm thấy chữ ở file dữ liệu.",
     "how": "Kéo Assembly-CSharp.dll vào → Search Assemblies tìm chữ → Edit Method → Compile → File → Save Module (sao lưu trước)."},
]
BY_ID = {t["id"]: t for t in TOOLS}
LINKS = [{"name": "LM Studio", "url": "https://lmstudio.ai", "what": "Chạy AI dịch ngay trên máy (miễn phí, không cần mạng). Cài xong: Developer → Start Server, "
          "rồi chọn “Mô hình trên máy” ở Cài đặt."}]

_lock = threading.Lock()
_jobs: dict[str, dict] = {}


router = APIRouter(prefix="/api/translate/tools", dependencies=[Depends(translate._local_only)])


def _state() -> dict:
    try:
        return config.read_json(STATE)
    except (OSError, ValueError):
        return {}


def exe(tid: str) -> Path | None:
    """Đường dẫn file chạy của công cụ đã cài (None nếu chưa cài)."""
    t, st = BY_ID.get(tid), _state().get(tid) or {}
    p = Path(st.get("exe") or "")
    return p if t and st.get("exe") and p.is_file() else None


def _get_json(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def _install(tid: str, job: dict):
    t = BY_ID[tid]
    rel = _get_json(f"https://api.github.com/repos/{t['repo']}/releases/latest")
    asset = next((a for a in rel.get("assets") or [] if re.search(t["asset"], a.get("name", ""))), None)
    if not asset:
        raise RuntimeError(f"Bản phát hành {rel.get('tag_name', '?')} của {t['name']} không có file cho Windows như mong đợi.")
    dest = TOOLS_DIR / tid
    tmp = TOOLS_DIR / f"{tid}.tai"
    tmp.mkdir(parents=True, exist_ok=True)
    f = tmp / asset["name"]
    job.update(text=f"Đang tải {asset['name']}…", total=int(asset.get("size") or 0), done=0)
    req = urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": UA["User-Agent"]})
    with urllib.request.urlopen(req, timeout=120) as r, open(f, "wb") as out:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            out.write(b)
            job["done"] += len(b)
    job["text"] = "Đang giải nén…"
    if f.suffix.lower() == ".zip":
        base = (tmp / "x").resolve()
        with zipfile.ZipFile(f) as z:
            for m in z.infolist():
                target = (base / m.filename).resolve()
                if base not in target.parents and target != base:      # chặn file zip ghi ra ngoài thư mục
                    raise RuntimeError("File tải về có đường dẫn lạ – đã dừng.")
            z.extractall(base)
        src = base
    else:
        src = tmp / "x"
        src.mkdir(exist_ok=True)
        shutil.move(str(f), src / f.name)
    shutil.rmtree(dest, ignore_errors=True)
    shutil.move(str(src), dest)
    shutil.rmtree(tmp, ignore_errors=True)
    found = next((p for p in sorted(dest.rglob("*.exe"), key=lambda p: len(p.parts)) if re.search(t["exe"], p.name)), None)
    if not found:
        raise RuntimeError(f"Đã tải {t['name']} nhưng không thấy file chạy trong gói.")
    with _lock:
        st = _state()
        st[tid] = {"version": rel.get("tag_name"), "exe": str(found), "at": time.time()}
        TOOLS_DIR.mkdir(parents=True, exist_ok=True)
        config.write_file(STATE, json.dumps(st, ensure_ascii=False, indent=1))
    return st[tid]


def _run(tid: str, job: dict):
    try:
        job["result"] = _install(tid, job)
        job["state"] = "done"
    except Exception as e:      # mạng, GitHub giới hạn lượt, file lạ…
        job.update(state="error", error=str(e)[:300])


@router.get("")
def list_tools():
    st = _state()
    out = []
    for t in TOOLS:
        s = st.get(t["id"]) or {}
        out.append({k: t[k] for k in ("id", "name", "repo", "engine", "what", "how")} | {
            "cli": bool(t.get("cli")), "installed": bool(exe(t["id"])), "version": s.get("version"),
            "job": {k: v for k, v in (_jobs.get(t["id"]) or {}).items()}})
    return {"tools": out, "links": LINKS, "windows": os.name == "nt", "dir": str(TOOLS_DIR)}


@router.post("/{tid}/install")
def install(tid: str):
    if tid not in BY_ID:
        raise HTTPException(404, "Không có công cụ này.")
    j = _jobs.get(tid)
    if j and j.get("state") == "running":
        return j
    j = _jobs[tid] = {"state": "running", "text": "Đang hỏi GitHub bản mới nhất…", "done": 0, "total": 0}
    threading.Thread(target=applog.wrap(f"Công cụ: cài {BY_ID[tid]['name']}", _run, tid, j, job=j), daemon=True).start()
    return j


class OpenIn(BaseModel):
    path: str | None = None          # mở công cụ kèm thư mục / file game (công cụ nào nhận đối số)


@router.post("/{tid}/open")
def open_tool(tid: str, body: OpenIn | None = None):
    p = exe(tid)
    if not p:
        raise HTTPException(400, "Công cụ chưa cài.")
    if BY_ID[tid].get("cli"):
        # công cụ dòng lệnh: mở cửa sổ lệnh tại thư mục công cụ để gõ lệnh theo hướng dẫn
        if os.name == "nt":
            subprocess.Popen(["cmd.exe", "/k", "cd", "/d", str(p.parent)], creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        return {"ok": True, "dir": str(p.parent)}
    args = [str(p)]
    if body and body.path and Path(body.path).exists():
        args.append(body.path)
    subprocess.Popen(args, cwd=str(p.parent))
    return {"ok": True}


@router.delete("/{tid}")
def remove(tid: str):
    if tid not in BY_ID:
        raise HTTPException(404, "Không có công cụ này.")
    shutil.rmtree(TOOLS_DIR / tid, ignore_errors=True)
    with _lock:
        st = _state()
        st.pop(tid, None)
        TOOLS_DIR.mkdir(parents=True, exist_ok=True)
        config.write_file(STATE, json.dumps(st, ensure_ascii=False, indent=1))
    return {"ok": True}
