"""Tests for admin dashboard summary endpoint."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.article import Article, ArticleStatus
from app.models.audit_log import AdminAuditLog
from app.models.contact import ContactMessage, ContactStatus
from app.models.newsletter import NewsletterSubscriber
from app.models.project import Project, ProjectStatus
from tests.admin.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD

# Configure test credentials; requests still exercise real login and authorization.
pytestmark = pytest.mark.usefixtures("admin_settings")

BASE = "/admin/api/dashboard"


async def _login(client: AsyncClient) -> None:
    resp = await client.post(
        "/admin/api/auth/login",
        json={"email": TEST_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
    )
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_summary_requires_auth(client: AsyncClient) -> None:
    resp = await client.get(f"{BASE}/summary")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_summary_empty_db(client: AsyncClient) -> None:
    await _login(client)
    resp = await client.get(f"{BASE}/summary")
    assert resp.status_code == 200
    data = resp.json()
    assert data["unread_messages"] == 0
    assert data["total_articles"] == 0
    assert data["published_articles"] == 0
    assert data["total_projects"] == 0
    assert data["active_subscribers"] == 0
    assert data["views_7d"] == 0
    assert data["unique_sessions_7d"] == 0
    assert data["availability"] is None
    assert len(data["recent_activity"]) == 1
    assert data["recent_activity"][0]["action"] == "admin.login_success"
    assert data["recent_activity"][0]["actor"] == TEST_ADMIN_EMAIL


@pytest.mark.asyncio
async def test_summary_counts_messages(client: AsyncClient, db_session: AsyncSession) -> None:
    await _login(client)
    db_session.add(
        ContactMessage(
            id=uuid.uuid4(),
            name="Alice",
            email="a@test.com",
            subject="Hi",
            message="Hello",
            status=ContactStatus.UNREAD,
        )
    )
    db_session.add(
        ContactMessage(
            id=uuid.uuid4(),
            name="Bob",
            email="b@test.com",
            subject="Hi",
            message="Hello",
            status=ContactStatus.READ,
        )
    )
    await db_session.commit()

    resp = await client.get(f"{BASE}/summary")
    assert resp.status_code == 200
    data = resp.json()
    assert data["unread_messages"] == 1


@pytest.mark.asyncio
async def test_summary_counts_articles(client: AsyncClient, db_session: AsyncSession) -> None:
    await _login(client)
    now = datetime.now(tz=UTC)
    db_session.add(
        Article(
            id=uuid.uuid4(),
            slug="pub-1",
            title="Pub",
            summary="s",
            category="eng",
            status=ArticleStatus.PUBLISHED,
            published_at=now,
        )
    )
    db_session.add(
        Article(
            id=uuid.uuid4(),
            slug="draft-1",
            title="Draft",
            summary="s",
            category="eng",
            status=ArticleStatus.DRAFT,
        )
    )
    await db_session.commit()

    resp = await client.get(f"{BASE}/summary")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_articles"] == 2
    assert data["published_articles"] == 1


@pytest.mark.asyncio
async def test_summary_counts_projects(client: AsyncClient, db_session: AsyncSession) -> None:
    await _login(client)
    db_session.add(
        Project(
            id=uuid.uuid4(),
            slug="proj-1",
            title="P1",
            description="d",
            category="cat",
            status=ProjectStatus.PUBLISHED,
        )
    )
    db_session.add(
        Project(
            id=uuid.uuid4(),
            slug="proj-2",
            title="P2",
            description="d",
            category="cat",
            status=ProjectStatus.DRAFT,
        )
    )
    await db_session.commit()

    resp = await client.get(f"{BASE}/summary")
    data = resp.json()
    assert data["total_projects"] == 1  # published only


@pytest.mark.asyncio
async def test_summary_counts_subscribers(client: AsyncClient, db_session: AsyncSession) -> None:
    await _login(client)
    db_session.add(
        NewsletterSubscriber(
            id=uuid.uuid4(),
            email="s1@example.com",
            status="active",
            token=str(uuid.uuid4()),
            confirmed_at=datetime.now(tz=UTC),
        )
    )
    db_session.add(
        NewsletterSubscriber(
            id=uuid.uuid4(),
            email="s2@example.com",
            status="pending",
            token=str(uuid.uuid4()),
        )
    )
    await db_session.commit()

    resp = await client.get(f"{BASE}/summary")
    data = resp.json()
    assert data["active_subscribers"] == 1


@pytest.mark.asyncio
async def test_summary_recent_activity(client: AsyncClient, db_session: AsyncSession) -> None:
    await _login(client)
    db_session.add(
        AdminAuditLog(
            id=uuid.uuid4(),
            actor="admin@example.com",
            action="article.create",
            resource_type="article",
            resource_id=str(uuid.uuid4()),
        )
    )
    await db_session.commit()

    resp = await client.get(f"{BASE}/summary")
    data = resp.json()
    # login + the entry above — there may be a login audit entry too
    assert len(data["recent_activity"]) >= 1
    entry = next(e for e in data["recent_activity"] if e["action"] == "article.create")
    assert entry["actor"] == "admin@example.com"
    assert entry["resource_type"] == "article"


@pytest.mark.asyncio
async def test_summary_response_schema(client: AsyncClient) -> None:
    await _login(client)
    resp = await client.get(f"{BASE}/summary")
    assert resp.status_code == 200
    data = resp.json()
    expected_keys = {
        "unread_messages",
        "total_articles",
        "published_articles",
        "total_projects",
        "active_subscribers",
        "views_7d",
        "unique_sessions_7d",
        "availability",
        "recent_activity",
    }
    assert expected_keys.issubset(data.keys())
