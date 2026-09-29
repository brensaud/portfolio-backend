"""Tests for newsletter subscription endpoints."""

from __future__ import annotations

import uuid
from datetime import UTC
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.newsletter import NewsletterSubscriber
from app.services.email_service import AbstractEmailService
from tests.admin.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD

# Configure test credentials; requests still exercise real login and authorization.
pytestmark = pytest.mark.usefixtures("admin_settings")

PUBLIC_SUBSCRIBE = "/api/v1/newsletter/subscribe"
PUBLIC_CONFIRM = "/api/v1/newsletter/confirm"
PUBLIC_UNSUBSCRIBE = "/api/v1/newsletter/unsubscribe"
ADMIN_BASE = "/admin/api/newsletter"


# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
def mock_email():
    """Replace the email service with a no-op mock for all tests in this module."""
    from app.main import app as _app
    from app.services import email_service as _mod

    mock = AsyncMock(spec=AbstractEmailService)

    _app.dependency_overrides[_mod.get_email_service] = lambda: mock
    yield mock
    _app.dependency_overrides.pop(_mod.get_email_service, None)


async def _login(client: AsyncClient) -> None:
    resp = await client.post(
        "/admin/api/auth/login",
        json={"email": TEST_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
    )
    assert resp.status_code == 200


async def _seed_subscriber(
    db_session: AsyncSession,
    *,
    email: str = "test@example.com",
    status: str = "active",
    token: str | None = None,
) -> NewsletterSubscriber:
    sub = NewsletterSubscriber(
        id=uuid.uuid4(),
        email=email,
        status=status,
        token=token or str(uuid.uuid4()),
        source="footer",
    )
    if status == "active":
        from datetime import datetime

        sub.confirmed_at = datetime.now(tz=UTC)
    db_session.add(sub)
    await db_session.commit()
    await db_session.refresh(sub)
    return sub


# ── Public: subscribe ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_subscribe_new_email(client: AsyncClient, mock_email) -> None:
    resp = await client.post(
        PUBLIC_SUBSCRIBE,
        json={"email": "new@example.com", "source": "footer"},
    )
    assert resp.status_code == 200
    assert "inbox" in resp.json()["message"].lower()
    mock_email.send_newsletter_confirmation.assert_awaited_once()


@pytest.mark.asyncio
async def test_subscribe_invalid_email(client: AsyncClient, mock_email) -> None:
    resp = await client.post(PUBLIC_SUBSCRIBE, json={"email": "not-an-email"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_subscribe_missing_email(client: AsyncClient, mock_email) -> None:
    resp = await client.post(PUBLIC_SUBSCRIBE, json={})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_subscribe_already_active_no_duplicate(
    client: AsyncClient, db_session: AsyncSession, mock_email
) -> None:
    await _seed_subscriber(db_session, email="active@example.com", status="active")
    resp = await client.post(PUBLIC_SUBSCRIBE, json={"email": "active@example.com"})
    assert resp.status_code == 200
    # Confirmation email still sent (per spec) but no new DB row
    rows = (
        (
            await db_session.execute(
                select(NewsletterSubscriber).where(
                    NewsletterSubscriber.email == "active@example.com"
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_subscribe_resubscribe_unsubscribed(
    client: AsyncClient, db_session: AsyncSession, mock_email
) -> None:
    await _seed_subscriber(db_session, email="left@example.com", status="unsubscribed")
    resp = await client.post(PUBLIC_SUBSCRIBE, json={"email": "left@example.com"})
    assert resp.status_code == 200
    row = (
        await db_session.execute(
            select(NewsletterSubscriber).where(NewsletterSubscriber.email == "left@example.com")
        )
    ).scalar_one()
    assert row.status == "pending"


# ── Public: confirm ───────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_confirm_valid_token(
    client: AsyncClient, db_session: AsyncSession, mock_email
) -> None:
    sub = await _seed_subscriber(db_session, status="pending")
    resp = await client.get(f"{PUBLIC_CONFIRM}/{sub.token}")
    assert resp.status_code == 200
    assert "confirmed" in resp.json()["message"].lower()


@pytest.mark.asyncio
async def test_confirm_invalid_token(client: AsyncClient, mock_email) -> None:
    resp = await client.get(f"{PUBLIC_CONFIRM}/bad-token")
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_confirm_already_active(
    client: AsyncClient, db_session: AsyncSession, mock_email
) -> None:
    sub = await _seed_subscriber(db_session, status="active")
    resp = await client.get(f"{PUBLIC_CONFIRM}/{sub.token}")
    assert resp.status_code == 400


# ── Public: unsubscribe ───────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_unsubscribe_valid_token(
    client: AsyncClient, db_session: AsyncSession, mock_email
) -> None:
    sub = await _seed_subscriber(db_session, status="active")
    resp = await client.post(PUBLIC_UNSUBSCRIBE, json={"token": sub.token})
    assert resp.status_code == 200
    assert "unsubscribed" in resp.json()["message"].lower()


@pytest.mark.asyncio
async def test_unsubscribe_invalid_token(client: AsyncClient, mock_email) -> None:
    resp = await client.post(PUBLIC_UNSUBSCRIBE, json={"token": "bad-token"})
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_unsubscribe_already_unsubscribed(
    client: AsyncClient, db_session: AsyncSession, mock_email
) -> None:
    sub = await _seed_subscriber(db_session, status="unsubscribed")
    resp = await client.post(PUBLIC_UNSUBSCRIBE, json={"token": sub.token})
    assert resp.status_code == 400


# ── Admin: auth guard ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_list_requires_auth(client: AsyncClient) -> None:
    resp = await client.get(f"{ADMIN_BASE}/subscribers")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_export_requires_auth(client: AsyncClient) -> None:
    resp = await client.get(f"{ADMIN_BASE}/subscribers/export")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_delete_requires_auth(client: AsyncClient) -> None:
    resp = await client.delete(f"{ADMIN_BASE}/subscribers/{uuid.uuid4()}")
    assert resp.status_code == 401


# ── Admin: list ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_list_empty(client: AsyncClient) -> None:
    await _login(client)
    resp = await client.get(f"{ADMIN_BASE}/subscribers")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 0
    assert data["items"] == []


@pytest.mark.asyncio
async def test_list_returns_subscribers(client: AsyncClient, db_session: AsyncSession) -> None:
    await _login(client)
    await _seed_subscriber(db_session, email="a@example.com")
    await _seed_subscriber(db_session, email="b@example.com", status="pending")
    resp = await client.get(f"{ADMIN_BASE}/subscribers")
    assert resp.status_code == 200
    assert resp.json()["total"] == 2


@pytest.mark.asyncio
async def test_list_filter_by_status(client: AsyncClient, db_session: AsyncSession) -> None:
    await _login(client)
    await _seed_subscriber(db_session, email="c@example.com", status="active")
    await _seed_subscriber(db_session, email="d@example.com", status="pending")
    resp = await client.get(f"{ADMIN_BASE}/subscribers?status=active")
    assert resp.status_code == 200
    assert resp.json()["total"] == 1
    assert resp.json()["items"][0]["email"] == "c@example.com"


@pytest.mark.asyncio
async def test_list_search(client: AsyncClient, db_session: AsyncSession) -> None:
    await _login(client)
    await _seed_subscriber(db_session, email="search@gmail.com")
    await _seed_subscriber(db_session, email="other@yahoo.com")
    resp = await client.get(f"{ADMIN_BASE}/subscribers?search=gmail")
    assert resp.status_code == 200
    assert resp.json()["total"] == 1


# ── Admin: export ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_export_csv(client: AsyncClient, db_session: AsyncSession) -> None:
    await _login(client)
    await _seed_subscriber(db_session, email="export@example.com", status="active")
    resp = await client.get(f"{ADMIN_BASE}/subscribers/export")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "text/csv; charset=utf-8"
    assert "export@example.com" in resp.text


# ── Admin: delete ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_delete_subscriber(client: AsyncClient, db_session: AsyncSession) -> None:
    await _login(client)
    sub = await _seed_subscriber(db_session, email="todelete@example.com")
    resp = await client.delete(f"{ADMIN_BASE}/subscribers/{sub.id}")
    assert resp.status_code == 204


@pytest.mark.asyncio
async def test_delete_not_found(client: AsyncClient) -> None:
    await _login(client)
    resp = await client.delete(f"{ADMIN_BASE}/subscribers/{uuid.uuid4()}")
    assert resp.status_code == 404
