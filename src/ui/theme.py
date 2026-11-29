"""Design tokens, HTML components and chart defaults."""
from __future__ import annotations

import datetime as dt
from html import escape

import plotly.graph_objects as go
import streamlit as st

INK, MUTED, GRID, SURFACE = "#10243e", "#56657a", "#e3e8ef", "#ffffff"
BLUE, AQUA, ORANGE, VIOLET, GREY = "#257de0", "#00a085", "#f47230", "#6a4ce2", "#b8c2cf"
GOOD, WARN, BAD = "#157347", "#9a6200", "#b3261e"
STATUS = {"SCALE": (GOOD, "#e6f4ec", "▲"), "CHANGE": (WARN, "#fdf3e0", "◆"), "STOP": (BAD, "#fbe9e7", "■"),
          "N/A": (MUTED, "#eef1f5", "•"), "NO DATA": (MUTED, "#eef1f5", "•"), "NOT STARTED": (MUTED, "#eef1f5", "•")}

CSS = f"""
<style>
.block-container {{padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1320px;}}
h1 {{font-size: 1.55rem !important; font-weight: 700; color: {INK}; padding: 0 0 .1rem 0 !important;}}
h2 {{font-size: 1.15rem !important; color: {INK};}} h3 {{font-size: 1rem !important; color: {INK};}}
[data-testid="stSidebar"] {{background: #0f2138;}}
[data-testid="stSidebar"] * {{color: #e8eef6;}}
[data-testid="stSidebar"] input, [data-testid="stSidebar"] [data-baseweb="select"] * {{color: {INK};}}
[data-testid="stSidebar"] button * {{color: {INK};}}
[data-testid="stSidebar"] [data-testid="stDateInputField"] *, [data-testid="stSidebar"] [data-testid="stDateInput"] [role="group"] *,
[data-testid="stSidebar"] [data-testid="stDateInput"] [role="spinbutton"], [data-testid="stSidebar"] [data-testid="stDateInput"] input {{color: {INK} !important;}}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"], [data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {{color: #b9c9dc !important; opacity: 1 !important;}}
[data-testid="stSidebarNav"]::before {{content: "CampusPulse AI"; display: block; font-weight: 700; font-size: 1.15rem; color: #fff; padding: 0 0 .1rem .5rem;}}
[data-testid="stSidebarNav"]::after {{content: "";}}
[data-testid="stSidebarNav"] a span {{color: #e8eef6 !important;}}
[data-testid="stSidebarNav"] a[aria-current="page"] {{background: #23466f;}}
.cp-brand {{font-weight: 700; font-size: 1.1rem; letter-spacing: .2px; color: #fff;}}
.cp-sub {{font-size: .78rem; color: #a9bbd1 !important; margin-bottom: .3rem;}}
.cp-grid {{display: grid; grid-template-columns: repeat(auto-fit, minmax(126px, 1fr)); gap: 10px; margin: .4rem 0 1rem 0;}}
.cp-card {{background: {SURFACE}; border: 1px solid {GRID}; border-radius: 10px; padding: 11px 12px;}}
.cp-card .l {{font-size: .76rem; color: {MUTED}; line-height: 1.25;}}
.cp-card .v {{font-size: 1.28rem; font-weight: 700; color: {INK}; line-height: 1.25; margin-top: 2px;}}
.cp-card .s {{font-size: .76rem; color: {MUTED}; margin-top: 2px;}}
.cp-tag {{display: inline-block; font-size: .72rem; font-weight: 600; padding: 2px 8px; border-radius: 999px; margin-right: 6px; white-space: nowrap;}}
.cp-note {{background: #eef4fc; border: 1px solid #cfe0f5; color: {INK}; border-radius: 8px; padding: 9px 12px; font-size: .86rem; margin: .3rem 0 .7rem 0;}}
.cp-warn {{background: #fff6e5; border: 1px solid #f0d9a8; color: #5c3c00; border-radius: 8px; padding: 9px 12px; font-size: .86rem; margin: .3rem 0 .7rem 0;}}
.cp-action {{background: #0f2138; color: #fff; border-radius: 10px; padding: 14px 16px; margin: .2rem 0 .6rem 0;}}
.cp-action .t {{font-size: .75rem; color: #a9bbd1;}} .cp-action .h {{font-size: 1.08rem; font-weight: 700;}} .cp-action .d {{font-size: .88rem; color: #dce6f2;}}
.cp-task {{background: {SURFACE}; border: 1px solid {GRID}; border-radius: 8px; padding: 9px 11px; margin-bottom: 4px; font-size: .84rem;}}
.cp-task .m {{color: {MUTED}; font-size: .75rem; margin-top: 3px;}}
.cp-cap {{font-size: .78rem; color: {MUTED}; margin: -.2rem 0 .6rem 0;}}
</style>"""


def inject() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def inr(v, dec=0) -> str:
    """Indian digit grouping: 300000 -> Rs 3,00,000."""
    if v is None:
        return "n/a"
    neg, v = v < 0, abs(v)
    whole, frac = f"{v:.{dec}f}".split(".") if dec else (f"{v:.0f}", "")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join(([head] if head else []) + parts + [tail])
    return f"{'-' if neg else ''}₹{whole}{'.' + frac if frac else ''}"


def num(v, dec=0) -> str:
    return "n/a" if v is None else f"{v:,.{dec}f}"


def pct(v, dec=1) -> str:
    return "n/a" if v is None else f"{v * 100:.{dec}f}%"


def cards(items: list[tuple]) -> None:
    html = "".join(f'<div class="cp-card"><div class="l">{escape(str(l))}</div><div class="v">{escape(str(v))}</div>'
                   f'<div class="s">{escape(str(s))}</div></div>' for l, v, s in items)
    st.markdown(f'<div class="cp-grid">{html}</div>', unsafe_allow_html=True)


def tag(text: str, kind: str = "N/A") -> str:
    fg, bg, icon = STATUS.get(kind, STATUS["N/A"])
    return f'<span class="cp-tag" style="color:{fg};background:{bg}">{icon} {escape(text)}</span>'


def note(text: str, warn=False) -> None:
    st.markdown(f'<div class="{"cp-warn" if warn else "cp-note"}">{escape(text)}</div>', unsafe_allow_html=True)


def caption(text: str) -> None:
    st.markdown(f'<div class="cp-cap">{escape(text)}</div>', unsafe_allow_html=True)


def action(kicker: str, title: str, detail: str) -> None:
    st.markdown(f'<div class="cp-action"><div class="t">{escape(kicker)}</div><div class="h">{escape(title)}</div>'
                f'<div class="d">{escape(detail)}</div></div>', unsafe_allow_html=True)


def style(fig: go.Figure, height=320, title=None, legend=False) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=8, r=16, t=(66 if legend else 44) if title else 14, b=8), paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
                      font=dict(family="Segoe UI, Arial, sans-serif", size=12, color=INK), showlegend=legend, bargap=0.28,
                      legend=dict(orientation="h", y=1.0, yanchor="bottom", x=0, xanchor="left", font=dict(size=11)),
                      hoverlabel=dict(bgcolor=SURFACE, font_color=INK, bordercolor=GRID))
    if title:
        fig.update_layout(title=dict(text=title, font=dict(size=14, color=INK), x=0.01, xanchor="left", y=0.97, yanchor="top"))
    fig.update_xaxes(gridcolor=GRID, zeroline=False, linecolor=GRID, tickfont=dict(color=MUTED), automargin=True)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, linecolor=GRID, tickfont=dict(color=MUTED), automargin=True)
    return fig


def day_label(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d:%b}"


def show(fig: go.Figure, key: str | None = None) -> None:
    st.plotly_chart(fig, width="stretch", key=key, config={"displayModeBar": False})


def hbar(labels, values, texts, colors=None, title=None, height=300, hover=None, room=1.22) -> go.Figure:
    fig = go.Figure(go.Bar(x=values, y=labels, orientation="h", text=texts, textposition="outside", cliponaxis=False,
                           marker=dict(color=colors or BLUE, cornerradius=4), textfont=dict(color=INK),
                           hovertemplate=hover or "%{y}: %{text}<extra></extra>"))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    top = max([v for v in values if v is not None] or [1])
    fig.update_xaxes(range=[min(0, min([v for v in values if v is not None] or [0])), top * room], showticklabels=False, showgrid=False)
    return style(fig, height, title)


def funnel_chart(stages: list[tuple[str, float]], title=None, height=320) -> go.Figure:
    """Bars on a common scale with the step rate to the next stage in the label."""
    labels, vals = [s[0] for s in stages], [s[1] for s in stages]
    texts = []
    for i, v in enumerate(vals):
        r = f"  ({v / vals[i - 1]:.0%} of previous)" if i and vals[i - 1] else ""
        texts.append(f"{v:,.0f}{r}")
    return hbar(labels, vals, texts, title=title, height=height, room=1.5)


def table(df, **kw) -> None:
    """Read-only table with thousands separators on every numeric column."""
    cfg = {c: st.column_config.NumberColumn(format="localized") for c in df.columns if df[c].dtype.kind in "if"}
    cfg.update(kw.pop("column_config", {}))
    st.dataframe(df, column_config=cfg, **kw)


def ask_ai(question: str, label="Ask the AI analyst", key: str | None = None) -> None:
    if st.button(label, key=key, icon=":material/forum:"):
        st.session_state["pending_question"] = question
        st.switch_page(st.session_state["_pages"]["ai"])
