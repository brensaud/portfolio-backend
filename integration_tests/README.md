# PostgreSQL project and resume verification

Use an existing local/test PostgreSQL instance (the repository's `db` Compose service is sufficient).
Set `TEST_POSTGRES_URL` to its `postgresql+asyncpg` connection URL, then run:

```sh
python -m pytest tests/admin/test_admin_projects.py tests/admin/test_project_management.py tests/test_projects.py integration_tests/test_project_postgres.py -q
```

Each test creates a random `test_<uuid>` schema, runs the committed Alembic migrations to head,
and drops only that schema in `finally`. The account needs permission to create schemas.
Existing application tables are not used. No new deployment stack is required.

The normal `python -m pytest` command uses SQLite and discovers `tests/`. This explicit PostgreSQL
profile also exercises concurrent requests with independent sessions; it fails if PostgreSQL
was not selected, rather than skipping the integration assertions.

Coverage includes the public visibility lifecycle, partial updates, uniqueness enforcement,
simultaneous creates (201/409), serialized feature toggles, and audit/commit rollback.

## Resume profile

With the same test connection configured, run:

```sh
python -m pytest tests/admin/test_resume_versions.py integration_tests/test_resume_postgres.py -q
```

This covers migration 0011, real PDF bytes, metadata and downloads, single-active
switching, concurrent capacity and activation/deletion conflicts, restrictive foreign
keys, audit/commit rollback, safe storage error logging, and the existing resume JSON
sections. See [resume management](../docs/resume-management.md) for deployment and API details.
