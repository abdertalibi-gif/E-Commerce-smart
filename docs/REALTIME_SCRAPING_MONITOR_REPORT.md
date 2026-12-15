# Real-Time Scraping Monitor — Implementation Report

## 1. Architecture Overview

The real-time scraping execution and monitoring system integrates both the **FastAPI backend** (`/backend/app/...`) and the **Node.js / Express runtime** (`/server/realtimeScraping.ts`, `/server/apiRouter.ts`) serving port `3000`, consumed by the **React dashboard** (`/src/hooks/useScrapingMonitor.ts`, `/src/components/scraping/ScrapingMonitorPanel.tsx`, `/src/pages/DataSourcesPage.tsx`).

### Why Server-Sent Events (SSE)
- **Protocol compatibility**: SSE (`text/event-stream`) runs natively over HTTP/1.1 through both Vite dev middleware and Nginx/Express proxies without extra WebSocket upgrade middleware or HMR conflicts (HMR WebSocket is disabled in the studio container).
- **Ordered replay & safe resume**: Standard `id: <seq>` SSE framing pairs with `Last-Event-ID` and `?after_seq=<n>` query parameters so reconnecting clients resume cleanly without duplicate or lost events.
- **Heartbeat keepalive**: Both FastAPI (`15s` queue timeout) and Express (`15s` timer) emit `: keepalive` SSE comments while background scraping is active.

---

## 2. Backend Real-Time Architecture

### FastAPI (`/backend/app/`)
- **Event Bus & Persistence** (`/backend/app/services/realtime_events.py`, `/backend/app/core/schema_extra.py`):
  - `JobEventBus` maintains thread-safe per-job monotonic sequence numbers (`seq`), in-memory event ring buffer (500 events/job), subscriber queues, and additive SQL persistence in `scraping_job_events` (`id`, `job_id`, `seq`, `event_type`, `source`, `activity`, `payload_json`, `created_at`).
- **Incremental Scraper Callbacks** (`/backend/app/scrapers/{authorized_source_scraper,jumia_scraper,ultrapc_scraper}.py`):
  - `scrape_catalog(..., progress_callback=...)` emits `page_visited`, `warning`, and `error` events immediately per page fetched rather than waiting until job completion.
- **Job Orchestration & Duplicate Guard** (`/backend/app/services/scraping_service.py`):
  - `_acquire_source_lock_and_guard()` enforces both per-source thread locks (`_SOURCE_LOCKS`) and database `status == 'running'` checks, returning `409 Conflict` if a job is already active for that source.
  - `job_runtime.update_job_columns()` persists incremental counters (`products_examined`, `prices_detected`, `price_changes`, `prices_unchanged`, `rejected_count`, `verification_writes`, `pages_visited`) and `heartbeat_at` in PostgreSQL during execution.
  - `db_writes_confirmed` guard: marks `completed` (`SUCCESS`) **only** when expected `verification_observations` writes are confirmed; otherwise marks `partial_success` (`PARTIAL_SUCCESS`) or `failed` / `source_unavailable` / `blocked_policy` / `rate_limited`.
- **Routes** (`/backend/app/api/routes/scraping.py`):
  - `POST /api/v1/scraping/jobs/start` (`202 Accepted`) & `POST /api/v1/scraping/jobs` (`async_mode: true` -> `202` or sync -> `201`)
  - `GET /api/v1/scraping/jobs/active`
  - `GET /api/v1/scraping/jobs/{job_id}?after_seq=0`
  - `GET /api/v1/scraping/jobs/{job_id}/events` (`text/event-stream`, supports `after_seq` and `Last-Event-ID`)

### Node.js / Express Runtime (`/server/realtimeScraping.ts` & `/server/apiRouter.ts`)
- Genuine HTTP + `cheerio` scraping for `authorized_catalog`, `ultrapc`, and `jumia` with SSRF validation, redirect hop checks, `robots.txt` enforcement, and bot-challenge detection.
- `amazon` remains strictly `blocked_policy` (`BLOCKED`) without official PA-API 5.0 credentials.
- When `DATABASE_URL` points to PostgreSQL (Neon), persists `scraping_jobs` incremental counters, `heartbeat_at`, `products`, `sellers`, `prices`, and `verification_observations` transactionally, confirming DB writes before emitting `SUCCESS`. When `DATABASE_URL` is absent or DB confirmation fails, downgrades honestly to `PARTIAL_SUCCESS` (`partial_success`) and emits a `warning` event.

---

## 3. Streamed Events & Live Counters

All 10 real event types are streamed with `{ seq, event, job_id, source, status, monitor_status, timestamp, activity, counters, progress, data }`:
1. `job_created`
2. `job_started`
3. `page_visited`
4. `product_examined`
5. `price_detected`
6. `price_changed`
7. `observation_persisted`
8. `warning`
9. `error`
10. `job_completed`

All 7 live counters are tracked and rendered with `tabular-nums`:
- `products_examined`
- `prices_detected`
- `price_changes`
- `prices_unchanged`
- `rejected_count`
- `verification_writes`
- `pages_visited`

---

## 4. Frontend Monitor & Reconnection (`/src/`)

- **`useScrapingMonitor` (`/src/hooks/useScrapingMonitor.ts`)**:
  - Discovers active running jobs on mount (`GET /api/v1/scraping/jobs/active`) and restores the most recently monitored job across page refreshes (`GET /api/v1/scraping/jobs/{id}`).
  - Opens `EventSource` to `/api/v1/scraping/jobs/{id}/events?after_seq={lastSeq}` and deduplicates strictly by `seq`.
  - **Safe reconnection**: on SSE `onerror` while running, transitions to `reconnecting`, immediately reloads persisted state & missed events from `GET /api/v1/scraping/jobs/{id}?after_seq={lastSeq}`, stops cleanly if the job reached a terminal status while disconnected, or resumes SSE with bounded exponential backoff.
  - Live `elapsedSeconds` ticker runs exclusively while `job.status === 'running'`.
- **`ScrapingMonitorPanel` (`/src/components/scraping/ScrapingMonitorPanel.tsx`)**:
  - Displays `Job ID`, `Source`, `Current status` (`RUNNING`, `SUCCESS`, `PARTIAL_SUCCESS`, `FAILED`, `BLOCKED`, `RATE_LIMITED`, `STALLED`), `Start time`, `Elapsed time`, `Last heartbeat`, `Current activity`, all 7 counters, and filterable `Live event log`.
  - Progress bar shows real `current / total (%)` only when `progress.measurable === true`, and renders an explicit indeterminate progress bar when total work is unknown.
- **`DataSourcesPage` (`/src/pages/DataSourcesPage.tsx`)**:
  - `Run Scraping` triggers `POST /api/v1/scraping/jobs/start` and attaches the live SSE monitor immediately.
  - Prevents duplicate runs for an already-active source (`disabled` UI button + `409 Conflict` auto-attach to the active job ID).

---

## 5. Verification Results (Observed)

### Executed & Passed in Container
- **Vitest (`npx vitest run`)**: **2 test files, 7/7 tests passed**:
  - `server/__tests__/realtimeScraping.test.ts` (4 tests):
    1. Live Express SSE streaming (`job_created`, `job_started`, `page_visited`, `product_examined`, `price_detected`, `warning`, `job_completed`) and honest `PARTIAL_SUCCESS` when `DATABASE_URL` is absent.
    2. `SUCCESS` (`completed`) verified only when PostgreSQL `verification_observations` writes are confirmed, emitting `price_changed` & `observation_persisted`.
    3. Duplicate active job guard returning HTTP `409` with `active_job_id`, Amazon remaining `BLOCKED`, and `Last-Event-ID` SSE reconnection replay.
    4. HTTP `503` source error emitting `error` event and finishing as `FAILED` (`source_unavailable`).
  - `src/__tests__/realtimeScrapingMonitor.test.tsx` (3 tests):
    1. Real-time SSE updates into all 7 counters, indeterminate -> measurable progress transition, and live event log.
    2. Active job recovery on mount and safe SSE reconnection reloading persisted state via `getScrapingJobDetail(505, 5, '/api/v1')` before resuming SSE at `?after_seq=6`.
    3. `DataSourcesPage` duplicate-run button disabling (`activeJobId`) and Amazon `BLOCKED` enforcement.
- **TypeScript (`npm run lint` / `tsc --noEmit`)**: **Passed (0 errors)**.
- **Production Build (`npm run build` / `vite build`)**: **Passed (`dist/` built cleanly)**.
- **Python Syntax Check (`python3 -m py_compile`)**: **Passed (exit code 0)** across all modified and newly created Python backend and test files (`backend/app/tests/test_realtime_scraping_monitor.py`, `backend/app/core/schema_extra.py`, `backend/app/services/realtime_events.py`, `backend/app/services/scraping_service.py`, `backend/app/api/routes/scraping.py`, `backend/app/schemas/schemas.py`, `backend/app/scrapers/*.py`).

### Environment Limitation for `pytest`
- Inside this Node.js runtime container (`python3` = `3.11.2` stdlib only), `pytest`, `fastapi`, `sqlalchemy`, and `pip` are not installed (`which pytest` -> `pytest_not_installed`), so the Python test suite `/backend/app/tests/test_realtime_scraping_monitor.py` was syntax-verified with `py_compile` but **not executed via `pytest`** inside this container. Run `pytest backend/app/tests/test_realtime_scraping_monitor.py` in a Python backend environment with `backend/requirements.txt` installed to execute the FastAPI/SQLAlchemy suite directly.
