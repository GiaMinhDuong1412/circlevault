"""Việt Hóa Studio – app dịch riêng (tách khỏi CircleVault, cùng mã xử lý trong backend/app).

Chạy:  python -m app.studio [--port 8720] [--no-browser]
App desktop (studio/src/main.js) gọi bằng Python nhúng, đặt CIRCLEVAULT_DATA = %APPDATA%\\Viet Hoa Studio\\du-lieu
(dữ liệu riêng, không dùng chung với CircleVault) và STUDIO_WEB = thư mục giao diện của Studio.
Chỉ có các API dịch: truyện tranh/truyện chữ (translate, novel), Việt hóa game (gametr + unitygame: gói VH có sẵn),
tiến trình, nhật ký. Chỉ nghe 127.0.0.1.
"""
from __future__ import annotations

import argparse
import os
import threading
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

os.environ.setdefault("CV_STUDIO", "1")

from fastapi import FastAPI                         # noqa: E402
from fastapi.responses import FileResponse          # noqa: E402
from fastapi.staticfiles import StaticFiles         # noqa: E402

from . import applog, config, db, gametr, novel, progress, tools, translate, unitygame   # noqa: E402

WEB = Path(os.environ.get("STUDIO_WEB") or config.ROOT.parent / "studio" / "web")
NAME = "Việt Hóa Studio"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.conn()
    yield


app = FastAPI(title=NAME, lifespan=lifespan)
app.add_middleware(applog.Timing)
applog.install()
for r in (applog.router, translate.router, gametr.router, unitygame.router, novel.router, progress.router, tools.router):
    app.include_router(r)


@app.get("/api/status")
def status():
    return {"app": {"name": NAME, "version": config.VERSION, "desktop": config.IS_APP, "data": str(config.DATA),
                    "exports": str(translate._export_dir())}}


@app.get("/static/css/base.css")
def base_css():
    """Thành phần giao diện dùng chung với CircleVault: bản đóng gói chép sẵn vào web/css/base.css, chạy từ mã nguồn thì lấy
    thẳng frontend/css/app.css."""
    f = WEB / "css" / "base.css"
    if not f.is_file():
        f = config.ROOT.parent / "frontend" / "css" / "app.css"
    return FileResponse(f, media_type="text/css", headers={"Cache-Control": "no-cache"})


class NoCacheStatic(StaticFiles):
    """Giao diện luôn hỏi lại máy chủ – cập nhật app xong là thấy giao diện mới ngay (không dùng party.py: nó gắn giao diện CircleVault)."""

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


app.mount("/static", NoCacheStatic(directory=WEB), name="static")


@app.get("/")
def index():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


def main() -> None:
    ap = argparse.ArgumentParser(description=NAME)
    ap.add_argument("--port", type=int, default=8720)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    import uvicorn
    url = f"http://127.0.0.1:{a.port}"
    print(f"\n  {NAME} {config.VERSION} đang chạy tại {url}\n  Nhấn Ctrl+C để tắt.\n", flush=True)
    if not a.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run("app.studio:app", host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
