from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from .models import Channel, LeadState, Stage

# Standard UTC offsets for target diaspora regions (safe even without system tzdata)
_TIMEZONE_UTC_OFFSETS: dict[str, int] = {
    "America/Los_Angeles": -7,
    "America/Denver": -6,
    "America/Chicago": -5,
    "America/New_York": -4,
    "Europe/London": 1,
    "Europe/Berlin": 2,
    "Europe/Paris": 2,
    "Europe/Amsterdam": 2,
    "Europe/Istanbul": 3,
    "Asia/Dubai": 4,
    "Asia/Singapore": 8,
    "UTC": 0,
}


def compute_priority_score(lead: LeadState) -> float:
    """
    Section 25.1: Priority scoring (0-100) for 1,000 leads.
    Prioritizes high expected basket, company/program payers, strong motivation fit,
    and multi-channel reachability.
    """
    if not lead.consents.any_allowed() or lead.order_placed or lead.stage in (
        Stage.OPTED_OUT,
        Stage.CLOSED,
        Stage.LOST,
    ):
        return 0.0

    # 1. Role / Basket potential (max 35)
    role_scores = {
        "corporate": 35.0,
        "accelerator": 35.0,
        "founder": 28.0,
        "cofounder": 28.0,
        "investor": 22.0,
        "employee": 15.0,
        "student": 8.0,
    }
    score = role_scores.get(lead.role.lower(), 20.0)
    if lead.team_size_discovered >= 4:
        score = max(score, 35.0)
    elif lead.team_size_discovered >= 2:
        score = min(35.0, score + 5.0)

    # 2. Payer & Startup stage (max 25)
    if lead.payer in ("company", "program"):
        score += 25.0
    else:
        stage_scores = {
            "series_a+": 24.0,
            "series_a": 24.0,
            "seed": 20.0,
            "pre-seed": 14.0,
            "pre_seed": 14.0,
            "idea": 8.0,
        }
        score += stage_scores.get(lead.startup_stage.lower(), 12.0)

    # 3. Region hook alignment (max 15)
    region_scores = {"US": 15.0, "EU_UK": 13.0, "OTHER": 10.0}
    score += region_scores.get(lead.region.upper(), 10.0)

    # 4. Channel reachability (max 15)
    open_channels = len(lead.consents.permitted_channels())
    score += {3: 15.0, 2: 10.0, 1: 6.0}.get(open_channels, 0.0)

    # 5. Funnel warmth (max 10)
    warmth = {
        Stage.EXPLICIT_YES: 10.0,
        Stage.CLOSING: 10.0,
        Stage.QUOTE: 9.0,
        Stage.OBJECTION: 8.0,
        Stage.FOLLOW_UP: 7.0,
        Stage.DISCOVERY: 6.0,
        Stage.NEW: 3.0,
    }
    score += warmth.get(lead.stage, 3.0)

    return round(min(100.0, score), 1)


def select_initial_channel(lead: LeadState) -> Optional[Channel]:
    """
    Choose the optimal permitted first-touch channel:
    1) Always honor explicit preferred_channel if consented.
    2) Otherwise Voice for high-priority discovery, then Email, then WhatsApp.
    """
    if lead.consents.is_allowed(lead.preferred_channel):
        return lead.preferred_channel

    priority = compute_priority_score(lead)
    order = (
        [Channel.VOICE, Channel.EMAIL, Channel.WHATSAPP]
        if priority >= 60.0
        else [Channel.WHATSAPP, Channel.EMAIL, Channel.VOICE]
    )
    for ch in order:
        if lead.consents.is_allowed(ch):
            return ch
    return None


def select_followup_channel(
    lead: LeadState, last_channel: Optional[Channel] = None
) -> Optional[Channel]:
    """
    Section 25.2 cadence:
      Voice -> Email (structured quote summary) -> WhatsApp (short nudge)
    Falls back cleanly to any permitted channel; never picks an opted-out channel.
    """
    if last_channel == Channel.VOICE:
        order = [Channel.EMAIL, Channel.WHATSAPP, Channel.VOICE]
    elif last_channel == Channel.EMAIL:
        order = [Channel.WHATSAPP, Channel.EMAIL, Channel.VOICE]
    elif last_channel == Channel.WHATSAPP:
        order = [Channel.WHATSAPP, Channel.EMAIL, Channel.VOICE]
    else:
        order = [lead.preferred_channel, Channel.EMAIL, Channel.WHATSAPP, Channel.VOICE]

    for ch in order:
        if lead.consents.is_allowed(ch):
            return ch
    return None


def compute_next_send_time(
    lead: LeadState, delay_hours: float = 24.0, now_utc: Optional[datetime] = None
) -> str:
    """
    Plans the next follow-up strictly inside 09:00-19:00 in the lead's local timezone
    (Senaryo C6 + Section 25.2).
    """
    base_utc = now_utc or datetime.now(timezone.utc)
    offset_hours = _TIMEZONE_UTC_OFFSETS.get(lead.timezone, 0)
    local_tz = timezone(timedelta(hours=offset_hours))
    target_local = (base_utc + timedelta(hours=delay_hours)).astimezone(local_tz)

    if target_local.hour < 9:
        target_local = target_local.replace(hour=10, minute=0, second=0, microsecond=0)
    elif target_local.hour >= 19:
        next_day = target_local + timedelta(days=1)
        target_local = next_day.replace(hour=10, minute=0, second=0, microsecond=0)

    return target_local.astimezone(timezone.utc).replace(microsecond=0).isoformat()
