"""The PDF is exactly three pages, names the candidate, and every headline figure reconciles with the model."""
import re
from pathlib import Path

import pytest

from src.database import db
from src.forecasting import growth_model as gm

ROOT = Path(__file__).resolve().parent.parent
PDF = ROOT / "presentation" / "RISA_Growth_Strategy.pdf"
pypdf = pytest.importorskip("pypdf")


@pytest.fixture(scope="module")
def pages():
    return [re.sub(r"\s+", " ", p.extract_text()) for p in pypdf.PdfReader(PDF).pages]


def test_exactly_three_landscape_16_9_pages():
    r = pypdf.PdfReader(PDF)
    assert len(r.pages) == 3
    for p in r.pages:
        assert float(p.mediabox.width) / float(p.mediabox.height) == pytest.approx(16 / 9, rel=0.01)


def test_candidate_name_and_challenge_on_first_slide(pages):
    assert "Nikunj Mathur" in pages[0] and "Challenge A" in pages[0] and "Delhi" in pages[0]


def test_figures_reconcile_with_the_model(pages):
    cfg = gm.load_config()
    with db.snapshot("2025-04-20", "original") as con:
        b = gm.benchmarks(con)
    sc = {s: gm.run(s, cfg, b) for s in gm.SCENARIOS}
    for s in gm.SCENARIOS:
        assert f"{sc[s]['attendees']:,.0f}" in pages[0], s
    for k in ("registrations", "confirmed", "identified"):
        assert f"{sc['Base'][k]:,.0f}" in pages[0] and f"{sc['Stretch'][k]:,.0f}" in pages[0]
    for c in sc["Base"]["contributions"]:
        if c["id"].startswith("P"):
            assert f"+{c['attendees']:,.0f}" in pages[1], c["name"]
    for x in gm.prioritise(cfg, b):
        assert f"{x['score']:.1f}" in pages[1]
    t = cfg["targets"]
    assert f"{t['base_attendees']:,}" in pages[0] and f"{t['stretch_attendees']:,}" in pages[0]


def test_required_content(pages):
    for w in ("2,050", "safe stretch", "₹7.5", "capacity", "Conservative", "[A]", "[R1]"):
        assert w.lower() in pages[0].lower(), w
    for w in ("Road-to-Fest League", "Bring Your Squad", "Pay-per-Check-in", "Show-Up Engine", "Creator + Paid-Social", "DOUBLE DOWN", "PILOT", "REJECT", "overlap"):
        assert w.lower() in pages[1].lower(), w
    for w in ("SCALE", "CHANGE", "STOP", "Early signal", "Next move", "AI"):
        assert w in pages[2], w
    assert pages[2].count("Risk:") == 5


def test_rejected_idea_shows_zero(pages):
    assert "₹0" in pages[1]


def test_slide_3_cost_lines_match_the_config(pages):
    for c in gm.load_config()["channels"]:
        for v in c.get("cost_lines", {}).values():
            assert f"₹{v}" in pages[2] or f"–{v}" in pages[2], (c["id"], v)
