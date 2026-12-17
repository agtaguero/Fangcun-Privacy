"""Opaque, destructive raster redaction. No uploaded object is copied into the new PDF."""

import math
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageOps
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

from .core import Audit, Problem

MAX_PAGES = 24
MAX_PIXELS = 18_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def image(path):
    with Image.open(path, formats=["JPEG", "PNG", "BMP", "WEBP"]) as src:
        if src.width * src.height > MAX_PIXELS or max(src.size) > 12000:
            raise Problem("图片上限为 1800 万像素，最长边不超过 12000 像素。")
        if getattr(src, "n_frames", 1) != 1:
            raise Problem("不支持动画或多帧图片，请先转为单张图片。")
        rgb = ImageOps.exif_transpose(src).convert("RGBA")
        result = Image.new("RGB", rgb.size, "white")
        result.paste(rgb, mask=rgb.getchannel("A"))
        return result


def geometry(doc):
    if not 1 <= len(doc) <= MAX_PAGES:
        raise Problem("每份 PDF 支持 1 至 24 页，请分段处理。")
    layouts = []
    total = 0
    for i in range(len(doc)):
        page = doc[i]
        try:
            w, h = page.get_size()
        finally:
            page.close()
        if not (1 <= w <= 14400 and 1 <= h <= 14400):
            raise Problem("页面尺寸超出范围。")
        scale = min(2.0, 3200 / max(w, h))
        total += math.ceil(w * scale) * math.ceil(h * scale)
        if total > 48_000_000:
            raise Problem("PDF 转为图片后超过 4800 万像素，请先按页拆分。")
        layouts.append((w, h, scale))
    return layouts


def raster(doc, i, layout):
    page = doc[i]
    try:
        bitmap = page.render(
            scale=layout[2],
            draw_annots=True,
            may_draw_forms=False,
            limit_image_cache=True,
            fill_color=(255, 255, 255, 255),
        )
        try:
            return bitmap.to_pil().convert("RGB")
        finally:
            bitmap.close()
    finally:
        page.close()


def pixel_rect(rect, w, h):
    if (
        not isinstance(rect, list)
        or len(rect) != 4
        or any(type(v) not in (int, float) or not 0 <= v <= 1 for v in rect)
    ):
        raise Problem("遮挡框坐标无效。")
    x, y, r, b = rect
    if x >= r or y >= b:
        raise Problem("遮挡框面积过小。")
    return (
        max(0, math.floor(x * w) - 2),
        max(0, math.floor(y * h) - 2),
        min(w, math.ceil(r * w) + 2),
        min(h, math.ceil(b * h) + 2),
    )


def apply(im, rects):
    draw = ImageDraw.Draw(im)
    for rect in rects:
        l, t, r, b = pixel_rect(rect, *im.size)
        draw.rectangle((l, t, r - 1, b - 1), fill="black")


def check_pixels(im, rects):
    for rect in rects:
        area = im.crop(pixel_rect(rect, *im.size))
        if area.getbbox() is not None:
            raise Problem("有遮挡区域未完全覆盖，已停止导出。")


def page_image(writer, pixels, layout):
    width, height, _ = layout
    page = writer.add_blank_page(width=width, height=height)
    image_stream = DecodedStreamObject()
    image_stream.set_data(pixels.tobytes())
    image_stream.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(pixels.width),
            NameObject("/Height"): NumberObject(pixels.height),
            NameObject("/BitsPerComponent"): NumberObject(8),
            NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
        }
    )
    image_ref = writer._add_object(image_stream.flate_encode(level=4))
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/Im"): image_ref})}
    )
    content = DecodedStreamObject()
    content.set_data(f"q\n{width:.6f} 0 0 {height:.6f} 0 0 cm\n/Im Do\nQ\n".encode())
    page[NameObject("/Contents")] = writer._add_object(content)


def inspect_pdf(path, terms, boxes=None):
    a = Audit()
    reader = PdfReader(path)
    root = reader.trailer["/Root"]
    if reader.metadata or "/Metadata" in root:
        a.warnings.append("含 PDF 文档属性或 XMP 数据")
    if any(
        k in root
        for k in ("/AcroForm", "/Names", "/OpenAction", "/AA", "/Outlines", "/AF", "/OCProperties")
    ):
        a.warnings.append("含表单、目录、附加对象或交互结构")
    with pdfium.PdfDocument(path) as doc:
        geometry(doc)
        pages_with_text, annots, chars = 0, 0, 0
        for i in range(len(doc)):
            page = doc[i]
            try:
                tp = page.get_textpage()
                try:
                    n = tp.count_chars()
                    chars += n
                    if chars > 2_000_000:
                        raise Problem("PDF 文字量超出范围，请先拆分。")
                    if n:
                        pages_with_text += 1
                        a.inspect(tp.get_text_bounded(), terms, f"第 {i + 1} 页")
                finally:
                    tp.close()
            finally:
                page.close()
            obj = reader.pages[i]
            if "/Annots" in obj or "/Metadata" in obj or "/AA" in obj:
                annots += 1
            if boxes is not None:
                res = obj["/Resources"]
                xobj = res["/XObject"]
                if "/Font" in res or len(xobj) != 1 or xobj["/Im"]["/Subtype"] != "/Image":
                    raise Problem("PDF 页面结构复核未通过。")
                img = xobj["/Im"]
                pixels = Image.frombytes("RGB", (img["/Width"], img["/Height"]), img.get_data())
                check_pixels(pixels, boxes[i])
        if annots:
            a.warnings.append(f"{annots} 页带有批注、页面元数据或交互内容")
        if pages_with_text:
            a.warnings.append(f"{pages_with_text} 页含可提取文字层")
        a.checks.append(f"PDF 共 {len(doc)} 页，可提取文字 {chars} 个字符")
    if boxes is not None:
        if a.warnings or chars:
            raise Problem("输出复核发现附加对象或文字层，已停止导出。")
        a.checks.append("已逐页重建为单张图像，无原文层、批注和文档属性")
    return a


def inspect_image(path, boxes=None):
    a = Audit()
    with Image.open(path, formats=["JPEG", "PNG", "BMP", "WEBP"]) as im:
        if im.width * im.height > MAX_PIXELS or max(im.size) > 12000:
            raise Problem("图片超过尺寸上限。")
        im.load()
        tags = set(im.info) - {
            "jfif",
            "jfif_version",
            "jfif_unit",
            "jfif_density",
            "dpi",
            "interlace",
            "progressive",
            "progression",
            "aspect",
            "gamma",
            "srgb",
            "chromaticity",
        }
        if tags or im.getexif():
            a.warnings.append("含图片元数据或附加字段")
        if "A" in im.getbands() or "transparency" in im.info:
            a.warnings.append("含透明通道，可能有不可见像素")
        if getattr(im, "n_frames", 1) > 1:
            a.warnings.append("含多个画面")
        a.checks.append(f"{im.format} · {im.width} × {im.height} 像素")
        if boxes is not None:
            if a.warnings or im.mode != "RGB" or im.info:
                raise Problem("图片输出仍含附加数据，已停止导出。")
            check_pixels(im, boxes[0])
            a.checks.append("已移除源图片属性和透明通道")
    return a


def visual(path, action, cfg, terms):
    pdf = path.suffix == ".pdf"
    if action == "audit":
        a = inspect_pdf(path, terms) if pdf else inspect_image(path)
        a.warnings.append("未对像素内容做 OCR，须人工复核画面")
        return a.result()
    doc = pdfium.PdfDocument(path) if pdf else None
    try:
        layout = geometry(doc) if pdf else [None]
        count = len(layout)
        if action == "view":
            i = cfg.get("page", 0)
            if type(i) is not int or not 0 <= i < count:
                raise Problem("页码超出范围。")
            im = raster(doc, i, layout[i]) if pdf else image(path)
            im.save("view.png", compress_level=2)
            return {"output": "view.png", "pages": count, "width": im.width, "height": im.height}
        boxes = cfg.get("boxes")
        if (
            not isinstance(boxes, list)
            or len(boxes) != count
            or any(not isinstance(r, list) for r in boxes)
            or sum(map(len, boxes)) > 250
        ):
            raise Problem("遮挡范围无效，每批最多设置 250 个遮挡框。")
        total = sum(map(len, boxes))
        if not total and cfg.get("cleanup") is not True:
            raise Problem("请先框选遮挡区域，或确认只清理附加信息。")
        if pdf:
            out = Path("clean.pdf")
            writer = PdfWriter()
            writer.metadata = None
            for i, info in enumerate(layout):
                im = raster(doc, i, info)
                apply(im, boxes[i])
                page_image(writer, im, info)
            writer.write(out)
            writer.close()
        else:
            out = Path("clean.png")
            im = image(path)
            apply(im, boxes[0])
            im.save(out, compress_level=5)
    finally:
        if doc is not None:
            doc.close()
    a = inspect_pdf(out, terms, boxes) if pdf else inspect_image(out, boxes)
    a.checks.append(f"已核验 {total} 个矩形的输出像素为纯黑")
    a.warnings.append("框外信息仍可见，请逐页检查输出图像")
    return {"output": out.name, **a.result()}
