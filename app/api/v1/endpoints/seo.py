"""
SEO endpoints — sitemap, RSS 2.0 feed, and JSON Feed 1.1.

  GET /api/v1/sitemap.xml  — XML sitemap of all published articles + projects + static pages
  GET /api/v1/feed.xml     — RSS 2.0 feed of the 20 most recent published articles
  GET /api/v1/feed.json    — JSON Feed 1.1 of the 20 most recent published articles

No authentication required.  No new database tables — queries the existing
articles and projects tables (published only).
"""

from __future__ import annotations

import html
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db
from app.models.article import Article, ArticleStatus
from app.models.project import Project, ProjectStatus

logger = logging.getLogger(__name__)
router = APIRouter(tags=["seo"])

# Maximum items returned in any feed to keep response sizes sane.
_FEED_LIMIT = 20

# Static pages that are always included in the sitemap.
_STATIC_PAGES: list[tuple[str, str]] = [
    ("", "1.0"),       # home
    ("/about", "0.8"),
    ("/work", "0.8"),
    ("/writing", "0.8"),
    ("/resume", "0.7"),
    ("/contact", "0.7"),
    ("/engineering", "0.6"),
]


# ─── Helpers ─────────────────────────────────────────────────────────────────


def _now_rfc822() -> str:
    """Current time in RFC 822 format for RSS pubDate / lastBuildDate."""
    return datetime.now(UTC).strftime("%a, %d %b %Y %H:%M:%S +0000")


def _to_rfc822(dt: datetime | None) -> str:
    if dt is None:
        return _now_rfc822()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.strftime("%a, %d %b %Y %H:%M:%S +0000")


def _to_iso8601(dt: datetime | None) -> str:
    if dt is None:
        return datetime.now(UTC).isoformat()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.isoformat()


def _sitemap_url(loc: str, lastmod: str | None, priority: str) -> str:
    """Return a single <url> block for the sitemap."""
    lastmod_tag = f"    <lastmod>{lastmod}</lastmod>\n" if lastmod else ""
    return (
        "  <url>\n"
        f"    <loc>{html.escape(loc)}</loc>\n"
        f"{lastmod_tag}"
        f"    <changefreq>weekly</changefreq>\n"
        f"    <priority>{priority}</priority>\n"
        "  </url>\n"
    )


# ─── Endpoints ────────────────────────────────────────────────────────────────


@router.get("/sitemap.xml", include_in_schema=False)
async def sitemap_xml(db: AsyncSession = Depends(get_db)) -> Response:
    """Dynamic XML sitemap including static pages, all published articles, and all published projects."""
    base = settings.site_url.rstrip("/")

    articles_stmt = (
        select(Article)
        .where(Article.status == ArticleStatus.PUBLISHED)
        .order_by(Article.published_at.desc())
    )
    articles = list((await db.execute(articles_stmt)).scalars().all())

    projects_stmt = (
        select(Project)
        .where(Project.status == ProjectStatus.PUBLISHED)
        .order_by(Project.display_order.asc(), Project.created_at.desc())
    )
    projects = list((await db.execute(projects_stmt)).scalars().all())

    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>\n',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n',
    ]

    for path, priority in _STATIC_PAGES:
        parts.append(_sitemap_url(f"{base}{path}", None, priority))

    for article in articles:
        lastmod = _to_iso8601(article.published_at).split("T")[0]
        parts.append(_sitemap_url(f"{base}/writing/{article.slug}", lastmod, "0.7"))

    for project in projects:
        lastmod = _to_iso8601(project.created_at).split("T")[0]
        parts.append(_sitemap_url(f"{base}/work/{project.slug}", lastmod, "0.7"))

    parts.append("</urlset>")
    return Response(content="".join(parts), media_type="application/xml")


@router.get("/feed.xml", include_in_schema=False)
async def rss_feed(db: AsyncSession = Depends(get_db)) -> Response:
    """RSS 2.0 feed of the most recent published articles."""
    base = settings.site_url.rstrip("/")

    stmt = (
        select(Article)
        .where(Article.status == ArticleStatus.PUBLISHED)
        .order_by(Article.published_at.desc())
        .limit(_FEED_LIMIT)
    )
    articles = list((await db.execute(stmt)).scalars().all())

    items: list[str] = []
    for a in articles:
        link = f"{base}/writing/{a.slug}"
        items.append(
            "    <item>\n"
            f"      <title>{html.escape(a.title)}</title>\n"
            f"      <link>{html.escape(link)}</link>\n"
            f"      <description>{html.escape(a.summary)}</description>\n"
            f"      <pubDate>{_to_rfc822(a.published_at)}</pubDate>\n"
            f"      <guid isPermaLink=\"true\">{html.escape(link)}</guid>\n"
            f"      <category>{html.escape(a.category)}</category>\n"
            "    </item>\n"
        )

    feed = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        f"    <title>{html.escape('Bren Saud — Writing')}</title>\n"
        f"    <link>{html.escape(base)}</link>\n"
        f"    <description>{html.escape('Engineering articles on Python, FastAPI, distributed systems, and AI.')}</description>\n"
        f"    <language>en-us</language>\n"
        f"    <lastBuildDate>{_now_rfc822()}</lastBuildDate>\n"
        f"    <atom:link href=\"{html.escape(f'{base}/api/v1/feed.xml')}\" rel=\"self\" type=\"application/rss+xml\" />\n"
        + "".join(items)
        + "  </channel>\n"
        "</rss>"
    )
    return Response(content=feed, media_type="application/rss+xml")


@router.get("/feed.json", include_in_schema=False)
async def json_feed(db: AsyncSession = Depends(get_db)) -> Response:
    """JSON Feed 1.1 of the most recent published articles."""
    import json

    base = settings.site_url.rstrip("/")

    stmt = (
        select(Article)
        .where(Article.status == ArticleStatus.PUBLISHED)
        .order_by(Article.published_at.desc())
        .limit(_FEED_LIMIT)
    )
    articles = list((await db.execute(stmt)).scalars().all())

    feed_items = [
        {
            "id": f"{base}/writing/{a.slug}",
            "url": f"{base}/writing/{a.slug}",
            "title": a.title,
            "summary": a.summary,
            "content_text": a.body or a.summary,
            "date_published": _to_iso8601(a.published_at),
            "tags": a.tags,
        }
        for a in articles
    ]

    feed_obj = {
        "version": "https://jsonfeed.org/version/1.1",
        "title": "Bren Saud — Writing",
        "home_page_url": base,
        "feed_url": f"{base}/api/v1/feed.json",
        "description": "Engineering articles on Python, FastAPI, distributed systems, and AI.",
        "language": "en",
        "items": feed_items,
    }

    return Response(
        content=json.dumps(feed_obj, ensure_ascii=False),
        media_type="application/feed+json",
    )
