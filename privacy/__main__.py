"""Run on loopback with python -m privacy."""

import argparse
import uvicorn
from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from .app import app

shell = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.state.standalone = True
shell.mount("/privacy", app)


@shell.get("/")
def root():
    return RedirectResponse("/privacy/")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="本机脱敏工具箱")
    parser.add_argument("--port", type=int, default=3781)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("端口须在 1 到 65535 之间")
    print(f"请在本机浏览器打开 http://127.0.0.1:{args.port}/privacy/", flush=True)
    uvicorn.run(
        shell, host="127.0.0.1", port=args.port, proxy_headers=False, access_log=False, ws="none"
    )
