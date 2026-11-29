"""Every test runs against a throw-away data directory with the LLM disabled."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_TMP = tempfile.mkdtemp(prefix="campuspulse_test_")
os.environ["CAMPUSPULSE_DATA_DIR"] = _TMP
os.environ["CAMPUSPULSE_DISABLE_LLM"] = "1"

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from src.database import db  # noqa: E402
from src.management import seed  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _boot():
    db.bootstrap()


@pytest.fixture(autouse=True)
def _clean():
    """Reset the planning database around each test; the source databases are immutable."""
    db.set_setting("active_dataset", "original")
    seed.reset_plan()
    yield
    db.set_setting("active_dataset", "original")


@pytest.fixture(scope="session")
def raw():
    """The workbook read straight with pandas: an independent path from the SQL views."""
    from src import config
    x = pd.read_excel(config.base_workbook(), sheet_name=None)
    return {k: v.drop_duplicates() for k, v in x.items()}


def pytest_collection_modifyitems(items):
    """Tests with figures from the supplied workbook are skipped where that workbook is not shared."""
    from src import config
    if config.has_original():
        return
    names = set((ROOT / "tests" / "needs_original_workbook.txt").read_text(encoding="utf-8").split())
    skip = pytest.mark.skip(reason="needs the supplied workbook in data/original")
    for it in items:
        if it.nodeid.split("::")[-1].split("[")[0] in names:
            it.add_marker(skip)


def trap_workbook(path):
    """A tiny workbook holding every trap the assignment warns about. Expected values are derived by hand."""
    ts = pd.Timestamp
    ev = pd.DataFrame([dict(event_name="Trap", history_start=ts("2025-01-15"), history_end=ts("2025-04-20"), event_starts_at=ts("2025-04-12 10:00"),
                            event_ends_at=ts("2025-04-13 20:00"), timezone="Asia/Kolkata", currency="INR", fictional=True)])
    tg = pd.DataFrame([dict(effective_at=ts("2025-01-15 09:00"), identified_external_people_goal=10, registration_goal=8, unique_external_visitors_goal=4, marketing_budget_inr=2000, target_version="v1"),
                       dict(effective_at=ts("2025-03-15 09:00"), identified_external_people_goal=20, registration_goal=16, unique_external_visitors_goal=8, marketing_budget_inr=4000, target_version="v2")])
    cp = pd.DataFrame([dict(campaign_name=n, channel="x", target_audience="a", objective="o", owner_name="Own", created_at=ts("2025-01-15 09:00"), planned_start_at=ts("2025-01-20"),
                            planned_end_at=ts("2025-04-13"), campaign_id=c, owner_id="T1") for c, n in (("C01", "Alpha Ads"), ("C02", "Beta Clubs"), ("C03", "Gamma Empty"))])

    def md(a, c, d, s, clicks=10):
        return dict(campaign_name=c, owner_name="Own", activity_date=ts(d), impressions=100, clicks=clicks, reported_reach=50, landing_page_sessions=8, registration_starts=2,
                    marketing_spend_inr=s, platform="p", activity_id=a, campaign_id=c, owner_id="T1")
    dm = pd.DataFrame([md("A1", "C01", "2025-02-01", 1000), md("A1", "C01", "2025-02-01", 1000), md("A2", "C01", "2025-02-02", -200), md("A3", "C02", "2025-02-01", 0),
                       md("A4", "C02", "2025-04-16", -50, 0)])

    def pr(i, n, t, c, src="campaign"):
        return dict(person_name=n, person_type=t, first_seen_at=ts("2025-01-25 09:00"), first_touch_source=src, first_campaign_name=c, owner_name="Own", person_id=i, first_campaign_id=c, owner_id="T1")
    pe = pd.DataFrame([pr("P1", "Asha Rao", "external", "C01"), pr("P2", "Asha Rao", "external", "C02"), pr("P3", "Ravi", "external", "C01"), pr("P4", "Int", "internal", None, "internal_registration"),
                       pr("P5", "Walk", "external", None, "walk_in"), pr("P6", "Staff", "staff", None, "event_access"), pr("P7", "Pend", "external", "C01"), pr("P8", "Den", "external", "C01"),
                       pr("P9", "Utc", "external", "C02")])
    it = pd.DataFrame([dict(person_name="Ravi", campaign_name="C01", owner_name="Own", occurred_at=ts("2025-02-01 09:00"), event_type="page_visit", detail="d", interaction_id="I1", person_id="P3", campaign_id="C01", owner_id="T1")])

    def rg(r, p, c, t):
        return dict(person_name="n", campaign_name=c, owner_name="Own", registered_at=t, registration_id=r, person_id=p, campaign_id=c, owner_id="T1")
    re = pd.DataFrame([rg("R1", "P1", "C01", ts("2025-02-01 10:00")), rg("R2", "P1", "C02", ts("2025-02-10 10:00")), rg("R3", "P2", "C02", ts("2025-02-03 10:00")), rg("R4", "P3", "C01", ts("2025-03-14 23:59:59")),
                       rg("R5", "P4", "C01", ts("2025-02-01 10:00")), rg("R6", "P7", "C01", ts("2025-02-01 10:00")), rg("R7", "P8", "C01", ts("2025-02-01 10:00")),
                       rg("R8", "P9", "C02", "2025-03-14T18:45:00+00:00")])   # 15 March 00:15 IST

    def hs(h, r, p, s, t):
        return dict(person_name="n", campaign_name="c", owner_name="Own", effective_at=ts(t), status=s, history_id=h, registration_id=r, person_id=p, campaign_id="C01", owner_id="T1")
    rh = pd.DataFrame([hs("H1", "R1", "P1", "interested", "2025-02-01 10:00"), hs("H2", "R1", "P1", "confirmed", "2025-02-02 10:00"), hs("H3", "R1", "P1", "cancelled", "2025-02-20 10:00"),
                       hs("H4", "R1", "P1", "confirmed", "2025-03-20 10:00"), hs("H4", "R1", "P1", "confirmed", "2025-03-20 10:00"), hs("H5", "R2", "P1", "interested", "2025-02-10 10:00"),
                       hs("H6", "R3", "P2", "interested", "2025-02-03 10:00"), hs("H7", "R3", "P2", "confirmed", "2025-02-05 10:00"), hs("H8", "R3", "P2", "cancelled", "2025-03-15 00:00:00"),
                       hs("H9", "R4", "P3", "confirmed", "2025-03-14 23:59:59"), hs("H10", "R5", "P4", "confirmed", "2025-02-02"), hs("H11", "R6", "P7", "confirmed", "2025-02-02"),
                       hs("HX", "R7", "P8", "confirmed", "2025-02-02"), hs("HX", "R7", "P8", "cancelled", "2025-02-02")])   # same id, different content

    def ck(k, p, r, res, ver, t, src="scanner"):
        return dict(person_name="n", campaign_name="c", owner_name="Own", occurred_at=ts(t), result=res, verification=ver, source=src, event_id=k, person_id=p, registration_id=r, campaign_id="C01" if r else None, owner_id="T1")
    ch = pd.DataFrame([ck("K1", "P1", "R1", "admitted", "verified", "2025-04-12 11:00"), ck("K1", "P1", "R1", "admitted", "verified", "2025-04-12 11:00"), ck("K2", "P1", "R1", "admitted", "verified", "2025-04-12 12:00", "manual"),
                       ck("K3", "P1", "R1", "admitted", "verified", "2025-04-13 12:00"), ck("K4", "P2", "R3", "admitted", "unverified", "2025-04-12 12:00"), ck("K5", "P3", "R4", "denied", "verified", "2025-04-12 12:00"),
                       ck("K6", "P3", "R4", "admitted", "verified", "2025-04-13 12:00"), ck("K7", "P4", "R5", "admitted", "verified", "2025-04-12 12:00"), ck("K8", "P5", None, "admitted", "verified", "2025-04-12 12:00"),
                       ck("K9", "P6", None, "admitted", "verified", "2025-04-12 12:00"), ck("K10", "P7", "R6", "pending", "unverified", "2025-04-12 12:00"), ck("K11", "P8", "R7", "denied", "verified", "2025-04-12 12:00")])
    with pd.ExcelWriter(path) as w:
        for n, d in {"Event": ev, "Targets": tg, "Campaigns": cp, "Daily Marketing": dm, "People": pe, "Interest and Engagement": it, "Registrations": re, "Registration History": rh, "Check-ins": ch}.items():
            d.to_excel(w, sheet_name=n, index=False)
    return path


@pytest.fixture
def trap(tmp_path):
    from src.management import store
    ds, rep = store.import_dataset(trap_workbook(tmp_path / "trap.xlsx"), "trap")
    store.activate_dataset(ds)
    return rep
