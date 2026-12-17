"""One short-lived process per request. Do not log filenames or submitted data."""

import json
import os
import resource
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))


def work():
    from privacy.core import Problem, audit_text, decode_csv, redact_text, terms_from

    job = json.loads(Path("job.json").read_text(encoding="utf8"))
    files = [Path(p) for p in job["files"]]
    cfg, action = job["settings"], job["action"]
    terms = terms_from(cfg)
    try:
        if action == "text":
            return redact_text(cfg, terms)
        if action in ("columns", "tables") or files[0].suffix in (".csv", ".xlsx"):
            from privacy.tables import tables

            return tables(files, action, cfg, terms)
        if files[0].suffix == ".txt":
            if files[0].stat().st_size > 2_000_000:
                raise Problem("文本文件最大 2 MB。")
            return audit_text(decode_csv(files[0]), terms)
        from privacy.pictures import visual

        return visual(files[0], action, cfg, terms)
    except Problem:
        raise
    except Exception as exc:
        raise Problem("文件无法读取或处理，请检查格式、是否加密及是否损坏。") from exc


if __name__ == "__main__":
    os.umask(0o077)
    for kind, cap in [
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_CPU, 90),
        (resource.RLIMIT_FSIZE, 192 * 1024**2),
        (resource.RLIMIT_AS, 2400 * 1024**2),
    ]:
        _, hard = resource.getrlimit(kind)
        resource.setrlimit(kind, (min(cap, hard) if hard >= 0 else cap, hard))
    from privacy.core import Problem

    try:
        result = work()
    except Problem as exc:
        result = {"error": str(exc)[:180]}
    except Exception:
        result = {"error": "处理失败，请检查参数或减小文件。"}
    Path("result.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
