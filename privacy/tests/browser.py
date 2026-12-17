"""Test the standalone application, or pass an already running AppImage URL ending in /privacy/."""

import io
import os
import shutil
import sys
import socket
import threading
import time
from pathlib import Path

import uvicorn
from PIL import Image
from openpyxl import load_workbook
from playwright.sync_api import sync_playwright
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))


def verify(url):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=shutil.which("chromium"))
        pg = browser.new_page(viewport={"width": 1360, "height": 1000}, accept_downloads=True)
        pg.set_default_timeout(12000)
        err = []
        pg.on("pageerror", lambda e: err.append(str(e)))
        pg.on("console", lambda m: err.append(m.text) if m.type == "error" else None)
        resp = pg.goto(url)
        print("entry", url, resp.status, flush=True)
        assert resp.ok and "frame-ancestors 'none'" in resp.headers["content-security-policy"]
        origin = url.split("/privacy/")[0]
        for hdr in (
            {},
            {"Origin": "http://cross-origin.invalid", "X-Fangcun": "1"},
            {"Origin": origin, "X-Fangcun": "1", "Sec-Fetch-Site": "cross-site"},
        ):
            blocked = pg.request.post(url + "api/text", data="{}", headers=hdr)
            assert blocked.status == 403, blocked.status
        if len(sys.argv) > 1:
            assert pg.locator(".home").get_attribute("href") == "/"
        else:
            assert pg.locator(".home").count() == 0

        def complete(selector):
            pg.wait_for_selector("#error:not([hidden])," + selector)
            assert not pg.is_visible("#error"), pg.inner_text("#error")

        def shot(name):
            if os.getenv("SHOTS") == "1":
                pg.screenshot(path=ROOT / "docs" / (name + ".png"), full_page=True)

        def sample(panel):
            pg.check(panel + " input[type=checkbox]")
            with pg.expect_download() as dl:
                pg.click(panel + " button.primary")
            return dl.value.path().read_bytes()

        pg.click("#textExample")
        complete("#textSave:enabled")
        assert "138-" not in pg.input_value("#cleanText") and "小满" not in pg.input_value(
            "#cleanText"
        )
        shot("text")
        pg.set_viewport_size({"width": 375, "height": 812})
        assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth")
        shot("mobile")
        pg.set_viewport_size({"width": 1360, "height": 1000})
        pg.click("[data-tab=tables]")
        pg.click("#tableExample")
        complete("#col-1-0")
        pg.click("#generate")
        complete("#sheetReport input")
        shot("tables")
        result = sample("#sheetReport")
        wb = load_workbook(io.BytesIO(result))
        assert wb["表01"]["A2"].value == wb["表02"]["A2"].value != "A001"
        assert "小满" not in str(list(wb["表01"].values))
        wb.close()
        pg.click("[data-tab=visual]")
        pg.click("#imageExample")
        complete("#canvas")

        def drag():
            box = pg.locator("#canvas").bounding_box()
            pg.mouse.move(box["x"] + box["width"] * 0.18, box["y"] + box["height"] * 0.44)
            pg.mouse.down()
            pg.mouse.move(box["x"] + box["width"] * 0.67, box["y"] + box["height"] * 0.89, steps=8)
            pg.mouse.up()

        drag()
        assert "1 个框" in pg.inner_text("#visualInfo")
        shot("paint")
        pg.click("#paint")
        complete("#paintReport input")
        output = sample("#paintReport")
        with Image.open(io.BytesIO(output)) as im:
            assert im.getpixel((300, 340)) == (0, 0, 0)
        w = PdfWriter()
        for _ in range(2):
            w.add_blank_page(width=210, height=145)
        buf = io.BytesIO()
        w.write(buf)
        pg.set_input_files(
            "#imageFile",
            {"name": "two.pdf", "mimeType": "application/pdf", "buffer": buf.getvalue()},
        )
        complete("#paint:visible")
        pg.click("#next")
        pg.locator("#pager").filter(has_text="2 / 2").wait_for()
        drag()
        pg.click("#paint")
        complete("#paintReport input")
        pg.click("#next")
        pg.locator("#pager").filter(has_text="2 / 2").wait_for()
        pdf = sample("#paintReport")
        reader = PdfReader(io.BytesIO(pdf))
        assert len(reader.pages) == 2 and reader.metadata is None
        pg.click("[data-tab=audit]")
        pg.set_input_files(
            "#checkFile",
            {"name": "audit.txt", "mimeType": "text/plain", "buffer": b"test@example.com"},
        )
        pg.click("#scan")
        complete("#auditReport h3")
        assert "邮箱" in pg.inner_text("#auditReport")
        assert not err, err
        print("PASS text, mobile, batch XLSX, PNG, two-page PDF, audit")
        browser.close()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        verify(sys.argv[1])
    else:
        from privacy.__main__ import shell

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen(32)
            server = uvicorn.Server(
                uvicorn.Config(shell, access_log=False, proxy_headers=False, ws="none")
            )
            thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(0.05)
                verify(f"http://127.0.0.1:{sock.getsockname()[1]}/privacy/")
            finally:
                server.should_exit = True
                thread.join(timeout=6)
