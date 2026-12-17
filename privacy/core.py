"""Bounded pattern matching and per-request, unlinkable-by-default tokenization."""

import hashlib
import hmac
import re
import secrets
from collections import Counter
from unicodedata import normalize


class Problem(ValueError):
    pass


KINDS = {
    "mobile": "手机号",
    "identity": "身份证号",
    "email": "邮箱",
    "phone": "座机",
    "card": "长号码",
    "custom": "自定义词",
}
TRANS = str.maketrans("０１２３４５６７８９Ｘｘ＠．－＋　", "0123456789Xx@.-+ ")
PATTERN = re.compile(
    r"(?P<email>[a-zA-Z0-9._%+-]{1,64}@[a-zA-Z0-9-]{1,63}(?:\.[a-zA-Z0-9-]{1,63}){1,8})"
    r"|(?P<identity>(?<!\d)\d{6}[ -]?(?:18|19|20)\d{6}[ -]?\d{3}[\dXx](?!\d)"
    r"|(?<!\d)\d{6}\d{6}\d{3}(?!\d))"
    r"|(?P<mobile>(?<!\d)(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d))"
    r"|(?P<phone>(?<!\d)(?:\+?86[ -]?)?(?:0\d{2,3}|\(0\d{2,3}\))[ -]?\d{7,8}(?!\d))"
    r"|(?P<card>(?<!\d)(?:\d[ -]?){15}\d(?:[ -]?\d){0,3}(?!\d))"
)


def terms_from(cfg):
    value = cfg.get("terms", "")
    if not isinstance(value, str) or len(value) > 3000:
        raise Problem("自定义词过长，最多 30 项。")
    words = {s.strip() for s in value.splitlines() if s.strip()}
    if len(words) > 30 or any(len(s) > 80 for s in words):
        raise Problem("自定义词每行一项，最多 30 项，每项最多 80 个字符。")
    return sorted(words, key=len, reverse=True)


def matches(text, terms):
    source = text.translate(TRANS)
    spans = [(m.start(), m.end(), m.lastgroup) for m in PATTERN.finditer(source)]
    for word in terms:
        at = text.find(word)
        while at >= 0:
            spans.append((at, at + len(word), "custom"))
            if len(spans) > 200000:
                raise Problem("单个文本命中次数过多，请分段处理。")
            at = text.find(word, at + len(word))
    if not spans:
        return
    spans.sort()
    start, end, kind = spans[0]
    for a, b, k in spans[1:]:
        if a < end:
            end = max(end, b)
            kind = "custom"
        else:
            yield start, end, kind
            start, end, kind = a, b, k
    yield start, end, kind


class Tokens:
    """The random HMAC key never leaves a worker and is not included in any report."""

    def __init__(self):
        self.key = secrets.token_bytes(32)

    def token(self, s):
        value = normalize("NFKC", s).strip()
        found = PATTERN.fullmatch(value)
        if found:
            if found.lastgroup == "email":
                value = value.lower()
            else:
                value = re.sub(r"[\s()+-]", "", value).upper()
                if found.lastgroup in ("mobile", "phone") and value.startswith("86"):
                    value = value[2:]
        return "代号_" + hmac.new(self.key, value.encode(), hashlib.sha256).hexdigest()[:16].upper()


def cover(s, kind):
    v = s.translate(TRANS).strip()
    if kind == "name":
        return v[:1] + "＊＊" if len(v) > 1 else "＊＊"
    if kind in ("mobile", "phone", "identity", "card"):
        compact = re.sub(r"[\s()+-]", "", v)
        if len(compact) >= 9 and re.fullmatch(r"\d+[\dXx]", compact):
            if kind in ("mobile", "phone"):
                return (
                    compact[-11:-8] + "****" + compact[-4:]
                    if len(compact) >= 11
                    else "****" + compact[-3:]
                )
            return compact[:2] + "********" + compact[-2:]
    if kind == "email" and "@" in v:
        return v[:1] + "***@***"
    return "【已遮蔽】"


def replace(text, mode, terms, tokens, counts=None):
    fragments = []
    last = 0
    for a, b, k in matches(text, terms):
        fragments.append(text[last:a])
        value = text[a:b]
        if counts is not None:
            counts[KINDS[k]] += 1
        if mode == "alias":
            target = tokens.token(value)
        elif mode == "mask":
            target = cover(value, k)
        else:
            target = "【" + KINDS[k] + "】"
        fragments.append(target)
        last = b
    fragments.append(text[last:])
    return "".join(fragments)


class Audit:
    def __init__(self):
        self.counts = Counter()
        self.places = []
        self.checks = []
        self.warnings = []

    def inspect(self, s, terms, location):
        hits = 0
        for _, _, kind in matches(s, terms):
            if len(self.places) < 10:
                self.places.append(f"{location} · {KINDS[kind]}")
            self.counts[KINDS[kind]] += 1
            hits += 1
        return hits

    def result(self):
        return {
            "counts": dict(self.counts),
            "total": sum(self.counts.values()),
            "places": self.places,
            "checks": self.checks,
            "warnings": self.warnings,
        }


def audit_text(text, terms):
    a = Audit()
    for i, line in enumerate(text.splitlines(), 1):
        a.inspect(line, terms, f"第 {i} 行")
    a.checks.append(f"检查 {len(text)} 个字符")
    return a.result()


def redact_text(cfg, terms):
    mode = cfg.get("mode", "label")
    text = cfg.get("text", "")
    if (
        mode not in ("label", "alias", "mask")
        or not isinstance(text, str)
        or not text.strip()
        or len(text) > 100000
    ):
        raise Problem("请粘贴 1 至 10 万个字符的文本，并选择处理方式。")
    if any(0xD800 <= ord(c) <= 0xDFFF for c in text):
        raise Problem("文本包含无效字符。")
    counts = Counter()
    cleaned = replace(text, mode, terms, Tokens(), counts)
    if len(cleaned) > 1_500_000:
        raise Problem("替换后文本过长，请拆分或减少自定义词。")
    return {"text": cleaned, "found": dict(counts), **audit_text(cleaned, terms)}


def decode_csv(path):
    data = path.read_bytes()
    for enc in ("utf-16",) if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    raise Problem("无法识别编码，请另存为 UTF-8。")
