"""Dashboard summary schema."""

from __future__ import annotations

from pydantic import BaseModel


class AuditLogEntry(BaseModel):
    id: str
    actor: str
    action: str
    resource_type: str | None
    resource_id: str | None
    created_at: str  # ISO 8601


class AvailabilitySummary(BaseModel):
    status: str
    message: str | None


class DashboardSummaryOut(BaseModel):
    # Counts
    unread_messages: int
    total_articles: int
    published_articles: int
    total_projects: int
    active_subscribers: int
    # Analytics (last 7 days)
    views_7d: int
    unique_sessions_7d: int
    # Availability
    availability: AvailabilitySummary | None
    # Recent audit log
    recent_activity: list[AuditLogEntry]
