"""Workbook contract, taken from the dataset's own Field guide sheet."""

# sheet -> (table, primary key or None, {column: kind})
# kinds: text | int | datetime | date | bool
SHEETS = {
    "Event": ("event", None, {
        "event_name": "text", "history_start": "date", "history_end": "date",
        "event_starts_at": "datetime", "event_ends_at": "datetime",
        "timezone": "text", "currency": "text", "fictional": "bool"}),
    "Targets": ("targets", None, {
        "effective_at": "datetime", "identified_external_people_goal": "int",
        "registration_goal": "int", "unique_external_visitors_goal": "int",
        "marketing_budget_inr": "int", "target_version": "text"}),
    "Campaigns": ("campaigns", "campaign_id", {
        "campaign_name": "text", "channel": "text", "target_audience": "text",
        "objective": "text", "owner_name": "text", "created_at": "datetime",
        "planned_start_at": "datetime", "planned_end_at": "datetime",
        "campaign_id": "text", "owner_id": "text"}),
    "Daily Marketing": ("daily_marketing", "activity_id", {
        "campaign_name": "text", "owner_name": "text", "activity_date": "date",
        "impressions": "int", "clicks": "int", "reported_reach": "int",
        "landing_page_sessions": "int", "registration_starts": "int",
        "marketing_spend_inr": "int", "platform": "text", "activity_id": "text",
        "campaign_id": "text", "owner_id": "text"}),
    "People": ("people", "person_id", {
        "person_name": "text", "person_type": "text", "first_seen_at": "datetime",
        "first_touch_source": "text", "first_campaign_name": "text",
        "owner_name": "text", "person_id": "text", "first_campaign_id": "text",
        "owner_id": "text"}),
    "Interest and Engagement": ("interactions", "interaction_id", {
        "person_name": "text", "campaign_name": "text", "owner_name": "text",
        "occurred_at": "datetime", "event_type": "text", "detail": "text",
        "interaction_id": "text", "person_id": "text", "campaign_id": "text",
        "owner_id": "text"}),
    "Registrations": ("registrations", "registration_id", {
        "person_name": "text", "campaign_name": "text", "owner_name": "text",
        "registered_at": "datetime", "registration_id": "text",
        "person_id": "text", "campaign_id": "text", "owner_id": "text"}),
    "Registration History": ("registration_history", "history_id", {
        "person_name": "text", "campaign_name": "text", "owner_name": "text",
        "effective_at": "datetime", "status": "text", "history_id": "text",
        "registration_id": "text", "person_id": "text", "campaign_id": "text",
        "owner_id": "text"}),
    "Check-ins": ("checkins", "event_id", {
        "person_name": "text", "campaign_name": "text", "owner_name": "text",
        "occurred_at": "datetime", "result": "text", "verification": "text",
        "source": "text", "event_id": "text", "person_id": "text",
        "registration_id": "text", "campaign_id": "text", "owner_id": "text"}),
}

ENUMS = {
    ("people", "person_type"): {"external", "internal", "staff", "test"},
    ("registration_history", "status"): {"interested", "confirmed", "cancelled", "waitlisted"},
    ("checkins", "result"): {"admitted", "denied", "pending"},
    ("checkins", "verification"): {"verified", "unverified"},
}

# child table, child column, parent table, parent column
RELATIONSHIPS = [
    ("daily_marketing", "campaign_id", "campaigns", "campaign_id"),
    ("people", "first_campaign_id", "campaigns", "campaign_id"),
    ("interactions", "person_id", "people", "person_id"),
    ("interactions", "campaign_id", "campaigns", "campaign_id"),
    ("registrations", "person_id", "people", "person_id"),
    ("registrations", "campaign_id", "campaigns", "campaign_id"),
    ("registration_history", "registration_id", "registrations", "registration_id"),
    ("checkins", "person_id", "people", "person_id"),
    ("checkins", "registration_id", "registrations", "registration_id"),
    ("checkins", "campaign_id", "campaigns", "campaign_id"),
]
