# ADR-0003: SSE with persisted event log + Last-Event-ID replay

- **Status:** accepted · **Context:** v1 SSE used an in-memory queue: disconnect
  = data loss, no heartbeat, unbounded buffers (G5). 2026 practice (WHATWG SSE,
  MDN `Last-Event-ID`): servers assign monotonic ids; clients send the last
  seen id on reconnect; server replays the gap.
- **Options:** (a) WebSockets (bidirectional — we need one-way + REST POST for
  decisions, ADR-0006); (b) SSE over persisted log; (c) long-polling (latency,
  statefulness — rejected).
- **Decision:** (b). Every event is appended to the store with a per-run
  monotonic `seq` *before* fan-out. Subscribers start at `Last-Event-ID`
  (header or `?last_event_id=`), replay missed events exactly once in order,
  then tail live. Heartbeat comment lines every `SSE_HEARTBEAT_S` (default
  15 s) keep proxies from idling out. Per-subscriber bounded queue (default
  1000): overflow ⇒ drop that subscriber's queue and emit `resync_required`
  (client refetches run state) instead of OOM — slow-consumer isolation.
- **Consequences:** correct reconnect is integration-testable against a real
  uvicorn server (Phase 3 test). Event log growth bounded by run count; runs
  are demo-scale.
