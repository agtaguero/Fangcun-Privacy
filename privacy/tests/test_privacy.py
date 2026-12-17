import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from starlette.datastructures import UploadFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from privacy.app import process
from privacy.core import Problem, redact_text, terms_from


class PrivacyTest(unittest.TestCase):
    def api(self, action, files=(), **settings):
        uploads = [UploadFile(io.BytesIO(raw), filename=name) for name, raw in files]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = process(root, action, uploads, settings)
            if "output" in result:
                self.last = (root / result["output"]).read_bytes()
                self.assertNotIn("input-", json.dumps(result))
            return result

    def test_text(self):
        result = redact_text(
            {
                "text": "姓王。王小明 +86 138-0000-0000 11000019900101999X abc@example.com 010-12345678 6222000000000000"
            },
            ["王小明"],
        )
        self.assertEqual(
            set(result["found"]), {"自定义词", "手机号", "邮箱", "身份证号", "座机", "长号码"}
        )
        self.assertNotIn("王小明", result["text"])
        self.assertEqual(result["total"], 0)

    def test_text_alias_and_limits(self):
        value = {"mode": "alias", "text": "１３８００００００００ / +8613800000000"}
        token = redact_text(value, [])["text"].split(" / ")
        self.assertEqual(token[0], token[1])
        self.assertNotIn(token[0], redact_text(value, [])["text"])
        with self.assertRaises(Problem):
            terms_from({"terms": "a" * 81})
        with self.assertRaises(Problem):
            redact_text({"text": "x" * 100001}, [])

    def test_excel_and_csv(self):
        w = Workbook()
        ws = w.active
        ws.title = "私有表名"
        ws.append(["账号", "姓名", "手机", "敏感列", "计算值", "备注"])
        ws.append(["A234", "示例甲", "13800000000", "隐藏信息", "=1+3", "abc@example.org"])
        ws.append(["A345", "示例乙", "13900000000", "内容", "=2+3", "备注"])
        ws.column_dimensions["D"].hidden = True
        ws.row_dimensions[3].hidden = True
        ws["A2"].comment = Comment("私有批注", "作者")
        ws["A2"].hyperlink = "https://example.invalid"
        w.create_sheet("不可见").sheet_state = "hidden"
        w.properties.creator = "示例作者"
        stream = io.BytesIO()
        w.save(stream)
        files = [
            ("../../private.xlsx", stream.getvalue()),
            ("作者.csv", "账号,备注\nA234,=1+2\n".encode("gb18030")),
        ]
        view = self.api("columns", files)
        self.assertEqual(len(view["tabs"]), 2)
        self.assertEqual(view["tabs"][0]["rows"], 1)
        self.assertEqual(len(view["tabs"][0]["cols"]), 5)
        report = self.api(
            "tables", files, rules=[["alias", "drop", "phone", "auto", "auto"], ["alias", "auto"]]
        )
        self.assertEqual(report["total"], 0)
        with ZipFile(io.BytesIO(self.last)) as z:
            self.assertFalse(any(n.startswith("docProps/") for n in z.namelist()))
            all_content = b"".join(z.read(p) for p in z.namelist())
            for token in (b"A234", b"13800000000", b"example.org", b"example.invalid", b"<f>"):
                self.assertNotIn(token, all_content)
        new = load_workbook(io.BytesIO(self.last))
        self.assertEqual(new.sheetnames, ["表01", "表02"])
        self.assertEqual(new["表01"]["A2"].value, new["表02"]["A2"].value)
        self.assertTrue(new["表01"]["A2"].value.startswith("代号_"))
        self.assertEqual(new["表02"]["B2"].data_type, "s")
        self.assertEqual(new["表01"]["B2"].value, "138****0000")
        self.assertIsNone(new["表01"]["C2"].value)
        new.close()

    def test_remaining(self):
        files = [("x.csv", "关联,复制列,备注\n样例字符,样例字符,13800000000\n".encode())]
        r = self.api("tables", files, neutral=True, rules=[["alias", "keep", "keep"]])
        self.assertEqual(r["counts"], {"原值复现": 1, "手机号": 1})
        self.assertEqual(r["sample"][0], ["列1", "列2", "列3"])
        reviewed = self.api("audit", [("result.xlsx", self.last)], terms="样例字符")
        self.assertEqual(reviewed["total"], 2)
        self.assertNotIn("样例字符", json.dumps(reviewed, ensure_ascii=False))

    def test_png_destructive(self):
        im = Image.new("RGBA", (200, 100), (255, 0, 0, 255))
        im.putpixel((1, 1), (4, 8, 12, 0))
        metadata = PngInfo()
        metadata.add_text("author", "secret-author")
        buf = io.BytesIO()
        im.save(buf, format="PNG", pnginfo=metadata)
        files = [("in.png", buf.getvalue())]
        self.assertTrue(self.api("audit", files)["warnings"])
        self.api("paint", files, boxes=[[[0.2, 0.1, 0.8, 0.6]]])
        with Image.open(io.BytesIO(self.last)) as clean:
            self.assertEqual(clean.mode, "RGB")
            self.assertEqual(clean.getpixel((1, 1)), (255, 255, 255))
            self.assertEqual(clean.getpixel((100, 40)), (0, 0, 0))
            self.assertEqual(clean.getpixel((180, 90)), (255, 0, 0))
            self.assertFalse(clean.info)
        self.assertNotIn(b"secret-author", self.last)

    def test_pdf_rebuilt(self):
        w = PdfWriter()
        first = w.add_blank_page(width=120, height=80)
        contents = DecodedStreamObject()
        contents.set_data(b"1 0 0 rg 0 0 120 80 re f\n% SECRET-CONTENT\n")
        first[NameObject("/Contents")] = w._add_object(contents)
        w.add_blank_page(width=240, height=110)
        w.add_metadata({"/Author": "secret-author"})
        w.add_attachment("private.txt", b"secret-attachment")
        buf = io.BytesIO()
        w.write(buf)
        files = [("private.pdf", buf.getvalue())]
        self.assertEqual(self.api("view", files, page=1)["pages"], 2)
        self.assertTrue(self.api("audit", files)["warnings"])
        result = self.api("paint", files, boxes=[[[0.1, 0.1, 0.5, 0.5]], []])
        reader = PdfReader(io.BytesIO(self.last))
        self.assertEqual(len(reader.pages), 2)
        self.assertIsNone(reader.metadata)
        self.assertFalse(reader.attachments)
        self.assertNotIn(b"SECRET-CONTENT", self.last)
        self.assertEqual(result["total"], 0)
        pixels = reader.pages[0].images[0].image
        self.assertEqual(pixels.getpixel((35, 35)), (0, 0, 0))
        self.assertEqual(pixels.getpixel((190, 110)), (255, 0, 0))
        self.assertEqual(reader.pages[0].extract_text(), "")
        self.assertNotIn("/Annots", reader.pages[0])

    def test_rejects(self):
        with self.assertRaises(ValueError):
            self.api("tables", [("x.csv", b"ID\nx")], rules=[["drop"]])
        with self.assertRaises(ValueError):
            self.api("audit", [("x.html", b"<script>x</script>")])
        with self.assertRaises(ValueError):
            self.api("text", text=" ")
        image = Image.new("RGB", (40, 40))
        b = io.BytesIO()
        image.save(b, "PNG")
        for boxes in ([], [[]], [[[-0.01, 0, 1, 1]]], [[[0.3, 0.1, 0.2, 0.8]]]):
            with self.assertRaises(ValueError):
                self.api("paint", [("x.png", b.getvalue())], boxes=boxes)

    def test_real_text_removed(self):
        from pypdf.generic import DictionaryObject

        writer = PdfWriter()
        page = writer.add_blank_page(width=240, height=140)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        resources = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
        )
        page[NameObject("/Resources")] = resources
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 16 Tf 20 70 Td (13800000000) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(stream)
        raw = io.BytesIO()
        writer.write(raw)
        files = [("text.pdf", raw.getvalue())]
        self.assertEqual(self.api("audit", files)["counts"]["手机号"], 1)
        self.api("paint", files, boxes=[[[0, 0, 1, 1]]])
        result = PdfReader(io.BytesIO(self.last))
        self.assertEqual(result.pages[0].extract_text(), "")
        self.assertIsNone(result.pages[0].images[0].image.getbbox())

    def test_request_guards(self):
        from starlette.requests import Request
        from privacy.app import guard

        headers = {
            "host": "127.0.0.1:3000",
            "origin": "http://127.0.0.1:3000",
            "x-fangcun": "1",
            "content-length": "10",
        }
        for diff, status in [
            ({"origin": "http://bad.invalid"}, 403),
            ({"host": "127.0.0.1.evil.invalid"}, 403),
            ({"x-fangcun": "0"}, 403),
            ({"content-length": "32000000"}, 413),
            ({"content-length": "NaN"}, 413),
            ({"transfer-encoding": "chunked"}, 413),
        ]:
            values = {**headers, **diff}
            req = Request(
                {
                    "type": "http",
                    "method": "POST",
                    "headers": [(k.encode(), v.encode()) for k, v in values.items()],
                }
            )
            # An invalid request must return immediately, before calling downstream code.
            with self.assertRaises(StopIteration) as done:
                guard(req, None).send(None)
            self.assertEqual(done.exception.value.status_code, status)
