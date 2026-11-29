"""Real-time screen recording of the full workflow in Chrome, with the live AI. Output: demo/demo_video.mp4

Run the app first on a throw-away database (see demo_capture.py). Only the wait for the AI reply is shown faster, and the caption says so.
"""
from __future__ import annotations

import base64
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.demo_capture import settle, wait_text  # noqa: E402

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8512"
W, H = 1280, 720
FRAMES: list[tuple[float, Path]] = []
NOTES: list[str] = []
WAITS: list[tuple[float, float]] = []
SPEED = 6


def cap(pg, text):
    pg.evaluate("""t => { let d = document.getElementById('cpcap'); if (!d) { d = document.createElement('div'); d.id = 'cpcap';
      d.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:999999;background:#0f2138;color:#fff;font:600 17px Segoe UI,Arial;padding:8px 18px';
      document.body.appendChild(d); } d.textContent = t; }""", text)


def nav(pg, label):
    pg.locator("[data-testid=stSidebarNav] a", has_text=label).click()
    settle(pg, 2200)


def ask(pg, q):
    n = pg.locator("[data-testid=stChatMessage]").count()
    box = pg.locator("[data-testid=stChatInput] textarea")
    box.fill(q)
    pg.wait_for_timeout(900)
    base = pg.evaluate("document.getElementById('cpcap').textContent")
    box.press("Enter")
    t = time.time()
    cap(pg, base + "   [waiting for Gemini, shown 6x faster]")
    while time.time() - t < 150:
        pg.wait_for_timeout(700)
        last = pg.locator("[data-testid=stChatMessage]").last
        if pg.locator("[data-testid=stChatMessage]").count() >= n + 2 and pg.locator("text=Querying the data").count() == 0 and "as of" in last.inner_text():
            break
    WAITS.append((t + 0.5, time.time()))
    cap(pg, base)
    settle(pg, 800)
    last = pg.locator("[data-testid=stChatMessage]").last
    last.evaluate("e => e.scrollIntoView({block: 'start'})")
    pg.mouse.move(760, 400)
    txt = last.inner_text()
    NOTES.append(f"{time.time() - t:.0f}s | {'LIVE' if 'gemini' in txt else 'FALLBACK'} | {q}")
    pg.wait_for_timeout(5500)
    return txt


def main():
    tmp = Path(tempfile.mkdtemp(prefix="cprec_"))
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        pg = b.new_context(viewport={"width": W, "height": H}).new_page()
        pg.goto(URL)
        wait_text(pg, "₹2,74,000", 60)
        settle(pg, 2500)
        cdp = pg.context.new_cdp_session(pg)

        def on(ev):
            f = tmp / f"{len(FRAMES):06d}.jpg"
            f.write_bytes(base64.b64decode(ev["data"]))
            FRAMES.append((ev["metadata"]["timestamp"], f))
            cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
        cdp.on("Page.screencastFrame", on)
        cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 72, "maxWidth": W, "maxHeight": H, "everyNthFrame": 1})
        cap(pg, "CampusPulse AI | 1. See: 2,050 verified attendees of 2,200, and the top action")
        pg.wait_for_timeout(5500)
        cap(pg, "2. Diagnose: where each campaign loses people")
        nav(pg, "Campaign analytics")
        pg.get_by_role("tab", name="Bottlenecks").click()
        settle(pg, 4500)
        cap(pg, "3. Ask the embedded AI (live Gemini)")
        nav(pg, "AI growth analyst")
        ask(pg, "Why is Paid Social underperforming, and when did it break?")
        cap(pg, "4. Follow-up question: it keeps the context")
        ask(pg, "What experiment would you run to improve it, and when would you stop?")
        cap(pg, "5. Insight to action: the AI only drafts. Nothing is saved yet")
        ask(pg, "Create a high-priority task for that experiment, due 2027-01-20.")
        btn = pg.get_by_role("button", name="Confirm", exact=True).first
        btn.scroll_into_view_if_needed()
        pg.wait_for_timeout(3500)
        cap(pg, "6. The user presses Confirm")
        btn.click()
        settle(pg, 2500)
        NOTES.append(f"confirm message: {pg.get_by_text(re.compile(r'Task #[0-9]+ saved')).count() >= 1}")
        cap(pg, "7. The confirmed task is on the board, tagged AI analyst")
        nav(pg, "Tasks")
        pg.wait_for_timeout(4500)
        cap(pg, "8. Change campaign data (an overlay; the source stays read-only)")
        nav(pg, "Data & settings")
        f = pg.locator("[data-testid=stForm]").first
        f.locator("[data-testid=stSelectbox] input").click()
        pg.get_by_role("option", name="Paid Social").click()
        f.get_by_label("Spend change (₹)").fill("-46500")
        f.get_by_label("Reason").fill("Demo: vendor refunds half of Paid Social spend")
        pg.wait_for_timeout(1500)
        f.get_by_role("button", name="Add adjustment").click()
        settle(pg, 2500)
        cap(pg, "9. The dashboard recalculates: spend 2,27,500 and a new top action")
        nav(pg, "Executive overview")
        NOTES.append(f"dashboard recalculated: {'₹2,27,500' in wait_text(pg, '₹2,27,500')}")
        pg.wait_for_timeout(5000)
        cap(pg, "10. The AI answers from the changed data")
        nav(pg, "AI growth analyst")
        ask(pg, "What is Paid Social's cost per verified attendee and its verdict now?")
        cap(pg, "11. And it says when the data cannot answer")
        ask(pg, "What was the average household income of attendees?")
        cap(pg, "12. Delhi 2027 planner: cut the League to its first tranche and see the forecast move")
        nav(pg, "Growth planner")
        pg.wait_for_timeout(2500)
        inp = pg.get_by_label("P1 Road-to-Fest League", exact=True)
        inp.fill("90000")
        inp.press("Enter")
        settle(pg, 2500)
        NOTES.append(f"planner shows 3,036: {'3,036' in wait_text(pg, '3,036')}")
        pg.evaluate("(document.querySelector('[data-testid=stMain]')||document.scrollingElement).scrollTo(0, 0)")
        pg.wait_for_timeout(6000)
        cdp.send("Page.stopScreencast")
        end = time.time()
        b.close()
    lst = tmp / "list.txt"
    with lst.open("w", encoding="utf-8") as fh:
        for i, (ts, f) in enumerate(FRAMES):
            nxt = FRAMES[i + 1][0] if i + 1 < len(FRAMES) else max(end, ts + 2)
            k = SPEED if any(a <= ts < z for a, z in WAITS) else 1
            fh.write(f"file '{f.as_posix()}'\nduration {max((nxt - ts) / k, 0.005):.4f}\n")
        fh.write(f"file '{FRAMES[-1][1].as_posix()}'\n")
    out = ROOT / "demo" / "demo_video.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-vf", f"fps=12,scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2",
                    "-c:v", "libx264", "-preset", "slow", "-crf", "27", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)], check=True)
    print(f"{out} | {FRAMES[-1][0] - FRAMES[0][0]:.0f}s real time, waits shown {SPEED}x faster | {out.stat().st_size / 1e6:.1f} MB")
    print("\n".join(NOTES))


if __name__ == "__main__":
    main()
