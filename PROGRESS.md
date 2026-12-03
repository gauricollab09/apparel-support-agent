# PROGRESS

- [x] Data: products (4 on sale), policies, customers, orders — `data/`
- [x] Agent: questions, returns, refunds, exchanges, cancellations, clarify, escalate
  - [x] rules + actions + state (`support/`), 23 rule tests
  - [x] model loop + tools (`support/agent.py`), 28 safety-net, guard and fallback tests (scripted model)
  - [x] run against a real model (Gemini `gemini-3.5-flash`)
- [x] Policies: 30 days from delivery; sale items exchange-only, defective sale items refundable — `support/rules.py`
- [x] Design decisions recorded — `ASSUMPTIONS.md`
- [x] Evals: repeatable, explicit pass/fail, every run kept in `eval_runs/`
  - [x] 34 scenarios (`evals/run_evals.py`)
  - [x] runs: 15/34 (rate-limited) -> 32/34 after fix -> 3/3 on the remaining two -> 10/10 final check
- [x] One command, state between calls, order-lookup failure switch, API key from the environment
- [x] Worst eval failure fixed (model rate limits) with regression tests — `tests/test_agent_loop.py::ModelFallback`
- [ ] Next steps: see "Known limits and next steps" in `README.md`
