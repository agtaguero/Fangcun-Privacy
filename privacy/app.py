"""FastAPI subapplication for local, single-user processing."""

import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

ROOT = Path(__file__).resolve().parent
MAX_INPUT = 28 * 1024**2
FORM_CAP = 768 * 1024
SH = {".xlsx", ".csv"}
VIS = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".bmp"}
TYPES = {
    "text": set(),
    "columns": SH,
    "tables": SH,
    "view": VIS,
    "paint": VIS,
    "audit": SH | VIS | {".txt"},
}
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'"
)
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="privacy-assets")
slots = threading.BoundedSemaphore(2)


def busy():
    """Optional integration with a desktop app's exit guard."""
    if not slots.acquire(False):
        return True
    if not slots.acquire(False):
        slots.release()
        return True
    slots.release()
    slots.release()
    return False


def error(message, status=400):
    return JSONResponse({"error": message}, status_code=status)


@app.middleware("http")
async def guard(request: Request, call_next):
    h = request.headers
    host = h.get("host", "")
    if not re.fullmatch(r"(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?", host):
        return error("仅限本机访问。", 403)
    if request.method not in ("GET", "HEAD", "POST"):
        return error("不支持该请求方式。", 405)
    if request.method == "POST":
        if (
            h.get("origin") != f"http://{host}"
            or h.get("x-fangcun") != "1"
            or h.get("sec-fetch-site", "same-origin") != "same-origin"
        ):
            return error("请从本机脱敏工具页面提交。", 403)
        size = h.get("content-length", "")
        if (
            not re.fullmatch("[0-9]{1,9}", size)
            or int(size) > MAX_INPUT + FORM_CAP
            or "transfer-encoding" in h
        ):
            return error("请求超过限制或缺少长度，文件合计最多 28 MiB。", 413)
    response = await call_next(request)
    response.headers.update(
        {
            "Content-Security-Policy": CSP,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        }
    )
    return response


@app.get("/")
def home(request: Request):
    content = (ROOT / "static" / "index.html").read_text(encoding="utf8")
    if request.scope.get("root_path", "").endswith("/privacy") and not getattr(
        app.state, "standalone", False
    ):
        content = content.replace("<!--BACK-->", '<a href="/" class="home">返回方寸</a>')
    return HTMLResponse(content)


def process(root, action, uploads, settings):
    if not isinstance(settings, dict):
        raise ValueError("参数格式无效。")
    if action == "text":
        if uploads:
            raise ValueError("文本工具不需要附件。")
    elif not 1 <= len(uploads) <= (8 if action in ("columns", "tables") else 1):
        raise ValueError("文件数量不正确，表格最多 8 份，其他工具每次 1 份。")
    names, size = [], 0
    for index, item in enumerate(uploads):
        if not isinstance(item, UploadFile):
            raise ValueError("无效的附件。")
        ext = Path(item.filename or "").suffix.lower()
        if ext not in TYPES[action]:
            raise ValueError("此工具不支持所选格式。")
        name = f"input-{index}{ext}"
        names.append(name)
        with (root / name).open("xb") as dest:
            while chunk := item.file.read(1024**2):
                size += len(chunk)
                if size > MAX_INPUT:
                    raise ValueError("文件合计最多 28 MiB。")
                dest.write(chunk)
    job = {"action": action, "files": names, "settings": settings}
    (root / "job.json").write_text(json.dumps(job), encoding="utf8")
    env = {k: os.environ[k] for k in ("LANG", "LC_ALL", "PATH", "TZ") if k in os.environ}
    env.update(
        TMPDIR=str(root),
        HOME=str(root),
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
        OPENBLAS_NUM_THREADS="1",
        OMP_THREAD_LIMIT="1",
    )
    try:
        result = subprocess.run(
            [sys.executable, "-s", "-B", str(ROOT / "worker.py")],
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=100,
        )
    except subprocess.TimeoutExpired as e:
        raise ValueError("处理超时，请分批或缩小文件后再试。") from e
    output = root / "result.json"
    if result.returncode or not output.is_file():
        raise ValueError("文件超出处理资源限制或格式异常，请缩小后再试。")
    data = json.loads(output.read_text(encoding="utf8"))
    if "error" in data:
        raise ValueError(data["error"])
    return data


@app.post("/api/{action}")
async def run(action: str, request: Request):
    if action not in TYPES:
        return error("没有此功能。", 404)
    if not slots.acquire(False):
        return error("已有两项处理正在进行，请稍候再试。", 429)
    tmp = None
    retain = False
    try:
        tmp = tempfile.TemporaryDirectory(prefix="privacy-")
        root = Path(tmp.name)
        async with request.form(max_files=8, max_fields=1, max_part_size=FORM_CAP) as form:
            settings = json.loads(str(form.get("settings", "{}")))
            data = await run_in_threadpool(process, root, action, form.getlist("files"), settings)
        if "output" not in data:
            return JSONResponse(data)
        name = data.pop("output")
        if name not in ("clean.png", "clean.pdf", "clean.xlsx", "view.png"):
            raise ValueError("未能生成安全的输出文件。")
        payload = base64.b64encode(json.dumps(data, ensure_ascii=False).encode()).decode()
        if len(payload) > 7200:
            raise ValueError("复核信息过长，请减小处理范围。")
        response = FileResponse(
            root / name,
            filename=name,
            headers={"X-Privacy-Review": payload},
            background=BackgroundTask(tmp.cleanup),
        )
        retain = True
        return response
    except (json.JSONDecodeError, OverflowError, RecursionError, HTTPException):
        return error("请求内容有误，请检查附件数量和参数。")
    except ValueError as exc:
        return error(str(exc)[:240])
    except Exception:
        return error("处理失败，请检查输入格式和本机资源。")
    finally:
        if tmp and not retain:
            tmp.cleanup()
        slots.release()
