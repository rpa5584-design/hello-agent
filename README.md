# RoomTour

RoomTour is a local Vue 3, FastAPI, and SQLite application. Assignment 2 Part 1 adds live hotel discovery and a map while preserving the existing hotel-name search and simulated booking CRUD. Select a demo user, search hotels, book a listed stay, read history, cancel while retaining the record, and delete newly generated test bookings. Instructor bookings are protected from deletion.

## Assignment 3.2 run

Branch: `assignment3_part2`. Use the existing backend virtual environment and frontend dependencies. Start each command from the repository root in a separate PowerShell terminal.

Backend:

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:create_assignment3_app --factory --host 127.0.0.1 --port 8000
```

Frontend:

```powershell
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [Assignment 3 breathing prototype](http://127.0.0.1:5173/assignment3.html). This separate backend factory uses `backend/data/assignment3.sqlite3`; it does not initialize RoomTour data. Check port ownership first and do not stop unrelated services. Choose the appropriate backend for port 8000.

Optional reflection requires backend-only `OPENROUTER_API_KEY` and `OPENROUTER_MODEL=openrouter/free` in the ignored repository-root `.env`. Use your existing key; never put it in frontend code, VITE variables or evidence. Inherited process environment values take precedence. Restart the intended backend after configuration changes. The router selects free models; the recorded successful exchange does not identify a downstream model. No paid fallback is configured. Breathing and bundled Crisis Support remain available without the provider; saved history needs the backend. Startup reuses stored records; do not reset the database or retry counters for verification.

See the [Part 3.2 report](report.md), [implementation decisions](docs/assignment3/part3.2/implementation-decisions.md), [verification](docs/assignment3/part3.2/verification.md) and [evidence log](docs/assignment3/part3.2/evidence-log.md).

## Assignment 3 presentation extension

On `assignment3_part3`, the integrated presentation baseline uses the same Assignment 3 launch commands above. Home and the introduction offer a fictional local profile and Standard/Fewer guidance. Save preferences explicitly to remember them; unsaved changes apply only on the current page. Recent activity reads real saved sessions. Restart the intended backend to load the new routes and additive `local_profile` table; existing session/conversation rows remain intact. No new dependencies or environment variables are required. The free OpenRouter configuration is unchanged, and profile/history GETs never call a model.

See the [four-minute presentation checklist and verification](docs/assignment3/presentation/demo-checklist.md). The assessed Part 3.2 commit remains `c96058ab260cd7b1d1f3a7b991ff92d53d0a429d`; the integrated presentation baseline adds functionality without rewriting that commit. The assessment report and Part 3.2 evidence remain pinned to the assessed version.

## Assignment 2 Part 1: Live hotel search and map

Enter a five-digit U.S. ZIP code; leading zeros are preserved. The backend resolves the requested U.S. postcode through Geoapify, then retrieves hotels within 5 km of the resolved point. The hotel list and Leaflet map use the same results, with OpenStreetMap tiles and visible attribution. Selecting a hotel in either view selects the same provider place_id in the other; list controls support keyboard selection.

Live hotels display available provider names and addresses without invented prices, ratings, room availability, or booking claims. Results vary, and the interface discloses when the result limit is reached. Invalid ZIPs, unresolved locations, empty results, and service failures have distinct feedback. New searches clear previous results, map markers, and selection. Existing local hotel search and bookings remain separate and unchanged.

## Setup and run

Project: `C:\Users\alana\Desktop\RoomTour`.

Existing dependencies are in backend/.venv and frontend/node_modules. On a fresh checkout, create a Python virtual environment, install backend/requirements.txt, and run npm ci in frontend/. Use a Node version supported by frontend/package.json. The existing local booking functionality uses built-in sqlite3. Live hotel discovery requires the Geoapify configuration below.

For Geoapify configuration, place `.env` in the project root beside `frontend/` and `backend/`, with the `GEOAPIFY_API_KEY` setting. The API key remains backend-only; never put it in frontend code or a `VITE_` variable. OpenStreetMap tiles require no private frontend credential. Restart the backend after changing `.env`. Existing process environment variables take precedence. `/api/health` reports application status and whether the key is configured; it never returns the key or contacts Geoapify.

For the RoomTour OpenRouter integration, `OPENROUTER_API_KEY` and `OPENROUTER_MODEL` are required local backend configuration variables for provider integration. Set them in the same ignored project-root `.env`; `OPENROUTER_MODEL` contains the selected provider model ID, with no hard-coded application default. Never put credentials in frontend code or a `VITE_` variable. Restart the backend after changing configuration; existing process environment variables take precedence. `/api/health` reports only boolean `openrouter_configured` and `openrouter_model_configured` statuses, preserving the existing `status` and `geoapify` fields. It never exposes credentials or contacts either provider. Configuration status does not verify model availability or provider access; successful basic and two-stage calls are recorded in the verification evidence; availability can change. Existing hotel and booking features do not require OpenRouter configuration.

Keep hotels.csv, trips.csv, users.csv, and bookings.csv in backend/data/. From the project root, run in separate PowerShell terminals:

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [RoomTour](http://127.0.0.1:5173/). [FastAPI documentation](http://127.0.0.1:8000/docs) is available locally. Vite proxies /api to the backend. Check port ownership before launch; never stop unrelated processes.

## Data and persistence

Schema version 4 adds only `conversation_history` and its `(conversation_id, message_id)` index, preserving all existing tables and records. Existing versions 1–3 migrate transactionally through the required additive steps; fresh databases receive version 4. Trace columns are `message_id` (integer primary key), `conversation_id`, `timestamp` (UTC), `role`, `content`, and `stage`. Each backend-controlled append commits independently, so completed steps survive a later provider/retrieval failure. Trace connections may insert only history records; model-generated retrieval remains limited to the three approved hotel tables on its separate read-only connection.

`POST /api/rag/answer` optionally accepts a UUID `conversation_id` to reuse a conversation, or creates one. Success and error responses include that ID. Expected stages are `user_question`, `proposed_sql`, `executed_sql`, `retrieval_result`, `assistant_answer`; failures append an `error` without fabricating a successful answer. If history storage is unavailable, the request fails rather than silently proceeding without a trace. `GET /api/rag/conversations/{conversation_id}` returns safe records ordered by `message_id`, up to 100 per page; use `after_message_id` and returned `next_after_message_id` to load more. Unknown IDs return empty messages. Configured credentials and authorization values are redacted before storage and again before returning history. No conversation history is supplied to the model; each RAG question remains independent.

First initialization creates backend/data/roomtour.sqlite3 and seeds all four CSVs in one transaction: 8 hotels, 12 trips, 6 users, and 6 bookings. Instructor IDs and values are preserved; every application database connection enforces foreign keys.

Later starts reuse the initialized database without reloading or duplicating starter rows, even when a table is empty. Creation, cancellation, and deletion persist after browser refresh and service restart. The database and journals are ignored by Git; CSVs are never rewritten.

Assignment 2 Part 2 schema initialization migrates existing version-1 databases to version 2 transactionally, adding empty `saved_hotels` and `demo_hotel_nights` tables. Version 3 then adds `saved_hotel_zips` to store each searched ZIP/location association; version-2 databases migrate directly to version 3. Fresh databases receive the same schema. Repeated startup does not reseed or alter existing records. No additional setup or dependencies are required.

Saved API hotels map `place_id` verbatim to `hotel_id`, `name` to nullable `name`, `formatted_address` to nullable `address`, and `latitude`/`longitude` to required, range-checked coordinates. The provider ID is the primary key. Daily records use `(hotel_id, stay_date)` as their primary key and reference `saved_hotels`; dates must be valid `YYYY-MM-DD` dates. Nonnegative integer defaults of `nightly_rate_cents=10000` ($100.00) and `rooms_available=20` are fictional classroom values, not hotel API data. Saving and removal are available beside ZIP-search hotel results. Saving creates five demo nights for October 10–14, 2026 without overwriting existing nightly values. Removing deletes the hotel, all its ZIP associations, and its demo nights transactionally; instructor records remain separate.

Existing uninitialized or unsupported databases cause startup to fail rather than silently reseed. Failed first imports roll back tables and rows but leave an uninitialized file. Inspect and back up an existing database before explicit manual recovery. Never delete/reset the database during normal launch or verification.

Part 1 hotel search still reads hotels.csv and trips.csv directly, joins by hotel_id, and returns one row per listed stay. Matching is case-insensitive and partial, trimming surrounding whitespace. Harbor returns T001 and T009; no matches return an empty stays array. These are listed stays, not live inventory.

ZIP searches now request local saved hotels first. A successful empty local lookup falls back to the unchanged Part 1 provider endpoint; storage failures show an error and never fall back. Local results are labelled Saved locally and describe a saved subset, not complete area inventory. API results are labelled separately. Saved status is reloaded from SQLite by provider ID on each search, including searches after page refresh. New API hotels are not automatically saved.

## API and structure

The chatbot panel below ZIP search sends hotel questions to `/api/rag/answer`. It retains only the current conversation ID in browser localStorage, restores it on page load, and sends it with subsequent questions, including after a failed request when the backend provides the ID. Each assistant answer has an expandable RAG-details section showing conversation ID, proposed/executed SQL, row count, and bounded rows. Reload saved trace uses the existing history endpoint and displays up to 100 ordered records. Conversation IDs group persisted traces; the model does not yet receive earlier questions, so users must include full ZIP/date context in each question. A page refresh restores the conversation ID without sending a message. Answers/details remain in memory; Reload saved trace retrieves the persisted SQLite history. The basic `/api/chat` endpoint and its API helper remain available, but the hotel-question panel uses RAG.

`POST /api/rag/answer` accepts `{ "question": "..." }` and performs Stage 1, independently revalidated SQLite retrieval, then Stage 2 using only the original question, hotel-assistant instructions, and retrieved records. Responses contain `conversation_id`, `answer`, `proposed_sql`, `executed_sql`, `retrieved_row_count`, and `retrieved_rows`. Retrieval opens the existing RoomTour database in read-only URI mode, enables query-only protection, and authorizes only SELECT/read operations on the three hotel tables and approved functions. Limits are 20 rows, 20 distinct output columns, 64 KB of row JSON, a one-second execution deadline, and one million VM steps (progress checks every 1,000 steps); lock waits are bounded to one second. Hotel retrieval performs no writes; backend-controlled trace writes use a separate connection. A safe deterministic no-match answer replaces unsupported model claims when no rows were retrieved; nonempty answers are prompted to remain grounded but do not have a general factual-verification guarantee. Retrieval failures return safe 503 errors; model failures return 502. The frontend hotel assistant uses this full endpoint.

RAG Stage 1 is backend-only: `POST /api/rag/propose-sql` accepts `{ "question": "..." }`, sends the startup-loaded hotel-assistant system prompt and question to the configured model, and returns `{ "sql": "...", "tables": [...] }` only after independent validation. It does not connect to SQLite or execute SQL. Validation accepts a conservative single SELECT subset over the three local hotel tables, requires a positive literal LIMIT, and caps that LIMIT at 20 rows. Comments, subqueries, CTEs, set operations, OFFSET, unapproved tables/functions, and unsupported syntax are rejected; rejected proposals return 422. This is a safety/structure gate, not a guarantee that the model interpreted the question correctly. This proposal-only endpoint makes no second model request; checked retrieval and Stage 2 belong to `/api/rag/answer`. The frontend uses the full `/api/rag/answer` endpoint.

Backend startup loads the UTF-8 `prompts/hotel-assistant.md` file from the project root into `app.state.hotel_assistant_prompt` for RAG service code, before database initialization. Keep that file present and nonempty; missing/unreadable or empty prompts fail startup with a safe configuration error. Loading the prompt makes no provider or database call and does not change the existing basic chat request behavior.

The original basic chat endpoint remains available: `POST /api/chat` accepts `{ "message": "..." }` and receives `{ "reply": "..." }`. The backend uses existing httpx and environment-selected OpenRouter configuration with a 30-second network timeout and no application retries. Missing configuration returns 503; provider errors or unusable responses return 502 with safe application messages. Messages must contain 1–2000 characters after trimming. Chat uses no SQLite retrieval, SQL generation, booking operations, or persistent conversation history; each message is independent and answers are not grounded in local records. Provider request format follows the [official OpenRouter API reference](https://openrouter.ai/docs/api_reference/overview).

| Route | Behavior |
|---|---|
| GET /api/health | Application health, safe Geoapify status, and boolean openrouter_configured / openrouter_model_configured |
| POST /api/chat | Basic independent chat message; returns assistant reply only |
| POST /api/rag/propose-sql | Stage-1 proposal only; validates without retrieval |
| POST /api/rag/answer | Checked hotel retrieval and grounded answer with persisted trace and conversation_id |
| GET /api/rag/conversations/{conversation_id} | Ordered, paginated conversation trace |
| GET /api/demo/zip-location?zip_code=... | Resolve a five-digit U.S. ZIP; defaults to 16802 when omitted |
| GET /api/demo/hotels?zip_code=... | Resolve the ZIP and return provider hotels within 5 km |
| GET /api/local/hotels?zip_code=... | Saved hotels associated with the searched ZIP, stored location and dated demo nights |
| GET /api/local/hotels/ids | All saved provider IDs for database-backed button status |
| POST /api/local/hotels | Save hotel and searched ZIP/location; repeated saves preserve existing records |
| DELETE /api/local/hotels?hotel_id=... | Remove saved hotel, ZIP associations and demo nights together |
| GET /api/stays?hotel_name=... | Existing hotel search |
| GET /api/users | Demo users |
| POST /api/bookings | Create confirmed booking from user_id and trip_id; 201 |
| GET /api/bookings?user_id=... | Joined history, including both statuses |
| PATCH /api/bookings/{booking_id} | Accept status cancelled only; retain record |
| DELETE /api/bookings/{booking_id} | Delete generated test booking; 204 |

Missing records return 404, invalid requests 422, and protected deletion 403. New booking IDs use B- plus a UUID.

- backend/app/main.py: startup and router registration.
- backend/app/database.py and seed.py: SQLite schema, connections, and one-time seed.
- backend/app/models.py, controllers/booking_controller.py, and booking_routes.py: models, CRUD, and thin HTTP adapters.
- backend/app/travel.py and travel_routes.py: preserved CSV-based search.
- frontend/src/components/: user selection, results, booking history, and feedback.
- frontend/src/composables/ and api/: interface state and HTTP calls.
- docs/design.md, docs/verification.md, prompts/part2-selected.md, handoffs/current.md: project context.

## Verification

From backend/:

```powershell
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider tests
```

From frontend/:

```powershell
node --test tests/*.test.js
node node_modules/oxlint/bin/oxlint .
node node_modules/eslint/bin/eslint.js .
npm run build
```

These lint commands avoid source changes; npm run lint auto-fixes. Run git diff --check from the root and also review untracked text files. Latest verification (October 8, 2026): 295 backend tests and 68 frontend tests passed; both non-fixing linters, production build, and whitespace checks passed. One existing Starlette/httpx deprecation warning remains. See docs/verification.md for manual evidence and limits.

## Revised Part 2 submission evidence

See [final Part 2 report](report.md), [RAG schema/context and observed SQL](docs/rag-context.md), [labeled fixed JSON sample](docs/rag-fixed-sample.json), and [verification log](docs/verification.md). User-reported completed manual checks include populated/no-match/two-night answers, direct DB comparison, RAG details, Ctrl+R ID restoration and restart/trace persistence; saved traces and dated DB values were also inspected read-only. Keyboard/narrow chatbot review remains pending. Report placeholders are `FINAL_COMMIT_PENDING` and `DEMO_VIDEO_LINK_PENDING`; no final assessed RAG commit or Part 2 demo link is asserted yet.

## Assignment 4.1: isolated backend foundation

Use only the sibling worktree C:\Users\alana\Desktop\RoomTour-Assignment4, branch assignment4_part1. Earlier applications and their launch targets remain intact. This stage implements persistence/replay with fictional fixtures; Yahoo streaming, browser WebSockets, charts and the live-feed demo are not implemented.

From that worktree root in PowerShell:

```powershell
py -3.13 -m venv backend/.venv
.\backend\.venv\Scripts\python.exe -m pip install --cache-dir backend/.pip-cache -r backend/requirements-assignment4.txt
.\backend\.venv\Scripts\python.exe -m pip check
cd backend
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider tests/test_assignment4_foundation.py -q
```

The environment was initially installed from existing requirements.txt, resolving FastAPI 0.162.7 and pytest 9.2.0; requirements-assignment4.txt now pins those direct requirements. Exact resolved versions and compatibility limits: [environment](docs/assignment4/part4.1/resolved-dependencies.txt), [sources](docs/assignment4/part4.1/sources.md). yfinance 1.8.0 and lightweight-charts 5.3.0 were confirmed available but deferred because unused.

For a later manual backend launch from backend/:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:create_assignment4_app --factory --host 127.0.0.1 --port 8001
```

Check port ownership; never stop unrelated processes. Startup explicitly initializes only backend/data/assignment4.sqlite3. It creates empty tables on first initialization, reuses supported existing data, and rejects incompatible files/policy without reset or seed. No new environment variable, credential, Yahoo/model request or original environment is needed. The default working DB was not launched or opened in foundation verification; tests inject disposable paths.

GET /api/assignment4/health reports foundation/not_implemented feed status. Read-only /candles, /receipts?after=0&limit=100 and /replay?through=N expose stored state and replay; no public ingestion endpoint. MarketService.record is the internal typed-provenance fixture boundary. Source/receipt times, app quote-slot IDs/revisions and application candle completion persist transactionally. Volume remains null/unknown; cumulative counters are preserved without summing.

Observed verification: 43 focused tests passed; full backend suite reported 436 passed plus the previously documented hotel_assistant_prompt teardown error (exit 1), left unchanged. Automated app-instance and fresh-process storage persistence passed; real browser refresh and owned Uvicorn restart remain unverified. No frontend implementation, live evidence or recording exists yet. See [verification](docs/assignment4/part4.1/verification.md), [evidence](docs/assignment4/part4.1/evidence-log.md), [schema](docs/assignment4/part4.1/schema.md) and [next-stage plan](docs/assignment4/part4.1/design.md). Root report.md remains Assignment 3; the Assignment 4 draft is [separate](docs/assignment4/part4.1/report-draft.md).

## Assignment 4.1 source-validation checkpoint

Supersedes the foundation-only source status above. yfinance==1.8.0 is now installed in THIS worktree and declared in requirements-assignment4.txt. Chart package remains deferred. No Yahoo connection starts from the FastAPI app.

The authorized 60.041s capture received six BTC-USD/ETH-USD messages with zero reconnects. One BTC history call used two chart requests (timezone + 1m). The investigation budget is exhausted; do not rerun without fresh authorization. See [actual source validation](docs/assignment4/part4.1/source-validation.md) and [latest environment](docs/assignment4/part4.1/resolved-dependencies-stream.txt).

Observed time is millisecond-unit strings with whole-second precision; receipt lag 5.7-10.7s. Stream volume remains null. Retrieved bar values have separate provenance and unverified units/coverage; no historical volume is spliced into streamed candles.

Schema v2 preserves different same-time Yahoo payloads as separate app observations. Fixture-only replacement revisions remain synthetic tests. v1 fixture-only data migrates additively; legacy Yahoo receipts require explicit review. No working DB was opened/migrated. Relevant tests: 70 passed; pip check passed. Full dashboard awaits a separate intraday OHLCV storage/quality contract. No frontend, automatic live ingestion, commit or video.


## Assignment 4.1 integrated dashboard (current checkpoint)

This section supersedes earlier Assignment 4 checkpoint status. Work only in `C:/Users/alana/Desktop/RoomTour-Assignment4`, branch `assignment4_part1`. The independent Vue/FastAPI/SQLite dashboard now has actual Yahoo stream ingestion, persisted WebSocket updates, two clearly separated chart products and receipt-order replay. Read the [data contract and requirement coverage](docs/assignment4/part4.1/dashboard-contract.md) and [observed verification](docs/assignment4/part4.1/dashboard-verification.md).

From this worktree root, reuse its own backend/.venv; for a clean setup:

```powershell
py -3.13 -m venv backend/.venv
.\backend\.venv\Scripts\python.exe -m pip install --cache-dir backend/.pip-cache -r backend/requirements-assignment4.txt
.\backend\.venv\Scripts\python.exe -m pip check
npm ci --prefix frontend --cache .npm-cache
```

Check port ownership first. In separate owned terminals:

```powershell
# From backend/
.\.venv\Scripts\python.exe -m uvicorn app.main:create_assignment4_app --factory --host 127.0.0.1 --port 8001
# From frontend/
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

Open http://127.0.0.1:5174/assignment4.html . Vite proxies Assignment 4 HTTP/WebSocket traffic to 8001; earlier applications keep their entries and proxy. Startup initializes/reuses ONLY backend/data/assignment4.sqlite3; no source connection starts automatically. Injectable factory database paths support disposable tests. Never reset an existing database or copy earlier working databases.

Start/Stop live is explicit. Stream candles use only received prices and always show unknown volume. The separate Yahoo interval mode pairs OHLC and volume from the same raw 1m record; Start live now refreshes the selected instrument immediately then60s after each completed request, with bounded60/120s failure backoff and the same durable three-fetch allowance shared with its manual button. Stop/expiry ends refresh work; no overlap or automatic startup polling. Provider-reported crypto volume units/completeness are unverified. Replay is clearly labelled, uses saved event cutoffs and never starts a provider. Completion/revisions are application rules, not exchange guarantees.

The development allowance is persisted: at most two instruments, 180 reserved seconds including cleanup, two connection attempts and three explicit history calls. This verification consumed all THREE history fetches, one attempt and 93 reserved seconds (90.178s managed runtime). Do not reset the budget or initiate further upstream work after this review checkpoint without authorization. Existing stored data/replay remains available. No credentials or new environment variables are needed.

Direct pins: yfinance 1.8.0, FastAPI 0.162.7, pytest 9.2.0; chart dependency lightweight-charts 5.3.0 (fancy-canvas 2.1.0). Python 3.13.7 and Node 24.20.0 were observed compatible in these checks. The earlier eight npm findings were triaged and resolved through compatible lockfile updates (ESLint10.15.0, Vite8.3.8 and allowed dependencies). Full/production audit now reports zero known vulnerabilities; see docs/assignment4/part4.1/npm-triage.md. Manifest version ranges were not changed. Chart attribution/logo and publisher notices are retained.

Verification: 100 relevant backend tests, 123 frontend tests, non-fixing Oxlint/ESLint, production build and pip check passed. Actual browser refresh AND owned-backend restart retained records, projections, price and budget, with no source auto-restart. The older full-backend hotel_assistant_prompt teardown issue was not fixed or rerun. Full keyboard/wide-layout review and submission video remain pending. No claim of fully streamed OHLCV or final submission readiness. Root report.md is unchanged; use the [separate draft](docs/assignment4/part4.1/report-draft.md).

## Assignment 4.1 bounded-refresh review

Current implementation/limits: [interval refresh](docs/assignment4/part4.1/interval-refresh.md), [verification](docs/assignment4/part4.1/refresh-verification.md), [submission readiness and video shot list](docs/assignment4/part4.1/submission-readiness.md). This stage made ZERO Yahoo/model calls and did not reset/open the working database. The previous exhausted allowance remains exhausted. Automatic scheduling is verified offline; actual automatic-polled OHLCV updates in a fresh live/browser run remain unobserved. Do not claim manual bars or this offline test establish live corresponding-volume updates or instructor approval. Earlier test counts/checkpoint observations above are historical; current totals are in refresh-verification.md. No final report overwrite, commit or push.

## Assignment 4.1 reproducible isolated / offline launch

Run these commands only in the Assignment4 checkout. Create its own environment with the setup commands above. Python commands below run from backend/ (running app.* modules from repository root fails import resolution).

```powershell
# New isolated live-verification DB; no connection occurs until Start live.
.\.venv\Scripts\python.exe -m app.assignment4.run_dashboard --database data/verification-live-20261114.sqlite3 --no-reconnect
# OR: no-network recorded-data demonstration in a DIFFERENT new DB.
.\.venv\Scripts\python.exe -m app.assignment4.run_dashboard --database data/offline-demo.sqlite3 --offline --recording ../docs/assignment4/part4.1/evidence/live-refresh-recording.json
```

The recording is decoded public Yahoo evidence from the bounded verification, with original source/receipt/retrieval times; it is NOT a fixture or a current feed. Import requires a new empty DB and refuses to overwrite existing events. On subsequent offline restarts, omit --recording and reuse --database data/offline-demo.sqlite3 --offline. No cookie, credential or working database is needed. Offline mode blocks source controls at backend and UI; its banner says recorded data/upstream disabled. Select Replay saved receipts, then Play or move the cursor to inspect stored data; Live view in offline mode is still labelled recorded/offline. Simulate unavailable is explicitly a simulation and preserves the records. Stream-candle volume remains unknown; separate interval mode shows matching provider records.

Frontend in a second terminal from frontend/: `npm run dev -- --host 127.0.0.1 --port 5174 --strictPort`. Open http://127.0.0.1:5174/assignment4.html . Stop only owned terminals with Ctrl+C. Never run the live launcher as part of a zero-network clean-checkout check.

For offline focused tests from backend/, run all tests/test_assignment4_*.py plus tests/test_assignment3_structure.py using pytest -p no:cacheprovider. Frontend: node --test tests/*.test.js; non-fixing Oxlint/ESLint commands above; npm run build. No model/Yahoo calls are made by these tests. --no-reconnect limits the dashboard to one saved connection attempt for the disposable live verification, even after a failure; ordinary durable budgets are not reset.

Exact Windows PowerShell focused backend command (from backend/; Python does not expand a quoted *.py path):

```powershell
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider tests/test_assignment4_launcher.py tests/test_assignment4_refresh.py tests/test_assignment4_dashboard.py tests/test_assignment4_foundation.py tests/test_assignment4_source_policy.py tests/test_assignment4_stream.py tests/test_assignment3_structure.py -q
```

Actual automatic-refresh evidence is now in [live verification](docs/assignment4/part4.1/live-refresh-verification.md): one83.259s BTC session,12 stream receipts,two automatic interval fetches. Both fetches returned unchanged valid OHLCV; no changing volume bar is claimed. Earlier manual-only evidence statuses above are historical.

## Assignment 4.2 Part 2: SMA, paper trading, and backtesting

The existing `/assignment4.html` dashboard now overlays 5-candle and 20-candle SMAs on saved Yahoo interval candles and marks crossovers. Completed-candle signals are confirmed; an unfinished candle can show a provisional signal, which never creates an order. Stream-observed candles remain separate and are not trading input.

The local paper account starts with $10,000.00, buys up to $1,000.00 notional on an upward confirmed crossover when flat, and sells its long position on a downward confirmed crossover. Orders fill at the next available candle open. The dashboard displays orders, fills, cash, positions, realized/unrealized P&L, and equity. Run Backtest uses saved completed interval candles and the same SMA and execution rules; results and trades are stored in the Assignment 4 database. It is a local simulation and sends no real orders.

The accounting, signal, migration, and no-look-ahead assumptions are in [Assignment 4.2 design](docs/assignment4/part4.2/design.md); actual verification results belong in [Assignment 4.2 verification](docs/assignment4/part4.2/verification.md). The database migrates additively through schema version 5. The app still uses the Assignment 4.1 isolated backend and port 8001 with the frontend on port 5174. No new market-data environment variables are required. Gemini Voice uses the backend-only `GEMINI_API_KEY` documented below. GitHub Actions runs the focused Assignment 4 backend tests, frontend tests, non-fixing linters, and production build on pushes and pull requests.

## Assignment 4.3 AI trading decision API

`POST /api/assignment4/decision` accepts only a supported `symbol`, for example `{ "symbol": "BTC-USD" }`. The backend constructs the model context from saved Yahoo interval records and the persisted simulated account: up to 20 latest completed candles, SMA 5/20 values, the latest confirmed crossover when available, cash, positions, P&L/equity, and pending simulated orders. Forming candles and stream-observed price data are excluded. The context is read-only and the endpoint does not sync the paper account or place orders.

The API returns exactly `decision` (`BUY`, `SELL`, or `HOLD`), a short explanation, bounded `confidence`, and the requested `symbol`. The response is parsed as strict JSON and validated independently; unsupported/extra fields, wrong symbols, malformed output, numeric claims in the free-form explanation, or invalid confidence are rejected. It reuses the configured backend-only `OPENROUTER_API_KEY` and `OPENROUTER_MODEL`; no new environment variables are required. Missing saved candles return HTTP 409, missing model configuration HTTP 503, and provider or response-validation failures safe HTTP 502 errors. This is a recommendation only, not a trade or financial advice.

The dashboard includes an explicit AI-assisted paper-trading mode, disabled by default. Enabling it saves a per-instrument completed-candle baseline so saved history is not traded retroactively. On paper-account sync, only newly saved completed interval candles are candidates; only the latest unprocessed candle per instrument is evaluated when several arrive between syncs. Decisions must agree with a confirmed SMA crossover on that candle. HOLD, missing crossovers, disagreements, unavailable/invalid AI responses, pending orders, and paper-account validation failures are audited as skipped. Eligible orders use the existing fixed $1,000 maximum entry size, long-only account checks, and pending-order path; the existing sync fills them at the next completed candle open. The dashboard displays the mode and latest audited decision. Turning AI mode off restores the existing Part 4.2 SMA-only behavior. All trading remains simulated; no live orders are sent. See [Assignment 4.3 verification](docs/assignment4/part4.3/verification.md) for exact offline test results and limitations.

The market workstation also provides a read-only `POST /api/assignment4/chat` assistant. The backend retrieves a bounded snapshot for the selected BTC-USD or ETH-USD instrument: saved stream observations, recent completed and provisional interval candles, SMA/signal state, simulated account state, AI decisions, paper orders/fills, and the latest stored backtest. Only selected fields are passed to the existing OpenRouter service; hotel RAG and raw receipt history are not used. Answers must cite returned evidence IDs. The backend rejects unknown citations, unsupported numeric facts, cross-category account/market/trading claims, false execution claims, and malformed output. Missing data is passed as an explicit unavailable category. Conversation history is shown in the page for the current session; each request is answered from a fresh workstation snapshot without sending prior chat turns as evidence. The endpoint performs no writes and cannot trade or change mode.

The chart offers `Analyze Chart`, which captures the currently rendered Lightweight Charts canvas (including chart overlays) and sends that real image to `POST /api/assignment4/chart/analysis`. If browser capture is unavailable, PNG/JPEG/WebP upload is available. Requests are limited to 4 MB and include the selected symbol, 1-minute candle timestamps/completion labels, and SMA values when displayed. The backend verifies the configured `OPENROUTER_MODEL` metadata reports image input before sending the image; the existing backend-only `OPENROUTER_API_KEY` is never sent to the browser. The structured response separates visual observations from saved context, reports uncertainties, and is labelled as AI interpretation rather than prediction or trade instruction. This endpoint does not access or alter trading state. A genuine local browser analysis was observed on December 4, 2026 using the rendered historical BTC-USD chart; the saved chart ended at 2026-11-14 03:09 UTC. This proves one image-bearing request returned, not that the visual description is necessarily correct or that market data is current. See [Assignment 4.3 verification](docs/assignment4/part4.3/verification.md).

The workstation Voice Assistant uses Google Gemini Live over a browser WebSocket. The backend reads `GEMINI_API_KEY` from the ignored project-root `.env` and creates a one-use, short-lived v1beta ephemeral token constrained to `gemini-4-live` and AUDIO output; the standard key stays server-side. On Connect, the browser requests microphone access, sends 16 kHz PCM audio to Gemini, and plays returned 24 kHz PCM audio. The token's session setup includes a timestamped saved snapshot of the selected instrument, latest completed candle, SMA/signal state, simulated account, latest AI decision, and automated-trading mode. The session has no tools and cannot trade or change settings. No new Google SDK dependency is required. Model access and free-tier eligibility depend on the Google project and current model availability; implementation tests are mocked, and no successful live spoken exchange has been observed. See [Assignment 4.3 verification](docs/assignment4/part4.3/verification.md) and [Google's Live API guide](https://ai.google.dev/gemini-api/docs/live).

### Assignment 4.3 In-class Activity 4 — BabyBot

The market workstation includes one OpenAI Agents SDK agent named BabyBot with exactly two read-only function tools: `read_decision_rules` retrieves the current Activity 3 LONG/SHORT/WAIT definitions, and `assess_chart` passes the marked chart captured for that message through the existing official `POST /v1/decisions` integration. The agent model is `gpt-6-luna`; rule questions force the rules tool, explicit chart assessments force the assessment tool, and ambiguous questions such as “Should I wait?” have no assessment tool available and request clarification. No trading/account tools are registered.

The Vue panel binds each assessment request to the selected ticker and captured chart time. It displays the user/assistant conversation, structured assessment result, and expandable tool-call arguments and actual results. A delayed result is retained only as a result for its original snapshot and cannot replace the dashboard's current chart assessment. Backend history is held in RAM keyed by the server-created conversation ID; subsequent messages send that ID and the backend retrieves that conversation's Agents SDK input history. **New chat** starts a separate ID, a browser reload starts a fresh conversation, and restarting the backend clears all in-memory conversations. No SQLite chat persistence is used.

Assignment 4 uses pinned `openai==3.52.0` and `openai-agents==0.24.0` in `backend/requirements-assignment4.txt`. Install in the existing backend environment with `python -m pip install --upgrade-strategy only-if-needed openai==3.52.0 openai-agents==0.24.0`. BabyBot uses the backend-only root `.env` `OPENAI_API_KEY`; the OpenRouter credential does not authenticate the Agent. Automated tests mock the Agent runner and Activity 3 service. A prior user-supplied browser-test record shows an explicit BTC-USD assessment request calling `assess_chart` and returning an Activity 3 result; it was not independently repeated in this final audit, and the chart data was historical. See [Activity 4 verification](docs/assignment4/part4.3/verification.md).
