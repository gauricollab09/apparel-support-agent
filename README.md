# Apparel support agent

A chat support agent for a fictional apparel store. It answers questions and handles returns,
refunds, exchanges and cancellations. The model only *requests* actions; plain code decides and executes.

The evals in `eval_runs/` were run with Gemini (`gemini-3.5-flash`); see `eval_runs/README.md` for each run.
If a model is rate-limited the agent falls back to backup models before giving up. The Anthropic path uses the same
loop, tools and rules, and its safety nets are covered by the offline tests, but it was not run
end-to-end (the account had no credit).

Needs Python 3.9+ and nothing else (no packages to install).

## Run it (one command)

```bash
export GEMINI_API_KEY=...           # or: export ANTHROPIC_API_KEY=...   (read from the environment only)
python3 agent.py --customer C001 --message "I want to return the tee from order O1001"
python3 agent.py --customer ana.lima@example.com --message "Refund my beanie, order O1007"
```

`--customer` takes a customer ID or a guest email. Output is the reply, then every action taken:

```
REPLY:
<text>

ACTIONS:
- refund | order O1001 item L1 | $40.00 | reason changed_mind | ref RF-0002
```

Action types: `refund`, `exchange`, `cancellation`, `escalation`; `- none` when nothing was done.
The ACTIONS list is read from the database, not from the model's words. Add `--json` for JSON output.

## State between calls

State is kept in `state/support.db` (created on first run), so a repeated request is recognised
and nothing is done twice. Start fresh with:

```bash
python3 agent.py --reset
```

## Make the order-lookup tool fail

```bash
ORDER_LOOKUP_FAIL=1 python3 agent.py --customer C001 --message "Refund order O1001"
```

The agent then takes no order action and escalates to a human.

## Other switches

| Variable | Effect |
|---|---|
| `SUPPORT_TODAY=2026-12-20` | override the store's date (pinned to 2026-12-02 by default; see ASSUMPTIONS.md #1) |
| `SUPPORT_STATE_DB=/path/file.db` | use a different state file |
| `SUPPORT_PROVIDER` | `gemini` or `anthropic`; default is whichever API key is set (Anthropic first if both) |
| `SUPPORT_RETRY_WAIT` | seconds to wait when every model is rate-limited (default 12) |
| `SUPPORT_MODEL` | model; defaults: `gemini-3.5-flash` (Gemini), `claude-opus-5-5` (Anthropic) |

## Tests and evals

```bash
python3 -m unittest discover -s tests -v    # rules + safety nets, no model, no network
python3 evals/run_evals.py                  # 34 scenarios through the real command; needs the API key
python3 evals/run_evals.py sale_refund_denied   # run selected scenarios
```

Evals pass or fail on the actions recorded (type, order, amount), not on wording. Each scenario uses
a fresh state file. Every run, pass or fail, is saved as `eval_runs/run_<timestamp>.json` and `.md`.

## Where things are

| Path | What |
|---|---|
| `data/` | products (4 on sale), customers, orders, policies |
| `support/rules.py` | every policy rule, plain code |
| `support/actions.py` | the only code that changes anything; `_execute_refund` is the one place a refund happens |
| `support/store.py` | data, state, and the order-lookup tool |
| `support/agent.py` | the model loop and its tools |
| `SPEC.md`, `ASSUMPTIONS.md`, `PROGRESS.md` | design, decisions, checklist |

## Test data cheat sheet (today = 2026-12-02)

| Order | Who | Situation |
|---|---|---|
| O1001 | C001 | delivered 10 days ago, full price $40 |
| O1002 | C001 | delivered 45 days ago |
| O1013 | C001 | sale parka $260 |
| O1003 | C002 | sale hoodie $60, size L (XL out of stock) |
| O1004 | C002 | still processing, $120 |
| O1005 | C003 | shipped, not delivered |
| O1006 | C003 | overcoat $320 (over the $200 limit) |
| O1007 | ana.lima@example.com | delivered exactly 30 days ago |
| O1008 | tom.baker@example.com | delivered 31 days ago |
| O1009 | C004 | one full-price item, one sale item |
| O1010 | C004 | already refunded |
| O1011 | C005 | already cancelled |
| O1012 | C005 | $120 + $180 items (cumulative limit) |
| O1014 | C005 | two sale items |

## Known limits and next steps

Rules simplified on purpose (details in ASSUMPTIONS.md #25-30): no login check (identity is trusted as
given on the command line), defect claims trusted once per customer, whole items only,
size-only exchanges, refunds issued before the item is returned, word-list anger/manipulation checks.

Not built yet, in rough order of priority:

- **Voice agent.** Add speech-to-text and text-to-speech (for example Piper) in front of the same
  rules so customers can call. The rules and the refund path would not change.
- **Repeat each eval several times** and report a pass rate; each scenario was run once or twice.
- **Run the Anthropic path end to end.** Only Gemini was exercised with a real model.
- **Verify defect claims** (photo plus human or image check) instead of trusting the first claim.
- **Authenticate the customer** (login or email code) instead of trusting the identity given.
- **Partial refunds, shipping fees, store credit, exchanges for a different product, stock updates.**
- **A human's side of escalation:** a queue, approve/decline, and returning the answer to the chat.
- **Smarter anger and manipulation detection** than word lists (they can over- or under-trigger;
  the refund rules hold either way).
- **Simultaneous requests, other languages, and using the real date** instead of a pinned one.
