"""Build the submission ZIP from an allow-list, then scan it for secrets."""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "submission" / "RISA_Growth_APM_Nikunj_Mathur.zip"
TOP = "RISA_Labs_Growth_APM"
FILES = ["app.py", "requirements.txt", "README.md", ".env.example", ".gitignore", "run_app.bat", "run_app.sh", ".streamlit/config.toml"]
DIRS = ["src", "data/original", "data/sample", "data/scenarios", "tests", "presentation", "docs", "demo", "scripts", "submission"]
SKIP = re.compile(r"INTERVIEW_DEFENCE|QUICK_REVISION|SUBMISSION_CHECKLIST|__pycache__|\.pyc$|\.zip$|\.db$|~\$|\.pytest_cache|\.env$")
SECRET = re.compile(rb"AIza[0-9A-Za-z_\-]{30,}|GEMINI_API_KEY\s*=\s*[A-Za-z0-9_\-\.]{20,}")


def main():
    paths = [ROOT / f for f in FILES] + [p for d in DIRS for p in sorted((ROOT / d).rglob("*")) if p.is_file()]
    paths = [p for p in paths if not SKIP.search(p.relative_to(ROOT).as_posix())]
    key = b""
    env = ROOT / ".env"
    if env.exists():
        m = re.search(rb"GEMINI_API_KEY\s*=\s*(\S+)", env.read_bytes())
        key = m.group(1).strip(b"\"'") if m else b""
    bad = []
    for p in paths:
        b = p.read_bytes()
        if SECRET.search(b) or (key and key in b):
            bad.append(p.relative_to(ROOT).as_posix())
    if bad:
        sys.exit(f"REFUSED: possible secret in {bad}")
    OUT.unlink(missing_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for p in paths:
            z.write(p, f"{TOP}/{p.relative_to(ROOT).as_posix()}")
    print(f"{OUT} | {len(paths)} files | {OUT.stat().st_size / 1e6:.1f} MB | secret scan clean (.env excluded)")


if __name__ == "__main__":
    main()
