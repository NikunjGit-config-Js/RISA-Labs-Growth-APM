"""Page registry used by app.py."""
from src.ui.p_ai import ai_analyst
from src.ui.p_campaigns import campaign_analytics
from src.ui.p_data import data_settings
from src.ui.p_manage import manage
from src.ui.p_overview import overview
from src.ui.p_planner import planner
from src.ui.p_tasks import tasks

__all__ = ["overview", "campaign_analytics", "planner", "manage", "tasks", "ai_analyst", "data_settings"]
