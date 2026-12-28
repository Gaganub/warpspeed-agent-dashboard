# ADR-0001: Crash-safe checkpointing — SQLite (WAL) over JSON rewrite

- **Status:** accepted · **Context:** v1 `state_store.py` rewrote a whole JSON
  file via `write_text` per save (non-atomic, no fsync) and silently swallowed
  corruption on load (AUDIT G1).
- **Options:** (a) atomic write-then-rename + fsync of the JSON blob;
  (b) SQLite WAL, `synchronous=FULL`, one transaction per checkpoint;
  (c) external DB (Postgres) — operational weight unjustified for a demo-grade
  control plane, chosen later if multi-process writers appear.
- **Decision:** (b) via stdlib `sqlite3` (zero new deps). WAL gives atomic
  commit + durability with writers not blocking readers; per-row upserts keep
  write cost O(1) instead of O(store). `state_store` also owns runs, gates,
  events and audit tables so restart recovery is one consistent scan.
- **Consequences:** crash test = subprocess commits then `os._exit` (Phase 1).
  Single-node only: SQLite file must not live on NFS / be shared by two
  processes — documented in Limitations.
