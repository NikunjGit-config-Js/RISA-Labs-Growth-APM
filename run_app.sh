#!/usr/bin/env sh
# CampusPulse AI - macOS / Linux launcher. Usage: sh run_app.sh
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -c "import streamlit, plotly, sqlglot, google.genai" 2>/dev/null || .venv/bin/python -m pip install -q -r requirements.txt
[ -f .env ] || cp .env.example .env
exec .venv/bin/python -m streamlit run app.py
