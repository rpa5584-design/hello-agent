# IST 402 Assignment 4.3 — AI Trading Workstation

## Project and submission

I developed this assignment in the existing RoomTour Assignment 4 project and added a market workstation with charting, simulated trading, and read-only AI features.

- Repository: [hello-agent](https://github.com/rpa5584-design/hello-agent)
- Branch: `assignment4_part1`
- Assignment 4.3 implementation commit: [`8faa8a3f5c0ad9100eba54543f288479e523f315`](https://github.com/rpa5584-design/hello-agent/commit/8faa8a3f5c0ad9100eba54543f288479e523f315).
- Detailed checks: [Assignment 4.3 verification](docs/assignment4/part4.3/verification.md)
- Evidence record: [Assignment 4.3 evidence log](docs/assignment4/part4.3/evidence-log.md)
- AI use disclosure: [AI-USE.md](AI-USE.md)

The Assignment 4.3 implementation is committed in the SHA above. I verified a clean checkout at `769058ed20ad9b197996f00e0c302fddfef4c0be`, which contains that implementation and the report finalization. The current update records clean-checkout test results in documentation only. Nothing has been pushed.

## What the workstation does

The application keeps the instructor's Activity 3 chart decision separate from the workstation's simulated trading. Activity 3 sends a marked chart image and limited timing metadata to the official OpenAI Decisions API. It labels the two preceding completed one-minute candles as 1 and 2, oldest first. The rule is LONG for two green bodies, SHORT for two red bodies, and WAIT for mixed, flat, missing, unreadable, or stale evidence. Candle 3, wicks, volume, SMA, and trend do not determine the choice. This feature is read-only and does not place trades.

BabyBot has two tools: `read_decision_rules` and `assess_chart`. It answers rule questions, assesses the chart when asked, and can clarify ambiguous questions or compare assessments in the conversation. Its assessment uses the Activity 3 flow. BabyBot has no trading tools.

The workstation also has a separate BUY/SELL/HOLD decision feature and an optional AI-assisted paper-trading mode. The account is simulated. AI Trading was **disabled** in the last verified browser state, and I did not demonstrate an automatic AI trade. The market chat and Gemini Live Voice Assistant are read-only. The voice assistant has no trading tools. Gemini's timestamped workstation snapshot was marked as possibly stale, so the voice test does not show that market data was live.

## Observed project results

- **Yahoo Finance stream, December 6, 2026:** The BTC-USD stream delivered updates that were saved as receipts **#24–#28**. The 90-second stream ended. The unavailable-feed simulation then kept the saved chart data visible. This describes the observed stream session; it does not mean the saved chart stayed live after the stream ended.
- **Backtest:** The selected run used **957 completed bars** and produced **66 fills**. Ending cash was **$9,640.12**, with realized P&L of **-$359.88**. These are simulated results.
- **Official Activity 3 browser result:** The Decisions API returned **WAIT** with a matching probability of **78%** for signal minute **2026-12-06 10:39 UTC**.
- **BabyBot:** It successfully used both `read_decision_rules` and `assess_chart`. Its chart assessment returned **WAIT at 89%**. Clarification, comparison with a prior conversation assessment, and refresh/new-conversation behavior were also tested successfully.
- **Gemini Live voice:** A real WebSocket session connected, accepted microphone input, showed the conversation transcript, produced an audible assistant response confirmed by the user, and disconnected successfully. The final screenshot showed Disconnected while retaining the transcript. The voice assistant remained read-only.
- **Unresolved interface error:** The interface displayed `Interval processing failed: OperationalError`. Its root cause has not been established, and I do not claim it is fixed.

## Test and build results

The latest clean-checkout checks were run from a separate worktree at `769058ed20ad9b197996f00e0c302fddfef4c0be`:

| Check | Result |
| --- | --- |
| Mocked Activity 3, BabyBot, Vision, Voice, and OpenRouter-parameter backend tests | **78 passed in 9.44s** |
| Mocked AI Trading backend tests | **12 passed, 1 deselected in 6.02s** |
| Frontend tests (`node --test tests/*.test.js`) | **163 passed, 0 failed** |
| Oxlint and ESLint | Passed using non-fixing commands |
| Production frontend build | Passed; Vite transformed 78 modules |
| `npm ci` from `package-lock.json` | Installed **226** locked packages; npm reported **2 vulnerabilities** (1 low, 1 critical) |

`frontend/package.json` has no test script, so I ran the documented Node test command directly. The package lint scripts use `--fix`; I used the same Oxlint and ESLint tools without fix flags to avoid modifying source or tests. The full backend suite was not run, and no full-suite pass is claimed. Earlier targeted results remain recorded in the verification document; they are separate checkpoints.

Automated model and browser tests were mocked. They are separate from the actual Yahoo stream, Activity 3, BabyBot, and Gemini Live observations described above. I did not use the Gemini voice snapshot as evidence of live market data.

## Demo video and remaining submission work

- Demo video: [OneDrive recording](https://pennstateoffice365-my.sharepoint.com/:v:/g/personal/rpa5584_psu_edu/IQBdzJg16NNzQqUi7fdUeZXfAWYdSwzTv_6iFv_iEvoUVe0?nav=eyJyZWZlcnJhbEluZm8iOnsicmVmZXJyYWxBcHAiOiJPbmVEcml2ZUZvckJ1c2luZXNzIiwicmVmZXJyYWxBcHBQbGF0Zm9ybSI6IldlYiIsInJlZmVycmFsTW9kZSI6InZpZXciLCJyZWZlcnJhbFZpZXciOiJNeUZpbGVzTGlua0NvcHkifX0&e=t6rmhE) — duration **1 minute 25 seconds**. This exceeds the instructor's **30–60 second** requirement, so it does not meet the limit. I should record or edit a compliant 30–60 second version if the instructor requires that duration.
- The SHA above identifies the Assignment 4.3 implementation commit. Its report finalization is included in clean-checkout HEAD `769058ed20ad9b197996f00e0c302fddfef4c0be`; this clean-checkout documentation update is committed separately.
- The cause of `Interval processing failed: OperationalError` remains unknown.
- AI Trading was disabled in the last verified browser state; an automatic AI trade was not demonstrated.
- Clean-checkout verification was completed at `769058ed20ad9b197996f00e0c302fddfef4c0be`. The current documentation update is separate and does not change application code or dependency versions.

The earlier Assignment 3.2 report is preserved at [docs/assignment3/part3.2/submission/report.md](docs/assignment3/part3.2/submission/report.md).
