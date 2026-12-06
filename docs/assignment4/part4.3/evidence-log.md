# Assignment 4.3 curated evidence log

This log contains redacted, checkable evidence. It separates automated mocks, direct local observations, and user-provided browser evidence. No credentials, provider response headers, request IDs, audio payloads, or unobserved audio metrics are included.

## Repository snapshot

- Repository: `https://github.com/rpa5584-design/hello-agent`
- Branch: `assignment4_part1`
- Assignment 4.3 implementation commit: `8faa8a3f5c0ad9100eba54543f288479e523f315`.
- Clean-checkout verification was performed at `769058ed20ad9b197996f00e0c302fddfef4c0be`, which contains the implementation commit above. The verification result is recorded below; this documentation-only update does not change application code or dependency versions.
- No push or Canvas upload occurred during clean-checkout verification.

## Evidence chronology

| Intended change / instructor instruction | Resulting artifact or observation | Verification evidence | Decision and remaining uncertainty |
| --- | --- | --- | --- |
| Keep the existing `BUY` / `SELL` / `HOLD` trading service separate from Activity 3's `LONG` / `SHORT` / `WAIT` chart assessment; maintain the SMA/account gates and simulated-only execution. | `backend/app/assignment4/decision_service.py`, `trading_store.py`, `activity3_decision.py`; separate UI in `frontend/src/components/assignment4/MarketDashboard.vue`. | 12 simulated-trading behavior tests passed; Activity 3 mocked suite covers the assessment contract and confirms a failed/refused request is not a trade. | No automated-trading mode was enabled for live tests. One TestClient route test stalled in this environment and is not counted as passing. |
| “Rule questions must not trigger chart assessment; explicit chart requests must use `assess_chart`.” | `backend/app/assignment4/babybot.py`, `babybot_models.py`; `BabyBotPanel.vue`; regression tests in `backend/tests/test_assignment4_babybot.py` and `frontend/tests/assignment4BabyBot.test.js`. | Initial user-reported browser failure selected `read_decision_rules` for an explicit assessment. Routing was then fixed with strict tool selection; targeted mocked tests passed. A later user-supplied app transcript shows `assess_chart` returning `WAIT` at 0.74 for BTC-USD at 2026-11-14 05:18 UTC. | The failure and correction are documented. The later transcript was not independently refreshed in this audit; it uses historical saved chart data and is not a current-market result. |
| “Use the actual captured chart image as `input_image`; do not send candle OHLC; mark candles 1 and 2 oldest first.” | `activity3_decision.py`, `activity3_models.py`, `frontend/src/assignment4/activity3Assessment.js`. | 15 Activity 3 backend tests check the limited request, image numbering/timestamps, missing minutes, stale/unreadable evidence, matching probability by choice value, missing probability, refusal and no-trade behavior. | Mock tests do not prove image rendering/provider behavior. The one recorded live BabyBot result is a prior user-supplied browser transcript, not fresh evidence in this audit. |
| “Analyze the actual rendered chart image.” | `frontend/src/components/assignment4/MarketChart.vue`, `vision_service.py`. | Direct recorded browser observation: one actual Edge Analyze Chart action; the visible BTC-USD historical chart canvas was captured, `POST /api/assignment4/chart/analysis` returned HTTP 200, and a structured model response was displayed. Timestamp/model/context are in [verification.md](verification.md#live-assignment-43-vision-observation). | Genuine live image request succeeded on saved historical data. The visual interpretation's factual accuracy is not independently proved. |
| Verify one application-level OpenRouter model response. | Existing read-only market chatbot and BUY/SELL/HOLD decision route. | Earlier user-reported app chatbot returned the requested exact text `APPLICATION-OPENROUTER-OK`; an earlier user-reported OpenRouter AI Decision request also returned a validated decision. | Prior live successes are distinguished from mocks, but their original timestamp and full sanitized response record were not retained in this final audit. They do not establish a fresh model response now. |
| Diagnose the earlier OpenAI Realtime HTTP 429, then replace that provider with Gemini Live while preserving read-only voice boundaries. | `voice_service.py`, `voice_models.py`, `RealtimeVoicePanel.vue`, `realtimeVoice.js`. | The earlier OpenAI 429's raw response and matching backend log remain unavailable, so its cause is undetermined. After the Gemini decoder was revised for string, Blob, and ArrayBuffer frames, the mocked browser tests passed (**20/20**) and backend voice tests passed (**10/10**). A later **LIVE PROVIDER** observation on December 6 is recorded in the row below. | The successful Gemini observation does not establish the cause of the old OpenAI 429 or establish live market data. |
| **LIVE PROVIDER — successful Gemini Live voice session (December 6, 2026).** | User speaks to Gemini Live through the workstation Voice Assistant; session is read-only and can be disconnected. | User-provided browser screenshots and explicit user confirmation establish that a real WebSocket session reached **Connected** with `gemini-4-live`; the user spoke through the microphone, the transcript appeared, and the assistant spoke audibly. Disconnect succeeded. The final screenshot shows **Disconnected** while retaining the transcript. The timestamped workstation snapshot was labeled as possibly stale. | Genuine live provider observation, distinct from the mocked tests. The assistant had no trading tools. Market data was not claimed to be live. No request IDs, provider logs, audio metrics, or exact transcript text are asserted. |
| **LIVE BROWSER — official Activity 3 decision (December 6, 2026).** | The assessment panel shows the official decision, matching probability, and signal minute. | The browser showed `WAIT`, matching probability **78%**, signal minute **2026-12-06 10:39 UTC**. | User-provided browser observation; official Activity 3 Decisions flow, distinct from mocked tests. This is an assessment of saved chart evidence and is not a trading action or live-market claim. |
| **LIVE BROWSER — BabyBot (December 6, 2026).** | Rule request uses `read_decision_rules`; explicit chart request uses `assess_chart`; clarification/comparison/session behavior remains correct. | BabyBot successfully used both tools. The chart assessment returned **WAIT at 89%**. Clarification, comparison, and refresh/new-conversation behavior were tested successfully. | Browser observations and behavior tests as reported by the user. The assessment uses the saved chart snapshot; it is not proof of current market data. BabyBot has no trading tools. |
| **LIVE BROWSER — Yahoo stream and unavailable-feed behavior (December 6, 2026).** | BTC-USD stream updates are saved as receipts; after stream end, the unavailable-feed simulation preserves saved chart data. | The 90-second BTC-USD stream delivered saved receipts **#24–#28**. After it ended, the unavailable-feed simulation kept the saved chart visible. | User-provided browser observation. The saved chart remains historical/saved data after the stream ends; this does not establish ongoing live updates. |
| **SIMULATED BACKTEST — browser result.** | Report the displayed run size, fills, and account outcome without presenting it as live trading. | **957** completed bars, **66** fills, ending cash **$9,640.12**, realized P&L **-$359.88**. | User-provided browser result; simulated backtest only. No real order was placed. |
| **UNRESOLVED UI ERROR.** | Record the observed error without asserting a fix or root cause. | The interface displayed `Interval processing failed: OperationalError`. | Root cause is not established. No correction or resolution is claimed. |
| Recheck tests without provider calls and preserve installed dependency versions. | Added an Activity 3 regression for a returned probability of zero; application logic was unchanged. | At the earlier checkpoint, the targeted backend selection passed **49** tests; 12 trading behavior tests passed; frontend suite 153/153; both linters and production build passed; `git diff --check` passed. | A combined broader backend run stalled in a Windows TestClient request and was interrupted; no full backend-suite result was claimed. The newer clean-checkout run is detailed below. |

## Failed or revised approach

The first live BabyBot browser attempt used the rule tool for the explicit request “Please assess the current BTC-USD chart using the Activity 3 two-candle rule.” The actual outcome was a rules explanation instead of an assessment. The routing implementation was revised to constrain enabled tools by intent, and regression tests now verify: rule question → rules tool only; explicit assessment → assessment tool only; ambiguous “Should I wait?” → clarification with neither tool. The live post-fix transcript described above is user-supplied, not independently repeated during this final audit.

The earlier OpenAI Realtime voice failure showed an HTTP 429 according to the user's report. Its response body, request leg, provider error code and matching backend log could not be recovered; its cause remains undetermined. The later Gemini Live “unreadable WebSocket message” was a separate client-side decoding issue: the decoder was revised to decode string, Blob, and ArrayBuffer frames before JSON parsing. Mocked browser tests passed after that change, followed by the successful December 6 LIVE PROVIDER observation above. This sequence does not attribute the OpenAI 429 to the Gemini issue.

## Files and diff evidence

Implementation and test paths are listed in the repository worktree status. Key new paths include:

- `backend/app/assignment4/activity3_decision.py`
- `backend/app/assignment4/babybot.py`
- `backend/app/assignment4/vision_service.py`
- `backend/app/assignment4/voice_service.py`
- `frontend/src/components/assignment4/BabyBotPanel.vue`
- `frontend/src/components/assignment4/MarketChatPanel.vue`
- `frontend/src/components/assignment4/RealtimeVoicePanel.vue`
- `backend/tests/test_assignment4_activity3_decision.py`
- `backend/tests/test_assignment4_babybot.py`
- `frontend/tests/assignment4Activity3.test.js`
- `frontend/tests/assignment4BabyBot.test.js`

At the earlier evidence checkpoint, the full worktree was intentionally left uncommitted for review. The latest clean-checkout verification is on the committed implementation/report state identified above. No source/database/credential files were modified for this documentation update.

## Recording and submission

The user supplied a OneDrive demo recording (link below) with duration **1 minute 25 seconds**. It exceeds the instructor's **30–60 second** requirement and does not meet the limit. The recording's accessibility was not independently checked. Record or edit a compliant accessible single-screen version showing the offline chart, trading disabled, a BabyBot rule response, and an explicit assessment with its visible `assess_chart` trace/result; include Vision only if concise. The December 6 Gemini Live observation is documented from user-provided screenshots and explicit confirmation; do not stage a simulated transcript as live audio. Submit only the root `report.md` to Canvas; do not submit a ZIP. A final commit identifying the complete submission does not exist yet.

OneDrive recording: [Assignment 4.3 demo video](https://pennstateoffice365-my.sharepoint.com/:v:/g/personal/rpa5584_psu_edu/IQBdzJg16NNzQqUi7fdUeZXfAWYdSwzTv_6iFv_iEvoUVe0?nav=eyJyZWZlcnJhbEluZm8iOnsicmVmZXJyYWxBcHAiOiJPbmVEcml2ZUZvckJ1c2luZXNzIiwicmVmZXJyYWxBcHBQbGF0Zm9ybSI6IldlYiIsInJlZmVycmFsTW9kZSI6InZpZXciLCJyZWZlcnJhbFZpZXciOiJNeUZpbGVzTGlua0NvcHkifX0&e=t6rmhE) (**1:25**, over the required duration).

### December 6 targeted verification and local artifact review

| Check | Observed result | Evidence type |
| --- | --- | --- |
| Activity 3 frontend tests | **7 passed** | Mocked/local |
| Activity 3 backend tests | **16 passed** | Mocked provider transport |
| Gemini Live voice backend tests | **30 passed** | Mocked; no live provider request during the test run |
| Oxlint, ESLint, production build | All passed | Local checks; production build transformed 78 modules |
| Backend suite | No full-suite pass established | Broader run stalled in a Windows `TestClient` case and was interrupted |

Four untracked local logs were inspected without printing their contents: `backend/data/vision-backend.err.log` (empty), `vision-backend.out.log` (empty), `vision-frontend.err.log` (empty), and `vision-frontend.out.log` (72 bytes, local runtime output). The scan found no credential-like values, audio markers, or long base64 payloads. They are generated diagnostic artifacts, not submission evidence; exclude them from the submission, but they were not deleted.

The dashboard also displayed `Interval processing failed: OperationalError`. Its cause remains unknown; no fix is claimed. The clean-checkout verification below supersedes the earlier statement that checkout verification was outstanding.

### Clean-checkout verification — December 6, 2026

The temporary clean worktree was checked out at `769058ed20ad9b197996f00e0c302fddfef4c0be`; it included implementation commit `8faa8a3f5c0ad9100eba54543f288479e523f315`. It remained clean after verification. The original worktree was not changed. No `.env`, credentials, or Vision logs were copied, and no live-provider request was made.

| Check | Command/result | Evidence type and limitation |
| --- | --- | --- |
| Focused mocked backend selection | `python -m pytest -q -p no:cacheprovider tests/test_assignment4_activity3_decision.py tests/test_assignment4_babybot.py tests/test_assignment4_vision.py tests/test_assignment4_voice.py tests/test_openrouter_request_parameters.py` — **78 passed in 9.44s** | Mocked/local; no full backend suite claim |
| AI Trading mocked selection | `python -m pytest -q -p no:cacheprovider tests/test_assignment4_ai_trading.py -k 'not mode_http_controls_are_explicit_and_persisted'` — **12 passed, 1 deselected in 6.02s** | Mocked/local; one previously hanging Windows TestClient test deselected |
| Locked frontend dependencies | `npm ci` — **226 packages installed**; npm reported **2 vulnerabilities** (1 low, 1 critical) | Lockfile-based install; no dependency version change or audit fix |
| Frontend tests | `node --test tests/*.test.js` — **163 passed, 0 failed** | Local tests; `package.json` has no test script, so run directly with Node |
| Oxlint and ESLint | `node node_modules/oxlint/bin/oxlint .` and `node node_modules/eslint/bin/eslint.js .` — both passed | Non-fixing commands; package lint scripts themselves include `--fix` |
| Production build | `npm run build` — passed; Vite transformed **78 modules** | Local production build |
| Full backend suite | Not run | No full-suite pass is claimed |
