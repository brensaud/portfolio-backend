"""Resume PDF security, lifecycle, public compatibility, and transaction regressions."""

from __future__ import annotations

import json
import uuid
from io import BytesIO
from urllib.parse import quote

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, TextStringObject
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AdminAuditLog
from app.models.resume import ResumeProfile, ResumeVersion
from app.repositories.audit_repo import AuditRepository
from app.schemas.admin.resume_versions import MAX_PDF_BYTES, ResumeUploadMetadata
from app.services.resume_pdf import validate_resume_pdf
from app.services.resume_version_service import ResumeVersionService
from tests.admin.test_admin_resume import _login

BASE = "/admin/api/resume/versions"


def pdf_bytes(*, pages: int = 1, encrypted: bool = False, script: bool = False) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    if encrypted:
        writer.encrypt("secret")
    if script:
        writer.add_open_action(
            DictionaryObject(
                {
                    NameObject("/S"): NameObject("/JavaScript"),
                    NameObject("/JS"): TextStringObject("app.alert('not allowed')"),
                }
            )
        )
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def upload_headers(filename: str = "Resume.pdf", label: str = "September") -> dict[str, str]:
    return {
        "Content-Type": "application/pdf",
        "X-Resume-Metadata": quote(json.dumps({"filename": filename, "label": label})),
    }


async def upload(client: AsyncClient, label: str = "September") -> dict:
    response = await client.post(BASE, headers=upload_headers(label=label), content=pdf_bytes())
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", ""),
        ("POST", ""),
        ("GET", "/{id}"),
        ("GET", "/{id}/download"),
        ("PATCH", "/{id}/activate"),
        ("PATCH", "/{id}/deactivate"),
        ("DELETE", "/{id}"),
    ],
)
async def test_every_version_route_requires_auth(
    admin_client: AsyncClient, method: str, path: str
) -> None:
    response = await admin_client.request(method, BASE + path.format(id=uuid.uuid4()))
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


async def test_upload_metadata_detail_and_safe_download(admin_client: AsyncClient) -> None:
    await _login(admin_client)
    row = await upload(admin_client, label="Résumé 2026")
    assert row["label"] == "Résumé 2026"
    assert not row["is_active"]
    assert row["original_filename"] == "Resume.pdf"
    assert row["mime_type"] == "application/pdf"
    assert row["size_bytes"] == len(pdf_bytes())
    assert "content" not in row
    detail = await admin_client.get(f"{BASE}/{row['id']}")
    assert detail.json() == row
    listing = await admin_client.get(BASE)
    assert listing.json()["items"] == [row]
    assert listing.json()["active_version_id"] is None
    assert listing.headers["cache-control"] == "no-store"
    download = await admin_client.get(f"{BASE}/{row['id']}/download")
    assert download.content == pdf_bytes()
    assert download.headers["content-type"] == "application/pdf"
    assert download.headers["cache-control"] == "no-store"
    assert download.headers["x-content-type-options"] == "nosniff"
    assert (
        download.headers["content-disposition"] == f'attachment; filename="resume-{row["id"]}.pdf"'
    )
    assert (await admin_client.get("/api/v1/resume/pdf")).status_code == 404


@pytest.mark.parametrize(
    "filename",
    [
        "resume.txt",
        "../resume.pdf",
        "a\\resume.pdf",
        "C:resume.pdf",
        "..pdf",
        "resume.pdf.exe",
        "evil\n.pdf",
        "x" * 181 + ".pdf",
    ],
)
async def test_unsafe_filenames_rejected(admin_client: AsyncClient, filename: str) -> None:
    await _login(admin_client)
    response = await admin_client.post(BASE, headers=upload_headers(filename), content=pdf_bytes())
    assert response.status_code == 422
    assert (await admin_client.get(BASE)).json()["items"] == []


@pytest.mark.parametrize("mime", ["text/plain", "application/octet-stream", "image/png", ""])
async def test_wrong_mime_rejected(admin_client: AsyncClient, mime: str) -> None:
    await _login(admin_client)
    headers = upload_headers()
    headers["Content-Type"] = mime
    response = await admin_client.post(BASE, headers=headers, content=pdf_bytes())
    assert response.status_code == 415


@pytest.mark.parametrize(
    "metadata",
    [
        "",
        "not-json",
        "%FF",
        "x" * 4097,
        '{"label":"", "filename":"resume.pdf"}',
        '{"label":" ", "filename":"resume.pdf"}',
        '{"label":"Resume", "filename":"resume.pdf", "is_active":true}',
        '{"label":123, "filename":"resume.pdf"}',
    ],
)
async def test_metadata_validation(admin_client: AsyncClient, metadata: str) -> None:
    await _login(admin_client)
    headers = upload_headers()
    headers["X-Resume-Metadata"] = metadata
    response = await admin_client.post(BASE, headers=headers, content=pdf_bytes())
    assert response.status_code == 422
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"not a pdf",
        b"%PDF-1.7\nmalformed\n%%EOF",
        pdf_bytes()[:-6],
        pdf_bytes(encrypted=True),
        pdf_bytes(script=True),
        pdf_bytes(pages=0),
        pdf_bytes(pages=21),
    ],
)
async def test_invalid_pdf_rejected(admin_client: AsyncClient, content: bytes) -> None:
    await _login(admin_client)
    response = await admin_client.post(BASE, headers=upload_headers(), content=content)
    assert response.status_code == 422
    assert "malformed" not in response.text
    assert (await admin_client.get(BASE)).json()["items"] == []


@pytest.mark.parametrize("chunked", [False, True])
async def test_upload_size_bounded(admin_client: AsyncClient, chunked: bool) -> None:
    await _login(admin_client)
    data = b"x" * (MAX_PDF_BYTES + 1)

    async def chunks():
        yield data[:MAX_PDF_BYTES]
        yield data[MAX_PDF_BYTES:]

    response = await admin_client.post(
        BASE,
        headers=upload_headers(),
        content=chunks() if chunked else data,
    )
    assert response.status_code == 413
    assert (await admin_client.get(BASE)).json()["items"] == []


async def test_cross_origin_mutations_denied(admin_client: AsyncClient) -> None:
    await _login(admin_client)
    row = await upload(admin_client)
    headers = {**upload_headers(), "Origin": "https://attacker.example"}
    for method, path in [
        ("POST", ""),
        ("PATCH", f"/{row['id']}/activate"),
        ("PATCH", f"/{row['id']}/deactivate"),
        ("DELETE", f"/{row['id']}"),
    ]:
        response = await admin_client.request(
            method, BASE + path, headers=headers, content=pdf_bytes()
        )
        assert response.status_code == 403
    response = await admin_client.options(
        BASE,
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, X-Resume-Metadata",
        },
    )
    assert response.status_code == 200
    assert "X-Resume-Metadata" in response.headers["access-control-allow-headers"]


async def test_switch_deactivate_delete_and_legacy_compatibility(
    admin_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await _login(admin_client)
    response = await admin_client.put(
        "/admin/api/resume/profile",
        json={
            "headline": "Engineer",
            "summary_paragraphs": ["Existing content"],
            "pdf_url": "/resume.pdf",
        },
    )
    assert response.status_code == 200
    a = await upload(admin_client, "A")
    b = await upload(admin_client, "B")
    public = await admin_client.get("/api/v1/resume")
    assert public.json()["profile"]["pdf_url"] == "/resume.pdf"
    for version in (a, b):
        activated = await admin_client.patch(f"{BASE}/{version['id']}/activate")
        assert activated.status_code == 204
        assert activated.headers["cache-control"] == "no-store"
        items = (await admin_client.get(BASE)).json()["items"]
        assert [row["id"] for row in items if row["is_active"]] == [version["id"]]
        public = await admin_client.get("/api/v1/resume")
        assert public.json()["profile"]["pdf_url"] == "/api/v1/resume/pdf"
        assert public.json()["profile"]["summary_paragraphs"] == ["Existing content"]
        download = await admin_client.get("/api/v1/resume/pdf")
        assert download.content == pdf_bytes()
        assert download.headers["cache-control"] == "no-store"
    assert (await admin_client.patch(f"{BASE}/{b['id']}/activate")).status_code == 204
    assert (await admin_client.delete(f"{BASE}/{b['id']}")).status_code == 409
    assert (await admin_client.patch(f"{BASE}/{a['id']}/deactivate")).status_code == 409
    assert (await admin_client.delete(f"{BASE}/{a['id']}")).status_code == 204
    assert (await admin_client.get(f"{BASE}/{a['id']}/download")).status_code == 404
    assert (await admin_client.patch(f"{BASE}/{b['id']}/deactivate")).status_code == 204
    assert (await admin_client.get("/api/v1/resume/pdf")).status_code == 404
    assert (await admin_client.get("/api/v1/resume")).json()["profile"]["pdf_url"] is None
    # Editing text can no longer silently revive the legacy download.
    await admin_client.put(
        "/admin/api/resume/profile", json={"headline": "Updated", "pdf_url": "/old.pdf"}
    )
    assert (await admin_client.get("/api/v1/resume")).json()["profile"]["pdf_url"] is None
    assert (await admin_client.delete(f"{BASE}/{b['id']}")).status_code == 204
    assert await db_session.scalar(select(func.count()).select_from(ResumeVersion)) == 0
    events = list(
        (
            await db_session.scalars(
                select(AdminAuditLog)
                .where(AdminAuditLog.resource_type == "resume_version")
                .order_by(AdminAuditLog.created_at, AdminAuditLog.id)
            )
        ).all()
    )
    assert sorted(event.action for event in events) == sorted(
        [
            "admin.resume.version.uploaded",
            "admin.resume.version.uploaded",
            "admin.resume.version.activated",
            "admin.resume.version.activated",
            "admin.resume.version.deleted",
            "admin.resume.version.deactivated",
            "admin.resume.version.deleted",
        ]
    )
    assert all("Resume.pdf" not in (e.metadata_ or "") for e in events)


async def test_version_capacity_and_filename_collisions(admin_client: AsyncClient) -> None:
    await _login(admin_client)
    ids = {(await upload(admin_client))["id"] for _ in range(20)}
    assert len(ids) == 20
    response = await admin_client.post(BASE, headers=upload_headers(), content=pdf_bytes())
    assert response.status_code == 409
    assert len((await admin_client.get(BASE)).json()["items"]) == 20


@pytest.mark.parametrize(
    "path,method",
    [
        ("", "GET"),
        ("/download", "GET"),
        ("/activate", "PATCH"),
        ("/deactivate", "PATCH"),
        ("", "DELETE"),
    ],
)
async def test_missing_version(admin_client: AsyncClient, path: str, method: str) -> None:
    await _login(admin_client)
    response = await admin_client.request(method, f"{BASE}/{uuid.uuid4()}{path}")
    assert response.status_code == 404


@pytest.mark.parametrize("action", ["upload", "activate", "deactivate", "delete"])
async def test_audit_failure_rolls_back_bytes_and_lifecycle(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    action: str,
) -> None:
    service = ResumeVersionService(db_session)
    version = await service.upload(
        ResumeUploadMetadata(label="A", filename="a.pdf"),
        pdf_bytes(),
        actor="admin@example.com",
        ip_address=None,
    )
    if action == "deactivate":
        await service.mutate(version.id, "activate", actor="admin@example.com", ip_address=None)
    before = await db_session.scalar(select(func.count()).select_from(AdminAuditLog))

    async def fail(*args, **kwargs):
        raise RuntimeError("simulated audit storage failure")

    monkeypatch.setattr(AuditRepository, "write", fail)
    with pytest.raises(RuntimeError):
        if action == "upload":
            await service.upload(
                ResumeUploadMetadata(label="B", filename="b.pdf"),
                pdf_bytes(),
                actor="admin@example.com",
                ip_address=None,
            )
        else:
            await service.mutate(version.id, action, actor="admin@example.com", ip_address=None)
    db_session.expire_all()
    assert await db_session.scalar(select(func.count()).select_from(ResumeVersion)) == 1
    assert (await service.download(version.id))[1] == pdf_bytes()
    profile = await db_session.get(ResumeProfile, 1)
    assert profile is not None
    assert profile.active_version_id == (version.id if action == "deactivate" else None)
    assert await db_session.scalar(select(func.count()).select_from(AdminAuditLog)) == before


@pytest.mark.parametrize("failure", ["flush", "commit"])
async def test_database_failure_rolls_back_upload(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    async def fail(*args, **kwargs):
        raise RuntimeError("simulated database failure")

    monkeypatch.setattr(db_session, failure, fail)
    with pytest.raises(RuntimeError):
        await ResumeVersionService(db_session).upload(
            ResumeUploadMetadata(label="A", filename="a.pdf"),
            pdf_bytes(),
            actor="admin@example.com",
            ip_address=None,
        )
    monkeypatch.undo()
    assert await db_session.scalar(select(func.count()).select_from(ResumeVersion)) == 0
    assert await db_session.scalar(select(func.count()).select_from(AdminAuditLog)) == 0


async def test_audit_ip_uses_connection_not_untrusted_forwarded_header(
    admin_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    await _login(admin_client)
    response = await admin_client.post(
        BASE,
        headers={
            **upload_headers(),
            "X-Forwarded-For": "spoofed-secret",
        },
        content=pdf_bytes(),
    )
    assert response.status_code == 201
    event = await db_session.scalar(
        select(AdminAuditLog).where(AdminAuditLog.action == "admin.resume.version.uploaded")
    )
    assert event is not None
    assert event.ip_address == "127.0.0.1"


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "//evil.test/r.pdf",
        "https://user:password@evil.test/r.pdf",
        "/\\evil.test",
        "/x\n.pdf",
    ],
)
async def test_legacy_pdf_url_rejects_unsafe_schemes(admin_client: AsyncClient, url: str) -> None:
    await _login(admin_client)
    response = await admin_client.put(
        "/admin/api/resume/profile",
        json={
            "headline": "Engineer",
            "pdf_url": url,
        },
    )
    assert response.status_code == 422


def test_embedded_file_rejected() -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.add_attachment("hidden.txt", b"secret")
    buffer = BytesIO()
    writer.write(buffer)
    with pytest.raises(HTTPException):
        validate_resume_pdf(buffer.getvalue())


def test_ordinary_pdf_with_safe_links_is_valid() -> None:
    from pypdf.annotations import Link

    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.add_annotation(0, Link(rect=(0, 0, 100, 20), url="https://example.com"))
    buffer = BytesIO()
    writer.write(buffer)
    validate_resume_pdf(buffer.getvalue())


def test_unsafe_annotation_link_rejected() -> None:
    from pypdf.annotations import Link

    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    link = Link(rect=(0, 0, 100, 20), url="https://example.com")
    link["/A"][NameObject("/URI")] = TextStringObject("javascript:alert(1)")
    writer.add_annotation(0, link)
    buffer = BytesIO()
    writer.write(buffer)
    with pytest.raises(HTTPException):
        validate_resume_pdf(buffer.getvalue())


async def test_storage_failure_never_logs_pdf_or_filename(
    admin_client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch,
    caplog,
) -> None:
    from sqlalchemy.exc import StatementError

    from app.services.resume_version_service import logger

    # The PostgreSQL migration fixture calls Alembic fileConfig, which disables
    # existing application loggers. Enable this logger to assert actual redaction.
    monkeypatch.setattr(logger, "disabled", False)
    await _login(admin_client)

    async def fail(*args, **kwargs):
        raise StatementError(
            "PRIVATE_PDF_CONTENT",
            "INSERT resume_versions",
            {"content": b"PRIVATE_PDF_CONTENT", "filename": "private.pdf"},
            RuntimeError("PRIVATE_PDF_CONTENT"),
        )

    monkeypatch.setattr(db_session, "flush", fail)
    response = await admin_client.post(
        BASE, headers=upload_headers("private.pdf"), content=pdf_bytes()
    )
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert "PRIVATE_PDF_CONTENT" not in response.text + caplog.text
    assert "private.pdf" not in response.text + caplog.text
    assert "Resume storage mutation failed" in caplog.text
    assert await db_session.scalar(select(func.count()).select_from(ResumeVersion)) == 0
