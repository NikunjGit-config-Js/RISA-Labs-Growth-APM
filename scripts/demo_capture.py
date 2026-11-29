"""Real-browser run of the full insight-to-action workflow (Chrome via Playwright). Saves screenshots and a log.

Run the app first on a throw-away database:
  set CAMPUSPULSE_DATA_DIR=<temp folder>  and  streamlit run app.py --server.port 8512
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "demo" / "screenshots"
URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8512"
LOG: list[dict] = []


def check(name, ok, detail=""):
    LOG.append({"step": name, "pass": bool(ok), "detail": detail[:700]})
    print("PASS" if ok else "FAIL", name, "|", detail[:160].replace("\n", " "), flush=True)


def settle(pg, ms=1800):
    pg.wait_for_timeout(400)
    try:
        pg.wait_for_function("!document.querySelector('[data-testid=stStatusWidget]')", timeout=120000)
    except Exception:
        pass
    pg.wait_for_timeout(ms)


def wait_text(pg, txt, seconds=25):
    """Body text once `txt` appears (Streamlit streams elements, so reading too early misses them)."""
    t = time.time()
    while time.time() - t < seconds:
        body = pg.inner_text("body")
        if txt in body:
            return body
        pg.wait_for_timeout(500)
    return pg.inner_text("body")


def go(pg, path):
    pg.goto(f"{URL}/{path}")
    pg.wait_for_selector("h1", timeout=60000)
    settle(pg, 3500)


def nav(pg, label):
    pg.locator("[data-testid=stSidebarNav] a", has_text=label).click()
    settle(pg, 3000)


def shot(pg, name, full=True):
    if full:
        h = pg.evaluate("(document.querySelector('[data-testid=stMain]')||document.querySelector('[data-testid=stAppScrollToBottomContainer]')||document.body).scrollHeight")
        pg.set_viewport_size({"width": 1440, "height": min(max(h, 900), 2200)})
        pg.wait_for_timeout(1200)
    pg.screenshot(path=str(OUT / f"{name}.png"))
    pg.set_viewport_size({"width": 1440, "height": 900})
    pg.wait_for_timeout(300)


def ask(pg, q):
    n = pg.locator("[data-testid=stChatMessage]").count()
    box = pg.locator("[data-testid=stChatInput] textarea")
    box.fill(q)
    box.press("Enter")
    t = time.time()
    while time.time() - t < 150:
        pg.wait_for_timeout(1000)
        if pg.locator("[data-testid=stChatMessage]").count() >= n + 2 and pg.locator("text=Querying the data").count() == 0 and pg.locator("[data-testid=stChatMessage]").last.inner_text().find("as of") >= 0:
            break
    settle(pg, 1500)
    a = pg.locator("[data-testid=stChatMessage]").last.inner_text()
    return a, round(time.time() - t, 1)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        go(pg, "")
        main_txt = wait_text(pg, "₹2,74,000")
        check("1 Overview shows verified attendance", "2,050" in main_txt and "₹2,74,000" in main_txt, "2,050 attendees, spend 2,74,000")
        shot(pg, "01_overview_2025")
        nav(pg, "Campaign analytics")
        shot(pg, "02_campaign_analytics")
        pg.get_by_role("tab", name="Bottlenecks").click()
        settle(pg, 2500)
        body = pg.inner_text("body")
        check("2 Underperforming campaign identified from data", "Confirmed -> attended" in body, "Biggest bottleneck: Confirmed -> attended")
        shot(pg, "03_bottleneck")
        nav(pg, "AI growth analyst")
        a, s = ask(pg, "Why is Paid Social underperforming, and when did it break?")
        check(f"3 AI diagnosis with evidence ({s}s)", "58.6" in a and "105" in a and "35" in a, a)
        shot(pg, "04_ai_diagnosis")
        a, s = ask(pg, "What experiment would you run to improve it, and when would you stop?")
        check(f"4 Follow-up keeps context ({s}s)", re.search(r"paid social|registration|form|confirm", a, re.I), a)
        shot(pg, "05_ai_follow_up")
        a, s = ask(pg, "Create a high-priority task for that experiment, due 2027-01-20.")
        pend = pg.get_by_text("Waiting for your decision").count()
        check(f"5 AI drafts a task, pending confirmation ({s}s)", pend == 1, a)
        shot(pg, "06_ai_task_proposal")
        pg.get_by_role("button", name="Confirm", exact=True).first.click()
        settle(pg, 3000)
        check("6 Task saved only after Confirm", pg.get_by_text(re.compile(r"Task #\d+ saved")).count() >= 1, "confirmation message shown")
        nav(pg, "Tasks")
        body = pg.inner_text("body")
        check("7 Confirmed task is on the board", "AI analyst" in body and "20" in body, "AI analyst tag on the board")
        shot(pg, "07_task_board")
        nav(pg, "Data & settings")
        f = pg.locator("[data-testid=stForm]").first
        f.locator("[data-testid=stSelectbox] input").click()
        pg.get_by_role("option", name="Paid Social").click()
        f.get_by_label("Spend change (₹)").fill("-46500")
        f.get_by_label("Reason").fill("Demo: vendor refunds half of Paid Social spend")
        f.get_by_role("button", name="Add adjustment").click()
        settle(pg, 3000)
        shot(pg, "08_data_change")
        nav(pg, "Executive overview")
        body = wait_text(pg, "₹2,27,500")
        check("8 Dashboard recalculates after the change", "₹2,27,500" in body, "Net spend is now 2,27,500")
        shot(pg, "09_overview_after_change")
        nav(pg, "AI growth analyst")
        a, s = ask(pg, "What is Paid Social's cost per verified attendee and its verdict now?")
        check(f"9 Same topic, updated answer ({s}s)", "136.76" in a or "₹137" in a or "INR 137" in a or "136.8" in a, a)
        shot(pg, "10_ai_after_change", False)
        a, s = ask(pg, "What was the average household income of attendees?")
        check(f"10 AI says the data cannot answer ({s}s)", re.search(r"cannot answer|not (available|captured|recorded|contain)|does not (contain|include)", a, re.I), a)
        shot(pg, "11_ai_cannot_answer", False)
        nav(pg, "Growth planner")
        before = pg.inner_text("body")
        inp = pg.get_by_label("P1 Road-to-Fest League", exact=True)
        inp.fill("100000")
        inp.press("Enter")
        settle(pg, 4000)
        after = pg.inner_text("body")
        check("11 Scenario recalculates live", "4,624" in before and "vs saved plan" in after, "League 2,85,000 to 1,00,000")
        shot(pg, "12_planner_scenario")
        pg.get_by_role("tab", name="Sensitivity").click()
        settle(pg, 2500)
        shot(pg, "13_planner_sensitivity")
        pg.get_by_text("Delhi 2027 plan", exact=True).first.click()
        settle(pg, 2500)
        nav(pg, "Executive overview")
        check("12 Plan workspace labels simulated rows", "SIMULATED" in wait_text(pg, "SIMULATED"), "simulated banner")
        shot(pg, "14_plan_overview")
        nav(pg, "Campaigns & experiments")
        pg.get_by_role("tab", name="Experiments").click()
        settle(pg, 2000)
        shot(pg, "15_experiments")
        pg.get_by_role("tab", name="Decision history").click()
        settle(pg, 2000)
        body = pg.inner_text("body")
        shot(pg, "16_decision_history")
        pg.reload()
        pg.wait_for_selector("h1")
        settle(pg, 3000)
        nav(pg, "Tasks")
        check("13 Task survives a browser refresh", "AI analyst" in pg.inner_text("body"), "after reload")
        nav(pg, "AI growth analyst")
        check("14 Chat history survives refresh", pg.locator("[data-testid=stChatMessage]").count() >= 8, f"{pg.locator('[data-testid=stChatMessage]').count()} messages")
        go(pg, "")
        pg.locator("[data-testid=stDateInputField] [role=spinbutton][data-type=month]").click()
        pg.keyboard.type("03")
        pg.keyboard.type("14")
        pg.keyboard.press("Enter")
        pg.keyboard.press("Escape")
        pg.locator("h1").first.click()
        settle(pg, 2500)
        body = wait_text(pg, "Forecast attendance")
        check("15 Earlier snapshot shows a forecast, not attendance", "Forecast attendance" in body and "1,452" in body and "Verified external attendees" not in body, "14 March 2025: forecast 1,452, goal 1,800")
        shot(pg, "17_snapshot_14_march")
        check("16 No browser errors or Streamlit exceptions", not errors and pg.locator("[data-testid=stException]").count() == 0, "; ".join(errors))
        b.close()
    (ROOT / "demo" / "workflow_log.json").write_text(json.dumps(LOG, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{sum(x['pass'] for x in LOG)}/{len(LOG)} passed")


if __name__ == "__main__":
    main()
