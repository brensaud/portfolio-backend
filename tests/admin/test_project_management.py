"""Sprint 3 regressions for validation, transactions and public compatibility."""

import json
import re
import uuid
from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.main import app
from app.models.audit_log import AdminAuditLog
from app.models.project import Project, ProjectStatus
from app.repositories.audit_repo import AuditRepository
from app.schemas.admin.project import ProjectUpdate
from app.services.admin_project_service import AdminProjectService
from tests.admin.test_admin_projects import _VALID_CREATE, BASE, _login, _seed


@pytest.mark.parametrize(
    "method,path,payload",
    [
        ("get", "", None),
        ("post", "", _VALID_CREATE),
        ("get", "/{id}", None),
        ("put", "/{id}", {"title": "Updated"}),
        ("delete", "/{id}", None),
        ("patch", "/{id}/publish", None),
        ("patch", "/{id}/unpublish", None),
        ("patch", "/{id}/archive", None),
        ("patch", "/{id}/feature", None),
        ("patch", "/reorder", {"items": []}),
    ],
)
async def test_every_project_endpoint_requires_admin(admin_client, method, path, payload):
    response = await admin_client.request(method, BASE + path.format(id=uuid.uuid4()), json=payload)
    assert response.status_code == 401


async def test_forged_token_is_rejected(admin_client):
    admin_client.cookies.set("access_token", "not-a-signed-token", path="/admin/api")
    assert (await admin_client.get(BASE)).status_code == 401


async def test_audit_ip_ignores_untrusted_forwarded_header(admin_client, db_session):
    await _login(admin_client)
    response = await admin_client.post(
        BASE, json=_VALID_CREATE, headers={"X-Forwarded-For": "198.51.100.42"}
    )
    assert response.status_code == 201
    audit = (
        await db_session.execute(
            select(AdminAuditLog).where(AdminAuditLog.action == "admin.project.created")
        )
    ).scalar_one()
    assert audit.ip_address == "127.0.0.1"


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", "   "),
        ("description", "\n\t"),
        ("category", " "),
        ("title", "x" * 301),
        ("description", "x" * 5001),
        ("tech_stack", [" "]),
        ("tech_stack", ["x"] * 21),
        ("links", [{"label": " ", "href": "https://example.com", "type": "demo"}]),
        ("thumbnail_url", "https://"),
        ("thumbnail_url", "https://user:pass@example.com"),
        ("thumbnail_url", "https://example.com/" + "x" * 500),
        ("thumbnail_url", "https://example.com/a b"),
        ("display_order", -1),
        ("slug", "chosen-slug"),
        ("status", "published"),
    ],
)
async def test_create_and_update_validate_input(admin_client, db_session, field, value):
    await _login(admin_client)
    project = await _seed(db_session)
    assert (await admin_client.post(BASE, json={**_VALID_CREATE, field: value})).status_code == 422
    assert (await admin_client.put(f"{BASE}/{project.id}", json={field: value})).status_code == 422


@pytest.mark.parametrize(
    "field",
    ["title", "description", "category", "tech_stack", "links", "is_featured", "display_order"],
)
async def test_nonnullable_updates_reject_null(admin_client, db_session, field):
    await _login(admin_client)
    project = await _seed(db_session)
    assert (await admin_client.put(f"{BASE}/{project.id}", json={field: None})).status_code == 422


async def test_nullable_clear_omission_and_false_values(admin_client):
    await _login(admin_client)
    result = await admin_client.post(
        BASE,
        json={
            **_VALID_CREATE,
            "subtitle": "Subtitle",
            "thumbnail_url": "https://example.com/image.png",
            "is_featured": True,
        },
    )
    project = result.json()
    path = f"{BASE}/{project['id']}"
    kept = (await admin_client.put(path, json={"title": "Renamed"})).json()
    assert kept["subtitle"] == "Subtitle"
    assert kept["thumbnail_url"] == project["thumbnail_url"]
    assert kept["slug"] == project["slug"]
    cleared = (
        await admin_client.put(
            path,
            json={
                "subtitle": None,
                "thumbnail_url": None,
                "is_featured": False,
                "tech_stack": [],
                "links": [],
                "display_order": 0,
            },
        )
    ).json()
    assert cleared["subtitle"] is None and cleared["thumbnail_url"] is None
    assert cleared["is_featured"] is False and cleared["tech_stack"] == []
    assert cleared["links"] == [] and cleared["display_order"] == 0
    assert (
        await admin_client.put(
            path, json={"thumbnail_url": "https://example.com/image.png", "clear_thumbnail": True}
        )
    ).status_code == 422


@pytest.mark.parametrize("title", ["!!!", "नमस्ते", "Café API", "x" * 199 + " - tail"])
async def test_generated_slugs_are_valid_unique_and_bounded(admin_client, title):
    await _login(admin_client)
    first = await admin_client.post(BASE, json={**_VALID_CREATE, "title": title})
    second = await admin_client.post(BASE, json={**_VALID_CREATE, "title": title})
    assert first.status_code == second.status_code == 201
    for response in (first, second):
        slug = response.json()["slug"]
        assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug)
        assert len(slug) <= 250
    assert first.json()["slug"] != second.json()["slug"]


async def test_database_slug_collision_returns_409_without_audit(
    admin_client, db_session, monkeypatch
):
    await _login(admin_client)
    await _seed(db_session, slug="occupied")

    async def raced_slug(self, base):
        return "occupied"

    monkeypatch.setattr(AdminProjectService, "_unique_slug", raced_slug)
    response = await admin_client.post(BASE, json=_VALID_CREATE)
    assert response.status_code == 409
    assert len((await db_session.execute(select(Project))).scalars().all()) == 1
    logs = (
        (
            await db_session.execute(
                select(AdminAuditLog).where(AdminAuditLog.action == "admin.project.created")
            )
        )
        .scalars()
        .all()
    )
    assert logs == []


async def test_lifecycle_preserves_public_visibility_and_audit(admin_client, db_session):
    await _login(admin_client)
    created = (await admin_client.post(BASE, json=_VALID_CREATE)).json()
    path = f"{BASE}/{created['id']}"
    public = f"/api/v1/projects/{created['slug']}"
    assert (await admin_client.get(public)).status_code == 404
    for action, state, public_status in [
        ("publish", "published", 200),
        ("unpublish", "draft", 404),
        ("publish", "published", 200),
        ("archive", "archived", 404),
        ("unpublish", "draft", 404),
    ]:
        response = await admin_client.patch(f"{path}/{action}")
        assert response.status_code == 200 and response.json()["status"] == state
        assert (await admin_client.get(public)).status_code == public_status
        listing = (await admin_client.get("/api/v1/projects")).json()
        assert listing["total"] == (1 if state == "published" else 0)
    await admin_client.put(path, json={"title": "New title"})
    await admin_client.patch(f"{path}/feature")
    await admin_client.patch(
        f"{BASE}/reorder", json={"items": [{"id": created["id"], "display_order": 5}]}
    )
    assert (await admin_client.delete(path)).status_code == 204
    assert (await admin_client.get(path)).status_code == 404
    logs = (
        (
            await db_session.execute(
                select(AdminAuditLog).where(AdminAuditLog.resource_type == "project")
            )
        )
        .scalars()
        .all()
    )
    actions = {log.action for log in logs}
    assert {
        f"admin.project.{action}"
        for action in [
            "created",
            "updated",
            "published",
            "unpublished",
            "archived",
            "feature_toggled",
            "reordered",
            "deleted",
        ]
    } <= actions
    restore_logs = [
        json.loads(log.metadata_) for log in logs if log.action == "admin.project.unpublished"
    ]
    assert {"status_before": "archived", "status_after": "draft"} in restore_logs
    assert all("description" not in json.loads(log.metadata_) for log in logs)


@pytest.mark.parametrize(
    "operation",
    ["update_project", "publish_project", "unpublish_project", "archive_project", "delete_project"],
)
async def test_audit_failure_rolls_back_project_mutation(db_session, monkeypatch, operation):
    project = await _seed(db_session, status=ProjectStatus.PUBLISHED)
    project_id = project.id

    async def fail(*args, **kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(AuditRepository, "write", fail)
    args = [project_id]
    if operation == "update_project":
        args.append(ProjectUpdate(title="Changed"))
    with pytest.raises(RuntimeError):
        await getattr(AdminProjectService(db_session), operation)(
            *args, actor="admin@example.com", ip_address=None
        )
    await db_session.rollback()
    persisted = (
        await db_session.execute(select(Project).where(Project.id == project_id))
    ).scalar_one()
    assert persisted.status == ProjectStatus.PUBLISHED
    assert persisted.title == "Seed Project"


async def test_list_search_sort_pagination_and_no_store(admin_client, db_session):
    await _login(admin_client)
    first = await _seed(db_session, slug="a", title="100% project", display_order=2)
    second = await _seed(db_session, slug="b", title="Other project", display_order=1)
    first.created_at = second.created_at = datetime(2026, 1, 1, tzinfo=UTC)
    await db_session.commit()
    response = await admin_client.get(BASE, params={"search": "%"})
    assert response.json()["total"] == 1
    assert response.headers["cache-control"] == "no-store"
    for sort in ["display_order_asc", "created_at_asc", "created_at_desc"]:
        ids = []
        for page in (1, 2):
            result = (
                await admin_client.get(BASE, params={"page": page, "page_size": 1, "sort": sort})
            ).json()
            assert result["pages"] == 2 and result["total"] == 2
            ids.append(result["items"][0]["id"])
        assert len(set(ids)) == 2
        if sort == "display_order_asc":
            assert ids == [str(second.id), str(first.id)]
    for query in [{"page": 0}, {"page_size": 101}, {"status": "unknown"}, {"sort": "unknown"}]:
        assert (await admin_client.get(BASE, params=query)).status_code == 422
    duplicate = {"id": str(first.id), "display_order": 0}
    assert (
        await admin_client.patch(f"{BASE}/reorder", json={"items": [duplicate, duplicate]})
    ).status_code == 422


@pytest.mark.parametrize(
    "authenticated,path,expected",
    [
        (False, "", 401),
        (True, "/00000000-0000-0000-0000-000000000000", 404),
        (True, "?page=0", 422),
        (True, "?sort=title", 422),
    ],
)
async def test_admin_error_responses_are_not_cached(admin_client, authenticated, path, expected):
    if authenticated:
        await _login(admin_client)
    response = await admin_client.get(BASE + path)
    assert response.status_code == expected
    assert response.headers["cache-control"] == "no-store"


async def test_internal_errors_are_private_and_do_not_leak_details(admin_client, monkeypatch):
    await _login(admin_client)

    async def fail(*args, **kwargs):
        raise RuntimeError("private database connection details")

    monkeypatch.setattr(AdminProjectService, "create_project", fail)
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
        cookies=admin_client.cookies,
    ) as client:
        response = await client.post(BASE, json=_VALID_CREATE)
    assert response.status_code == 500
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"detail": "An unexpected error occurred. Please try again later."}
