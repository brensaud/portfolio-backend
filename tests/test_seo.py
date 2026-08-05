"""Tests for SEO endpoints: GET /api/v1/sitemap.xml, /feed.xml, /feed.json."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.article import Article, ArticleStatus
from app.models.project import Project, ProjectStatus

SITEMAP_URL = "/api/v1/sitemap.xml"
RSS_URL = "/api/v1/feed.xml"
JSON_FEED_URL = "/api/v1/feed.json"


# ── Seed helpers ──────────────────────────────────────────────────────────────


async def _seed_article(
    db: AsyncSession,
    *,
    slug: str = "test-article",
    title: str = "Test Article",
    status: ArticleStatus = ArticleStatus.PUBLISHED,
) -> Article:
    article = Article(
        slug=slug,
        title=title,
        summary="A short summary for the article.",
        body="# Heading\n\nSome body content.",
        category="Backend",
        status=status,
        tags=["python", "fastapi"],
        published_at=datetime.now(UTC) if status == ArticleStatus.PUBLISHED else None,
    )
    db.add(article)
    await db.commit()
    await db.refresh(article)
    return article


async def _seed_project(
    db: AsyncSession,
    *,
    slug: str = "test-project",
    title: str = "Test Project",
    status: ProjectStatus = ProjectStatus.PUBLISHED,
) -> Project:
    project = Project(
        slug=slug,
        title=title,
        description="A project description.",
        category="Backend",
        status=status,
        tech_stack=["Python"],
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return project


# ── Sitemap ───────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_sitemap_returns_200(client: AsyncClient) -> None:
    resp = await client.get(SITEMAP_URL)
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_sitemap_content_type(client: AsyncClient) -> None:
    resp = await client.get(SITEMAP_URL)
    assert "xml" in resp.headers["content-type"]


@pytest.mark.asyncio
async def test_sitemap_contains_static_pages(client: AsyncClient) -> None:
    resp = await client.get(SITEMAP_URL)
    body = resp.text
    assert "/about" in body
    assert "/writing" in body
    assert "/work" in body


@pytest.mark.asyncio
async def test_sitemap_includes_published_article(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _seed_article(db_session, slug="my-article")
    resp = await client.get(SITEMAP_URL)
    assert "/writing/my-article" in resp.text


@pytest.mark.asyncio
async def test_sitemap_excludes_draft_article(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _seed_article(db_session, slug="draft-article", status=ArticleStatus.DRAFT)
    resp = await client.get(SITEMAP_URL)
    assert "draft-article" not in resp.text


@pytest.mark.asyncio
async def test_sitemap_includes_published_project(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _seed_project(db_session, slug="my-project")
    resp = await client.get(SITEMAP_URL)
    assert "/work/my-project" in resp.text


@pytest.mark.asyncio
async def test_sitemap_excludes_draft_project(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _seed_project(db_session, slug="draft-project", status=ProjectStatus.DRAFT)
    resp = await client.get(SITEMAP_URL)
    assert "draft-project" not in resp.text


# ── RSS feed ──────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_rss_returns_200(client: AsyncClient) -> None:
    resp = await client.get(RSS_URL)
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_rss_content_type(client: AsyncClient) -> None:
    resp = await client.get(RSS_URL)
    assert "xml" in resp.headers["content-type"]


@pytest.mark.asyncio
async def test_rss_contains_rss_root(client: AsyncClient) -> None:
    resp = await client.get(RSS_URL)
    assert '<rss version="2.0"' in resp.text


@pytest.mark.asyncio
async def test_rss_includes_published_article(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _seed_article(db_session, slug="rss-article", title="RSS Test")
    resp = await client.get(RSS_URL)
    body = resp.text
    assert "RSS Test" in body
    assert "/writing/rss-article" in body


@pytest.mark.asyncio
async def test_rss_excludes_draft_article(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _seed_article(db_session, slug="rss-draft", status=ArticleStatus.DRAFT)
    resp = await client.get(RSS_URL)
    assert "rss-draft" not in resp.text


@pytest.mark.asyncio
async def test_rss_empty_channel_when_no_articles(client: AsyncClient) -> None:
    resp = await client.get(RSS_URL)
    assert resp.status_code == 200
    assert "<item>" not in resp.text


# ── JSON Feed ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_json_feed_returns_200(client: AsyncClient) -> None:
    resp = await client.get(JSON_FEED_URL)
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_json_feed_content_type(client: AsyncClient) -> None:
    resp = await client.get(JSON_FEED_URL)
    assert "json" in resp.headers["content-type"]


@pytest.mark.asyncio
async def test_json_feed_version(client: AsyncClient) -> None:
    resp = await client.get(JSON_FEED_URL)
    body = resp.json()
    assert body["version"] == "https://jsonfeed.org/version/1.1"


@pytest.mark.asyncio
async def test_json_feed_includes_published_article(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _seed_article(db_session, slug="json-article", title="JSON Feed Test")
    resp = await client.get(JSON_FEED_URL)
    body = resp.json()
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["title"] == "JSON Feed Test"
    assert "/writing/json-article" in item["url"]


@pytest.mark.asyncio
async def test_json_feed_excludes_draft(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _seed_article(db_session, slug="json-draft", status=ArticleStatus.DRAFT)
    resp = await client.get(JSON_FEED_URL)
    assert resp.json()["items"] == []


@pytest.mark.asyncio
async def test_json_feed_item_has_required_fields(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await _seed_article(db_session, slug="fields-check")
    resp = await client.get(JSON_FEED_URL)
    item = resp.json()["items"][0]
    for field in ("id", "url", "title", "summary", "content_text", "date_published"):
        assert field in item, f"Missing field: {field}"
