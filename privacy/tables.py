"""Only visible scalar values are transferred to newly created files."""

import csv
import io
import re
from dataclasses import dataclass
from zipfile import ZipFile, ZIP_DEFLATED
from xml.etree import ElementTree as ET

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .core import Audit, Problem, Tokens, cover, decode_csv, matches, replace

MODES = {"auto", "keep", "drop", "hide", "alias", "name", "phone", "identity", "email"}
BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


@dataclass
class Tab:
    source: int
    title: str
    headers: list
    rows: list
    nums: list
    positions: list


class Batch:
    def __init__(self):
        self.tabs = []
        self.cells = self.rows = self.chars = self.columns = 0
        self.formulas = self.hidden = self.links = self.comments = self.properties = 0

    def add(self, src, title, lines):
        headers, rows, nums, positions = [], [], [], []
        for num, row, cols in lines:
            if len(row) > 160 or num > 80000:
                raise Problem("单表上限为 160 列、8 万行，请先拆分。")
            if not any(v is not None and str(v).strip() for v in row):
                continue
            if not headers:
                headers = ["" if v is None else str(v).strip() for v in row]
                while headers and not headers[-1]:
                    headers.pop()
                positions = cols[: len(headers)]
                if not all(headers) or any(len(v) > 250 for v in headers):
                    raise Problem("表头中间有空白或列名超过 250 字，请整理为单行表头。")
                self.columns += len(headers)
            else:
                if any(v is not None and str(v).strip() for v in row[len(headers) :]):
                    raise Problem("有数据超出表头列数，请检查 CSV 分隔符及表头。")
                row = tuple(row[: len(headers)]) + (None,) * max(0, len(headers) - len(row))
                rows.append(row)
                nums.append(num)
            for v in row:
                if isinstance(v, str):
                    if len(v) > 32767 or BAD_XML.search(v):
                        raise Problem("表格包含过长单元格或不支持的控制字符。")
                    self.chars += len(v)
            self.cells += len(headers)
            self.rows += 1
            if (
                self.cells > 400000
                or self.chars > 8_000_000
                or self.rows > 65000
                or self.columns > 600
            ):
                raise Problem("每批上限为 40 万格、65000 行、600 列及 800 万字符，请分批处理。")
        if headers:
            self.tabs.append(Tab(src, title, headers, rows, nums, positions))
        if len(self.tabs) > 16:
            raise Problem("每批最多处理 16 张非空工作表。")

    def csv(self, path, i):
        text = decode_csv(path)
        sample = text[:65536].lstrip("\r\n")
        sep = max(
            ",\t;",
            key=lambda c: len(next(csv.reader(io.StringIO(sample, newline=""), delimiter=c), [])),
        )
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=sep, strict=True)
        try:
            self.add(
                i, "CSV", ((n, row, range(1, len(row) + 1)) for n, row in enumerate(reader, 1))
            )
        except csv.Error as e:
            raise Problem("CSV 引号、分隔符或单元格长度有误。") from e

    def excel(self, path, i):
        with ZipFile(path) as z:
            if len(z.filelist) > 2500 or sum(x.file_size for x in z.filelist) > 64 * 1024**2:
                raise Problem("工作簿解压后过大，请按工作表分批保存。")
            self.properties += int(any(n.startswith("docProps/") for n in z.namelist()))
        book = load_workbook(path, data_only=False, keep_links=False)
        try:
            for ws in book.worksheets:
                if ws.sheet_state != "visible":
                    self.hidden += 1
                    continue
                if ws.max_column > 160 or ws.max_row > 80000 or ws.max_column * ws.max_row > 450000:
                    raise Problem("工作表过大，请删除空白区域或拆分后再进行处理。")
                excluded = set()
                for dim in ws.column_dimensions.values():
                    if dim.hidden:
                        excluded.update(range(dim.min, dim.max + 1))
                self.hidden += len(excluded)
                self.add(i, ws.title, self.excel_rows(ws, excluded))
        finally:
            book.close()

    def excel_rows(self, ws, excluded):
        cols = [n for n in range(1, ws.max_column + 1) if n not in excluded]
        for n, cells in enumerate(ws.iter_rows(), 1):
            if n in ws.row_dimensions and ws.row_dimensions[n].hidden:
                self.hidden += 1
                continue
            row = []
            for i in cols:
                cell = cells[i - 1]
                self.comments += int(bool(cell.comment))
                self.links += int(bool(cell.hyperlink))
                if cell.data_type == "f":
                    self.formulas += 1
                    row.append(None)
                    continue
                v = cell.value
                if type(v) is int and v >= 0 and re.fullmatch("0{2,30}", cell.number_format or ""):
                    v = str(v).zfill(len(cell.number_format))
                row.append(v)
            yield n, row, cols

    def read(self, files):
        for i, path in enumerate(files):
            before = len(self.tabs)
            if path.suffix == ".csv":
                self.csv(path, i)
            else:
                self.excel(path, i)
            if len(self.tabs) == before:
                raise Problem(f"第 {i + 1} 份文件未找到可读取的非空表格。")
        return self

    def warnings(self):
        return [
            f"{name} {n} 项"
            for name, n in [
                ("隐藏表、行或列", self.hidden),
                ("公式", self.formulas),
                ("批注", self.comments),
                ("超链接", self.links),
                ("含文档属性的工作簿", self.properties),
            ]
            if n
        ]


def guess(label):
    for pattern, action in [
        (r"手机号?|电话|联系方式|联系电话|phone|mobile|tel\b", "phone"),
        (r"邮箱|邮件|e-?mail", "email"),
        (r"身份证|证件号|护照|银行卡|卡号|id.card", "identity"),
        (r"姓名|联系人|收件人|收货人|真实姓名|^客户$|^name$", "name"),
        (r"详细地址|地址|住址|密码|口令|address|password|token", "hide"),
        (r"客户号|编号|学号|工号|订单号|流水号|用户号|用户id|客户id|^id$", "alias"),
    ]:
        if re.search(pattern, label, re.I):
            return action
    return "auto"


def describe(batch, terms):
    tabs = []
    for i, t in enumerate(batch.tabs, 1):
        cols = []
        for k, label in enumerate(t.headers):
            hits = sum(
                1
                for row in t.rows
                if row[k] is not None and next(matches(str(row[k]), terms), None)
            )
            cols.append({"name": label, "guess": guess(label), "hits": hits})
        tabs.append(
            {
                "file": t.source,
                "sheet": t.title,
                "output": f"表{i:02d}",
                "rows": len(t.rows),
                "cols": cols,
            }
        )
    return {"tabs": tabs, "warnings": batch.warnings()}


def convert(v, mode, tokens, terms):
    if v is None or not str(v).strip():
        return None
    if mode == "keep":
        return v
    if mode == "hide":
        return "【已遮蔽】"
    s = str(v).strip()
    if mode == "alias":
        return tokens.token(s)
    if mode == "auto":
        value = replace(str(v), "label", terms, tokens)
        return v if value == str(v) else value
    return cover(s, mode)


def literal(ws, v, is_header=False):
    c = WriteOnlyCell(ws, value=v)
    if isinstance(v, str):
        c.data_type = "s"
    if is_header:
        c.font = Font(color="FFFFFF", bold=True)
        c.fill = PatternFill("solid", fgColor="5040BE")
    return c


def remove_props(source, target):
    # Only process archives just created here. No source OOXML part is forwarded.
    with ZipFile(source) as src, ZipFile(target, "w", ZIP_DEFLATED) as dst:
        for name in src.namelist():
            if name.startswith("docProps/"):
                continue
            data = src.read(name)
            if name in ("_rels/.rels", "[Content_Types].xml"):
                root = ET.fromstring(data)
                for node in list(root):
                    dest = node.get("Target") or node.get("PartName") or ""
                    if dest.lstrip("/").startswith("docProps/"):
                        root.remove(node)
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            dst.writestr(name, data)


def export(batch, rules, terms, neutral):
    if not isinstance(rules, list) or len(batch.tabs) != len(rules):
        raise Problem("请先读取表头，确认每张表的处理规则。")
    tokens = Tokens()
    book = Workbook(write_only=True)
    raw_values = set()
    changed = dropped = kept = 0
    size = 0
    for i, (t, modes) in enumerate(zip(batch.tabs, rules), 1):
        if (
            not isinstance(modes, list)
            or len(modes) != len(t.headers)
            or any(not isinstance(m, str) or m not in MODES for m in modes)
        ):
            raise Problem("列规则无效，请重新读取文件。")
        cols = [k for k, mode in enumerate(modes) if mode != "drop"]
        if not cols:
            raise Problem("每张工作表至少保留一列。")
        dropped += len(modes) - len(cols)
        kept += sum(mode == "keep" for mode in modes)
        ws = book.create_sheet(f"表{i:02d}")
        ws.freeze_panes = "A2"
        headers = []
        for n, k in enumerate(cols, 1):
            h = f"列{n}" if neutral else replace(t.headers[k], "label", terms, tokens)
            headers.append(h)
            ws.column_dimensions[get_column_letter(n)].width = 25
        ws.append([literal(ws, h, True) for h in headers])
        for row in t.rows:
            for k, v in enumerate(row):
                if modes[k] not in ("keep", "auto") and v is not None and len(str(v).strip()) > 1:
                    raw_values.add(str(v).strip())
            clean = []
            for k in cols:
                new = convert(row[k], modes[k], tokens, terms)
                if new != row[k]:
                    changed += 1
                if isinstance(new, str):
                    size += len(new)
                    if len(new) > 32767 or size > 14_000_000:
                        raise Problem("替换后的数据过长，请减少关键词或分批处理。")
                clean.append(literal(ws, new))
            ws.append(clean)
        ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(t.rows) + 1}"
    book.save("work.xlsx")
    remove_props("work.xlsx", "clean.xlsx")
    from pathlib import Path

    actual = Batch().read([Path("clean.xlsx")])
    audit = review(actual, terms, raw_values)
    audit.checks.extend(
        [f"已替换 {changed} 格，移除 {dropped} 列", "新建纯数据工作簿，移除原始文件属性和对象"]
    )
    if kept:
        audit.warnings.append(f"{kept} 列设置为原样保留")
    if any(
        "name" in modes or "identity" in modes or "phone" in modes or "email" in modes
        for modes in rules
    ):
        audit.warnings.append("局部打码仍保留部分特征")
    first = actual.tabs[0]
    sample = [
        [("" if v is None else str(v))[:20] for v in row[:5]]
        for row in [first.headers, *first.rows[:2]]
    ]
    return {"output": "clean.xlsx", "sample": sample, **audit.result()}


def review(batch, terms, raw_values=None):
    a = Audit()
    a.checks.append(f"复核 {len(batch.tabs)} 张表、{batch.cells} 个可见单元格")
    a.warnings.extend(batch.warnings())
    for i, t in enumerate(batch.tabs, 1):
        a.inspect(t.title, terms, f"表{i:02d} 名称")
        for n, row in [(1, t.headers), *zip(t.nums, t.rows)]:
            for k, v in enumerate(row):
                if v is None:
                    continue
                where = f"表{i:02d} · {get_column_letter(t.positions[k])}{n}"
                text = str(v)
                a.inspect(text, terms, where)
                if raw_values and text.strip() in raw_values:
                    a.counts["原值复现"] += 1
                    if len(a.places) < 10:
                        a.places.append(where + " · 原值复现")
    return a


def tables(files, action, cfg, terms):
    batch = Batch().read(files)
    if action == "columns":
        return describe(batch, terms)
    if action == "audit":
        return review(batch, terms).result()
    return export(batch, cfg.get("rules"), terms, cfg.get("neutral") is True)
