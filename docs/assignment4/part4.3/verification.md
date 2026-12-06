# Assignment 4.3 verification

Date: December 3, 2026. The sections below retain the scope and evidence of each implementation checkpoint; later sections extend the original decision-API verification to automated paper trading, market chat, chart vision, and speech. Mocked automated tests are distinguished from live-provider/browser observations.

## Checks

| Input/action | Expected | Observed | Result |
| --- | --- | --- | --- |
| Full Assignment 4 backend test set, including `test_assignment4_decision.py` | Existing market, paper-trading, replay, and new decision behavior pass | `pytest -q tests/test_assignment4_foundation.py tests/test_assignment4_source_policy.py tests/test_assignment4_dashboard.py tests/test_assignment4_trading.py tests/test_assignment4_refresh.py tests/test_assignment4_launcher.py tests/test_assignment4_decision.py tests/test_assignment4_stream.py` — 142 passed in 13.11s | Pass |
| Valid model response for BUY, SELL, and HOLD | Exact decision contract returned with correct symbol and bounded confidence | All three response cases passed; returned fields were decision, explanation, confidence, symbol only | Pass; provider responses mocked |
| Context assembly | Only saved completed Yahoo interval candles and backend paper-account state reach the model | Test inspected the model prompt: 20 completed BTC interval candles, SMA 5/20, latest confirmed signal, cash, position, and pending order were present; forming candle excluded | Pass; disposable SQLite fixture |
| Invalid model outputs | Malformed JSON, duplicate/extra/missing keys, unsupported action, invalid confidence, wrong symbol, and numeric explanation claims rejected safely | Endpoint returned generic HTTP 502 validation response with no raw payload | Pass; provider responses mocked |
| Missing request or saved market context | Invalid request rejected; absent completed candles do not call the model | Invalid/unknown requests returned 422; empty saved context returned 409; mocked provider was not called | Pass |
| Unavailable provider/configuration | No crash or private provider detail in the response | Mocked configuration/provider exceptions returned generic 503/502 responses without private error text | Pass |
| Trade side effects | Decision request must not place or fill an order or change account state | Account/order/fill response was identical before and after BUY, SELL, and HOLD decision calls | Pass |

## Limits

- The OpenRouter call is mocked in tests. No live model/provider call or semantic accuracy review was performed.
- Responses are schema-checked, symbol-matched, and numeric/currency claims in explanations are rejected. Free-form explanations are not semantically proven correct.
- The endpoint does not execute trades. UI integration and downstream trading policy are separate work.
- No vision-language chart-image integration, workstation chatbot, live speech session, or audio-failure testing is included in this component.

## Assignment 4.3 AI-assisted simulated trading

Date: December 3, 2026. This stage adds an explicit persisted AI mode, completed-candle decision evaluation, agreement gating with the confirmed SMA crossover, auditable records, existing paper-order creation, and dashboard status. It does not alter the existing SMA-only path while AI mode is disabled.

### Checks

| Input/action | Expected | Observed | Result |
| --- | --- | --- | --- |
| Full Assignment 4 backend suite | Existing behavior and AI automation pass against disposable SQLite databases | `pytest -q tests/test_assignment4_foundation.py tests/test_assignment4_source_policy.py tests/test_assignment4_dashboard.py tests/test_assignment4_trading.py tests/test_assignment4_refresh.py tests/test_assignment4_launcher.py tests/test_assignment4_decision.py tests/test_assignment4_ai_trading.py tests/test_assignment4_stream.py` — 154 passed in 7.13s | Pass; model responses mocked; no Yahoo/model API calls |
| BUY plus bullish crossover; SELL/HOLD disagreement or HOLD | Only matching BUY/UP or SELL/DOWN creates an order; HOLD and disagreement skip | BUY/UP created one PENDING paper order; SELL/UP and HOLD created none, with reasons recorded | Pass; provider output mocked |
| Provisional candle then completed revision; newer candle arrives during request | Forming candles are ignored; a response made stale by newer saved data cannot place an order | No provider call while forming; one call after completion; simulated concurrent newer candle resulted in a skipped stale decision | Pass; local interval fixture |
| Duplicate sync across a newly constructed store | Same instrument/candle does not repeat model decision or order after refresh/reconnect | One provider call, one AI record, one paper order across two store instances | Pass; disposable SQLite |
| Account validation | Insufficient cash or missing sell position never creates an order | BUY with zero cash and SELL while flat were skipped with safe reasons | Pass; simulated account fixture |
| Provider failure or invalid structured response | Failure is safely audited and cannot trade | Provider exception and malformed JSON produced skipped records, no order, and no private error detail | Pass; mocked provider |
| Simulated execution | Eligible order remains pending and fills only through existing next-candle-open sync | BUY remained pending after decision; next completed candle filled at its fixture open; audit account state updated | Pass; simulated ledger only |
| Explicit mode controls | Default disabled, enable/disable persisted, non-boolean body rejected | API mode routes returned saved state; invalid `enabled: 1` returned HTTP 422 | Pass; offline TestClient |
| Frontend regression and build | Existing frontend tests, linters, and production build pass | `node --test tests/*.test.js`: 131 passed; Oxlint and ESLint exited 0; Vite build transformed 70 modules and succeeded | Pass |

### Failed check and correction

The first full backend run after schema version 5 was added had three failures because older migration tests downgraded only to schema version 4 and left the new AI tables in place. The migration fixtures were corrected to remove the new tables when simulating old schemas, and expected the latest schema version. The final full suite above passed.

### Limits

- OpenRouter remained mocked throughout; no live provider observation, live-model semantic review, or credential access was performed.
- The integration evaluates only the newest unprocessed completed candle per instrument at each sync. If multiple new completed candles arrive between syncs, older ones are audited as skipped rather than asking the model for stale decisions.
- A decision creates a pending simulated order; execution remains subject to the existing next-candle-open path. No live trading, leverage, or real-money execution exists.
- Automated tests verify persistence across store instances but not a manually observed browser refresh/server restart. No browser UI interaction was performed in this stage.
- The model explanation is schema-validated, not semantically proven accurate. Chatbot, vision-language, and speech components remain unimplemented.

## Assignment 4.3 market workstation chatbot

Date: December 3, 2026. The workstation chat endpoint builds a fresh bounded evidence packet for each selected instrument using saved dashboard snapshots and read-only paper/account/backtest stores. Chat history is displayed in the browser session but prior turns are not sent as evidence to the model.

### Checks

| Input/action | Expected | Observed | Result |
| --- | --- | --- | --- |
| Complete Assignment 4 suite and existing OpenRouter transport tests | Chat, decision, AI paper trading, and existing market behavior pass | `pytest -q tests/test_assignment4_foundation.py tests/test_assignment4_source_policy.py tests/test_assignment4_dashboard.py tests/test_assignment4_trading.py tests/test_assignment4_refresh.py tests/test_assignment4_launcher.py tests/test_assignment4_decision.py tests/test_assignment4_ai_trading.py tests/test_assignment4_market_chat.py tests/test_assignment4_stream.py tests/test_chat.py` — 189 passed in 8.68s | Pass; all provider completions and HTTP transport tests mocked; no live provider/Yahoo calls |
| Grounded answer with saved BTC stream observation, completed/provisional candles, SMA, paper account, AI decision, order/fill, and backtest | Backend sends bounded relevant records and accepts citations from those records | Test inspected the actual prompt (under 18,000 characters), verified all data categories and the latest completed close, and accepted its cited answer | Pass; fixture records in disposable SQLite |
| Missing market/backtest data | Answer explicitly states unavailable and cites backend availability facts | Empty ETH workspace returned an unavailable answer and listed missing data categories | Pass; model response mocked |
| Unsupported numeric value, wrong data category, invented trade, malformed JSON/shape, unknown citation, provider credential echo | Reject safely without exposing raw payload or secret | Endpoint returned generic HTTP 502 for each invalid response; no unsupported answer/credential reached the client | Pass; model responses mocked |
| Provider unavailable/configuration absent | Safe generic HTTP error | Mocked provider and configuration failures returned 502/503 without private detail; existing `test_chat.py` also passed timeout handling over a mock HTTP transport | Pass; no network request |
| Read-only guarantee | Chat request leaves balances, orders, fills, AI decision records, and trading mode unchanged | Before/after account and database counts matched after an order-instruction question | Pass; disposable SQLite |
| Dashboard chat states | Empty state, loading state, message history, citation display, and recoverable error state render | New frontend component tests passed for empty/loading/answer/citation and error-with-question-retained cases | Pass; local component harness |
| Frontend regression and build | Node tests, linters, production build pass | `node --test tests/*.test.js`: 133 passed; Oxlint and ESLint exited 0; Vite production build transformed 72 modules and succeeded | Pass |

### Test corrections

The first chatbot frontend suite run failed because the existing dashboard compiler harness did not inject the new child component; the new component test harness also lacked `getRootNode`, `Document`, and `ShadowRoot` shims used by Vue's textarea `v-model` directive. The harness now supplies those test-only values, and the final frontend suite passed. Initial focused backend chatbot runs also exposed an invalid saved quote-type fixture and an unavailable-answer assertion mismatch; the fixture and expected status/text were corrected, then the final backend suite passed.

### Limits

- No live-provider observation or semantic answer review was performed. OpenRouter was not called; provider completion and transport failure paths were mocked.
- Numeric claims are checked against cited values, and market/account/trading/backtest terms require evidence from the matching source category. Natural-language entailment cannot be completely proven by these checks; answer wording still depends on model behavior.
- Chat context is capped at 18,000 characters and selects up to five completed candles, four stream candles, five AI decisions, five orders, five fills, and five recent backtest trades. It includes only safe selected fields, not raw receipts or credentials.
- Chat conversation history is in-memory in the open dashboard page, is not persisted, and prior turns are not sent to the model. Every question is answered using a newly retrieved snapshot.
- Browser refresh/server restart persistence and a live-provider answer were not tested. No vision or audio feature was started.

## Assignment 4.3 vision-language chart analysis

Date: December 3, 2026. The dashboard captures the actual rendered Lightweight Charts image through its `takeScreenshot()` API and offers PNG/JPEG/WebP upload as fallback. The request carries selected symbol, one-minute candle times with completed/provisional labels, and available interval-chart SMA values. The backend validates image bytes, MIME, maximum 4 MiB size, context bounds, and a strict structured response. Before inference it queries the selected OpenRouter model endpoint metadata and requires `architecture.input_modalities` to include `image`; a text-only/unverifiable model is rejected without sending the image. The OpenRouter image request and result are read-only and do not connect to trading/account mutation paths.

### Checks

| Input/action | Expected | Observed | Result |
| --- | --- | --- | --- |
| `pytest -q tests/test_assignment4_vision.py` | Image/context validation, structured output, model capability gate, configuration/provider failures pass offline | **13 passed in 0.70s** | Pass; metadata, image completions, unavailable model, and timeout were mocked; no live provider request |
| Valid in-memory PNG request | Provider receives a data URL for the exact image bytes plus symbol, 1m timestamps/completion labels, and SMA metadata | Test decoded the request metadata and matched the image data URL byte-for-byte | Pass; generated bytes existed only inside the test and were not presented as actual chart evidence |
| Unsupported/mismatched MIME, malformed image, and image >4 MiB | Reject before provider completion | JPEG/WebP mismatch, invalid PNG payload, unsupported MIME, and oversized payload raised validation errors; oversized request did not call the provider | Pass |
| Missing chart candles | Return unavailable context without calling provider | Empty candle metadata raised `ChartContextUnavailable`; provider call count remained zero | Pass |
| Malformed/incomplete model JSON | Reject invalid schema | Invalid JSON and extra-field response were rejected | Pass; output mocked |
| OpenRouter image capability | Only post image when configured model metadata lists `image` input | Mocked catalog with `[text,image]` caused GET metadata then POST image; `[text]` caused GET only and safe provider error | Pass; model capability was not checked against a live configured model |
| Provider unavailable, absent credentials, or timeout | No crash or secret/provider detail returned | Mock provider/config exceptions and mocked `httpx.ReadTimeout` were safely surfaced as generic typed failures | Pass; no network request |
| Chart capture UI support | Use the chart component screenshot API and retain upload fallback | Frontend chart test verified the component calls `takeScreenshot(true, false)` and returns its canvas; dashboard includes Analyze Chart and constrained image upload | Pass; local component harness, no live browser chart capture |
| Frontend regression and build | Node tests, linters, production build pass | `node --test tests/*.test.js`: **133 passed**; Oxlint and ESLint exited 0; Vite transformed 72 modules and succeeded | Pass |
| Full Assignment 4 backend regression suite | All existing and new backend tests complete | Attempt stalled before assertions in the pre-existing `test_new_app_instance_reuses_persisted_state` while AnyIO/Starlette `TestClient` initialized a Windows asyncio loop; faulthandler showed Python blocked in `socket.py:accept` inside Proactor self-pipe creation. The run was interrupted; no suite result is claimed. | Not verified in this environment; focused vision suite passed |

### Limits

- No live OpenRouter metadata lookup or image inference was performed. The currently configured model ID is environment-selected; actual support is checked at runtime before inference, but cannot be asserted from these mocked tests.
- The chart library API and its screenshot call were validated locally, but no browser session captured a currently displayed chart or exercised the upload fallback end-to-end. The actual displayed chart capture path is implemented; browser capture remains unobserved.
- Image validation checks MIME/signature, bounded headers, dimensions, and byte length; it does not fully decode every accepted JPEG/WebP bitstream before forwarding. Provider image interpretation may still be incomplete or mistaken.
- The structured fields are validated but not semantically proven against image pixels. The UI distinguishes visual observations from supplied saved context and labels the result as AI interpretation, not prediction or trading instruction.
- Chatbot, SMA strategy, account, and trading execution logic were not changed by this vision stage.

## Assignment 4.3 real-time speech integration

Date: December 3, 2026. The voice panel uses genuine browser WebRTC audio, not a record-then-transcribe upload flow. The backend builds a small timestamped snapshot from saved workstation state and creates a short-lived Realtime client secret. The browser sends its SDP offer to the current GA `/v1/realtime/calls` endpoint with that short-lived credential. The standard OpenAI API key remains in the backend. The session is configured with no tools and read-only workstation instructions.

Configuration: set backend-only `OPENAI_API_KEY` in the ignored project-root `.env`. `OPENAI_REALTIME_MODEL` is optional and defaults to `gpt-realtime-2.1`. A missing key produces a configuration message and no microphone request. The existing OpenRouter key does not authenticate OpenAI Realtime.

### Checks

| Input/action | Expected | Observed | Result |
| --- | --- | --- | --- |
| Backend voice tests | Missing key, mocked client-secret success/failures, timeout, GA request schema, safe errors, and no-store headers are checked | `pytest -q tests/test_assignment4_voice.py` — **9 passed in 1.54s** | Mocked provider; no network call |
| Browser voice controller tests | Permission denied, session failure, WebRTC/SDP failure, remote disconnect, manual disconnect, pending permission cancellation, transcript/audio handling, and cleanup are checked | `node --test tests/assignment4RealtimeVoice.test.js` — **9 passed** | Mocked browser/provider behavior; no microphone or live session |
| Voice panel tests | Missing-key empty state and configured connect/transcript/disconnect UI are checked | Included in `node --test tests/*.test.js` — **144 passed, 0 failed** total | Local Vue component harness |
| Full frontend tests, non-fixing lint, and production build | Regression suite and production artifacts complete | `node --test tests/*.test.js`: **144 passed**; Oxlint exit 0; ESLint exit 0; `npm run build`: success, Vite transformed 75 modules | Local; no provider requests |
| Combined Assignment 4.3 backend test selection | Decision, AI trading, chatbot, vision, and voice suites complete together | Combined run stalled without output; individual exploratory runs also stalled before terminal results for decision/trading/chatbot. Vision and voice suites passed separately. Interrupted; no broad-suite result claimed. | Environment verification limitation; those files were not modified by voice work |
| Live voice conversation | Browser connects and a two-way spoken exchange succeeds | Not performed | Not verified; no live functionality claim |

### Limits

- No actual OpenAI Realtime client-secret request, WebRTC negotiation, microphone permission, or spoken exchange was performed. Current credential validity, account access, and model availability are therefore unverified.
- Automated browser tests use mocked media devices, peer connections, data channels, audio elements, and provider/session responses; these verify failure handling and cleanup rather than audio quality or real-time behavior.
- The context is a point-in-time snapshot at session creation, not guaranteed live data. It contains saved completed market/account values and may be unavailable or stale. The assistant is instructed not to invent missing facts.
- Browser/device codec support, permission UX, network interruption recovery, and actual transcript/audio event behavior remain to be observed in a live browser session.
- Voice has no function tools and cannot trade or modify paper-account settings. All existing trading remains simulated.

### Verification note

The focused voice backend suite and complete frontend checks finished successfully. Broader pre-existing Part 4.3 backend suites were attempted, but this Windows environment stalled during combined/individual pytest runs for decision, AI trading, and chatbot before producing results; they were interrupted. No test result is claimed for those runs. The voice-specific backend suite completed independently with 9 passing tests.

## Live integration readiness audit

Audit timestamp: **2026-12-03 21:38:38 UTC**. Credential inspection printed configured/not-configured status only; secret values were neither displayed nor copied. The result reflects process environment and the project-root `.env` lookup used by backend configuration.

| Check | Observed | Result |
| --- | --- | --- |
| OpenRouter credential and model | `OPENROUTER_API_KEY`: not configured; `OPENROUTER_MODEL`: missing | Live decision, chatbot, and vision provider calls cannot be made from this workspace configuration |
| OpenAI credential and Realtime model | `OPENAI_API_KEY`: not configured; `OPENAI_REALTIME_MODEL`: default resolves to `gpt-realtime-2.1` | [OpenAI model documentation](https://developers.openai.com/api/docs/models/gpt-realtime-2.1) describes speech-to-speech and interruption behavior. Account access, client-secret creation, and an actual call were not verified |
| OpenRouter model modality support | No model is selected, so text/image modalities cannot be confirmed for this configuration. The vision endpoint checks OpenRouter endpoint metadata for `image` at runtime before sending an image. | Not verified against a live model catalog; no provider metadata request was made |
| Provider observations | No decision, chat, image, or Realtime provider requests were sent during this audit | No live-provider result or model-response timestamp exists; all prior provider results in this document are labeled mocked |
| Yahoo streaming allowance | Read-only inspection of the working DB's latest dashboard event (26, `server_started`, `2026-11-14T03:22:14.431778Z`) found attempts 1, reconnects 0, history fetches 3, reserved stream time 93 seconds, observed stream time 90.177583 seconds, and six recorded history HTTP calls. | Persisted three-fetch allowance is exhausted; no fresh Yahoo stream/interval request was attempted and no budget was reset. Saved values are historical, not current market data |
| Startup instructions and working database | README points to backend `uvicorn app.main:create_assignment4_app --factory --host 127.0.0.1 --port 8001` and frontend Vite `--host 127.0.0.1 --port 5174 --strictPort`; required local executables exist. A read-only database inspection found `PRAGMA user_version=3`, while current code initializes schema version 5. | Commands/config were reviewed, but a normal start against the working DB was avoided because it would apply migrations. An offline temporary-DB start was attempted; no listener remained and loopback checks were blocked/refused, so no HTTP smoke endpoint was successfully observed. The original DB was not migrated |
| Missing-credential failure behavior | Missing providers fail before transport and the status response does not expose credentials | Direct local calls with actual configuration raised `ChatConfigurationError` for OpenRouter text and vision and `VoiceConfigurationMissing` for Realtime; `voice_status()` returned only `{"configured":false}` with `Cache-Control: no-store`. No external request was made. Provider timeouts/rejections remain covered by mocked tests; live browser UI was not observed |
| AI/SMA simulated-trading path | AI trading mode remains disabled; no model request, mode change, order, fill, or account update was performed | Mocked integration evidence only. A live decision was not passed into the trading path |

### Safe deferred live smoke-test sequence

These steps remain pending until the required credentials are configured locally. Do not paste credentials into chat or frontend environment variables. Use a disposable copy of `backend/data/assignment4.sqlite3` for backend startup because its observed schema version is 3 and current startup migrates to version 5. Launch the copied database with the documented offline launcher so Yahoo remains disabled; the saved market records are historical and must be described as such.

1. Set backend-only `OPENROUTER_API_KEY`, a text-capable `OPENROUTER_MODEL`, and backend-only `OPENAI_API_KEY` in the ignored project-root `.env`; set `OPENAI_REALTIME_MODEL` only if selecting a different supported Realtime model. Restart the backend. Confirm its configuration status endpoints without printing credential values. For vision, confirm that the selected OpenRouter model's endpoint metadata lists image input; the application should refuse an unsupported model.
2. Submit a read-only `POST /api/assignment4/decision` request for an instrument with saved completed candles, record UTC time, selected model ID, response fields, and outcome. This endpoint cannot place an order.
3. In the market dashboard, select the instrument and ask the chatbot for a timestamp/price from the saved workstation context. Record the request time, model ID, and whether the answer matches available evidence; label data as saved/historical.
4. With an actual chart displayed, click **Analyze Chart** once. Record whether the chart screenshot was captured and the structured response. Keep the returned image/analysis evidence local and redact account/provider details as appropriate.
5. In the **Voice Assistant** panel click **Connect**, allow the browser microphone prompt, then say: “Read the saved BTC-USD workstation snapshot. Tell me its latest completed candle timestamp and close, the SMA 5 and SMA 20 values, and whether automated simulated trading is enabled. If any value is missing, say it is unavailable.” Wait for a spoken response, then ask a follow-up question to establish two-way audio and natural turn handling. Click **Disconnect** and confirm the UI reports disconnected and releases the microphone. Do not mark this step passed until a real spoken exchange succeeds.
6. Keep AI trading disabled during provider smoke tests. A live AI decision cannot be passed into automated execution merely by calling the read-only decision endpoint; the automation path evaluates a newly completed candle through its own validated service. Enabling it can create a pending paper order. Only enable through an explicit user click/authorization after confirming the next eligible candle and accepting that simulated order side effect. Never use real-money execution.
7. Exercise failure handling only by controlled configuration/service unavailability, recording safe UI/HTTP feedback and confirming no trade. Existing mocked failure tests are not evidence of a live provider outage.

### Remaining submission work identified in this checkout

- Obtain genuine OpenRouter text and image responses for decision, chatbot, and chart analysis after local configuration; record actual UTC timestamps and model IDs.
- Complete a real browser/microphone WebRTC session and successful two-way spoken exchange; record the actual model ID and observed outcome.
- A live AI/SMA-to-paper-order observation is still absent. It requires a newly completed candle and explicit user authorization because it may create a pending simulated order; the mode was not enabled in this audit.
- Fresh Yahoo data could not be exercised because the documented allowance is exhausted. The dashboard currently has saved/historical records; do not describe them as live/current.
- This repository contains `docs/assignment4/part4.3/verification.md`, but no dedicated Part 4.3 `submission/report.md`, evidence directory/log, or demo/process video was found. If required for the course hand-in, those artifacts still need to be prepared from actual observations. The repository's existing `AI-USE.md` and `README.md` include Assignment 4.3 disclosures and setup notes.
- Clean-checkout verification of the complete Part 4.3 implementation and a successful local HTTP/browser smoke test remain outstanding. No commit or push was made.

## Live Assignment 4.3 Vision observation

Observation recorded: **2026-12-04 23:02:14 UTC**.

| Item | Observed result |
| --- | --- |
| Image source | In the open local Edge dashboard, clicked **Analyze Chart** once. `MarketDashboard.analyzeDisplayedChart()` captured the displayed `MarketChart` through its chart screenshot canvas (`takeScreenshot(true, false)`) and submitted the resulting PNG. This was the real rendered BTC-USD chart; no generated or uploaded replacement image was used. |
| Chart context | Saved historical BTC-USD one-minute interval data; 190 bars in view. Latest saved completed candle: **2026-11-14 03:09 UTC**. This is historical data, not a live market observation. |
| Application HTTP result | Backend access log recorded `POST /api/assignment4/chart/analysis` with **200 OK**. The UI displayed the structured Vision result. |
| OpenRouter model | Configured/requested model ID: `nvidia/nemotron-3.5-super-vl:free`. The application verified image input capability through its model metadata gate before submitting the image. The application response does not expose OpenRouter's separate provider-routed model field, so the configured/requested ID is the only model identifier observed. |
| Request count | One Analyze Chart action produced one application Vision request and one OpenRouter image-analysis completion; no retry was made. The service's built-in model-capability metadata lookup also ran before that image completion. |
| Sanitized model result | Trend: “Sideways after sharp decline and partial recovery.” Visible patterns: early consolidation, sharp decline, partial bounce, then choppy sideways action. The model described the visible SMA 20 label (67587.48) above the SMA 5 label (67564.98), with price fluctuating around them in the chart's right half. It reported exact candle highs/lows and the drop's precise time as unclear. |
| Observation/context distinction | The returned UI kept “Visual SMA observations” separate from “Saved market context (not visual)” and included explicit uncertainties. The result is an AI interpretation, not a prediction or trading instruction. |
| Safety | Offline market mode remained active and AI trading remained disabled. No trade, paper order, account update, source change, `.env` change, or original database change was made. |

This is a genuine live-provider browser observation, separate from the mocked Vision tests above. The successful image-analysis response demonstrates that the configured model accepted the image-bearing request; it does not establish that the visual interpretation is factually exact.

## Instructor Activity 3 — chart Decisions API

Implementation verification: December 4, 2026. This is a separate read-only contract from the existing BUY/SELL/HOLD AI trading endpoint. It calls the official OpenAI `POST /v1/decisions` integration with `gpt-6-luna`, one `chart_signal` choice question (`long`, `short`, `wait`), the captured chart image in `input_image`, and limited metadata in `input_json`. No candle OHLC values or price arrays are sent. Activity 3 assessment responses have no paper-trading side effects; existing SMA and simulated-account safeguards are unchanged.

| Input/action | Expected | Observed | Result |
| --- | --- | --- | --- |
| Mocked provider response: `long`, `short`, or `wait` | Preserve the exact supported choice | `pytest -q tests/test_assignment4_activity3_decision.py` — **15 passed in 0.72s**; mocked responses covered all three choices | Pass; mocked only |
| Flat and mixed-body cases | Exact question defines flat/mixed evidence as `wait` | Prompt contract and frontend rule matrix checked; mixed and flat cases passed | Pass; no live model inference |
| Missing minute, stale chart, unreadable or incomplete candle evidence | Fail closed to `WAIT`; never skip a missing minute | Local evidence gate requires exactly the two completed preceding one-minute starts; five fail-closed variants passed without provider calls | Pass |
| Marked image and input metadata | Send the actual chart capture marked `1` then `2`, oldest first; provide start times and context only | Mock transport verified image payload, order and timestamps, and confirmed OHLC fields/arrays absent from `input_json` | Pass; capture/provider path was not exercised in a live browser during this implementation |
| Choice probabilities in reordered response array | Match probability by the returned choice's `value` | Mocked reordered probability array returned the matching value; a missing match remained unavailable | Pass |
| Refusal, malformed/unavailable provider response | Show refusal/error separately from valid `WAIT`; never convert to trade | Mocked refusal and provider failure stayed distinct; route test verified no trading side effect | Pass; mocked only |
| Activity 3 plus dashboard/trading frontend regressions | Assessment display shows returned choice, matching probability, signal minute, marker and separate errors without changing simulated trading UI | `node --test tests/assignment4Activity3.test.js tests/assignment4Dashboard.test.js tests/assignment4Trading.test.js` — **22 passed, 0 failed** | Pass |
| Existing Vision regression suite | Preserve chart analysis behavior | `pytest -q tests/test_assignment4_vision.py` — **14 passed in 0.85s** | Pass; mocked/local tests |
| Existing BUY/SELL/HOLD decision regression suite | Preserve its existing behavior | `pytest -vv -s tests/test_assignment4_decision.py` stalled at its first pre-existing `TestClient` case (`test_valid_decisions_use_saved_completed_context_and_do_not_trade[BUY]`); interrupted without a result | Not verified in this environment; no failure was attributed to Activity 3 |

No live Decisions API request was made. The chart evidence tests use mocked chart/provider behavior; they do not prove a genuine image request or model assessment. Refusal and transport failure remain API errors/states and are not represented as `WAIT` decisions. No trade was executed and the Activity 3 endpoint is assessment-only.

### Remaining course work at the Activity 3 checkpoint

Activity 4 BabyBot is now implemented and verified below. Activity 5 coordinated-agent work remains; it was not started as part of this task.

## Instructor Activity 4 — BabyBot

Implementation verification: December 4, 2026. The backend defines exactly one OpenAI Agents SDK `Agent` (`BabyBot`, model `gpt-6-luna`) and exactly two function tools: `read_decision_rules` and `assess_chart`. Rule definitions are read directly from the Activity 3 `CHOICES` and question instructions. For rule questions, the SDK run requires the rule tool and disables assessment; for explicit chart requests it requires the assessment tool and disables the rule tool; for ambiguous and unsupported requests both tools are unavailable. “Should I wait?” asks for clarification without an assessment call. The chart tool calls the existing `activity3_decision.assess_chart` implementation and does not duplicate decision logic or expose trading/account tools.

The Vue panel captures the actual chart component screenshot and attaches ticker, interval, rounded signal/chart time, evidence timestamps/status, and limitations to that single chat request when chart assessment is explicitly requested. Image and chart context stay in backend tool context until the `assess_chart` function calls the Activity 3 service; the BabyBot Agent itself receives only the user text and that conversation's prior Agents SDK input history. Assessment output is rendered from the actual tool result and includes ticker, UTC chart time, choice, probability when returned, model, and status. The expandable trace shows tool names, arguments, and actual returned results. A delayed result remains attached to its original capture and does not update the current chart marker/assessment if the chart signature has changed.

Chat input/tool history is stored in a process-local RAM dictionary indexed by a server-created UUID. Subsequent chat requests include that conversation ID and the matching saved Agents SDK input list is passed back to `Runner`. New chat creates a separate ID; a page reload creates a fresh conversation; backend restart clears all conversations. No SQLite chat persistence was added.

| Input/action | Expected | Observed | Result |
| --- | --- | --- | --- |
| Backend dependency state | Required exact versions, imports, and consistent environment | Existing `backend/.venv` reports `openai==3.52.0` and `openai-agents==0.24.0`; `AsyncOpenAI`, `Agent`, `Runner`, and `function_tool` imports succeeded; `pip check` — `No broken requirements found.` | Pass; no install was run during implementation |
| Rule question “What does WAIT mean?” | Call `read_decision_rules` only | Mock Runner forced the rules tool, verified it was enabled while assessment was disabled, and captured the returned Activity 3 definitions | Pass; mocked Agent behavior |
| Explicit “Please assess the current chart” request | Capture and bind current chart; call `assess_chart` and reuse Activity 3 | Mocked Agent invoked the existing Activity 3 service once; actual mocked tool result was returned and displayed with BTC-USD, timestamp, LONG and 0.83 probability | Pass; both Agent and Decisions provider were mocked |
| Ambiguous “Should I wait?” | Ask clarification without chart assessment | Mock run used `tool_choice=none`; assessment tool unavailable and no tool trace/result was fabricated | Pass; mocked Agent behavior |
| Compare previous and current assessment in one conversation | Preserve prior assessment output and compare only actual results | Mock test confirmed the second Runner input contains the earlier `assess_chart` function output; deterministic reply identifies prior/current ticker and result | Pass; mocked conversation history |
| New conversation isolation | New ID cannot read prior assessment | Separate conversation started with only its own new user input; an unknown ID is rejected | Pass; backend RAM store test |
| Activity 3 tool/provider failure | Show error/unavailable without inventing a choice or probability | Mock provider failure was retained in the tool result; response assessment has no choice/probability | Pass; mocked failure |
| Delayed response for previous chart | Do not replace current assessment | Frontend deferred-response test changed chart signature before resolving; old result was labelled as captured snapshot, callback did not update current chart result | Pass; mocked UI/API response |
| BabyBot and Activity 3 backend tests | Verify tool selection, context isolation, reuse, errors, and Activity 3 regressions | `pytest -q tests/test_assignment4_babybot.py tests/test_assignment4_activity3_decision.py` — **21 passed** | Pass; mocked Agent/Decisions behavior, no live request |
| Frontend regression suite | Chat states, new chat, exact result/trace, and existing UI behavior pass | `node --test tests/*.test.js` — **153 passed, 0 failed** | Pass; local Vue/Node harnesses, not a live browser session |
| Frontend lint and production build | No lint errors; production bundle builds | Oxlint exit 0; ESLint exit 0; `npm run build` succeeded, Vite transformed 78 modules | Pass |

Two initial verification attempts exposed test harness limitations: async tests first assumed an absent pytest-asyncio plugin and default Windows asyncio self-pipe could not be created in this environment; the tests were rewritten as deterministic coroutine-level mocks. The first full frontend run also lacked a stub for the newly added dashboard child in existing component harnesses; those harnesses were updated and the complete suite then passed.

At the time of the initial Activity 4 implementation run, no live BabyBot Agent model or Activity 3 Decisions API request had been made; the frontend was tested in local component harnesses, not through a manual browser session. Later user-supplied browser-test evidence is recorded in the final submission update below. The chat is process-memory only and is intentionally lost on restart. Activity 5 was not started.

During an extra, out-of-scope Realtime Voice regression run, 8 voice tests passed and `test_voice_routes_are_no_store_and_report_missing_key_safely` failed: it expected 503 but received 502. Inspection found that the test mocks the key lookup imported by `routes.py` but does not mock the separate lookup inside `voice_service.create_client_secret`; the route therefore entered the Realtime client-secret request path. The application returned 502 and no provider success/credential response was observed. No retry was made and no Voice source file was changed. This failure is disclosed as a test limitation; Voice was not part of this Activity 4 change.

Follow-up on December 4, 2026: the missing-key test now mocks both credential lookups and installs a fail-fast HTTP transport spy; it asserts zero client-secret transport requests. `pytest -q tests/test_assignment4_voice.py` — **9 passed**. This corrected suite run made no provider request; the earlier run above remains disclosed as the original test-harness leak.

## Final submission readiness update — December 4, 2026

This section records the final verification pass and supersedes the earlier readiness snapshot where later evidence is available. Credentials were checked locally by configured/not-configured status only; no values were printed. The root `.env` has `OPENROUTER_API_KEY` and `OPENAI_API_KEY` configured. `OPENROUTER_MODEL` is `nvidia/nemotron-3.5-super-vl:free`; `OPENAI_REALTIME_MODEL` is `gpt-realtime-2.1`. The official Activity 3 Decisions path uses `gpt-6-luna`. No provider calls were made during this final audit.

### Automated verification in this pass

| Input/action | Expected | Observed | Result |
| --- | --- | --- | --- |
| Activity 3, BabyBot, Vision, Voice, and OpenRouter request-parameter tests | Offline mocked suites complete without live API calls | Existing backend interpreter `backend/.venv\Scripts\python.exe`: after adding the explicit zero-probability case, `pytest -q -p no:cacheprovider tests/test_assignment4_activity3_decision.py tests/test_assignment4_babybot.py tests/test_assignment4_vision.py tests/test_assignment4_voice.py tests/test_openrouter_request_parameters.py` — **49 passed in 2.63s**; Activity 3 alone also passed **16/16 in 2.68s** | Pass; mocked/local only |
| Simulated-trading service/behavior tests | Agreement, disagreement, HOLD, candle gates, idempotency, failures, and bounded decision parameters retain paper-only behavior | `pytest -vv -s -p no:cacheprovider tests/test_assignment4_ai_trading.py -k "not mode_http_controls_are_explicit_and_persisted"` — **12 passed, 1 deselected in 3.40s** | Pass for selected behavior tests; HTTP route case excluded due TestClient stall |
| Combined broader Assignment 4.3 backend selection | All selected suites finish | Combined run stalled in a Windows `TestClient` case after initial progress and was interrupted; a second route-focused attempt stalled at a `TestClient` request | Incomplete; no full backend-suite pass claimed |
| Frontend suite | Existing and new UI/controller regressions pass | `node --test tests/*.test.js` — **153 passed, 0 failed** | Pass; local Node/Vue harness, mocked APIs |
| Oxlint, ESLint, production bundle | Non-fixing linters and production build succeed | `node node_modules/oxlint/bin/oxlint .` exit 0; `node node_modules/eslint/bin/eslint.js .` exit 0; `npm run build` succeeded (Vite transformed 78 modules) | Pass |
| Python dependency health | Required Agents SDK versions remain installed and consistent | `openai==3.52.0`, `openai-agents==0.24.0`; `pip check`: `No broken requirements found.` | Pass |
| Whitespace/conflict-marker check | No whitespace errors | `git diff --check` exit 0; Git emitted only line-ending notices | Pass |

### Later live observations and failures

| Feature | Evidence/outcome | Confidence and limits |
| --- | --- | --- |
| Vision | The genuine live observation above records one Edge **Analyze Chart** action on the actual rendered BTC-USD chart, backend `POST /api/assignment4/chart/analysis` **200**, configured model `nvidia/nemotron-3.5-super-vl:free`, and a structured response. Image input was the captured chart canvas; latest saved completed candle was 2026-11-14 03:09 UTC. | Direct observation recorded at 2026-12-04 23:02:14 UTC; saved historical chart, not live market data. The model's visual accuracy is not independently established. |
| Activity 3 through BabyBot | A user-supplied browser-test transcript records the corrected explicit request selecting `assess_chart`, status `assessed`, model `gpt-6-luna`, BTC-USD chart time `2026-11-14T05:18:00Z`, choice `WAIT`, matching probability `0.74`, and one visible tool trace with returned result. | User-provided record, not independently re-run in this final audit; historical chart, no market-current claim. The read-only assessment has no trading action. |
| Earlier app-level OpenRouter tests | Earlier user messages reported a successful application chatbot response `APPLICATION-OPENROUTER-OK` and a successful live BUY/SELL/HOLD decision endpoint response. | Those were prior app-level observations for the OpenRouter-based endpoints; original full response logs/timestamps are not present in this verification pass. They do not verify the later official Activity 3 Decisions API by themselves. |
| Previous OpenAI Realtime HTTP 429 | The user reported a previous browser error indicating HTTP 429 during the OpenAI Realtime flow. | The actual Network response body, request endpoint/status for each leg, provider error code, and matching backend log are not retained. Its cause (billing, model access, rate limit, negotiation, or other) remains **undetermined**. This historical OpenAI failure is separate from the later successful Gemini Live session documented below. |

### Submission blockers and handoff

- One accessible Assignment 4.3 demo/process video of **30–60 seconds** has not been recorded. The existing Assignment 4.2 video is 1:03 and is not a valid substitute. Record one concise screen capture showing the offline BTC-USD chart, automated trading disabled, a BabyBot rule question and explicit chart assessment with its tool trace, plus the already completed Vision result if practical. The genuine Gemini Live exchange below may be represented only from actual captured evidence; do not stage a simulated transcript as live audio.
- The Edge window was actively controlled by the user and showed another site during this audit. Browser automation stopped without navigating or submitting a request. The final live browser assessment was not repeated from this session.
- Gemini Live two-way audio was subsequently verified in the user-provided December 6 observation below. No further live attempt is needed for this documentation update. The earlier OpenAI Realtime 429 cause remains undetermined.
- A clean checkout of this uncommitted Assignment 4.3 state has not been verified. Current `HEAD` is `438bd7029b294e17d1428d2a088e60b375b64cc`; the requested code and documentation remain uncommitted, so this SHA identifies only the base checkout, not the full submission.
- Root `report.md` now contains the Assignment 4.3 hand-in. The earlier Assignment 3.2 report was preserved unchanged at `docs/assignment3/part3.2/submission/report.md`. GitHub repository: `https://github.com/rpa5584-design/hello-agent`.

No commit, push, Canvas upload, trade, AI-trading enablement, original database change, or Activity 5 implementation occurred in this verification pass.

## Previous OpenAI Realtime voice failure diagnosis — December 4, 2026 (before provider replacement)

No request was retried and no provider request was made during this diagnosis. The reported UI text was: “OpenAI Realtime SDP negotiation failed. Check the model/account and retry.” In the current frontend source, that exact string is set only when the browser's `POST https://api.openai.com/v1/realtime/calls` response has `ok === false`. The session-creation endpoint therefore returned usable client-secret metadata, the browser created an SDP offer and sent the calls request, and the calls request returned a non-2xx response. This is a code-path inference from the exact UI text and current source, not a retained Network capture.

The actual HTTP status, provider error type/code/message, request ID, and whether the failing response was 429 are unavailable in the retained logs. The app's current handler discarded the calls response details, and no browser Network record from the last attempt was retained. Thus the failing stage is **SDP API rejection after client-secret creation**, but the underlying cause (including account entitlement, rate limiting, billing/credits, or another provider rejection) is **undetermined**. The separate backend `POST /v1/realtime/client_secrets` route returns its own configuration/session-creation error message; the reported UI string does not match that path. A prior 429 was user-reported, but cannot be tied to this attempt without its response record.

### GA WebRTC request comparison

The backend config resolves `OPENAI_REALTIME_MODEL` to `gpt-realtime-2.1`; the root `.env` has an OpenAI key configured (value not printed). The official [Realtime WebRTC guide](https://developers.openai.com/api/docs/guides/voice-webrtc) documents both a unified server-side interface (`multipart/form-data` containing `sdp` and `session`, authenticated server-side with the standard API key) and an ephemeral-key browser interface (`POST /v1/realtime/calls`, raw SDP body with `Content-Type: application/sdp`, authenticated with the short-lived client secret). This implementation uses the latter: its backend creates the short-lived key, and the browser sends the SDP offer directly to `/v1/realtime/calls` with that key. The guide still includes this ephemeral flow; using the unified multipart flow is not required to make this current flow valid. The client sends no obsolete `OpenAI-Beta` header. The configured Realtime model is used in session setup and is present in the current guide's Realtime examples. No implementation mismatch that explains the provider rejection was established.

### Diagnostic correction and checks

The browser previously collapsed a non-2xx calls response, a network failure, and `setRemoteDescription` failure into nearly identical messages and discarded safe response diagnostics. The frontend now distinguishes these cases. On a non-2xx response it displays only HTTP status, allowlisted provider `type`/`code`, a bounded sanitized `message`, and `x-request-id` when the browser exposes it. It redacts credential-like strings and omits SDP-like text. A fetch failure reports that no HTTP response was received; a browser answer failure reports that OpenAI returned an SDP answer and includes only the status and browser exception name. No response body, offer/answer SDP, API key, or ephemeral credential is logged.

| Input/action | Expected | Observed | Result |
| --- | --- | --- | --- |
| Backend Voice tests | Secret creation/failure paths remain safe and make no real request | `pytest -q -p no:cacheprovider tests/test_assignment4_voice.py` — **9 passed in 3.33s** | Pass; mocked transport |
| Browser Voice tests | Distinguish SDP rejection, no HTTP response, browser SDP failure; redact secrets/SDP and clean up | `node --test tests/assignment4RealtimeVoice.test.js tests/assignment4RealtimeVoicePanel.test.js` — **14 passed, 0 failed** | Pass; mocked browser/provider behavior |
| Frontend lint/build | No lint errors; production bundle builds | Oxlint exit 0; ESLint exit 0; `npm run build` succeeded (Vite transformed 78 modules) | Pass |
| Whitespace check | No whitespace errors | `git diff --check` exit 0; line-ending notices only | Pass |
| Live provider/browser retry | Do not retry while diagnosing | No request was made | Not performed |

Remaining action: make one manual Connect attempt from the running workstation. If it again fails, use the new sanitized UI diagnostic fields; do not retry repeatedly. If WebRTC connects, speak the workstation snapshot request, ask one follow-up, verify actual model audio, and disconnect. A real two-way exchange remains unverified.

## Gemini Live Voice provider replacement — December 4, 2026

This section records the current Voice Assistant implementation. The OpenAI Realtime diagnosis above is historical and describes the provider used before this replacement. No provider request or live browser conversation was made during this implementation.

### Current flow and boundaries

The existing `POST /api/assignment4/voice/session` endpoint now creates a one-use v1beta ephemeral token through `POST https://generativelanguage.googleapis.com/v1beta/auth_tokens`. It reads `GEMINI_API_KEY` from the project-root `.env`, sends the key only in the backend request's `x-goog-api-key` header, and never logs or returns it. The token request limits its new-session window to one minute and its session expiry to 30 minutes. The response is `Cache-Control: no-store` and contains the ephemeral token, expiry metadata, selected model, snapshot timestamp, and setup needed to satisfy the locked token configuration.

The token's `bidiGenerateContentSetup` binds the request to `models/gemini-4-live`, `responseModalities: ["AUDIO"]`, the workstation snapshot instructions, transcript events, and an empty tool configuration. The snapshot includes its timestamp, selected instrument/timeframe, latest saved completed candle, SMA values and confirmed signal, simulated account, latest AI decision, and automated-trading status. The instructions identify it as saved snapshot data, require the model to say when information is unavailable, and prohibit invented values or trading/settings actions.

After Connect, the browser requests microphone access and opens Google's documented constrained v1beta WebSocket using the ephemeral token as `access_token`. It sends the locked setup first and waits for `setupComplete`. Microphone audio is streamed as resampled 16 kHz little-endian PCM; returned 24 kHz PCM is scheduled through the browser AudioContext. Input/output transcription events are displayed when present. Provider interruptions clear queued playback. Disconnect, provider errors, permission denial, and WebSocket failure release microphone tracks, audio nodes/context, and the socket. The Voice Assistant has no tools and cannot execute orders or modify settings. The interface does not silently fall back to mocks or OpenAI.

### Configuration and provider documentation

The backend imports configuration through `backend/app/config.py`, which loads the project-root `.env`. `GEMINI_API_KEY` was confirmed configured without reading or displaying its value. The current model identifier is `gemini-4-live`; the successful December 6 browser session verified that a Live session could be established for this project. Free-tier eligibility remains unverified. Google documents ephemeral Live tokens, the constrained WebSocket URL, AUDIO configuration, and 16 kHz input/24 kHz output in its [Live API overview](https://ai.google.dev/gemini-api/docs/live), [ephemeral-token guide](https://ai.google.dev/gemini-api/docs/live-api/ephemeral-tokens), and [raw WebSocket guide](https://ai.google.dev/gemini-api/docs/live-api/get-started-websocket). Free-tier access and rates depend on the project and model; see [Google's current pricing page](https://ai.google.dev/gemini-api/docs/pricing/).

The existing backend interpreter reported `httpx 0.28.1`, no installed `google-genai` package, and `pip check` reported no broken requirements. The implementation uses the already-installed HTTPX transport and browser WebSocket/AudioContext APIs; no package was installed or upgraded.

### Verification evidence

| Input/action | Expected | Observed | Result |
| --- | --- | --- | --- |
| Check root environment through backend config | Report only whether Gemini credential exists | `GEMINI_API_KEY configured: True`; value was not read or displayed | Pass; local configuration check |
| Check existing backend dependencies | No unrelated changes; dependency state is healthy | `httpx 0.28.1`; `google-genai` not installed; `pip check`: `No broken requirements found.` | Pass; no dependency change |
| Backend Voice tests | Mock token creation, locked model/audio context, expiry, missing key, provider rejection/timeout, no-store route | `pytest -q -p no:cacheprovider tests/test_assignment4_voice.py` — **10 passed in 3.91s** | Pass; mocked provider HTTP transport |
| Browser Voice tests at initial provider replacement | Mock token expiry, WebSocket lifecycle, PCM microphone input/audio output, transcript, interruption, failures and cleanup | `node --test tests/assignment4RealtimeVoice.test.js tests/assignment4RealtimeVoicePanel.test.js` — **13 passed, 0 failed** | Pass; mocked browser/provider/audio behavior at that checkpoint |
| Decoder revision voice tests | Exercise text, Blob and ArrayBuffer frames, Gemini event handling, safe malformed-frame diagnostics, audio parts, lifecycle, and cleanup | `node --test tests/assignment4RealtimeVoice.test.js tests/assignment4RealtimeVoicePanel.test.js` — **20 passed, 0 failed**; backend `pytest -q -p no:cacheprovider tests/test_assignment4_voice.py` — **10 passed** | Pass; mocked tests only; no provider request |
| Frontend static checks | No lint errors | Non-fixing Oxlint exit 0; ESLint exit 0 | Pass |
| Production build | Assignment 4 frontend compiles | `npm run build` succeeded; Vite transformed 78 modules | Pass |
| Live provider and two-way browser conversation at initial implementation checkpoint | Actual account/model accepts token and browser audio exchange succeeds | No provider request or live browser session was made at the December 4 implementation checkpoint; superseded by the December 6 observation below | Not performed at that checkpoint |

### Live provider observation — December 6, 2026

This was an actual Google Gemini Live provider observation, not a mocked test. The evidence source is the user-provided browser screenshots and the user's explicit confirmation of audible assistant speech. No request ID, provider logs, audio metrics, or unobserved transcript wording is asserted.

| Input/action | Expected | Observed | Result |
| --- | --- | --- | --- |
| Connect with the Voice Assistant | Reach Connected with the displayed Gemini Live model | A real WebSocket session reached **Connected**; the UI displayed `gemini-4-live` | Pass; live provider observation |
| Speak through the microphone | User speech enters the session and the conversation transcript appears | The user spoke through the microphone and the transcript appeared in the UI | Pass; live browser observation |
| Hear the assistant response | Assistant returns audible speech | The user explicitly confirmed that the assistant spoke back audibly | Pass; user-confirmed live audio |
| Disconnect and inspect final state | Release the session and show Disconnected without losing the displayed conversation | Disconnect succeeded; the final screenshot shows **Disconnected** while retaining the conversation transcript | Pass; screenshot observation |
| Check session boundaries and context label | Keep the assistant read-only; do not represent saved market data as live | The assistant had no trading tools and remained read-only. The timestamped workstation snapshot was marked as possibly stale; no claim is made that the market data was live. | Pass; UI/session behavior as reported |

The earlier Gemini “unreadable WebSocket message” issue was addressed by revising the client decoder to handle string, Blob, and ArrayBuffer frames before JSON parsing. The mocked decoder/event tests listed above passed before this successful live session. No additional provider request was made for this documentation update.

## Latest user-provided browser evidence — December 6, 2026

This update records the latest reported browser results. Live/browser observations below are distinct from the mocked tests. Values displayed from saved chart/history data are not described as current market data.

| Input/action | Observed result | Evidence classification and limit |
| --- | --- | --- |
| Official Activity 3 chart assessment | `WAIT`, matching probability **78%**, signal minute **2026-12-06 10:39 UTC** | User-provided browser observation of the official Activity 3 result. It is read-only; the decision does not place a trade. |
| BabyBot rule and chart requests | Successfully used `read_decision_rules` and `assess_chart`; chart result **WAIT at 89%** | User-provided browser observation. Exactly those two tools remain available; no trading tool is provided. The assessment uses chart evidence, not a guarantee about current market behavior. |
| BabyBot follow-up behavior | Clarification, comparison, and refresh/new-conversation behavior were tested successfully | User-reported workflow checks; these are distinct from the separate mocked Agent tests earlier in this document. |
| BTC-USD stream and simulated unavailable feed | On December 6, the 90-second Yahoo Finance stream delivered receipts **#24–#28**. After it ended, the unavailable-feed simulation kept saved chart data visible. | User-provided browser observation. The chart remained saved data after the stream ended; this does not establish ongoing live updates. |
| Backtest | **957** completed bars, **66** fills, ending cash **$9,640.12**, realized P&L **-$359.88** | User-provided displayed result for the simulated backtest. No real trade was placed. |
| Interval processing error | UI displayed `Interval processing failed: OperationalError` | Observed error reported by the user. Root cause has not been established; no fix is claimed. |

### Latest targeted tests and checks

| Check | Result | Classification |
| --- | --- | --- |
| Activity 3 frontend tests | **7 passed** | Mocked/local tests |
| Activity 3 backend tests | **16 passed** | Mocked provider transport |
| Gemini Live voice tests | **30 passed** | Mocked; no live provider request during tests |
| Oxlint and ESLint | Passed | Local static checks |
| Production frontend build | Passed; Vite transformed 78 modules | Local build |
| Full backend suite | Not established as passing | A broader run stalled in a Windows `TestClient` case and was interrupted; no full-suite pass is claimed. |

### Recording and local log artifacts

The user supplied this OneDrive recording: [Assignment 4.3 demo video](https://pennstateoffice365-my.sharepoint.com/:v:/g/personal/rpa5584_psu_edu/IQBdzJg16NNzQqUi7fdUeZXfAWYdSwzTv_6iFv_iEvoUVe0?nav=eyJyZWZlcnJhbEluZm8iOnsicmVmZXJyYWxBcHAiOiJPbmVEcml2ZUZvckJ1c2luZXNzIiwicmVmZXJyYWxBcHBQbGF0Zm9ybSI6IldlYiIsInJlZmVycmFsTW9kZSI6InZpZXciLCJyZWZlcnJhbFZpZXciOiJNeUZpbGVzTGlua0NvcHkifX0&e=t6rmhE). Its stated duration is **1 minute 25 seconds**, exceeding the instructor's **30–60 second** requirement. The link's access was not independently checked, and the recording does not meet the duration limit.

Four untracked local Vision logs were inspected without displaying their contents. `vision-backend.err.log`, `vision-backend.out.log`, and `vision-frontend.err.log` are empty; `vision-frontend.out.log` is 72 bytes of local runtime output. The inspection found no credential-like patterns, audio markers, or long base64 payloads. These generated diagnostic logs are not submission evidence and should be excluded from the submission; they were not deleted.

AI Trading was disabled in the last verified browser state, and no automatic AI trade was demonstrated. The clean-checkout verification below supersedes the earlier checkpoint notes in this document that said the committed Assignment 4.3 checkout had not yet been verified.

## Clean-checkout verification — implementation commit `769058ed20ad9b197996f00e0c302fddfef4c0be`

The separate clean Git worktree was checked out at `769058ed20ad9b197996f00e0c302fddfef4c0be`. Its history contained implementation commit `8faa8a3f5c0ad9100eba54543f288479e523f315`. No `.env`, credentials, or Vision logs were copied. The original checkout was not switched, reset, or cleaned. The verification used the existing Python environment from the original checkout to execute tests against the clean worktree source. No provider calls were made.

| Input/action | Expected | Observed | Result |
| --- | --- | --- | --- |
| Focused mocked backend tests for Activity 3, BabyBot, Vision, Voice, and OpenRouter request parameters | These selected offline test groups pass without live-provider calls | `python -m pytest -q -p no:cacheprovider tests/test_assignment4_activity3_decision.py tests/test_assignment4_babybot.py tests/test_assignment4_vision.py tests/test_assignment4_voice.py tests/test_openrouter_request_parameters.py` — **78 passed in 9.44s** | Pass; focused mocked selection only |
| Mocked AI Trading group | Safe simulated-trading behavior passes; omit the previously hanging Windows TestClient case | `python -m pytest -q -p no:cacheprovider tests/test_assignment4_ai_trading.py -k 'not mode_http_controls_are_explicit_and_persisted'` — **12 passed, 1 deselected in 6.02s** | Pass; one test intentionally deselected |
| Install frontend dependencies from the lockfile | Reproduce locked dependency tree without changing versions | `npm ci` — **226 packages installed**; npm reported **2 vulnerabilities** (1 low, 1 critical) | Pass; no `npm audit fix` run |
| Frontend test suite | All documented Node tests pass | `node --test tests/*.test.js` — **163 passed, 0 failed** | Pass; `package.json` has no test script, so invoked directly |
| Oxlint | Static check passes without changing source | `node node_modules/oxlint/bin/oxlint .` — exit 0 | Pass; non-fixing |
| ESLint | Static check passes without changing source | `node node_modules/eslint/bin/eslint.js .` — exit 0 | Pass; non-fixing |
| Production frontend build | Vite builds the production frontend | `npm run build` — passed; Vite transformed **78 modules** | Pass |
| Full backend suite | Do not overstate unrun suite | Full backend suite was not run | Not claimed as passing |

The package's `lint` scripts include `--fix`; to preserve the no-source-change requirement, the equivalent lint binaries were run directly without fix flags. The clean worktree remained at the expected HEAD with no tracked or untracked changes after verification; `dist/` and installed dependencies are ignored. No live Gemini, OpenAI, OpenRouter, or Yahoo request was made. The reported npm audit findings were not investigated or auto-fixed.
