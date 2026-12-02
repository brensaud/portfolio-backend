# Resume PDF management

Sprint 4 extends the existing resume CMS with bounded, durable PDF versions. Existing
profile, experience, skills, education and certification routes remain available.

## Storage and deployment

PDF bytes and metadata live in `resume_versions` in the existing PostgreSQL database.
No upload directory, Render disk, Vercel filesystem, or additional storage provider is used.
Each version is limited to 5 MiB and there are at most 20 versions (100 MiB of live PDF
payload). Database backups must therefore include these documents. Normal PostgreSQL
vacuum, WAL, and backup retention still apply.

Run `uv run alembic upgrade head` before deploying the new backend, then deploy the
frontend. Migration `0011` adds the version table, a nullable active-version foreign key,
and `resume_profile.pdf_managed`. Existing content and legacy PDF URLs are preserved.
Downgrading this migration removes uploaded PDFs; export required files and take a
database backup before deliberately rolling back the schema.

Migration 0007 already declares summary paragraphs, experience highlights, and skills
as JSON on PostgreSQL. Their ORM mappings now match that schema. Existing SQLite
serialization remains compatible; this correction requires no data migration.

## Lifecycle and transactions

- Upload creates an inactive version with a generated UUID. Labels and filenames are
  metadata only. No client-provided value is used as a storage path.
- Activate atomically replaces the singleton profile's active-version pointer.
- Deactivate succeeds only for the currently active version, avoiding stale requests
  disabling a different PDF. The public download then returns 404.
- Old versions stay inactive; there is no separate archive state.
- Delete permanently removes an inactive version and its bytes. Active deletion is
  rejected by the service and a database foreign key.
- Once a managed version has been activated, the legacy URL never silently becomes
  public again. The legacy URL editor becomes read-only, while text editing continues.
- Mutations lock the singleton profile row on PostgreSQL. Capacity, activation and
  deletion decisions are serialized, and bytes, metadata, pointer and audit event
  commit together. Failures roll back the transaction; no orphan file cleanup is needed.
  SQLite supports local/unit-test use; production concurrency is verified on PostgreSQL.

Audit events are `admin.resume.version.uploaded`, `.activated`, `.deactivated` and
`.deleted`. Audit metadata includes identifiers and size, never document bytes,
labels, or filenames. Peer IP comes from the connection, not an untrusted forwarded
header. Database parameters are hidden in logs; mutation storage errors are sanitized.

## HTTP API

All version-management routes inherit the existing admin authentication and no-store
middleware:

| Method | Path | Behavior |
| --- | --- | --- |
| GET | /admin/api/resume/versions | Bounded metadata list and active ID |
| POST | /admin/api/resume/versions | Upload an inactive PDF; returns 201 |
| GET | /admin/api/resume/versions/{id} | Metadata detail |
| GET | /admin/api/resume/versions/{id}/download | Authenticated attachment download |
| PATCH | /admin/api/resume/versions/{id}/activate | Activate/switch; returns 204 |
| PATCH | /admin/api/resume/versions/{id}/deactivate | Deactivate current version; returns 204 |
| DELETE | /admin/api/resume/versions/{id} | Delete inactive version; returns 204 |
| GET | /api/v1/resume/pdf | Download the current active PDF only |

The existing public `GET /api/v1/resume` response retains its shape. `profile.pdf_url`
contains the legacy URL until first activation, then `/api/v1/resume/pdf` while a
managed version is active, or null while deactivated. The frontend resolves that
managed path against its API origin. Public PDFs and resume JSON use no-store;
downloads use attachment disposition, nosniff, and a restrictive CSP.

Upload protocol (avoids multipart temporary files):

```ts
await fetch(apiBase + '/admin/api/resume/versions', {
  method: 'POST',
  credentials: 'include',
  headers: {
    'Content-Type': 'application/pdf',
    'X-Resume-Metadata': encodeURIComponent(JSON.stringify({
      label: 'September 2026',
      filename: file.name,
    })),
  },
  body: file,
})
```

Authentication, Origin, MIME and metadata checks happen before streaming the body.
CORS allows the metadata header only from the existing configured origins. Browser
mutations also explicitly reject unapproved Origin values. Server-to-server clients
may omit Origin but still require the authenticated admin cookie.

Validation requires a printable label (1–100 characters), a safe .pdf filename
(5–180 characters), PDF MIME, size within 5 MiB, a PDF signature and EOF marker,
and a strict structural parse. Encrypted, empty, over-20-page, excessively complex,
interactive/form, embedded-file and unsafe-action PDFs are rejected. Parsing runs off
the event loop with bounded parser settings and does not render, extract text, or
execute files. These checks are not an antivirus engine or a guarantee that every
PDF viewer is vulnerability-free. Some complex or interactive PDFs must be re-exported
as a plain PDF. Nothing uploads resumes to an external scanning service.

## Frontend behavior

`/admin/resume` opens PDF Versions. Existing content sections remain tabs. Tabs use
arrow-key focus and Enter/Space activation, store selection in the query string,
and support browser back/forward without duplicate history entries. Selecting another
tab preserves an unsubmitted PDF selection. A browser unload warns while a selected
file or request is pending.

The form validates file selection as UX only; the server remains authoritative.
Mutations have a synchronous duplicate-submit guard and pending state. Failed uploads
retain the selection. Activation, deactivation and deletion require accessible
confirmation dialogs, default focus to Cancel, restore focus, and show safe errors.
Admin and public resume query caches refresh after mutations, including conflicts.
Private downloads use authenticated fetch and short-lived object URLs; no inline
PDF preview is embedded.

## Verification

```sh
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy app
```

The existing PostgreSQL fixture migrates and removes only a random disposable test
schema. Set `TEST_POSTGRES_URL` to an existing test PostgreSQL instance, then run:

```sh
uv run pytest integration_tests/test_resume_postgres.py tests/admin/test_resume_versions.py
```

This exercises real byte storage, single-active invariants, concurrent capacity and
activation/deletion conflicts, restrictive foreign keys, JSON compatibility, and
audit/commit rollback. Frontend tests cover upload validation, retries, cache refresh,
confirmations, authentication, public URL compatibility and history. Playwright runs
the actual responsive UI with isolated HTTP fixtures on desktop and mobile.
