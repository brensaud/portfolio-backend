"""Explicit PostgreSQL profile: requires TEST_POSTGRES_URL; never silently skips.

Run alongside tests/admin/test_project_management.py and tests/test_projects.py.
The shared fixture creates and drops only a randomly named test schema.
"""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.session import get_db
from app.main import app
from app.models.audit_log import AdminAuditLog
from app.models.project import Project
from app.repositories.audit_repo import AuditRepository
from app.schemas.admin.project import ProjectCreate
from app.services.admin_project_service import AdminProjectService
from tests.admin.conftest import admin_settings as admin_settings
from tests.admin.conftest import test_admin_hash as test_admin_hash
from tests.admin.test_admin_projects import _VALID_CREATE, BASE, _login
from tests.conftest import test_engine as test_engine


@pytest.fixture
def sessions(test_engine):
    assert test_engine.dialect.name == "postgresql", "Set TEST_POSTGRES_URL for this profile."
    return async_sessionmaker(test_engine, expire_on_commit=False)


async def test_concurrent_create_returns_201_and_409(sessions, admin_settings, monkeypatch):
    async def database():
        async with sessions() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_db, database)
    monkeypatch.setattr(app.state, "redis", None, raising=False)
    barrier = asyncio.Barrier(2)
    original = AdminProjectService._unique_slug

    async def same_slug(self, base):
        slug = await original(self, base)
        await asyncio.wait_for(barrier.wait(), timeout=10)
        return slug

    monkeypatch.setattr(AdminProjectService, "_unique_slug", same_slug)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _login(client)
        results = await asyncio.wait_for(
            asyncio.gather(*(client.post(BASE, json=_VALID_CREATE) for _ in range(2))), 15
        )
        assert sorted(response.status_code for response in results) == [201, 409]
        conflict = next(response for response in results if response.status_code == 409)
        assert conflict.headers["cache-control"] == "no-store"
        assert "INSERT" not in conflict.text and "constraint" not in conflict.text

    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(Project)) == 1
        assert (
            await session.scalar(
                select(func.count())
                .select_from(AdminAuditLog)
                .where(AdminAuditLog.action == "admin.project.created")
            )
            == 1
        )


async def test_database_enforces_unique_slug(sessions):
    async with sessions() as session:
        first = await AdminProjectService(session).create_project(
            ProjectCreate(**_VALID_CREATE), actor="admin@example.com", ip_address=None
        )
    async with sessions() as session:
        session.add(
            Project(slug=first.slug, title="Duplicate", description="Test", category="Test")
        )
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()
        assert await session.scalar(select(func.count()).select_from(Project)) == 1


@pytest.mark.parametrize("failure", ["audit", "commit"])
async def test_failed_create_rolls_back_project_and_audit(sessions, monkeypatch, failure):
    original = AuditRepository.write

    async def failed_audit(self, **kwargs):
        await original(self, **kwargs)
        raise RuntimeError("audit write failed")

    async def failed_commit():
        raise RuntimeError("commit unavailable")

    if failure == "audit":
        monkeypatch.setattr(AuditRepository, "write", failed_audit)
    with pytest.raises(RuntimeError):
        async with sessions() as session:
            if failure == "commit":
                monkeypatch.setattr(session, "commit", failed_commit)
            await AdminProjectService(session).create_project(
                ProjectCreate(**_VALID_CREATE), actor="admin@example.com", ip_address=None
            )
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(Project)) == 0
        assert await session.scalar(select(func.count()).select_from(AdminAuditLog)) == 0


async def test_concurrent_feature_toggles_preserve_all_mutations(sessions):
    async with sessions() as session:
        project = await AdminProjectService(session).create_project(
            ProjectCreate(**_VALID_CREATE), actor="admin@example.com", ip_address=None
        )
    barrier = asyncio.Barrier(4)

    async def toggle():
        async with sessions() as session:
            await asyncio.wait_for(barrier.wait(), timeout=10)
            return await AdminProjectService(session).toggle_feature(
                project.id, actor="admin@example.com", ip_address=None
            )

    results = await asyncio.wait_for(asyncio.gather(*(toggle() for _ in range(4))), 15)
    assert sorted(item.is_featured for item in results) == [False, False, True, True]
    async with sessions() as session:
        stored = await session.get(Project, project.id)
        assert stored is not None and stored.is_featured is False
        assert (
            await session.scalar(
                select(func.count())
                .select_from(AdminAuditLog)
                .where(AdminAuditLog.action == "admin.project.feature_toggled")
            )
            == 4
        )
