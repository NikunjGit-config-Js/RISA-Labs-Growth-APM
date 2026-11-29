"""Build the three-slide strategy deck from the shared model, so every figure reconciles."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pptx import Presentation  # noqa: E402
from pptx.chart.data import CategoryChartData  # noqa: E402
from pptx.dml.color import RGBColor  # noqa: E402
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION  # noqa: E402
from pptx.enum.shapes import MSO_SHAPE  # noqa: E402
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # noqa: E402
from pptx.oxml.ns import qn  # noqa: E402
from pptx.util import Inches, Pt  # noqa: E402

from src import config  # noqa: E402
from src.database import db  # noqa: E402
from src.forecasting import growth_model as gm  # noqa: E402

NAVY, INK, MUTED, GRID, PALE = "0F2138", "10243E", "56657A", "DCE3EC", "F3F6FA"
BLUE, TEAL, GREEN, AMBER, RED = "1F5FBF", "00806A", "157347", "9A6200", "B3261E"
GTINT, ATINT, RTINT, BTINT = "E6F4EC", "FDF3E0", "FBE9E7", "E8F0FB"
FONT = "Calibri"


def rgb(h):
    return RGBColor.from_string(h)


def inr(v):
    s = f"{v:.0f}"
    if len(s) > 3:
        h, t = s[:-3], s[-3:]
        p = []
        while len(h) > 2:
            p.insert(0, h[-2:])
            h = h[:-2]
        s = ",".join(([h] if h else []) + p + [t])
    return "₹" + s


def lakh(v):
    return f"₹{v / 1e5:.2f}".rstrip("0").rstrip(".") + " L"


def numbers() -> dict:
    """Pristine plan (config file) on the original workbook. Never the edited plan."""
    db.bootstrap()
    if not config.has_original():
        sys.exit("The slides and reports need the supplied workbook in data/original.")
    with db.snapshot("2025-04-20", "original") as con:
        bench = gm.benchmarks(con)
    cfg = gm.load_config()
    sc = {s: gm.run(s, cfg, bench) for s in gm.SCENARIOS}

    def with_budget(**kw):
        c = copy.deepcopy(cfg)
        for ch in c["channels"]:
            ch["budget"] = kw.get(ch["id"], ch["budget"])
        return gm.run("Base", c, bench)["attendees"]
    sens = {x["driver"]: x for x in gm.sensitivity(cfg, bench)}
    keep = ("C01", "C04", "C05", "C06", "C07")
    return dict(cfg=cfg, bench=bench, sc=sc, sens=sens, pri={x["id"]: x for x in gm.prioritise(cfg, bench)}, rej=gm.rejected_what_if(cfg, bench),
                kept_att=sum(bench[c]["attendees"] for c in keep), kept_reg=sum(bench[c]["registrations"] for c in keep),
                p3_fail=with_budget(P3=60000, P1=395000), p1_stuck=with_budget(P1=90000), fund_p5=with_budget(P1=285000 - 152000) + gm.rejected_what_if(cfg, bench)["attendees"])


def box(s, x, y, w, h, fill=None, line=None, shape=MSO_SHAPE.RECTANGLE, name=None):
    sh = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.shadow.inherit = False
    if fill:
        sh.fill.solid()
        sh.fill.fore_color.rgb = rgb(fill)
    else:
        sh.fill.background()
    if line:
        sh.line.color.rgb = rgb(line)
        sh.line.width = Pt(0.75)
    else:
        sh.line.fill.background()
    if name:
        sh.name = name
    return sh


def runs(p, parts, size, color=INK, bold=False):
    """parts: str or list of (text, {bold,color,size})."""
    for part in [(parts, {})] if isinstance(parts, str) else [(q, {}) if isinstance(q, str) else q for q in parts]:
        t, o = part
        r = p.add_run()
        r.text = t
        r.font.name, r.font.size = FONT, Pt(o.get("size", size))
        r.font.bold = o.get("bold", bold)
        r.font.color.rgb = rgb(o.get("color", color))


def text(s, x, y, w, h, paras, size=11, color=INK, bold=False, align=None, anchor=MSO_ANCHOR.TOP, after=2, name=None, margin=0.0):
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap, tf.vertical_anchor = True, anchor
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(margin / 2)
    paras = paras if isinstance(paras, list) and paras and isinstance(paras[0], (list, tuple)) and not (isinstance(paras[0], tuple)) else [paras]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(after)
        if align:
            p.alignment = align
        runs(p, para, size, color, bold)
    return tb


def title(s, txt):
    t = s.shapes.title
    t.left, t.top, t.width, t.height = Inches(0.45), Inches(0.26), Inches(12.43), Inches(0.62)
    tf = t.text_frame
    tf.word_wrap, tf.vertical_anchor = True, MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.paragraphs[0].alignment = PP_ALIGN.LEFT
    runs(tf.paragraphs[0], txt, 25, NAVY, True)


def head(s, x, y, w, txt):
    text(s, x, y, w, 0.26, txt, 12.5, BLUE, True)


NBSP = "\u00a0"


def glue(v):
    for op in ("≥", "≤", ">", "<"):
        v = v.replace(op + " ", op + NBSP)
    return v


def cell(c, paras, size=10, color=INK, bold=False, fill=None, align=None, anchor=MSO_ANCHOR.MIDDLE, m=0.06):
    c.margin_left = c.margin_right = Inches(m)
    c.margin_top = c.margin_bottom = Inches(0.025)
    c.vertical_anchor = anchor
    if fill:
        c.fill.solid()
        c.fill.fore_color.rgb = rgb(fill)
    else:
        c.fill.background()
    tf = c.text_frame
    tf.word_wrap = True
    paras = paras if isinstance(paras, list) and paras and isinstance(paras[0], list) else [paras]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if align:
            p.alignment = align
        runs(p, para, size, color, bold)


def table(s, x, y, widths, row_h, rows, name):
    gf = s.shapes.add_table(rows, len(widths), Inches(x), Inches(y), Inches(sum(widths)), Inches(sum(row_h)))
    gf.name = name
    t = gf.table
    tbl = gf._element.graphic.graphicData.tbl
    tbl.tblPr.set("bandRow", "0")
    tbl.tblPr.set("firstRow", "1")
    sid = tbl.tblPr.find(qn("a:tableStyleId"))
    if sid is not None:
        sid.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"   # no style, no grid
    for i, w in enumerate(widths):
        t.columns[i].width = Inches(w)
    for i, h in enumerate(row_h):
        t.rows[i].height = Inches(h)
    return t


def hline(s, x, y, w):
    box(s, x, y - 0.006, w, 0.012, GRID, name="Rule")


# ------------------------------------------------------------------ slide 1
def slide1(prs, n):
    s = prs.slides.add_slide(prs.slide_layouts[5])
    base, st, co = n["sc"]["Base"], n["sc"]["Stretch"], n["sc"]["Conservative"]
    goal, sg = n["cfg"]["targets"]["base_attendees"], n["cfg"]["targets"]["stretch_attendees"]
    title(s, f"Aim for {goal:,} verified attendees in Delhi on ₹7.5 lakh; safe stretch {sg:,}")
    text(s, 0.45, 0.88, 12.43, 0.28, [("Nikunj Mathur", {"bold": True, "color": INK}), "  ·  IIT (BHU) Varanasi  ·  Challenge A: Attendee Growth  ·  Proposed 3-day fest, 2–4 April 2027  ·  Goal = 2.2× CampusFest 2025, unique verified external people"], 12, MUTED, name="Candidate")
    # left
    x, w = 0.45, 3.95
    head(s, x, 1.28, w, "Why Delhi, and who we target")
    facts = [("4.79 lakh", "regular-mode students [R1]"), ("325", "institutions, 1,752 per college [R1]"), ("303", "NCR metro stations [R2]")]
    for i, (a, b) in enumerate(facts):
        bx = x + i * 1.34
        box(s, bx, 1.58, 1.27, 0.82, BTINT)
        text(s, bx, 1.60, 1.27, 0.36, a, 17, NAVY, True, PP_ALIGN.CENTER)
        text(s, bx + 0.04, 1.94, 1.19, 0.44, b, 10, MUTED, False, PP_ALIGN.CENTER)
    text(s, x, 2.46, w, 1.0, [["We drop 6.62 lakh distance learners from Delhi’s 11.45 lakh headline [R1]."],
                              ["Crowd control is the real limit: DU asks for pre-registration below venue capacity [R3]; IIT Bombay barred unregistered outsiders from Mood Indigo in Dec 2025 [R4]. So we plan to capacity."]], 10.5, INK, after=3)
    seg = [["Segment, in priority order", "Size", "Why"],
           ["1  Society and competition teams at 36 partner colleges", "63,072", "2025 partnerships: 92% of confirmed came"],
           ["2  Friends of people who registered (squads)", "4,951 seeds", "Referrals: cheapest, ₹69 each"],
           ["3  Students at 24 ambassador-only campuses", "42,048", "Largest 2025 channel, 390"],
           ["4  City communities and search", "not sized", "No credible source, so small"],
           ["✕  Host students", "₹0", "Internal: do not count to goal"]]
    t = table(s, x, 3.62, [1.95, 0.75, 1.25], [0.25] + [0.385] * 5, 6, "Segments")
    for r, row in enumerate(seg):
        for c, v in enumerate(row):
            cell(t.cell(r, c), v, 9.5, "FFFFFF" if r == 0 else INK, r == 0 or c == 1, NAVY if r == 0 else (PALE if r % 2 == 0 else None), m=0.05)
    # centre
    x, w = 4.68, 4.4
    head(s, x, 1.28, w, "The funnel: reach to registrations to attendance")
    cols = [1.62, 0.86, 0.98, 0.94]
    stages = [("Reach", "6.66 lakh*", f"{base['reach_unique_estimate']:,.0f}", f"{st['reach_unique_estimate']:,.0f}"),
              ("Identified interest", "3,625", f"{base['identified']:,.0f}", f"{st['identified']:,.0f}"),
              ("Registrations", "2,800", f"{base['registrations']:,.0f}", f"{st['registrations']:,.0f}"),
              ("Confirmed", "2,500", f"{base['confirmed']:,.0f}", f"{st['confirmed']:,.0f}"),
              ("Verified attendees", "2,050", f"{base['attendees']:,.0f}", f"{st['attendees']:,.0f}"),
              ("Registered → attended", "68.8%", f"{base['reg_to_attend']:.1%}", f"{st['reg_to_attend']:.1%}"),
              ("₹ per registration", "₹98", inr(base["cpr"]), inr(st["cpr"])),
              ("₹ per attendee, all-in", "₹134", inr(base["cpa_total"]), inr(st["cpa_total"]))]
    t = table(s, x, 1.58, cols, [0.27] + [0.272] * 8, 9, "Funnel")
    for c, v in enumerate(["Stage", "2025 actual", "Base model", "Stretch"]):
        cell(t.cell(0, c), v, 10.5, "FFFFFF", True, NAVY, PP_ALIGN.LEFT if c == 0 else PP_ALIGN.RIGHT)
    for r, row in enumerate(stages, 1):
        top = r == 5
        for c, v in enumerate(row):
            cell(t.cell(r, c), v, 11 if not top else 12, INK, top or c == 2, BTINT if top else (PALE if r > 5 else None), PP_ALIGN.LEFT if c == 0 else PP_ALIGN.RIGHT)
    text(s, x, 4.1, w, 0.42, "*Summed platform reach, not unique people [O]. 2027 reach = 60 campuses × 1,752 students × 60% seen [R1, A]; a check only, because spend drives the forecast. Attendees include 125 walk-ins.", 9.5, MUTED)
    head(s, x, 4.72, w, f"Why {base['reg_to_attend']:.1%} show-up is believable when 2025 got 68.8%")
    sh = n["sc"]["Base"]
    text(s, x, 4.99, w, 1.2, [
        [("Channel mix does the work. ", {"bold": True}), f"Creators and paid social took 55% of 2025 spend and half their registrants came. The channels we keep already converted {n['kept_att']:,} of {n['kept_reg']:,} = {n['kept_att'] / n['kept_reg']:.1%} [O]."],
        [("Then two fixes, after a 5% new-city haircut: ", {"bold": True}), f"release waitlist seats (+{sh['waitlist_attendees']:.0f}) and rescue 20% of confirmed no-shows (+{sh['rescued']:.0f}). In 2025, 575 confirmed people did not come while 88 stayed waitlisted."]], 10.5, INK, after=3)
    # right
    x, w = 9.35, 3.53
    head(s, x, 1.28, w, "Four outcomes against the safe ceiling")
    cd = CategoryChartData()
    cd.categories = ["2025 actual", "Conservative", "Base", "Stretch"]
    cd.add_series("Verified attendees", (2050, round(co["attendees"]), round(base["attendees"]), round(st["attendees"])))
    gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x - 0.05), Inches(1.5), Inches(w + 0.05), Inches(1.98), cd)
    gf.name = "Scenario chart"
    ch = gf.chart
    ch.has_legend, ch.has_title = False, False
    ch.font.size, ch.font.name, ch.font.color.rgb = Pt(10.5), FONT, rgb(INK)
    ch.value_axis.visible, ch.value_axis.has_major_gridlines = False, False
    ch.value_axis.maximum_scale, ch.value_axis.minimum_scale = 7400, 0
    ch.category_axis.format.line.color.rgb = rgb(GRID)
    ch.category_axis.has_major_gridlines = False
    pl = ch.plots[0]
    pl.gap_width, pl.has_data_labels = 55, True
    pl.data_labels.number_format, pl.data_labels.number_format_is_linked = "#,##0", False
    pl.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    pl.data_labels.font.size, pl.data_labels.font.bold = Pt(12), True
    for i, col in enumerate(["B8C2CF", "9DBCE6", BLUE, TEAL]):
        pt = pl.series[0].points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = rgb(col)
    text(s, x, 3.5, w, 0.6, [(f"Goals sit under the model: base {goal:,}, stretch {sg:,}. ", {"bold": True}), f"Safe ceiling {base['capacity']['unique_external_cap']:,.0f}, or {st['capacity']['unique_external_cap']:,.0f} once slot booking cuts peak-day share to 55%."], 10.5)
    head(s, x, 4.2, w, "Budget and capacity")
    text(s, x, 4.46, w, 1.0, [
        [("₹7.5 L cap [A], ", {"bold": True}), f"2.5× 2025’s ₹3 L. Base costs {inr(base['cpa_excl_contingency'])} per attendee before ₹75,000 contingency; 2025 was ₹134."],
        [("Capacity [A]: ", {"bold": True}), "3,000 at once × 1.5 turns × 90% safety × 85% external = 3,442 a day. Peak day takes 60% of visitors, so 5,738 unique."]], 10.5, after=3)
    head(s, x, 5.5, w, "What would break it (base attendees)")
    sn = n["sens"]
    brk = [("League stuck at ₹90,000", n["p1_stuck"]), ("Budget −30%", sn["Total budget -30% / +30%"]["low"]), ("Weaker response (0.75)", sn["Response elasticity -0.10 / +0.10"]["low"]),
           ("Venue −30%", sn["Venue occupancy -30% / +30%"]["low"]), ("Show rate −10%", sn["Show rate -10% / +5% (relative)"]["low"])]
    t = table(s, x, 5.76, [2.45, 1.08], [0.205] * 5, 5, "Sensitivity")
    for r, (a, b) in enumerate(brk):
        cell(t.cell(r, 0), a, 10.5, fill=PALE if r % 2 == 0 else None)
        cell(t.cell(r, 1), f"{b:,.0f}", 10.5, RED if r == 0 else INK, True, PALE if r % 2 == 0 else None, PP_ALIGN.RIGHT)
    box(s, 0.45, 6.24, 8.63, 0.6, NAVY, name="Risk strip")
    text(s, 0.58, 6.26, 8.4, 0.56, [("Biggest leap: ", {"bold": True, "color": "FFFFFF"}), "the League runs at 9.2× its 2025 spend. Registrations = 2025 level × (budget ÷ inflated 2025 spend) ^ 0.85, and 2025 data cannot confirm the 0.85. So we release ₹90,000 first and test it by Gate 1 (31 Jan)."], 11, "E8EEF6", anchor=MSO_ANCHOR.MIDDLE)
    text(s, 0.45, 7.02, 12.43, 0.36, "[O] observed in CampusFest 2025 (fictional, synthetic; not a Delhi event)  [A] assumption, editable in the product.  [R1] AISHE 2021-22, Ministry of Education, Tables 1(a), 2, 6(a)  [R2] Millennium Post, 16 Mar 2026  [R3] Careers360/PTI, 17 Apr 2023  [R4] Careers360, 17 Dec 2025.  Links, equations and all assumptions: README.", 9, MUTED)


# ------------------------------------------------------------------ slide 2
def slide2(prs, n):
    s = prs.slides.add_slide(prs.slide_layouts[5])
    base = n["sc"]["Base"]
    c = {x["id"]: x for x in base["contributions"]}
    p, rej = n["pri"], n["rej"]
    title(s, "₹4.1 lakh to campus bets, ambassadors paid per check-in, ₹0 to creator reach")
    text(s, 0.45, 0.88, 12.43, 0.28, f"Ranked by risk-adjusted attendees per unit of scarce effort. The plan totals {base['attendees']:,.0f}: four funded ideas, plus always-on search and communities ({c['B1']['attendees'] + c['B2']['attendees']:.0f}) and walk-ins (125).", 12, MUTED)
    W = [1.95, 3.6, 0.95, 1.2, 1.85, 2.23, 0.65]
    H = ["Idea and decision", "Concept, and why it could work", "Attendees", "Budget", "Team and timeline", "Test and KPI", "Score"]
    rows = [
        ("1  Road-to-Fest League", "DOUBLE DOWN", GREEN, GTINT, "Prelims on 36 campuses, finals only at the fest, college leaderboard scored on check-ins. 2025 partnerships had the best show rate (91.7%) on just 11% of spend.",
         "P1", "34 person-weeks. Sign colleges in Dec; prelims 18 Jan–14 Mar", "Random wave order, 18 early vs 18 late colleges. KPI: confirmed per active college"),
        ("2  Bring Your Squad", "DOUBLE DOWN", GREEN, GTINT, "Squad Pass perks unlock when 3 of 4 friends check in. Referrals were cheapest in 2025 (₹69). Rewards are paid on attendance, so cost scales with success.",
         "P2", "12 person-weeks. Live 18 Jan, peak 8–28 Mar. Needs a check-in app", "Squad Pass vs single link, 610 per arm. KPI: k-factor 0.143 → 0.20"),
        ("3  Pay-per-Check-in Ambassadors", "PILOT, THEN SCALE", AMBER, ATINT, "Captains on 24 campuses are paid per verified check-in, not per sign-up. Ambassadors gave the most 2025 attendees (390) but 25% of registrants never came.",
         "P3", "24 person-weeks. ₹60,000 on 10 campuses; ₹1.1 L locked to Gate 1", "Campus-random: pay per check-in vs per sign-up. KPI: cost per confirmed"),
        ("4  Show-Up Engine", "ALWAYS ON", BLUE, BTINT, "Reconfirm, pick a day slot, get a metro plan; waitlist fills expected no-show seats. Converts, does not acquire. 2025 nurture emails had no link to attendance, so not more email.",
         "P4", "8 person-weeks. Build Jan; tested at Feb prelims; full from 12 Mar", "Randomise at prelims, so show-up is seen 6 weeks early. KPI: confirmed → attended"),
        ("5  Creator + Paid-Social Reach", "REJECT", RED, RTINT, f"Flat-fee creators and broad ads. 2025: ₹1.52 L, 55% of spend, 25% of attendees, 50% show-up, 12% opt-outs on paid social.",
         "P5", "10 person-weeks: pushes the team to 98 of 96 available", "Only a ₹30,000 retargeting kill-test from contingency, if Gate 2 shows a reach gap"),
    ]
    t = table(s, 0.45, 1.24, W, [0.3] + [0.775] * 5, 6, "Bets")
    for i, h in enumerate(H):
        cell(t.cell(0, i), h, 10.5, "FFFFFF", True, NAVY)
    for r, (idea, dec, col, tint, concept, pid, team, test) in enumerate(rows, 1):
        x = p[pid]
        if pid == "P5":
            extra = [[("0", {"bold": True, "size": 14})], [(f"({rej['attendees']:.0f} if funded)", {"size": 9, "color": MUTED})]]
            bud = [[("₹0", {"bold": True, "size": 12})], [(f"{inr(rej['cpa'])} each vs ₹163 allowed", {"size": 9, "color": RED})]]
        else:
            extra = [[(f"+{c[pid]['attendees']:,.0f}", {"bold": True, "size": 14})]]
            bud = [[(inr(c[pid]["budget"]), {"bold": True, "size": 12})], [(f"{inr(c[pid]['cost_per_attendee'])} each", {"size": 9.5, "color": MUTED})]]
        cell(t.cell(r, 0), [[(idea, {"bold": True, "size": 11.5})], [(dec, {"bold": True, "size": 10, "color": col})]], fill=tint)
        cell(t.cell(r, 1), concept, 10)
        cell(t.cell(r, 2), extra, align=PP_ALIGN.CENTER)
        cell(t.cell(r, 3), bud, align=PP_ALIGN.CENTER)
        cell(t.cell(r, 4), team, 10)
        cell(t.cell(r, 5), test, 10)
        cell(t.cell(r, 6), [[(f"{x['score']:.1f}", {"bold": True, "size": 13})]], align=PP_ALIGN.CENTER)
    for r in range(1, 6):
        hline(s, 0.45, 1.24 + 0.3 + 0.775 * r, sum(W))
    y = 5.56
    head(s, 0.45, y, 3.9, "How we ranked")
    text(s, 0.45, y + 0.27, 3.9, 1.3, [
        [("Score = extra attendees × confidence ÷ effort. ", {"bold": True}), "Effort = person-weeks + ₹10,000 units. Confidence is our judgement: League 80%, Squad and Ambassadors 65%, Show-Up 55%, Reach 60%."],
        [("Then a cost gate: ", {"bold": True}), "₹7.5 L ÷ 4,600 = ₹163 per attendee. Ambassadors sit at ₹165, so they must earn scale. Reach is 2× over and fails."]], 10.5, after=3)
    head(s, 4.65, y, 4.2, "Trade-offs we chose")
    text(s, 4.65, y + 0.27, 4.25, 1.3, [
        [("Reach blast would cost us attendees. ", {"bold": True}), f"Funding it at 2025’s ₹1.52 L from the League loses about {base['attendees'] - n['fund_p5']:,.0f}."],
        [("Concentration. ", {"bold": True}), f"If the ambassador pilot fails, moving ₹1.1 L to the League still gives {n['p3_fail']:,.0f}, but puts 53% of money in one bet. If the League stalls at ₹90,000 we fall to {n['p1_stuck']:,.0f}."]], 10.5, after=3)
    head(s, 9.15, y, 3.75, "Overlap, limits and the rest of ₹7.5 L")
    text(s, 9.15, y + 0.27, 3.75, 1.3, [
        [("No double counting: ", {"bold": True}), f"8% overlap across campus ideas removes {base['overlap_removed']:.0f} people; Show-Up only counts people others brought."],
        [("Dependencies: ", {"bold": True}), "Squad needs seeds from 1 and 3; all pay-outs need QR check-in."],
        [("Also funded: ", {"bold": True}), "always-on ₹60,000, measurement ₹35,000, contingency ₹75,000."]], 10.5, after=3)
    text(s, 0.45, 7.08, 12.43, 0.3, "Extra attendees are unique, after overlap, and additional to always-on channels and walk-ins. 2025 rates are observed in synthetic data and are associations, not proof of cause. Team: 8 people × 12 weeks = 96 person-weeks; plan uses 88.", 9, MUTED)


# ------------------------------------------------------------------ slide 3
def slide3(prs, n):
    s = prs.slides.add_slide(prs.slide_layouts[5])
    title(s, "Every bet has a scale, change and stop line, set on cost and pace, not clicks")
    text(s, 0.45, 0.88, 12.43, 0.28, "Cost rises with scale, so a test must beat ₹163 per attendee at full budget, not today. Gates 31 Jan, 21 Feb, 14 Mar. Guardrails: opt-outs < 8%, duplicates < 3%.", 12, MUTED)
    W = [1.5, 2.35, 2.2, 1.75, 1.75, 1.55, 1.33]
    H = ["Bet", "Critical variable and biggest risk", "Early signal", "SCALE", "CHANGE", "STOP", "Next move"]
    rows = [
        ("1  League", "Active colleges × confirmed each. Risk: faculty permission and exam clashes", "24 of 36 colleges signed by 24 Jan; 682 registrations across the plan by 31 Jan", "≥ 30 confirmed per active college in 21 days and ≤ ₹100 each", "15–29 per college or ₹100–130: fix format, hold money", "< 15 per college, or > ₹130 per confirmed", "Scale: ₹95,000 now; last ₹1 L at Gate 2 if ≤ ₹118"),
        ("2  Squad", "k-factor. Risk: fake or duplicate friends", "Invites sent per registrant, 48 hours after sign-up", "k ≥ 0.20, lift ≥ 5pp, fraud < 3%", "k 0.143–0.20: change the perk, not the budget", "k < 0.143 after 610 per arm, or fraud > 5%", "Stop: plain link, move rewards to League"),
        ("3  Ambassadors", "Cost per confirmed. Risk: low-intent sign-ups, gaming", "Week-2 confirm rate (2025: 92%) and active captains", "≤ ₹99 per confirmed and confirm ≥ 88%", "₹99–116: raise fee, drop slowest third", "> ₹116 at Gate 1, or confirm < 70%", "Stop: move ₹1.1 L to League"),
        ("4  Show-Up", "Confirmed → attended. Risk: peak-day crowd, message fatigue", "Prelim show-up in Feb; reconfirm rate at T-7", "Lift ≥ 5pp, or ≥ 70% reconfirm", "50–69%: captain calls for weakest colleges", "< 50%, or opt-outs > 8%", "Stop: release more waitlist, cap peak day"),
        ("5  Reach test", "Intent of registrants. Risk: clicks that never attend", "Only run if Gate 2 pace < 80% because reach is short", "≤ ₹90 per confirmed, 200+ registrations", "₹90–135: one new creative, no new money", "> ₹135, or confirm < 60% at 100", "Stop: contingency returns to League"),
    ]
    t = table(s, 0.45, 1.24, W, [0.3] + [0.66] * 5, 6, "Thresholds")
    for i, h in enumerate(H):
        cell(t.cell(0, i), h, 11, "FFFFFF", True, {3: GREEN, 4: AMBER, 5: RED}.get(i, NAVY))
    for r, row in enumerate(rows, 1):
        for i, v in enumerate(row):
            fill = {3: GTINT, 4: ATINT, 5: RTINT}.get(i, PALE if i == 0 else None)
            cell(t.cell(r, i), glue(v), 11.5 if i == 0 else 10, INK, i == 0, fill)
    for r in range(1, 6):
        hline(s, 0.45, 1.24 + 0.3 + 0.66 * r, sum(W))
    y = 4.98
    head(s, 0.45, y, 7.3, "CampusPulse AI closes the loop, in one screen flow")
    steps = [("1  See", "Pace, cost per confirmed and verdict per campaign, at any date"), ("2  Ask", "AI queries live data, shows evidence, says what data cannot answer"), ("3  Decide", "Scenario and reallocation show attendees gained or lost"),
             ("4  Act", "AI drafts a task or budget change; nothing saves until Confirm"), ("5  Learn", "New results recalculate verdicts, forecast and the next AI answer")]
    for i, (a, b) in enumerate(steps):
        bx = 0.45 + i * 1.51
        sh = box(s, bx, y + 0.3, 1.33, 1.28, BTINT, shape=MSO_SHAPE.RECTANGLE, name=f"Loop {i + 1}")
        sh.text_frame.word_wrap = True
        text(s, bx + 0.07, y + 0.34, 1.2, 0.28, a, 12, NAVY, True)
        text(s, bx + 0.07, y + 0.61, 1.22, 0.95, b, 10, INK)
        if i < 4:
            ar = box(s, bx + 1.345, y + 0.85, 0.15, 0.18, BLUE, shape=MSO_SHAPE.RIGHT_ARROW)
            ar.name = f"Arrow {i + 1}"
    x = 8.2
    head(s, x, y, 4.68, "Does it work? Two checks on 2025 data")
    text(s, x, y + 0.28, 4.68, 1.4, [
        [("Early warning. ", {"bold": True}), "On the 14 March 2025 snapshot, 29 days before the fest and using no later data, the rules stop Paid Social and Creators. Final cost per attendee: ₹274 and ₹337, against ₹136 allowed."],
        [("Diagnosis. ", {"bold": True}), "Week of 3 March: Paid Social kept its ₹14,400 spend and clicks fell 12%, yet registrations fell 105 → 35. Clicks would have hidden it. The cause is a hypothesis to test: form or audience."]], 10.5, after=3)
    box(s, 0.45, 6.68, 12.43, 0.36, NAVY, name="Lesson strip")
    text(s, 0.58, 6.68, 12.2, 0.36, [("What we learned from our own rule: ", {"bold": True, "color": "FFFFFF"}), "a simple cost cut-off would also have stopped College Partnerships on 14 March. So a stop now needs 10% of budget spent and 14 bad days."], 11, "E8EEF6", anchor=MSO_ANCHOR.MIDDLE)
    text(s, 0.45, 7.1, 12.43, 0.28, "The 10% guard was added after seeing 2025, so that check is in-sample. Ideas 1–4 are randomised, but college-level tests are small and directional; idea 5 is observational. 2027 rows in the product are simulated.", 9, MUTED)


def main():
    n = numbers()
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    prs.core_properties.title = "RISA Growth APM - Attendee Growth Strategy"
    prs.core_properties.author = "Nikunj Mathur"
    for f in (slide1, slide2, slide3):
        f(prs, n)
    out = ROOT / "presentation" / "RISA_Growth_Strategy.pptx"
    prs.save(out)
    print("saved", out)


if __name__ == "__main__":
    main()
