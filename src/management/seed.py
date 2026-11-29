"""First-run content for the Delhi 2027 plan. Simulated rows are labelled as such."""
from __future__ import annotations

from src.database import db
from src.forecasting import growth_model as gm

AUDIENCE = {
    "P1": "Societies, competition teams and their supporters at 36 partner colleges",
    "P2": "Friends of people who already registered (squads of 4)",
    "P3": "Students at 24 campuses without a League partner, plus PG and hostel clusters",
    "P4": "Everyone already registered, waitlisted or part-way through the form",
    "P5": "Broad 18-25 social audience in Delhi NCR",
    "B1": "People searching for fest information",
    "B2": "Student interest and city community groups",
}
OBJECTIVE = {
    "P1": "Run prelims on campus; finals only at the fest. College leaderboard scored on verified check-ins",
    "P2": "Squad Pass benefits unlock only when 3 of 4 friends check in",
    "P3": "Pay captains per verified check-in, never per sign-up",
    "P4": "Reconfirm, book a day slot, send metro plan, release waitlist into expected no-show seats",
    "P5": "Flat-fee creators and broad paid social for reach",
    "B1": "Help information seekers complete registration",
    "B2": "Nurture communities without over-contacting people",
}
DECISION = {"P1": "DOUBLE DOWN", "P2": "DOUBLE DOWN", "P3": "PILOT, then scale at Gate 1", "P4": "ALWAYS ON (conversion)", "P5": "REJECT",
            "B1": "MAINTAIN", "B2": "MAINTAIN"}

# (spend, reach, registrations, confirmed, cancelled) for four SIMULATED weeks from 11 Jan 2027.
SIM_WEEKS = ["2027-01-11", "2027-01-18", "2027-01-25", "2027-02-01"]
SIM = {
    "P1": [(9000, 21000, 62, 50, 1), (12000, 33000, 148, 128, 3), (13000, 41000, 186, 164, 4), (14000, 44000, 205, 184, 5)],
    "P2": [(1500, 4000, 14, 11, 0), (2500, 6000, 28, 24, 1), (3500, 7500, 37, 32, 1), (3500, 8000, 43, 37, 2)],
    "P3": [(9000, 9000, 36, 26, 2), (11000, 13000, 66, 49, 4), (12000, 14000, 74, 56, 5), (12000, 15000, 79, 60, 6)],
    "B1": [(1500, 3500, 12, 10, 0), (2000, 4200, 17, 15, 1), (2000, 4400, 19, 17, 1), (2000, 4500, 21, 18, 1)],
    "B2": [(2000, 4000, 9, 7, 0), (2500, 6000, 16, 13, 1), (3000, 7000, 19, 16, 1), (3000, 7200, 22, 19, 1)],
}

EXPERIMENTS = [
    dict(eid="E1", pid="P1", name="League wave order: early vs late campuses", design="randomized", min_days=21, n=18, lift=0.0,
         hypothesis="Campuses that host a prelim generate more confirmed registrations per 1,000 students than campuses that do not (yet).",
         population="36 partner colleges", unit="College (cluster)", control="18 colleges whose prelim runs after Gate 1",
         treatment="18 colleges whose prelim runs before Gate 1", metric="Colleges with 25+ confirmed registrations by Gate 1",
         guard="No venue or safety incident; duplicate identities < 3%",
         scale="Gate 1: >= 30 confirmed per active college and <= INR 100 per confirmed. Gate 2 (INR 1,85,000): <= INR 118", change="15-29 per college, or INR 100-130: fix the format, hold the money",
         stop="< 15 per college after 21 days, or > INR 130 per confirmed"),
    dict(eid="E2", pid="P2", name="Squad Pass vs single referral link", design="randomized", min_days=14, n=610, lift=5.0,
         hypothesis="A squad benefit that unlocks on check-in lifts registrants who bring a friend from 14% to at least 19%.",
         population="New registrants", unit="Registrant", control="Single referral link", treatment="Squad Pass (unlock when 3 of 4 check in)",
         metric="Registrants who bring at least one confirmed friend", guard="Duplicate or self-referral rate < 3%; opt-outs < 8%",
         scale="k >= 0.20, lift >= 5pp with the 95% interval above 0, fraud < 3%", change="k 0.143-0.20: change the perk, not the budget",
         stop="k < 0.143 after 610 per arm, top of interval < 5pp, or fraud > 5%"),
    dict(eid="E3", pid="P3", name="Pay per check-in vs pay per registration", design="randomized", min_days=21, n=440, lift=8.0,
         hypothesis="Paying captains on check-in raises registration-to-confirmed slot booking versus paying on sign-up.",
         population="24 ambassador campuses", unit="Campus (cluster), read at registrant level with design effect 1.8",
         control="12 campuses paid per registration", treatment="12 campuses paid per verified check-in",
         metric="Registrants who confirm and book a day slot", guard="Registrations per captain not below 60% of control",
         scale="Cost per confirmed <= INR 99 and confirm rate >= 88%, with lift >= 8pp", change="INR 99-116 per confirmed: raise the check-in fee, drop the slowest third of captains",
         stop="> INR 116 per confirmed at Gate 1, or confirm rate < 70%"),
    dict(eid="E4", pid="P4", name="Reconfirm + slot booking vs standard email", design="randomized", min_days=10, n=1020, lift=5.0,
         hypothesis="Asking people to pick a day slot and travel plan raises confirmed-to-attended from 77% to at least 82%.",
         population="Registrants of the February League prelims, then all confirmed registrants", unit="Registrant", control="Standard reminder email", treatment="Reconfirm, slot, metro plan on WhatsApp",
         metric="Confirmed registrants who attend", guard="Opt-out < 8%; peak-day share <= 60%",
         scale="Lift >= 5pp, or T-7 reconfirm rate >= 70%", change="T-7 reconfirm 50-69%: add captain phone calls for the bottom colleges",
         stop="T-7 reconfirm < 50% in test week: drop the messages, release more waitlist seats"),
    dict(eid="E5", pid="P5", name="Kill-test: retargeting only (unfunded)", design="observational pilot", min_days=10, n=200, lift=0.0,
         hypothesis="Retargeting people who started but did not finish a registration can reach INR 90 per confirmed. Broad reach cannot.",
         population="Form abandoners", unit="Registrant", control="2025 paid social benchmark", treatment="INR 30,000 retargeting only, from contingency",
         metric="Confirmed registrations per rupee", guard="Opt-out < 8%", scale="Cost per confirmed <= INR 90 with 200+ registrations",
         change="INR 90-135: one creative change, no new money", stop="> INR 135 per confirmed, or confirm rate < 60% at 100 registrations"),
]

TASKS = [
    ("Confirm venue, safe occupancy and police NOC", "Venue occupancy of 3,000 is an assumption. Get it in writing before any target is announced.", "Show-Up Engine", "Arjun Verma", "High", "In progress", "2026-12-15"),
    ("Shortlist 36 League colleges and named faculty contacts", "Rank by society strength and metro distance.", "Road-to-Fest League", "Meera Iyer", "High", "To do", "2026-12-11"),
    ("Draft pay-per-check-in captain agreement", "Include fraud clause: payment only on verified unique external check-in.", "Pay-per-Check-in Ambassadors", "Meera Iyer", "High", "To do", "2026-11-27"),
    ("Build Squad Pass unlock logic", "Unlock when 3 of 4 unique people check in. Block duplicate phone and ID.", "Bring Your Squad", "Dev Malhotra", "High", "To do", "2026-12-20"),
    ("Set up QR check-in with unique-person de-duplication", "Pending or unverified scans must never count toward attendance.", "Show-Up Engine", "Arjun Verma", "High", "To do", "2027-01-05"),
    ("Write opt-out and contact-frequency policy", "Paid Social had a 12% opt-out rate in 2025.", "Community Groups (always-on)", "Nisha Rao", "Medium", "To do", "2027-01-08"),
    ("Baseline dashboard review with all owners", "Agree Gate 1 thresholds before launch.", "", "Dev Malhotra", "Medium", "Done", "2026-11-24"),
]


def seed_if_empty() -> None:
    with db.app() as con:
        if con.execute("SELECT COUNT(*) FROM plan_campaigns").fetchone()[0]:
            return
    cfg = gm.load_config()
    base = gm.run("Base", cfg)
    rows = {r["id"]: r for r in base["channels"]}
    contrib = {c["id"]: c for c in base["contributions"]}
    ev = cfg["event"]
    with db.app() as con:
        for i, ch in enumerate(cfg["channels"], 1):
            r = rows.get(ch["id"])
            rejected = ch["kind"] == "rejected"
            regs = round(r["registrations"]) if r and not rejected else 0
            att = round(contrib[ch["id"]]["attendees"]) if ch["id"] in contrib and not rejected else 0
            con.execute("""INSERT INTO plan_campaigns (plan_campaign_id, name, kind, strategy_rank, audience, objective, owner, status,
                decision, budget_inr, target_registrations, target_attendees, start_date, end_date, benchmark_campaign_id, notes,
                created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (ch["id"], ch["name"], ch["kind"], i if ch["id"].startswith("P") else None, AUDIENCE[ch["id"]], OBJECTIVE[ch["id"]],
                         ch["owner"], "rejected" if rejected else "planned", DECISION[ch["id"]], ch["budget"], regs, att,
                         ev["campaign_start"], ev["end"], ch["benchmark"], "", db.now(), db.now()))
        for e in EXPERIMENTS:
            con.execute("""INSERT INTO experiments (experiment_id, plan_campaign_id, name, design, hypothesis, population, unit, control,
                treatment, primary_metric, guardrail, min_days, min_sample_per_arm, scale_rule, change_rule, stop_rule, status, min_lift_pp,
                updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (e["eid"], e["pid"], e["name"], e["design"], e["hypothesis"], e["population"], e["unit"], e["control"], e["treatment"],
                         e["metric"], e["guard"], e["min_days"], e["n"], e["scale"], e["change"], e["stop"], "designed", e["lift"], db.now()))
        for t, d, c, o, p, s, due in TASKS:
            con.execute("""INSERT INTO tasks (title, description, campaign, owner, priority, status, due_date, source, evidence, created_at,
                updated_at) VALUES (?,?,?,?,?,?,?,'seed plan','',?,?)""", (t, d, c, o, p, s, due, db.now(), db.now()))
        con.execute("INSERT INTO decision_log (ts, entity, entity_id, action, detail, reason, actor) VALUES (?,?,?,?,?,?,?)",
                    (db.now(), "plan", "delhi_2027", "seeded", "Delhi 2027 plan created from data/scenarios/delhi_2027.json", "", "system"))
    load_simulation()


def load_simulation() -> int:
    clear_simulation()
    n = 0
    with db.app() as con:
        for pid, weeks in SIM.items():
            for week, (spend, reach, regs, conf, canc) in zip(SIM_WEEKS, weeks):
                con.execute("""INSERT INTO plan_updates (plan_campaign_id, week_start, spend_inr, reported_reach, registrations, confirmed,
                    cancelled, source, note, created_at) VALUES (?,?,?,?,?,?,?,'simulated','Simulated pre-launch rehearsal data',?)""",
                            (pid, week, spend, reach, regs, conf, canc, db.now()))
                n += 1
        con.execute("""UPDATE experiments SET control_n=318, control_x=45, treatment_n=321, treatment_x=62, status='running',
            result_source='simulated', conclusion='Simulated rehearsal result' WHERE experiment_id='E2'""")
    return n


def clear_simulation() -> None:
    with db.app() as con:
        con.execute("DELETE FROM plan_updates WHERE source='simulated'")
        con.execute("""UPDATE experiments SET control_n=NULL, control_x=NULL, treatment_n=NULL, treatment_x=NULL, status='designed',
            result_source=NULL, conclusion=NULL WHERE result_source='simulated'""")


def reset_plan() -> None:
    """Return the editable plan to its first-run state. Source data is not touched."""
    with db.app() as con:
        for t in ("plan_updates", "experiments", "plan_campaigns", "tasks", "scenario_overrides", "saved_scenarios", "proposals",
                  "hist_adjustments", "target_overrides", "chat_messages", "decision_log"):
            con.execute(f"DELETE FROM {t}")
    seed_if_empty()
