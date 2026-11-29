"""Captioned GIF of the real screenshots (a screenshot walkthrough, not a screen recording)."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SH = ROOT / "demo" / "screenshots"
STEPS = [("01_overview_2025", "1  See: 2,050 verified attendees, and the top action"), ("03_bottleneck", "2  Diagnose: where registrants were lost"),
         ("04_ai_diagnosis", "3  Ask: why is Paid Social underperforming?"), ("05_ai_follow_up", "4  Follow-up: which experiment, and when to stop"),
         ("06_ai_task_proposal", "5  Act: AI drafts a task; nothing is saved yet"), ("07_task_board", "6  Confirmed task is on the board"),
         ("08_data_change", "7  Change data: an overlay, the source stays untouched"), ("09_overview_after_change", "8  Dashboard recalculates"),
         ("10_ai_after_change", "9  AI answers from the changed data"), ("11_ai_cannot_answer", "10  AI says when the data cannot answer"),
         ("17_snapshot_14_march", "11  Earlier date: forecast only, no future data"), ("12_planner_scenario", "12  Delhi 2027: live scenario"),
         ("13_planner_sensitivity", "13  Sensitivity"), ("14_plan_overview", "14  Plan tracking on labelled simulated weeks"), ("15_experiments", "15  Experiments with scale, change and stop lines")]
W, H, BAR = 1100, 690, 46


def main():
    font = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 22)
    frames = []
    for name, cap in STEPS:
        im = Image.open(SH / f"{name}.png").convert("RGB")
        im = im.resize((W, int(im.height * W / im.width)), Image.LANCZOS)
        top = max(im.height - (H - BAR), 0) if name.startswith(("04", "05", "06", "10", "11")) else 0
        fr = Image.new("RGB", (W, H), "#f7f9fc")
        fr.paste(im.crop((0, top, W, min(top + H - BAR, im.height))), (0, BAR))
        d = ImageDraw.Draw(fr)
        d.rectangle((0, 0, W, BAR), fill="#0f2138")
        d.text((18, 9), cap, font=font, fill="white")
        frames.append(fr.quantize(96, dither=Image.Dither.NONE))
    out = ROOT / "demo" / "walkthrough.gif"
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=3800, loop=0, optimize=True)
    print(out, round(out.stat().st_size / 1e6, 2), "MB")


if __name__ == "__main__":
    main()
