"""Admin dashboard summary endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.article import Article, ArticleStatus
from app.models.audit_log import AdminAuditLog
from app.models.contact import ContactMessage, ContactStatus
from app.models.newsletter import NewsletterSubscriber
from app.models.project import Project, ProjectStatus
from app.repositories.analytics_repo import PageViewRepository
from app.repositories.availability_repo import AvailabilityRepository
from app.schemas.admin.dashboard import AuditLogEntry, AvailabilitySummary, DashboardSummaryOut

router = APIRouter()


@router.get("/summary", response_model=DashboardSummaryOut)
async def get_dashboard_summary(
    db: AsyncSession = Depends(get_db),
) -> DashboardSummaryOut:
    """Return aggregated counts and recent activity for the admin dashboard."""

    # ── Message counts ────────────────────────────────────────────────────────
    unread = (
        await db.execute(
            select(func.count(ContactMessage.id)).where(
                ContactMessage.status == ContactStatus.UNREAD
            )
        )
    ).scalar_one() or 0

    # ── Article counts ────────────────────────────────────────────────────────
    total_articles = (await db.execute(select(func.count(Article.id)))).scalar_one() or 0

    published_articles = (
        await db.execute(
            select(func.count(Article.id)).where(Article.status == ArticleStatus.PUBLISHED)
        )
    ).scalar_one() or 0

    # ── Project counts ────────────────────────────────────────────────────────
    total_projects = (
        await db.execute(
            select(func.count(Project.id)).where(Project.status == ProjectStatus.PUBLISHED)
        )
    ).scalar_one() or 0

    # ── Subscriber count ──────────────────────────────────────────────────────
    active_subscribers = (
        await db.execute(
            select(func.count(NewsletterSubscriber.id)).where(
                NewsletterSubscriber.status == "active"
            )
        )
    ).scalar_one() or 0

    # ── Analytics (7d) ───────────────────────────────────────────────────────
    analytics = PageViewRepository(db)
    views_7d = await analytics.total_views("7d")
    unique_sessions_7d = await analytics.unique_sessions("7d")

    # ── Availability ──────────────────────────────────────────────────────────
    avail_record = await AvailabilityRepository(db).get()
    availability = (
        AvailabilitySummary(
            status=avail_record.status,
            message=avail_record.message,
        )
        if avail_record
        else None
    )

    # ── Recent audit log (last 10 entries) ───────────────────────────────────
    audit_rows = (
        (
            await db.execute(
                select(AdminAuditLog).order_by(AdminAuditLog.created_at.desc()).limit(10)
            )
        )
        .scalars()
        .all()
    )

    recent_activity = [
        AuditLogEntry(
            id=str(row.id),
            actor=row.actor,
            action=row.action,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            created_at=row.created_at.isoformat(),
        )
        for row in audit_rows
    ]

    return DashboardSummaryOut(
        unread_messages=unread,
        total_articles=total_articles,
        published_articles=published_articles,
        total_projects=total_projects,
        active_subscribers=active_subscribers,
        views_7d=views_7d,
        unique_sessions_7d=unique_sessions_7d,
        availability=availability,
        recent_activity=recent_activity,
    )
