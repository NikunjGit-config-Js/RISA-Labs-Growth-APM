"""Deterministic historical metrics. Every function takes a snapshot connection.

North Star: unique external people with at least one admitted + verified
admission record. Registrations, reach and clicks are supporting measures.
"""
from __future__ import annotations

import datetime as dt

from src import config
from src.database import db

DEFINITIONS = {
    "reported_reach": "Sum of daily platform-reported reach. The same person can be counted on many days and in many campaigns, so this is NOT unique people.",
    "impressions": "Anonymous impression events, not people.",
    "clicks": "Anonymous click events, not people and not registrations.",
    "landing_page_sessions": "Anonymous sessions including repeat visits, not unique people.",
    "identified_people": "Distinct external person_ids first seen on or before the snapshot date (walk-ins included in totals, not attributed to a campaign).",
    "registrations": "Distinct external people with at least one registration on or before the snapshot date.",
    "confirmed": "External registrants whose latest eligible status is confirmed.",
    "cancelled": "External registrants whose latest eligible status is cancelled.",
    "attendees": "North Star. Distinct external people with at least one admitted + verified admission record.",
    "spend_inr": "Net posted marketing ledger amount (debits minus credits) up to the snapshot date, whole INR.",
    "cost_per_registration": "Net spend / registrations.",
    "cost_per_attendee": "Net spend / verified external attendees. Portfolio figure includes walk-ins in the denominator unless stated.",
    "people_to_registration": "Registrations / identified people of the same campaign.",
    "confirm_rate": "Confirmed / registrations.",
    "show_rate": "Attendees with a registration / confirmed.",
    "registration_to_attendance": "Attendees with a registration / registrations.",
    "budget_utilisation": "Net spend / approved budget of the latest eligible target version.",
    "opt_out_rate": "Identified people of the campaign who opted out / identified people.",
}


def div(a, b):
    return a / b if b else None


def day_add(day: str, n: int) -> str:
    return (dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()


def with_rates(r: dict) -> dict:
    r = dict(r)
    r["people_to_registration"] = div(r["registrations"], r["identified_people"])
    r["confirm_rate"] = div(r["confirmed"], r["registrations"])
    r["cancel_rate"] = div(r["cancelled"], r["registrations"])
    reg_att = r.get("registered_attendees", r["attendees"])
    r["show_rate"] = div(reg_att, r["confirmed"])
    r["registration_to_attendance"] = div(reg_att, r["registrations"])
    r["click_through_rate"] = div(r["clicks"], r["impressions"])
    r["cost_per_registration"] = div(r["spend_inr"], r["registrations"])
    r["cost_per_confirmed"] = div(r["spend_inr"], r["confirmed"])
    r["cost_per_attendee"] = div(r["spend_inr"], r["attendees"])
    r["confirmed_no_shows"] = r["confirmed"] - reg_att if reg_att else None
    return r


def campaign_table(con) -> list[dict]:
    opt = {r["campaign_id"]: r["n"] for r in con.execute(
        "SELECT campaign_id, COUNT(DISTINCT person_id) n FROM interactions WHERE event_type='opted_out' GROUP BY 1")}
    out = []
    for r in db.rows(con, "SELECT * FROM campaign_metrics ORDER BY campaign_id"):
        r = with_rates(r)
        r["opted_out"] = opt.get(r["campaign_id"], 0)
        r["opt_out_rate"] = div(r["opted_out"], r["identified_people"])
        out.append(r)
    return out


def funnel(con) -> dict:
    t = db.one(con, """SELECT SUM(impressions) impressions, SUM(reported_reach) reported_reach, SUM(clicks) clicks,
        SUM(landing_page_sessions) landing_page_sessions, SUM(registration_starts) registration_starts,
        SUM(spend_inr) spend_inr FROM campaign_metrics""")
    t = {k: v or 0 for k, v in t.items()}
    t["identified_people"] = con.execute("SELECT COUNT(*) FROM people WHERE person_type='external'").fetchone()[0]
    st = {r["status"]: r["n"] for r in con.execute("SELECT status, COUNT(*) n FROM person_status GROUP BY 1")}
    for s in ("confirmed", "cancelled", "waitlisted", "interested"):
        t[s] = st.get(s, 0)
    t["registrations"] = sum(st.values())
    a = {r["entry_type"]: r["n"] for r in con.execute("SELECT entry_type, COUNT(*) n FROM verified_attendees GROUP BY 1")}
    t["registered_attendees"] = a.get("registered", 0)
    t["walk_in_attendees"] = a.get("walk-in (no registration)", 0)
    t["attendees"] = t["registered_attendees"] + t["walk_in_attendees"]
    return with_rates(t)


def target_status(con, as_of: str) -> dict:
    t, f = db.one(con, "SELECT * FROM current_target"), funnel(con)
    if not t:
        return {"as_of": as_of, "available": False}
    pairs = [("identified_people", "identified_external_people_goal"), ("registrations", "registration_goal"),
             ("attendees", "unique_external_visitors_goal")]
    return {"as_of": as_of, "available": True, "target_version": t["target_version"], "effective_at": t["effective_at"],
            "origin": t["origin"], "event_started": as_of >= config.EVENT_START,
            "goals": {k: {"actual": f[k], "goal": t[g], "achievement": div(f[k], t[g]), "gap": t[g] - f[k]} for k, g in pairs},
            "budget_inr": t["marketing_budget_inr"]}


def budget_status(con, as_of: str) -> dict:
    t, f = db.one(con, "SELECT * FROM current_target"), funnel(con)
    budget = t.get("marketing_budget_inr")
    last = con.execute("SELECT SUM(marketing_spend_inr) FROM daily_marketing WHERE activity_date > ?",
                       (day_add(as_of, -14),)).fetchone()[0] or 0
    credits = con.execute("SELECT COALESCE(SUM(marketing_spend_inr),0), COUNT(*) FROM daily_marketing WHERE marketing_spend_inr<0").fetchone()
    return {"as_of": as_of, "approved_budget_inr": budget, "target_version": t.get("target_version"), "net_spend_inr": f["spend_inr"],
            "remaining_inr": budget - f["spend_inr"] if budget is not None else None,
            "budget_utilisation": div(f["spend_inr"], budget), "spend_last_14_days_inr": last,
            "credits_included_inr": credits[0], "credit_rows": credits[1],
            "by_campaign": [{"campaign_id": r["campaign_id"], "campaign_name": r["campaign_name"], "spend_inr": r["spend_inr"],
                             "share_of_spend": div(r["spend_inr"], f["spend_inr"])} for r in campaign_table(con)],
            "note": "The source has one portfolio budget. It does not contain per-campaign budgets."}


def registration_status(con, as_of: str) -> dict:
    f = funnel(con)
    rec = con.execute("""SELECT COUNT(*) FROM (SELECT registration_id FROM registration_history h
        WHERE status='confirmed' AND EXISTS (SELECT 1 FROM registration_history x WHERE x.registration_id=h.registration_id
        AND x.status='cancelled' AND x.effective_at < h.effective_at) GROUP BY registration_id)""").fetchone()[0]
    wl = con.execute("""SELECT COUNT(DISTINCT h.registration_id) FROM registration_history h JOIN registration_status s USING(registration_id)
        WHERE h.status='waitlisted' AND s.status='confirmed' AND s.person_type='external'""").fetchone()[0]
    return {"as_of": as_of, "external_registrants": f["registrations"], "confirmed": f["confirmed"], "cancelled": f["cancelled"],
            "waitlisted": f["waitlisted"], "interested_not_confirmed": f["interested"], "confirm_rate": f["confirm_rate"],
            "cancel_rate": f["cancel_rate"], "reconfirmed_after_cancelling": rec, "external_waitlisted_later_confirmed": wl,
            "by_campaign": db.rows(con, """SELECT campaign_name, registrations, confirmed, cancelled, waitlisted, interested
                                           FROM campaign_metrics ORDER BY registrations DESC""")}


def attendance(con, as_of: str) -> dict:
    f = funnel(con)
    by_day = db.rows(con, """SELECT substr(c.occurred_at,1,10) AS day, COUNT(DISTINCT c.person_id) AS unique_external_present
        FROM checkins c JOIN people p USING(person_id) WHERE p.person_type='external' AND c.result='admitted'
        AND c.verification='verified' GROUP BY 1""")
    multi = con.execute("SELECT COUNT(*) FROM verified_attendees WHERE days_attended > 1").fetchone()[0]
    ex = db.one(con, """SELECT SUM(c.result='denied') AS denied_records, SUM(c.result='pending') AS pending_records,
        SUM(p.person_type<>'external' AND c.result='admitted' AND c.verification='verified') AS non_external_admissions,
        COUNT(*) AS admission_observations FROM checkins c JOIN people p USING(person_id)""")
    return {"as_of": as_of, "unique_verified_external_attendees": f["attendees"], "registered": f["registered_attendees"],
            "walk_ins": f["walk_in_attendees"], "by_day": by_day, "people_present_on_more_than_one_day": multi,
            "do_not_add": "Daily counts overlap (some people came on more than one day) and walk-ins are already inside the total and the daily counts. "
                          "Total = registered + walk_ins.", "excluded_records": ex, "show_rate": f["show_rate"],
            "note": "The event opens 2025-04-12. Before that date attendance is zero by definition, not by failure."
            if as_of < config.EVENT_START else None}


def timeseries(con, grain: str = "week", campaign_id: str | None = None) -> list[dict]:
    """Flows per period: spend, clicks, people, registrations, attendees (of those registrants, when known)."""
    key = {"day": "{c}", "week": "date({c}, '-6 days', 'weekday 1')"}[grain]
    flt, p = ("AND campaign_id = :c", {"c": campaign_id}) if campaign_id else ("", {})
    pflt = "AND first_campaign_id = :c" if campaign_id else ""
    out: dict = {}

    def add(sql, cols):
        for r in con.execute(sql, p):
            row = out.setdefault(r["k"], {"period": r["k"], "spend_inr": 0, "reported_reach": 0, "clicks": 0,
                                          "new_people": 0, "registrations": 0, "registrants_who_attended": 0})
            for c in cols:
                row[c] = r[c] or 0
    add(f"""SELECT {key.format(c='activity_date')} k, SUM(marketing_spend_inr) spend_inr, SUM(reported_reach) reported_reach,
            SUM(clicks) clicks FROM daily_marketing WHERE 1=1 {flt} GROUP BY 1""", ("spend_inr", "reported_reach", "clicks"))
    add(f"""SELECT {key.format(c='substr(first_seen_at,1,10)')} k, COUNT(*) new_people FROM people
            WHERE person_type='external' {pflt} GROUP BY 1""", ("new_people",))
    add(f"""SELECT {key.format(c='substr(s.registered_at,1,10)')} k, COUNT(*) registrations,
            SUM(a.person_id IS NOT NULL) registrants_who_attended FROM person_status s
            LEFT JOIN verified_attendees a USING(person_id) WHERE 1=1 {flt.replace('campaign_id', 's.campaign_id')} GROUP BY 1""",
        ("registrations", "registrants_who_attended"))
    res = [out[k] for k in sorted(out)]
    for r in res:
        r["cost_per_registration"] = div(r["spend_inr"], r["registrations"])
    return res


def window_metrics(con, start: str, end: str) -> list[dict]:
    """Flows inside [start, end] per campaign. Spend and registrations are dated by posting/registration day."""
    start, end = db.parse_day(start), db.parse_day(end)
    p = {"a": start, "b": day_add(end, 1)}
    q = """SELECT c.campaign_id, c.campaign_name, c.owner_name,
      (SELECT COALESCE(SUM(marketing_spend_inr),0) FROM daily_marketing m WHERE m.campaign_id=c.campaign_id AND activity_date>=:a AND activity_date<:b) spend_inr,
      (SELECT COALESCE(SUM(clicks),0) FROM daily_marketing m WHERE m.campaign_id=c.campaign_id AND activity_date>=:a AND activity_date<:b) clicks,
      (SELECT COALESCE(SUM(reported_reach),0) FROM daily_marketing m WHERE m.campaign_id=c.campaign_id AND activity_date>=:a AND activity_date<:b) reported_reach,
      (SELECT COUNT(*) FROM people x WHERE x.person_type='external' AND x.first_campaign_id=c.campaign_id AND first_seen_at>=:a AND first_seen_at<:b) new_people,
      (SELECT COUNT(*) FROM person_status s WHERE s.campaign_id=c.campaign_id AND registered_at>=:a AND registered_at<:b) registrations,
      (SELECT COUNT(*) FROM verified_attendees v WHERE v.campaign_id=c.campaign_id AND first_admitted_at>=:a AND first_admitted_at<:b) attendees
      FROM campaigns c ORDER BY 1"""
    out = db.rows(con, q, p)
    for r in out:
        r["cost_per_registration"] = div(r["spend_inr"], r["registrations"])
        r["clicks_per_registration"] = div(r["clicks"], r["registrations"])
    return out


def explain_change(con, a_start, a_end, b_start, b_end) -> dict:
    """What moved registrations between two windows, by campaign (an accounting split, not a causal claim)."""
    a = {r["campaign_id"]: r for r in window_metrics(con, a_start, a_end)}
    b = window_metrics(con, b_start, b_end)
    drv = []
    for r in b:
        x = a[r["campaign_id"]]
        drv.append({"campaign_name": r["campaign_name"], "registrations_before": x["registrations"], "registrations_after": r["registrations"],
                    "change": r["registrations"] - x["registrations"], "spend_before": x["spend_inr"], "spend_after": r["spend_inr"],
                    "clicks_before": x["clicks"], "clicks_after": r["clicks"],
                    "cpr_before": x["cost_per_registration"], "cpr_after": r["cost_per_registration"]})
    drv.sort(key=lambda r: -abs(r["change"]))
    ta, tb = sum(x["registrations_before"] for x in drv), sum(x["registrations_after"] for x in drv)
    return {"window_before": [a_start, a_end], "window_after": [b_start, b_end], "registrations_before": ta, "registrations_after": tb,
            "change": tb - ta, "spend_before": sum(x["spend_before"] for x in drv), "spend_after": sum(x["spend_after"] for x in drv),
            "by_campaign": drv, "caveat": "Accounting split of observed counts. It shows where the change happened, not why."}


STAGES = [("people_to_registration", "Identified -> registered", "identified_people"),
          ("confirm_rate", "Registered -> confirmed", "registrations"),
          ("show_rate", "Confirmed -> attended", "confirmed")]


def bottleneck(con, campaign_id: str, as_of: str) -> dict:
    """Stage-by-stage comparison with all other campaigns, expressed in lost attendees."""
    table = campaign_table(con)
    me = next(r for r in table if r["campaign_id"] == campaign_id)
    rest = [r for r in table if r["campaign_id"] != campaign_id]
    tot = with_rates({k: sum(r[k] for r in rest) for k in ("impressions", "clicks", "identified_people", "registrations", "confirmed",
                                                          "cancelled", "attendees", "spend_inr")})
    event_done = as_of >= config.EVENT_END
    stages = []
    for key, label, vol in STAGES:
        if key == "show_rate" and not event_done:
            stages.append({"stage": label, "status": "not observable before the event ends"})
            continue
        mine, other = me[key], tot[key]
        if mine is None or other is None:
            continue
        down = 1.0
        for k2, _, _ in STAGES[[s[0] for s in STAGES].index(key) + 1:]:
            if k2 == "show_rate" and not event_done:
                continue
            down *= me[k2] or 1.0
        stages.append({"stage": label, "campaign_rate": mine, "other_campaigns_rate": other, "gap_pp": (mine - other) * 100,
                       "volume_in": me[vol], "outcome_lost_vs_others": max((other - mine) * me[vol] * down, 0)})
    scored = [s for s in stages if s.get("outcome_lost_vs_others") is not None]
    worst = max(scored, key=lambda s: s["outcome_lost_vs_others"], default=None)
    extra = {}
    if event_done:
        extra["confirmed_no_shows"] = me["confirmed"] - me["attendees"]
        extra["share_of_all_confirmed_no_shows"] = div(me["confirmed"] - me["attendees"],
                                                       sum(r["confirmed"] - r["attendees"] for r in table))
    weeks = [w for w in timeseries(con, "week", campaign_id) if w["registrations"] or w["spend_inr"]]
    return {"as_of": as_of, "campaign": {k: me[k] for k in ("campaign_id", "campaign_name", "owner_name", "spend_inr", "identified_people",
            "registrations", "confirmed", "cancelled", "attendees", "cost_per_registration", "cost_per_attendee", "show_rate",
            "confirm_rate", "people_to_registration", "opt_out_rate")},
            "stages": stages, "biggest_bottleneck": worst["stage"] if worst and worst["outcome_lost_vs_others"] > 0.5 else "No stage is below the other campaigns",
            "unit_of_loss": "attendees" if event_done else "confirmed registrations", "weekly": weeks, **extra,
            "caveat": "Rates compare this campaign with all other campaigns combined. Audiences differ, so gaps are associations, not proof of cause."}


def drop_off(con) -> list[dict]:
    """Where external registrants were lost, by campaign."""
    return db.rows(con, """SELECT s.campaign_name, COUNT(*) registrations,
        SUM(s.status='cancelled') cancelled, SUM(s.status='waitlisted') waitlisted, SUM(s.status='interested') never_confirmed,
        SUM(s.status='confirmed' AND v.person_id IS NULL) confirmed_not_attended, SUM(v.person_id IS NOT NULL) attended
        FROM person_status s LEFT JOIN verified_attendees v USING(person_id) GROUP BY 1 ORDER BY 2 DESC""")


def engagement_association(con, event_type: str) -> dict:
    """Attendance of registrants with / without an identified action, overall and within campaign."""
    q = """SELECT s.campaign_name, (i.person_id IS NOT NULL) AS did, COUNT(*) n, SUM(v.person_id IS NOT NULL) att
        FROM person_status s LEFT JOIN (SELECT DISTINCT person_id FROM interactions WHERE event_type=?) i USING(person_id)
        LEFT JOIN verified_attendees v USING(person_id) GROUP BY 1,2"""
    data = db.rows(con, q, (event_type,))

    def rate(rs):
        return div(sum(r["att"] for r in rs), sum(r["n"] for r in rs))
    overall = {"attendance_rate_with": rate([r for r in data if r["did"]]), "attendance_rate_without": rate([r for r in data if not r["did"]]),
               "n_with": sum(r["n"] for r in data if r["did"]), "n_without": sum(r["n"] for r in data if not r["did"])}
    by, w_gap, w_n = [], 0.0, 0
    for name in sorted({r["campaign_name"] for r in data}):
        a, b = [r for r in data if r["campaign_name"] == name and r["did"]], [r for r in data if r["campaign_name"] == name and not r["did"]]
        ra, rb = rate(a), rate(b)
        by.append({"campaign_name": name, "attendance_rate_with": ra, "attendance_rate_without": rb, "n_with": sum(r["n"] for r in a), "n_without": sum(r["n"] for r in b),
                   "gap_pp": (ra - rb) * 100 if ra is not None and rb is not None else None})
        if ra is not None and rb is not None:
            n = by[-1]["n_with"] + by[-1]["n_without"]
            w_gap, w_n = w_gap + (ra - rb) * n, w_n + n
    w, wo = overall["attendance_rate_with"], overall["attendance_rate_without"]
    gap = (w - wo) * 100 if None not in (w, wo) else None
    return {"event_type": event_type, "overall": overall, "overall_gap_pp": gap,
            "within_campaign_gap_pp": w_gap / w_n * 100 if w_n else None, "by_campaign": by,
            "caveat": "Observational. If the overall gap is larger than the within-campaign gap, the difference is mostly campaign mix, not the action."}
