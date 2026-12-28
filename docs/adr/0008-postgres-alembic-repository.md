# ADR-0008: Repository pattern now, Alembic-owned schema, Postgres as driver option

## Context
Schema was created by `CREATE TABLE IF NOT EXISTS` strings inside `StateStore`
(AUDIT M5). The mission asks for a repository pattern over SQLite with a Postgres
driver option and Alembic migrations "from day one", but the authoring sandbox has
no Postgres server or container runtime to verify a second dialect against.

## Options
1. Dual-dialect repository (SQLite + hand-written Postgres SQL) — unverifiable here;
   untested code is worse than an explicit boundary.
2. Repository protocol + SQLite implementation now; Alembic owns the schema for both
   dialects; Postgres URL/driver wired through settings + migrations, live PG support
   explicitly deferred (chosen).
3. SQLAlchemy ORM everywhere — cleanest long-term, but rewrites the proven,
   property-tested store for a cosmetic gain; rejected for this milestone.

## Decision
- `backend/engine/repository.py`: `RunRepository` protocol describing the store surface;
  `SQLiteRunRepository` (the existing `StateStore` implementation) satisfies it;
  `get_repository(settings)` selects by `WARPSPEED_DATABASE_URL` — `sqlite://...` → SQLite;
  `postgresql://...` → clear `NotImplementedError` naming this ADR (no silent fallback).
- `alembic/` + `migrations/versions/0001_initial.py` own the schema (all six tables incl.
  `idempotency_keys`). Migration is verified locally: `alembic upgrade head` on a scratch
  SQLite file, then the app boots and completes a run against the migrated DB.
- `StateStore` keeps `IF NOT EXISTS` creation so existing DBs/tests keep working;
  Alembic is the forward schema source of truth.

## Consequences
Schema evolution becomes reviewable migrations. Postgres remains a config-level option
(driver `psycopg[binary]` in requirements) but is **not claimed working** until someone
runs it against a real server — recorded in EVIDENCE/limitations, not hidden.
