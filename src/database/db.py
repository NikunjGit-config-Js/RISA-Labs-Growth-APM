"""Two databases, one rule: source is read-only, planning is editable.

* ``source_<id>.db``  - one per imported workbook, opened with mode=ro.
* ``campuspulse_app.db`` - editable planning, execution and overlay records.

``snapshot(as_of)`` returns a read-only connection whose TEMP views only expose
records that existed at the end of ``as_of`` (Asia/Kolkata). Every metric and
every copilot query goes through those views, so future data cannot leak in.
"""
from __future__ import annotations

import datetime as dt
import sqlite3
from contextlib import contextmanager

from src import config
from src.ingestion import loader

APP_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS datasets (
  dataset_id TEXT PRIMARY KEY, label TEXT NOT NULL, file_name TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plan_campaigns (
  plan_campaign_id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
  strategy_rank INTEGER, audience TEXT, objective TEXT, owner TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('planned','live','paused','stopped','completed','rejected')),
  decision TEXT, budget_inr INTEGER NOT NULL CHECK(budget_inr >= 0),
  target_registrations INTEGER CHECK(target_registrations >= 0),
  target_attendees INTEGER CHECK(target_attendees >= 0),
  start_date TEXT, end_date TEXT, benchmark_campaign_id TEXT, notes TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plan_updates (
  update_id INTEGER PRIMARY KEY AUTOINCREMENT, plan_campaign_id TEXT NOT NULL REFERENCES plan_campaigns,
  week_start TEXT NOT NULL, spend_inr INTEGER NOT NULL DEFAULT 0, reported_reach INTEGER NOT NULL DEFAULT 0,
  registrations INTEGER NOT NULL DEFAULT 0, confirmed INTEGER NOT NULL DEFAULT 0,
  cancelled INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL CHECK(source IN ('simulated','manual','import')),
  note TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS experiments (
  experiment_id TEXT PRIMARY KEY, plan_campaign_id TEXT NOT NULL REFERENCES plan_campaigns, name TEXT NOT NULL,
  design TEXT NOT NULL CHECK(design IN ('randomized','observational pilot')),
  hypothesis TEXT, population TEXT, unit TEXT, control TEXT, treatment TEXT, primary_metric TEXT,
  guardrail TEXT, min_days INTEGER, min_sample_per_arm INTEGER, scale_rule TEXT, change_rule TEXT, stop_rule TEXT,
  status TEXT NOT NULL CHECK(status IN ('designed','running','concluded','abandoned')),
  control_n INTEGER, control_x INTEGER, treatment_n INTEGER, treatment_x INTEGER,
  min_lift_pp REAL, result_source TEXT, conclusion TEXT, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks (
  task_id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, description TEXT, campaign TEXT, owner TEXT NOT NULL,
  priority TEXT NOT NULL CHECK(priority IN ('High','Medium','Low')),
  status TEXT NOT NULL CHECK(status IN ('To do','In progress','Blocked','Done')),
  due_date TEXT NOT NULL, source TEXT NOT NULL CHECK(source IN ('manual','ai copilot','seed plan')),
  evidence TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS decision_log (
  log_id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, entity TEXT NOT NULL, entity_id TEXT,
  action TEXT NOT NULL, detail TEXT, reason TEXT, actor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hist_adjustments (
  adj_id INTEGER PRIMARY KEY AUTOINCREMENT, campaign_id TEXT NOT NULL, activity_date TEXT NOT NULL,
  impressions INTEGER NOT NULL DEFAULT 0, clicks INTEGER NOT NULL DEFAULT 0, reported_reach INTEGER NOT NULL DEFAULT 0,
  landing_page_sessions INTEGER NOT NULL DEFAULT 0, registration_starts INTEGER NOT NULL DEFAULT 0,
  marketing_spend_inr INTEGER NOT NULL DEFAULT 0, reason TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS target_overrides (
  override_id INTEGER PRIMARY KEY AUTOINCREMENT, effective_at TEXT NOT NULL,
  identified_external_people_goal INTEGER NOT NULL, registration_goal INTEGER NOT NULL,
  unique_external_visitors_goal INTEGER NOT NULL, marketing_budget_inr INTEGER NOT NULL,
  target_version TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scenario_overrides (path TEXT PRIMARY KEY, value REAL NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS saved_scenarios (
  name TEXT PRIMARY KEY, payload TEXT NOT NULL, projected_attendees REAL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS proposals (
  proposal_id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, payload TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('pending','confirmed','rejected')),
  result_id TEXT, created_at TEXT NOT NULL, resolved_at TEXT);
CREATE TABLE IF NOT EXISTS chat_messages (
  msg_id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL,
  meta TEXT, created_at TEXT NOT NULL);
"""


def now() -> str:
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    return dt.datetime.now(ist).strftime("%Y-%m-%d %H:%M:%S")


def today() -> str:
    return now()[:10]


def init_app_db() -> None:
    config.PROCESSED.mkdir(parents=True, exist_ok=True)
    with app() as con:
        con.executescript(APP_SCHEMA)


@contextmanager
def app():
    """Writable connection to the planning database; commits on success."""
    con = sqlite3.connect(config.APP_DB, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def get_setting(key: str, default=None):
    with app() as con:
        row = con.execute("SELECT v FROM settings WHERE k=?", (key,)).fetchone()
    return row["v"] if row else default


def set_setting(key: str, value) -> None:
    with app() as con:
        con.execute("INSERT INTO settings VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, str(value)))


def active_dataset() -> str:
    ds = get_setting("active_dataset", "original")
    return ds if config.source_db_path(ds).exists() else "original"


def parse_day(value) -> str:
    """Validate a YYYY-MM-DD day. Anything else is rejected (it is inlined into SQL)."""
    return dt.date.fromisoformat(str(value)[:10]).isoformat()


# View name -> one-line description used in the copilot's schema tool.
VIEWS = {
    "event": "Planned event window and metadata (one row).",
    "targets": "Every target/budget version effective on or before the snapshot date (source + user-added versions).",
    "current_target": "The single latest eligible target/budget version.",
    "campaigns": "Campaign dictionary: id, name, channel, audience, objective, owner, planned dates.",
    "daily_marketing": "Anonymous daily campaign activity and net spend (source rows + user adjustments, flagged in origin). Reach is NOT unique people.",
    "people": "One row per identity. person_type external/internal/staff/test. first_campaign_id = first-touch source.",
    "interactions": "Identified person-level actions: page_visit, brochure_download, registration_start, event_question_submitted, nurture_email_sent/opened/clicked, opted_out.",
    "registrations": "One row per registration, with person_type joined in.",
    "registration_history": "Dated full-state status versions up to the snapshot.",
    "registration_status": "Latest eligible status per registration at the snapshot.",
    "person_status": "One row per EXTERNAL registrant: campaign and best current status (confirmed>waitlisted>interested>cancelled).",
    "checkins": "Admission observations up to the snapshot (repeats already de-duplicated by event_id).",
    "verified_attendees": "NORTH STAR: one row per external person with at least one admitted+verified admission. campaign_id NULL = walk-in.",
    "campaign_metrics": "One row per campaign with reach, clicks, sessions, spend, identified_people, registrations, confirmed, cancelled, waitlisted, interested, attendees.",
}
APP_TABLES_FOR_AI = {
    "plan_campaigns": "Delhi 2027 plan: campaigns, owners, budgets, targets, status, decision.",
    "plan_updates": "Delhi 2027 weekly performance updates. source = simulated/manual/import.",
    "experiments": "Delhi 2027 experiment register with hypotheses, thresholds and recorded results.",
    "tasks": "Execution tasks: owner, priority, status, due_date, source.",
    "decision_log": "Audit trail of every management change.",
}


def _view_sql(eod: str) -> list[str]:
    """TEMP views, each filtered to records known by ``eod`` (exclusive upper bound)."""
    return [
        "CREATE TEMP VIEW event AS SELECT * FROM src.event",
        f"""CREATE TEMP VIEW targets AS
            SELECT effective_at, identified_external_people_goal, registration_goal, unique_external_visitors_goal,
                   marketing_budget_inr, target_version, 'source' AS origin FROM src.targets WHERE effective_at < '{eod}'
            UNION ALL
            SELECT effective_at, identified_external_people_goal, registration_goal, unique_external_visitors_goal,
                   marketing_budget_inr, target_version, 'user-added' FROM main.target_overrides
            WHERE active=1 AND effective_at < '{eod}'""",
        "CREATE TEMP VIEW current_target AS SELECT * FROM targets ORDER BY effective_at DESC, origin DESC LIMIT 1",
        f"CREATE TEMP VIEW campaigns AS SELECT * FROM src.campaigns WHERE created_at < '{eod}'",
        f"""CREATE TEMP VIEW daily_marketing AS
            SELECT activity_id, campaign_id, campaign_name, owner_name, activity_date, impressions, clicks, reported_reach,
                   landing_page_sessions, registration_starts, marketing_spend_inr, platform, 'source' AS origin
            FROM src.daily_marketing WHERE activity_date < '{eod}'
            UNION ALL
            SELECT 'ADJ-'||a.adj_id, a.campaign_id, c.campaign_name, c.owner_name, a.activity_date, a.impressions, a.clicks,
                   a.reported_reach, a.landing_page_sessions, a.registration_starts, a.marketing_spend_inr,
                   'user adjustment', 'user adjustment'
            FROM main.hist_adjustments a JOIN src.campaigns c USING (campaign_id)
            WHERE a.active=1 AND a.activity_date < '{eod}'""",
        f"CREATE TEMP VIEW people AS SELECT * FROM src.people WHERE first_seen_at < '{eod}'",
        f"CREATE TEMP VIEW interactions AS SELECT * FROM src.interactions WHERE occurred_at < '{eod}'",
        f"""CREATE TEMP VIEW registrations AS
            SELECT r.*, p.person_type FROM src.registrations r JOIN src.people p ON p.person_id = r.person_id
            WHERE r.registered_at < '{eod}'""",
        f"CREATE TEMP VIEW registration_history AS SELECT * FROM src.registration_history WHERE effective_at < '{eod}'",
        f"""CREATE TEMP VIEW registration_status AS
            SELECT r.registration_id, r.person_id, p.person_type, r.campaign_id, r.campaign_name, r.owner_name,
                   r.registered_at, COALESCE(h.status,'interested') AS status, h.effective_at AS status_since
            FROM src.registrations r JOIN src.people p ON p.person_id = r.person_id
            LEFT JOIN (SELECT registration_id, status, effective_at,
                              ROW_NUMBER() OVER (PARTITION BY registration_id ORDER BY effective_at DESC, history_id DESC) AS rn
                       FROM src.registration_history WHERE effective_at < '{eod}') h
                   ON h.registration_id = r.registration_id AND h.rn = 1
            WHERE r.registered_at < '{eod}'""",
        """CREATE TEMP VIEW person_status AS
            SELECT person_id, campaign_id, campaign_name, owner_name, registered_at, status FROM (
              SELECT person_id,
                     FIRST_VALUE(campaign_id) OVER w AS campaign_id, FIRST_VALUE(campaign_name) OVER w AS campaign_name,
                     FIRST_VALUE(owner_name) OVER w AS owner_name, MIN(registered_at) OVER (PARTITION BY person_id) AS registered_at,
                     FIRST_VALUE(status) OVER (PARTITION BY person_id ORDER BY CASE status WHEN 'confirmed' THEN 1
                        WHEN 'waitlisted' THEN 2 WHEN 'interested' THEN 3 ELSE 4 END) AS status,
                     ROW_NUMBER() OVER (PARTITION BY person_id ORDER BY registered_at) AS rn
              FROM registration_status WHERE person_type='external'
              WINDOW w AS (PARTITION BY person_id ORDER BY registered_at, registration_id)) WHERE rn=1""",
        f"CREATE TEMP VIEW checkins AS SELECT * FROM src.checkins WHERE occurred_at < '{eod}'",
        """CREATE TEMP VIEW verified_attendees AS
            SELECT c.person_id, p.person_name, s.campaign_id, s.campaign_name, s.owner_name,
                   CASE WHEN s.person_id IS NULL THEN 'walk-in (no registration)' ELSE 'registered' END AS entry_type,
                   MIN(c.occurred_at) AS first_admitted_at, COUNT(DISTINCT substr(c.occurred_at,1,10)) AS days_attended,
                   COUNT(*) AS verified_admissions
            FROM checkins c JOIN src.people p ON p.person_id = c.person_id AND p.person_type='external'
            LEFT JOIN person_status s ON s.person_id = c.person_id
            WHERE c.result='admitted' AND c.verification='verified' GROUP BY c.person_id""",
        """CREATE TEMP VIEW campaign_metrics AS
            SELECT c.campaign_id, c.campaign_name, c.channel, c.owner_name,
              COALESCE(m.impressions,0) AS impressions, COALESCE(m.reach,0) AS reported_reach, COALESCE(m.clicks,0) AS clicks,
              COALESCE(m.sessions,0) AS landing_page_sessions, COALESCE(m.starts,0) AS registration_starts,
              COALESCE(m.spend,0) AS spend_inr,
              (SELECT COUNT(*) FROM people p WHERE p.person_type='external' AND p.first_campaign_id=c.campaign_id) AS identified_people,
              COALESCE(s.regs,0) AS registrations, COALESCE(s.confirmed,0) AS confirmed, COALESCE(s.cancelled,0) AS cancelled,
              COALESCE(s.waitlisted,0) AS waitlisted, COALESCE(s.interested,0) AS interested,
              COALESCE(a.attendees,0) AS attendees
            FROM campaigns c
            LEFT JOIN (SELECT campaign_id, SUM(impressions) impressions, SUM(reported_reach) reach, SUM(clicks) clicks,
                              SUM(landing_page_sessions) sessions, SUM(registration_starts) starts,
                              SUM(marketing_spend_inr) spend FROM daily_marketing GROUP BY 1) m ON m.campaign_id=c.campaign_id
            LEFT JOIN (SELECT campaign_id, COUNT(*) regs, SUM(status='confirmed') confirmed, SUM(status='cancelled') cancelled,
                              SUM(status='waitlisted') waitlisted, SUM(status='interested') interested
                       FROM person_status GROUP BY 1) s ON s.campaign_id=c.campaign_id
            LEFT JOIN (SELECT campaign_id, COUNT(*) attendees FROM verified_attendees GROUP BY 1) a ON a.campaign_id=c.campaign_id""",
    ]


@contextmanager
def snapshot(as_of: str | None = None, dataset_id: str | None = None):
    """Read-only, point-in-time connection. A new one per request = never stale."""
    day = parse_day(as_of or config.HISTORY_END)
    eod = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
    ds = dataset_id or active_dataset()
    con = sqlite3.connect(f"file:{config.APP_DB.as_posix()}?mode=ro", uri=True, timeout=15)
    con.row_factory = sqlite3.Row
    try:
        con.execute("ATTACH DATABASE ? AS src", (f"file:{config.source_db_path(ds).as_posix()}?mode=ro",))
        for sql in _view_sql(eod):
            con.execute(sql)
        yield con
    finally:
        con.close()


def rows(con, sql: str, params=()) -> list[dict]:
    return [dict(r) for r in con.execute(sql, params)]


def one(con, sql: str, params=()) -> dict:
    r = con.execute(sql, params).fetchone()
    return dict(r) if r else {}


def bootstrap() -> None:
    """Idempotent start-up: build source DB, create app schema, seed the plan once."""
    loader.ensure_original()
    init_app_db()
    from src.management import seed
    seed.seed_if_empty()
