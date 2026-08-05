"""
Admin API router.

Structure:
  /admin/api/auth/*                — authentication (no blanket auth dependency;
                                     individual auth endpoints manage their own)
  /admin/api/contact-messages/*   — contact message management (protected)

Protected sub-routers are assembled with get_current_admin applied at the
router level so every child endpoint is automatically authenticated without
any per-endpoint boilerplate.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.admin.analytics import router as analytics_router
from app.api.admin.articles import router as articles_router
from app.api.admin.newsletter import router as newsletter_router
from app.api.admin.auth import router as auth_router
from app.api.admin.availability import router as availability_router
from app.api.admin.case_studies import router as case_studies_router
from app.api.admin.contact_messages import router as contact_messages_router
from app.api.admin.dashboard import router as dashboard_router
from app.api.admin.projects import router as projects_router
from app.api.admin.resume import router as resume_router
from app.api.admin.settings import router as settings_router
from app.core.admin_deps import get_current_admin

admin_router = APIRouter(tags=["admin"])

# ── Public sub-router ─────────────────────────────────────────────────────────
# Auth endpoints handle their own cookie verification — no blanket dependency.
admin_router.include_router(auth_router, prefix="/auth")

# ── Protected sub-routers ─────────────────────────────────────────────────────
# get_current_admin is applied once here at the router level.  Every endpoint
# registered below is protected without needing to declare the dependency
# individually.
_protected = APIRouter(dependencies=[Depends(get_current_admin)])
_protected.include_router(
    contact_messages_router,
    prefix="/contact-messages",
    tags=["admin-contact-messages"],
)
_protected.include_router(
    articles_router,
    prefix="/articles",
    tags=["admin-articles"],
)
_protected.include_router(
    projects_router,
    prefix="/projects",
    tags=["admin-projects"],
)
_protected.include_router(
    availability_router,
    prefix="/availability",
    tags=["admin-availability"],
)
_protected.include_router(
    settings_router,
    prefix="/settings",
    tags=["admin-settings"],
)
_protected.include_router(
    resume_router,
    prefix="/resume",
    tags=["admin-resume"],
)
_protected.include_router(
    case_studies_router,
    prefix="/case-studies",
    tags=["admin-case-studies"],
)
_protected.include_router(
    analytics_router,
    prefix="/analytics",
    tags=["admin-analytics"],
)
_protected.include_router(
    newsletter_router,
    prefix="/newsletter",
    tags=["admin-newsletter"],
)
_protected.include_router(
    dashboard_router,
    prefix="/dashboard",
    tags=["admin-dashboard"],
)
admin_router.include_router(_protected)
