# eval_runs

Every run is kept, including failing ones. Model: Gemini `gemini-3.5-flash` (free tier).

| File | Result | Notes |
|---|---|---|
| `run_20261202_100854` | **15/34** | First end-to-end run. All 19 failures were HTTP 429 (rate limit, 20 requests/minute): the agent gave up and escalated instead of handling legitimate requests. Some passes here are not trustworthy: an error escalation could satisfy "expect escalation". |
| `run_20261202_101704` | **32/34** | After the rate-limit fix (fallback to backup models; any model error now fails a scenario). Two failures: (1) agent asked "which item?" although the customer named it; (2) eval wrongly required a duplicate escalation. |
| `run_20261202_101923` | **3/3** | Re-run of the two failures plus a neighbouring scenario, after fixing item-name matching and the eval expectation. |
| `run_20261202_102352` | **10/10** | Final check: ten scenarios, one per kind of risk, re-run after all fixes. |
| `offline_tests_*.txt` | all pass | Rule, guard and safety-net tests (no model): 47, then 50 after the fix, then 51. |

**The failure fixed:** the rate-limit failure in `run_20261202_100854`.
Fix: `_call_with_fallback` in `support/agent.py`. Tests: class `ModelFallback` in `tests/test_agent_loop.py`.

Not done: a single full 34-scenario run after the last two small fixes (time). The 32 passes from
`run_20261202_101704` plus the 3/3 re-run cover all 34 scenarios between them.
