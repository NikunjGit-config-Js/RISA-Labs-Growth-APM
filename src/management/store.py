"""CRUD for every editable record. All writes validate input and leave an audit row."""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil

import pandas as pd

from src import config
from src.database import db
from src.ingestion import loader

TASK_STATUSES = ["To do", "In progress", "Blocked", "Done"]
PRIORITIES = ["High", "Medium", "Low"]
CAMPAIGN_STATUSES = ["planned", "live", "paused", "stopped", "completed", "rejected"]
EXPERIMENT_STATUSES = ["designed", "running", "concluded", "abandoned"]
OWNERS = ["Meera Iyer", "Arjun Verma", "Nisha Rao", "Dev Malhotra"]


class ValidationError(ValueError):
    pass


def _need(cond, msg):
    if not cond:
        raise ValidationError(msg)


def _text(v, name, limit=300, required=True):
    v = (str(v) if v is not None else "").strip()
    _need(v or not required, f"{name} is required")
    _need(len(v) <= limit, f"{name} must be {limit} characters or fewer")
    return v


def _day(v, name):
    try:
        return db.parse_day(v)
    except (ValueError, TypeError):
        raise ValidationError(f"{name} must be a valid date (YYYY-MM-DD)") from None


def _int(v, name, lo=0, hi=100_000_000):
    try:
        f = float(v)
        n = int(f)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be a number") from None
    _need(f == n, f"{name} must be a whole number")
    _need(lo <= n <= hi, f"{name} must be between {lo:,} and {hi:,}")
    return n


def log(con, entity, entity_id, action, detail="", reason="", actor="user"):
    con.execute("INSERT INTO decision_log (ts, entity, entity_id, action, detail, reason, actor) VALUES (?,?,?,?,?,?,?)",
                (db.now(), entity, str(entity_id), action, detail, reason, actor))


def fetch(sql, params=()):
    with db.app() as con:
        return db.rows(con, sql, params)


# ---------------------------------------------------------------- tasks
def create_task(title, owner, priority, due_date, description="", campaign="", evidence="", source="manual", status="To do") -> int:
    title = _text(title, "Title", 160)
    owner = _text(owner, "Owner", 80)
    _need(priority in PRIORITIES, f"Priority must be one of {PRIORITIES}")
    _need(status in TASK_STATUSES, f"Status must be one of {TASK_STATUSES}")
    due = _day(due_date, "Due date")
    with db.app() as con:
        cur = con.execute("""INSERT INTO tasks (title, description, campaign, owner, priority, status, due_date, source, evidence,
            created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                          (title, _text(description, "Description", 2000, False), _text(campaign, "Campaign", 120, False), owner,
                           priority, status, due, source, _text(evidence, "Evidence", 2000, False), db.now(), db.now()))
        log(con, "task", cur.lastrowid, "created", title, actor="ai copilot (user confirmed)" if source == "ai copilot" else "user")
        return cur.lastrowid


def update_task(task_id, **fields) -> None:
    allowed = {"title", "description", "campaign", "owner", "priority", "status", "due_date"}
    _need(set(fields) <= allowed, f"Unknown field(s): {set(fields) - allowed}")
    if "title" in fields:
        fields["title"] = _text(fields["title"], "Title", 160)
    if "owner" in fields:
        fields["owner"] = _text(fields["owner"], "Owner", 80)
    if "priority" in fields:
        _need(fields["priority"] in PRIORITIES, "Invalid priority")
    if "status" in fields:
        _need(fields["status"] in TASK_STATUSES, "Invalid status")
    if "due_date" in fields:
        fields["due_date"] = _day(fields["due_date"], "Due date")
    with db.app() as con:
        old = db.one(con, "SELECT * FROM tasks WHERE task_id=?", (task_id,))
        _need(old, f"Task {task_id} does not exist")
        ch = {k: v for k, v in fields.items() if str(old[k] or "") != str(v or "")}
        if not ch:
            return
        sets = ", ".join(f"{k}=?" for k in ch)
        con.execute(f"UPDATE tasks SET {sets}, updated_at=? WHERE task_id=?", (*ch.values(), db.now(), task_id))
        log(con, "task", task_id, "updated", "; ".join(f"{k}: {old[k]} -> {v}" for k, v in ch.items()))


def delete_task(task_id) -> None:
    with db.app() as con:
        old = db.one(con, "SELECT title FROM tasks WHERE task_id=?", (task_id,))
        _need(old, f"Task {task_id} does not exist")
        con.execute("DELETE FROM tasks WHERE task_id=?", (task_id,))
        log(con, "task", task_id, "deleted", old["title"])


def list_tasks(status=None, owner=None, campaign=None, overdue=False) -> list[dict]:
    q, p = "SELECT *, (due_date < ? AND status <> 'Done') AS overdue FROM tasks WHERE 1=1", [db.today()]
    for col, v in (("status", status), ("owner", owner), ("campaign", campaign)):
        if v:
            q += f" AND lower({col}) = lower(?)"
            p.append(v)
    if overdue:
        q += " AND due_date < ? AND status <> 'Done'"
        p.append(db.today())
    q += " ORDER BY (status='Done'), due_date, CASE priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END"
    return fetch(q, p)


# ---------------------------------------------------------------- plan campaigns
def list_plan_campaigns() -> list[dict]:
    return fetch("SELECT * FROM plan_campaigns ORDER BY (plan_campaign_id NOT LIKE 'P%'), plan_campaign_id")


def create_plan_campaign(name, owner, budget_inr, target_registrations, target_attendees, start_date, end_date, audience="",
                         objective="", benchmark_campaign_id=None, status="planned", notes="") -> str:
    name = _text(name, "Name", 120)
    start, end = _day(start_date, "Start date"), _day(end_date, "End date")
    _need(start <= end, "End date must be on or after the start date")
    _need(status in CAMPAIGN_STATUSES, "Invalid status")
    with db.app() as con:
        _need(not con.execute("SELECT 1 FROM plan_campaigns WHERE lower(name)=lower(?)", (name,)).fetchone(),
              f"A campaign called '{name}' already exists")
        n = con.execute("SELECT COUNT(*) FROM plan_campaigns WHERE plan_campaign_id LIKE 'U%'").fetchone()[0]
        pid = f"U{n + 1}"
        while con.execute("SELECT 1 FROM plan_campaigns WHERE plan_campaign_id=?", (pid,)).fetchone():
            n += 1
            pid = f"U{n + 1}"
        con.execute("""INSERT INTO plan_campaigns (plan_campaign_id, name, kind, audience, objective, owner, status, decision, budget_inr,
            target_registrations, target_attendees, start_date, end_date, benchmark_campaign_id, notes, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (pid, name, "acquisition", _text(audience, "Audience", 300, False), _text(objective, "Objective", 300, False),
                     _text(owner, "Owner", 80), status, "PILOT", _int(budget_inr, "Budget"), _int(target_registrations, "Target registrations"),
                     _int(target_attendees, "Target attendees"), start, end, benchmark_campaign_id or None,
                     _text(notes, "Notes", 1000, False), db.now(), db.now()))
        log(con, "campaign", pid, "created", f"{name}, budget INR {int(budget_inr):,}")
        return pid


def update_plan_campaign(pid, reason="", **fields) -> list[str]:
    allowed = {"name", "audience", "objective", "owner", "status", "decision", "budget_inr", "target_registrations",
               "target_attendees", "start_date", "end_date", "benchmark_campaign_id", "notes"}
    _need(set(fields) <= allowed, f"Unknown field(s): {set(fields) - allowed}")
    for k in ("name", "owner"):
        if k in fields:
            fields[k] = _text(fields[k], k.title(), 120)
    for k in ("budget_inr", "target_registrations", "target_attendees"):
        if k in fields:
            fields[k] = _int(fields[k], k.replace("_", " "))
    if "status" in fields:
        _need(fields["status"] in CAMPAIGN_STATUSES, "Invalid status")
    for k in ("start_date", "end_date"):
        if k in fields:
            fields[k] = _day(fields[k], k.replace("_", " "))
    with db.app() as con:
        old = db.one(con, "SELECT * FROM plan_campaigns WHERE plan_campaign_id=?", (pid,))
        _need(old, f"Campaign {pid} does not exist")
        s, e = fields.get("start_date", old["start_date"]), fields.get("end_date", old["end_date"])
        _need(not s or not e or s <= e, "End date must be on or after the start date")
        ch = {k: v for k, v in fields.items() if str(old[k] if old[k] is not None else "") != str(v if v is not None else "")}
        if not ch:
            return []
        con.execute(f"UPDATE plan_campaigns SET {', '.join(f'{k}=?' for k in ch)}, updated_at=? WHERE plan_campaign_id=?",
                    (*ch.values(), db.now(), pid))
        msg = [f"{k}: {old[k]} -> {v}" for k, v in ch.items()]
        log(con, "campaign", pid, "updated", "; ".join(msg), reason)
        return msg


def delete_plan_campaign(pid) -> None:
    _need(str(pid).startswith("U"), "Seed campaigns cannot be deleted. Set the status to stopped or rejected instead.")
    with db.app() as con:
        old = db.one(con, "SELECT name FROM plan_campaigns WHERE plan_campaign_id=?", (pid,))
        _need(old, "Campaign does not exist")
        con.execute("DELETE FROM plan_updates WHERE plan_campaign_id=?", (pid,))
        con.execute("DELETE FROM experiments WHERE plan_campaign_id=?", (pid,))
        con.execute("DELETE FROM plan_campaigns WHERE plan_campaign_id=?", (pid,))
        log(con, "campaign", pid, "deleted", old["name"])


# ---------------------------------------------------------------- performance updates
def add_update(pid, week_start, spend_inr=0, reported_reach=0, registrations=0, confirmed=0, cancelled=0, source="manual", note="") -> int:
    vals = {k: _int(v, k.replace("_", " "), lo=-10_000_000 if k == "spend_inr" else 0) for k, v in
            dict(spend_inr=spend_inr, reported_reach=reported_reach, registrations=registrations, confirmed=confirmed, cancelled=cancelled).items()}
    _need(vals["confirmed"] + vals["cancelled"] <= vals["registrations"] or vals["registrations"] == 0,
          "Confirmed + cancelled cannot exceed registrations in the same update")
    week = _day(week_start, "Week start")
    with db.app() as con:
        _need(con.execute("SELECT 1 FROM plan_campaigns WHERE plan_campaign_id=?", (pid,)).fetchone(), f"Campaign {pid} does not exist")
        cur = con.execute("""INSERT INTO plan_updates (plan_campaign_id, week_start, spend_inr, reported_reach, registrations, confirmed,
            cancelled, source, note, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                          (pid, week, vals["spend_inr"], vals["reported_reach"], vals["registrations"], vals["confirmed"], vals["cancelled"],
                           source, _text(note, "Note", 300, False), db.now()))
        log(con, "performance update", pid, "added", f"week {week}: {vals['registrations']} regs, INR {vals['spend_inr']:,}", actor=source)
        return cur.lastrowid


def delete_update(update_id) -> None:
    with db.app() as con:
        con.execute("DELETE FROM plan_updates WHERE update_id=?", (update_id,))
        log(con, "performance update", update_id, "deleted")


def import_updates_csv(file) -> int:
    df = pd.read_csv(file)
    need = {"plan_campaign_id", "week_start", "spend_inr", "registrations", "confirmed"}
    _need(need <= set(df.columns), f"CSV needs columns: {', '.join(sorted(need))}")
    n = 0
    for r in df.fillna(0).to_dict("records"):
        add_update(r["plan_campaign_id"], r["week_start"], r["spend_inr"], r.get("reported_reach", 0), r["registrations"], r["confirmed"],
                   r.get("cancelled", 0), source="import")
        n += 1
    return n


# ---------------------------------------------------------------- experiments
def list_experiments() -> list[dict]:
    return fetch("""SELECT e.*, p.name AS campaign_name FROM experiments e JOIN plan_campaigns p USING(plan_campaign_id) ORDER BY experiment_id""")


def create_experiment(pid, name, hypothesis, primary_metric, design, min_days, min_sample_per_arm, min_lift_pp, **kw) -> str:
    _need(design in ("randomized", "observational pilot"), "Invalid design")
    with db.app() as con:
        n = con.execute("SELECT COUNT(*) FROM experiments").fetchone()[0]
        eid = f"E{n + 1}"
        while con.execute("SELECT 1 FROM experiments WHERE experiment_id=?", (eid,)).fetchone():
            n += 1
            eid = f"E{n + 1}"
        con.execute("""INSERT INTO experiments (experiment_id, plan_campaign_id, name, design, hypothesis, population, unit, control,
            treatment, primary_metric, guardrail, min_days, min_sample_per_arm, scale_rule, change_rule, stop_rule, status, min_lift_pp, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (eid, pid, _text(name, "Name", 160), design, _text(hypothesis, "Hypothesis", 1000), kw.get("population", ""), kw.get("unit", ""),
                     kw.get("control", ""), kw.get("treatment", ""), _text(primary_metric, "Primary metric", 200), kw.get("guardrail", ""),
                     _int(min_days, "Minimum days", 1, 365), _int(min_sample_per_arm, "Minimum sample per arm", 1), kw.get("scale_rule", ""),
                     kw.get("change_rule", ""), kw.get("stop_rule", ""), kw.get("status", "designed"), float(min_lift_pp), db.now()))
        log(con, "experiment", eid, "created", name)
        return eid


def record_result(eid, control_n, control_x, treatment_n, treatment_x, status="running", conclusion="", result_source="manual") -> None:
    cn, cx, tn, tx = (_int(v, k) for v, k in ((control_n, "Control sample"), (control_x, "Control successes"),
                                             (treatment_n, "Treatment sample"), (treatment_x, "Treatment successes")))
    _need(cx <= cn and tx <= tn, "Successes cannot exceed the sample size")
    _need(status in EXPERIMENT_STATUSES, "Invalid status")
    with db.app() as con:
        _need(con.execute("SELECT 1 FROM experiments WHERE experiment_id=?", (eid,)).fetchone(), "Experiment does not exist")
        con.execute("""UPDATE experiments SET control_n=?, control_x=?, treatment_n=?, treatment_x=?, status=?, conclusion=?,
            result_source=?, updated_at=? WHERE experiment_id=?""", (cn, cx, tn, tx, status, conclusion, result_source, db.now(), eid))
        log(con, "experiment", eid, "result recorded", f"control {cx}/{cn}, treatment {tx}/{tn}, status {status}", conclusion)


def experiment_readout(e: dict) -> dict:
    """Difference in proportions with a 95% interval. Sample size is checked before any verdict."""
    cn, tn = e.get("control_n") or 0, e.get("treatment_n") or 0
    if cn == 0 or tn == 0:
        return {"verdict": "NOT STARTED", "detail": "No results recorded."}
    p1, p2 = e["control_x"] / cn, e["treatment_x"] / tn
    diff = p2 - p1
    se = (p1 * (1 - p1) / cn + p2 * (1 - p2) / tn) ** 0.5
    lo, hi = diff - 1.96 * se, diff + 1.96 * se
    need, lift = e["min_sample_per_arm"] or 0, (e["min_lift_pp"] or 0) / 100
    base = {"control_rate": p1, "treatment_rate": p2, "diff_pp": diff * 100, "ci_low_pp": lo * 100, "ci_high_pp": hi * 100,
            "sample_ok": min(cn, tn) >= need}
    causal = "Randomised, so the difference can be read as the effect of the treatment." if e["design"] == "randomized" else \
        "Observational pilot: the difference may reflect who was in each group, not the treatment."
    if not base["sample_ok"]:
        v, d = "CHANGE", f"Insufficient evidence: smallest arm is {min(cn, tn):,} of the {need:,} needed. Keep running, do not scale."
        causal = "" if e["design"] == "randomized" else causal
    elif lo > 0 and diff >= lift:
        v, d = "SCALE", f"Lift of {diff * 100:.1f}pp meets the {lift * 100:.1f}pp threshold and the 95% interval excludes zero."
    elif hi < lift:
        v, d = "STOP", f"Even the top of the 95% interval ({hi * 100:.1f}pp) is below the {lift * 100:.1f}pp needed."
    else:
        v, d = "CHANGE", f"Lift of {diff * 100:.1f}pp is not conclusive (95% interval {lo * 100:.1f} to {hi * 100:.1f}pp)."
    return {**base, "verdict": v, "detail": f"{d} {causal}".strip()}


# ---------------------------------------------------------------- historical overlays (source stays untouched)
def add_adjustment(campaign_id, activity_date, reason, **deltas) -> int:
    cols = ["impressions", "clicks", "reported_reach", "landing_page_sessions", "registration_starts", "marketing_spend_inr"]
    _need(set(deltas) <= set(cols), "Unknown field")
    vals = [_int(deltas.get(c, 0), c.replace("_", " "), lo=-100_000_000) for c in cols]
    _need(any(vals), "Enter at least one non-zero change")
    reason = _text(reason, "Reason", 300)
    day = _day(activity_date, "Date")
    with db.app() as con:
        cur = con.execute(f"INSERT INTO hist_adjustments (campaign_id, activity_date, {', '.join(cols)}, reason, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                          (campaign_id, day, *vals, reason, db.now()))
        log(con, "historical adjustment", cur.lastrowid, "added", f"{campaign_id} {day} " +
            ", ".join(f"{c} {v:+,}" for c, v in zip(cols, vals) if v), reason)
        return cur.lastrowid


def remove_adjustment(adj_id) -> None:
    with db.app() as con:
        con.execute("UPDATE hist_adjustments SET active=0 WHERE adj_id=?", (adj_id,))
        log(con, "historical adjustment", adj_id, "removed")


def add_target_override(effective_date, people_goal, reg_goal, attendee_goal, budget, label) -> int:
    day = _day(effective_date, "Effective date")
    with db.app() as con:
        cur = con.execute("""INSERT INTO target_overrides (effective_at, identified_external_people_goal, registration_goal,
            unique_external_visitors_goal, marketing_budget_inr, target_version, created_at) VALUES (?,?,?,?,?,?,?)""",
                          (f"{day} 09:00:00", _int(people_goal, "People goal", 1), _int(reg_goal, "Registration goal", 1),
                           _int(attendee_goal, "Attendee goal", 1), _int(budget, "Budget", 1), _text(label, "Label", 80), db.now()))
        log(con, "target version", cur.lastrowid, "added", f"{label}: attendees {attendee_goal}, budget INR {int(budget):,}, from {day}")
        return cur.lastrowid


def remove_target_override(oid) -> None:
    with db.app() as con:
        con.execute("UPDATE target_overrides SET active=0 WHERE override_id=?", (oid,))
        log(con, "target version", oid, "removed")


# ---------------------------------------------------------------- datasets
def import_dataset(src_path, label) -> tuple[str, dict]:
    """Validate and load a changed workbook next to the original. The original is never replaced."""
    label = _text(label, "Label", 80)
    ds = "imp_" + dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    config.IMPORTS.mkdir(parents=True, exist_ok=True)
    dest = config.IMPORTS / f"{ds}.xlsx"
    shutil.copyfile(src_path, dest)
    try:
        report = loader.build_source_db(dest, ds, label)
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    with db.app() as con:
        con.execute("INSERT INTO datasets VALUES (?,?,?,?)", (ds, label, dest.name, db.now()))
        log(con, "dataset", ds, "imported", label)
    return ds, report


def list_datasets() -> list[dict]:
    return [{"dataset_id": "original", "label": config.base_label()}] + \
        [d for d in fetch("SELECT dataset_id, label FROM datasets ORDER BY created_at") if config.source_db_path(d["dataset_id"]).exists()]


def activate_dataset(ds) -> None:
    _need(re.fullmatch(r"original|imp_[0-9_]+", ds) and config.source_db_path(ds).exists(), "Unknown dataset")
    db.set_setting("active_dataset", ds)
    with db.app() as con:
        log(con, "dataset", ds, "activated")


# ---------------------------------------------------------------- copilot proposals (nothing is written until confirmed)
def create_proposal(kind, payload) -> int:
    with db.app() as con:
        return con.execute("INSERT INTO proposals (kind, payload, status, created_at) VALUES (?,?,'pending',?)",
                           (kind, json.dumps(payload), db.now())).lastrowid


def pending_proposals() -> list[dict]:
    out = fetch("SELECT * FROM proposals WHERE status='pending' ORDER BY proposal_id")
    for r in out:
        r["payload"] = json.loads(r["payload"])
    return out


def confirm_proposal(proposal_id, edits: dict | None = None):
    with db.app() as con:
        row = db.one(con, "SELECT * FROM proposals WHERE proposal_id=?", (proposal_id,))
    _need(row, "Proposal does not exist")
    _need(row["status"] == "pending", f"Proposal is already {row['status']}")
    p = {**json.loads(row["payload"]), **(edits or {})}
    if row["kind"] == "task":
        rid = create_task(p["title"], p["owner"], p["priority"], p["due_date"], p.get("description", ""), p.get("campaign", ""),
                          p.get("evidence", ""), source="ai copilot")
    elif row["kind"] == "plan_change":
        update_plan_campaign(p["plan_campaign_id"], reason=p.get("reason", "") + " (copilot proposal, user confirmed)", **p["changes"])
        rid = p["plan_campaign_id"]
    else:
        raise ValidationError("Unknown proposal kind")
    with db.app() as con:
        con.execute("UPDATE proposals SET status='confirmed', result_id=?, resolved_at=? WHERE proposal_id=?", (str(rid), db.now(), proposal_id))
    return rid


def reject_proposal(proposal_id) -> None:
    with db.app() as con:
        con.execute("UPDATE proposals SET status='rejected', resolved_at=? WHERE proposal_id=? AND status='pending'", (db.now(), proposal_id))
        log(con, "proposal", proposal_id, "rejected")
