"""Generate data/sample/Sample Attendee Data.xlsx: a schema-compatible SYNTHETIC example.

Every row comes from a seeded random generator. Nothing is copied or derived from the workbook RISA Labs supplied, so
the figures do NOT match the README, slides or reports. It exists so the app can run where that workbook is not shared.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sample" / "Sample Attendee Data.xlsx"
# id, label, owner, people, p(register), p(confirm), p(cancel after confirm), p(show), spend
CAMPAIGNS = [("C01", "Campus Ambassadors", "T03", 130, .70, .85, .06, .70, 11000), ("C02", "Paid Social", "T04", 190, .60, .80, .10, .50, 24000),
             ("C03", "Creator Partners", "T05", 110, .60, .80, .10, .55, 15000), ("C04", "College Partnerships", "T03", 120, .80, .90, .04, .85, 9000),
             ("C05", "Student Referrals", "T06", 90, .80, .90, .05, .80, 6000), ("C06", "Organic Search", "T04", 70, .80, .88, .06, .78, 4000),
             ("C07", "Community Groups", "T05", 60, .70, .85, .05, .75, 4500)]
OWNERS = {"T03": "Meera Iyer", "T04": "Arjun Verma", "T05": "Nisha Rao", "T06": "Dev Malhotra"}
T0, EVENT = pd.Timestamp("2025-01-20 09:00"), pd.Timestamp("2025-04-12 10:00")


def main():
    g = np.random.default_rng(20270402)
    people, inter, regs, hist, chk, daily = [], [], [], [], [], []
    n = {"p": 0, "i": 0, "r": 0, "h": 0, "k": 0}

    def nid(k, pre):
        n[k] += 1
        return f"{pre}{n[k]:05d}"

    def ev(reg, pid, name, cid, cname, oid, t, s):
        hist.append(dict(person_name=name, campaign_name=cname, owner_name=OWNERS[oid], effective_at=t, status=s, history_id=nid("h", "SH"), registration_id=reg, person_id=pid, campaign_id=cid, owner_id=oid))

    def admit(pid, name, reg, cid, cname, oid, t, res="admitted", ver="verified"):
        chk.append(dict(person_name=name, campaign_name=cname, owner_name=OWNERS[oid], occurred_at=t, result=res, verification=ver, source=str(g.choice(["scanner", "manual"], p=[.9, .1])),
                        event_id=nid("k", "SK"), person_id=pid, registration_id=reg, campaign_id=cid, owner_id=oid))

    def gate_time():
        return EVENT + pd.Timedelta(days=int(g.integers(0, 2)), minutes=int(g.integers(0, 480)))
    for cid, cname, oid, size, pr, pc, px, ps, spend in CAMPAIGNS:
        for _ in range(size):
            pid = nid("p", "S")
            name = f"Sample Person {n['p']:04d}"
            seen = T0 + pd.Timedelta(days=int(g.integers(0, 76)), minutes=int(g.integers(0, 600)))
            people.append(dict(person_name=name, person_type="external", first_seen_at=seen, first_touch_source="campaign", first_campaign_name=cname, owner_name=OWNERS[oid], person_id=pid, first_campaign_id=cid, owner_id=oid))
            acts = [("page_visit", 1.0), ("brochure_download", .5), ("registration_start", .85), ("nurture_email_sent", .4), ("nurture_email_opened", .28), ("opted_out", .05)]
            for et, p in acts:
                if g.random() < p:
                    inter.append(dict(person_name=name, campaign_name=cname, owner_name=OWNERS[oid], occurred_at=seen + pd.Timedelta(hours=int(g.integers(0, 48))), event_type=et, detail="Synthetic sample action",
                                      interaction_id=nid("i", "SI"), person_id=pid, campaign_id=cid, owner_id=oid))
            if g.random() > pr:
                continue
            rid, t = nid("r", "SR"), seen + pd.Timedelta(days=int(g.integers(0, 5)), hours=2)
            regs.append(dict(person_name=name, campaign_name=cname, owner_name=OWNERS[oid], registered_at=t, registration_id=rid, person_id=pid, campaign_id=cid, owner_id=oid))
            ev(rid, pid, name, cid, cname, oid, t, "interested")
            u = g.random()
            if u > pc:
                if u > 1 - (1 - pc) / 2:
                    ev(rid, pid, name, cid, cname, oid, t + pd.Timedelta(days=1), "waitlisted")
                continue
            ev(rid, pid, name, cid, cname, oid, t + pd.Timedelta(days=1), "confirmed")
            if g.random() < px:
                ev(rid, pid, name, cid, cname, oid, t + pd.Timedelta(days=3), "cancelled")
                continue
            if g.random() < ps:
                for _ in range(int(g.integers(1, 3))):
                    admit(pid, name, rid, cid, cname, oid, gate_time())
            elif g.random() < .1:
                admit(pid, name, rid, cid, cname, oid, gate_time(), *(("denied", "verified") if g.random() < .5 else ("pending", "unverified")))
        days = pd.date_range("2025-01-20", "2025-04-13")
        pay = set(g.choice(len(days), 8, replace=False))
        for i, d in enumerate(days):
            clicks = int(g.integers(5, 40))
            daily.append(dict(campaign_name=cname, owner_name=OWNERS[oid], activity_date=d, impressions=clicks * 30, clicks=clicks, reported_reach=clicks * 20, landing_page_sessions=int(clicks * .75), registration_starts=int(clicks * .15),
                              marketing_spend_inr=spend // 8 if i in pay else 0, platform="synthetic sample", activity_id=f"SD-{cid}-{d:%m%d}", campaign_id=cid, owner_id=oid))
    for kind, k in (("external", 25), ("internal", 8), ("staff", 3), ("test", 3)):
        for _ in range(k):
            pid = nid("p", "S")
            name = f"Sample Person {n['p']:04d}"
            people.append(dict(person_name=name, person_type=kind, first_seen_at=EVENT, first_touch_source="walk_in" if kind == "external" else "event_access", first_campaign_name=None, owner_name=OWNERS["T06"], person_id=pid, first_campaign_id=None, owner_id="T06"))
            admit(pid, name, None, None, None, "T06", gate_time())
    daily.append(daily[0]); hist.append(hist[0]); chk.append(chk[0])          # exact repeats, so de-duplication can be seen  # noqa: E702
    camp = [dict(campaign_name=c[1], channel=c[1].lower().replace(" ", "_"), target_audience="Synthetic sample", objective="Synthetic sample", owner_name=OWNERS[c[2]], created_at=pd.Timestamp("2025-01-15 09:00"),
                 planned_start_at=T0, planned_end_at=pd.Timestamp("2025-04-13 20:00"), campaign_id=c[0], owner_id=c[2]) for c in CAMPAIGNS]
    event = [dict(event_name="Synthetic sample fest", history_start=pd.Timestamp("2025-01-15"), history_end=pd.Timestamp("2025-04-20"), event_starts_at=EVENT, event_ends_at=pd.Timestamp("2025-04-13 20:00"), timezone="Asia/Kolkata", currency="INR", fictional=True)]
    tg = [dict(effective_at=pd.Timestamp(d), identified_external_people_goal=p, registration_goal=r, unique_external_visitors_goal=a, marketing_budget_inr=b, target_version=v) for d, p, r, a, b, v in
          (("2025-01-15 09:00", 700, 500, 350, 70000, "Sample launch plan"), ("2025-03-15 09:00", 800, 600, 420, 80000, "Sample revised plan"))]
    sheets = {"Read me": [dict(topic="Synthetic sample", description="Randomly generated. Not the RISA Labs workbook and not derived from it. Figures do not match the README or slides.")],
              "Event": event, "Targets": tg, "Campaigns": camp, "Daily Marketing": daily, "People": people, "Interest and Engagement": inter, "Registrations": regs, "Registration History": hist, "Check-ins": chk}
    sheets["Field guide"] = [dict(source_table=t, field=f, data_type="", meaning="") for t in sheets if t not in ("Read me",) for f in sheets[t][0]]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(OUT) as w:
        for name, rows in sheets.items():
            pd.DataFrame(rows).to_excel(w, sheet_name=name, index=False)
    print(OUT, {k: len(v) for k, v in sheets.items()})


if __name__ == "__main__":
    main()
