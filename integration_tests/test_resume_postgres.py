"""Resume lifecycle against real PostgreSQL migrations and independent transactions."""

import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.audit_log import AdminAuditLog
from app.models.resume import ResumeProfile, ResumeVersion
from app.repositories.audit_repo import AuditRepository
from app.schemas.admin.resume_versions import ResumeUploadMetadata
from app.services.resume_version_service import ResumeVersionService
from tests.admin.test_resume_versions import pdf_bytes
from tests.conftest import test_engine as test_engine

ACTOR = {"actor": "admin@example.com", "ip_address": None}


@pytest.fixture
def sessions(test_engine):
    assert test_engine.dialect.name == "postgresql", "Set TEST_POSTGRES_URL for this profile."
    return async_sessionmaker(test_engine, expire_on_commit=False)


async def create(sessions, label="A"):
    async with sessions() as session:
        return await ResumeVersionService(session).upload(
            ResumeUploadMetadata(label=label, filename="resume.pdf"), pdf_bytes(), **ACTOR
        )


async def test_real_storage_switch_deactivate_delete(sessions):
    a = await create(sessions, "A")
    b = await create(sessions, "B")
    for version in (a, b):
        async with sessions() as session:
            await ResumeVersionService(session).mutate(version.id, "activate", **ACTOR)
        async with sessions() as session:
            service = ResumeVersionService(session)
            assert await service.download() == (version.id, pdf_bytes())
            assert [v.id for v in (await service.list_versions()).items if v.is_active] == [
                version.id
            ]
    async with sessions() as session:
        await ResumeVersionService(session).mutate(a.id, "delete", **ACTOR)
    async with sessions() as session:
        service = ResumeVersionService(session)
        with pytest.raises(HTTPException) as error:
            await service.mutate(b.id, "delete", **ACTOR)
        assert error.value.status_code == 409
        await service.mutate(b.id, "deactivate", **ACTOR)
        await service.mutate(b.id, "delete", **ACTOR)
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(ResumeVersion)) == 0
        assert await session.scalar(select(func.count()).select_from(AdminAuditLog)) == 7


async def test_database_restricts_active_version_deletion(sessions):
    version = await create(sessions)
    async with sessions() as session:
        await ResumeVersionService(session).mutate(version.id, "activate", **ACTOR)
    async with sessions() as session:
        with pytest.raises(IntegrityError):
            await session.execute(delete(ResumeVersion).where(ResumeVersion.id == version.id))
            await session.commit()
        await session.rollback()
    async with sessions() as session:
        assert (await ResumeVersionService(session).download())[0] == version.id


async def test_concurrent_upload_capacity_and_singleton_creation(sessions):
    # Exercise an unseeded profile as well as the normal migration-seeded production path.
    async with sessions() as session:
        await session.execute(delete(ResumeProfile))
        await session.commit()
    await asyncio.wait_for(asyncio.gather(create(sessions, "A"), create(sessions, "B")), 15)
    for index in range(17):
        await create(sessions, str(index))
    barrier = asyncio.Barrier(2)

    async def upload():
        await barrier.wait()
        try:
            await create(sessions, "Final slot")
            return 201
        except HTTPException as error:
            return error.status_code

    assert sorted(await asyncio.wait_for(asyncio.gather(upload(), upload()), 15)) == [201, 409]
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(ResumeVersion)) == 20
        assert await session.scalar(select(func.count()).select_from(AdminAuditLog)) == 20
        assert await session.scalar(select(func.count()).select_from(ResumeProfile)) == 1


async def test_concurrent_activation_preserves_single_active_and_audits(sessions):
    versions = [await create(sessions, str(index)) for index in range(4)]
    barrier = asyncio.Barrier(4)

    async def activate(version):
        async with sessions() as session:
            await barrier.wait()
            await ResumeVersionService(session).mutate(version.id, "activate", **ACTOR)

    await asyncio.wait_for(asyncio.gather(*(activate(version) for version in versions)), 15)
    async with sessions() as session:
        service = ResumeVersionService(session)
        active = [v.id for v in (await service.list_versions()).items if v.is_active]
        assert len(active) == 1
        assert (await service.download())[0] == active[0]
        events = (
            await session.scalars(
                select(AdminAuditLog).where(
                    AdminAuditLog.action == "admin.resume.version.activated"
                )
            )
        ).all()
        assert len(events) == 4
        assert {event.resource_id for event in events} == {str(v.id) for v in versions}


async def test_concurrent_activation_and_delete_are_consistent(sessions):
    version = await create(sessions)
    barrier = asyncio.Barrier(2)

    async def mutate(action):
        async with sessions() as session:
            await barrier.wait()
            try:
                await ResumeVersionService(session).mutate(version.id, action, **ACTOR)
                return action
            except HTTPException as error:
                return error.status_code

    results = await asyncio.wait_for(asyncio.gather(mutate("activate"), mutate("delete")), 15)
    assert results in (["activate", 409], [404, "delete"])
    async with sessions() as session:
        profile = await session.get(ResumeProfile, 1)
        assert profile is not None
        count = await session.scalar(select(func.count()).select_from(ResumeVersion))
        assert count == (1 if profile.active_version_id else 0)


@pytest.mark.parametrize("action", ["upload", "activate", "deactivate", "delete"])
@pytest.mark.parametrize("failure", ["audit", "commit"])
async def test_failed_mutations_rollback_real_bytes_pointer_and_audit(
    sessions,
    monkeypatch,
    action,
    failure,
):
    version = await create(sessions)
    if action == "deactivate":
        async with sessions() as session:
            await ResumeVersionService(session).mutate(version.id, "activate", **ACTOR)
    original = AuditRepository.write

    async def fail_audit(self, **kwargs):
        await original(self, **kwargs)
        raise RuntimeError("audit unavailable after flush")

    async def fail_commit():
        raise RuntimeError("commit unavailable")

    if failure == "audit":
        monkeypatch.setattr(AuditRepository, "write", fail_audit)
    with pytest.raises(RuntimeError):
        async with sessions() as session:
            if failure == "commit":
                monkeypatch.setattr(session, "commit", fail_commit)
            service = ResumeVersionService(session)
            if action == "upload":
                await service.upload(
                    ResumeUploadMetadata(label="Failed", filename="f.pdf"), pdf_bytes(), **ACTOR
                )
            else:
                await service.mutate(version.id, action, **ACTOR)
    async with sessions() as session:
        service = ResumeVersionService(session)
        assert await service.download(version.id) == (version.id, pdf_bytes())
        assert await session.scalar(select(func.count()).select_from(ResumeVersion)) == 1
        assert await session.scalar(select(func.count()).select_from(AdminAuditLog)) == (
            2 if action == "deactivate" else 1
        )
        profile = await session.get(ResumeProfile, 1)
        assert profile is not None
        assert profile.active_version_id == (version.id if action == "deactivate" else None)


async def test_existing_resume_json_sections_round_trip(sessions):
    from app.repositories.resume_repo import ResumeRepository
    from app.services.resume_service import ResumeService

    async with sessions() as session:
        repo = ResumeRepository(session)
        await repo.update_profile(
            headline="PostgreSQL engineer",
            summary_paragraphs=["Paragraph one", "Paragraph two"],
            pdf_url="/legacy.pdf",
        )
        experience = await repo.create_experience(
            role="Engineer", context="Portfolio", period="2026", highlights=["Reliable PDF storage"]
        )
        skills = await repo.create_skill_group(
            group_name="Resume integration", skills=["Python", "PostgreSQL"]
        )
        await session.commit()
        experience_id, skills_id = experience.id, skills.id
    async with sessions() as session:
        public = await ResumeService(session).get_public()
        assert public.profile.summary_paragraphs == ["Paragraph one", "Paragraph two"]
        assert public.profile.pdf_url == "/legacy.pdf"
        assert next(row for row in public.experience if row.id == experience_id).highlights == [
            "Reliable PDF storage"
        ]
        assert next(row for row in public.skill_groups if row.id == skills_id).skills == [
            "Python",
            "PostgreSQL",
        ]
