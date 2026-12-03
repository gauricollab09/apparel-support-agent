# SPEC — Customer-support agent (apparel)

## Goal
Answer customer questions and handle returns, refunds and cancellations for a fictional apparel
store. Clarify or escalate to a human when information is missing or an action is unsafe.
Priority: reliable, consistent outcomes. Every action is decided by code, never by the model.

## Input / output
- **Input:** a customer identity (customer ID such as `C001`, or a guest email) and one message.
- **Output:** the reply text, plus every action taken in that call:
  `refund`, `exchange`, `cancellation`, `escalation`, or `none` (with order, amount, reference).
- Actions are printed from the database record, not from what the model says it did.

## Design: model asks, code decides
```
message -> model (reads, picks a tool) -> tool -> rules.py (decide) -> actions.py (execute) -> state DB
```
- `support/store.py`   seed data (read-only JSON) + state (SQLite) + the order-lookup tool
- `support/rules.py`   every policy rule, plain code, returns a Decision
- `support/actions.py` the only code that changes anything; `_execute_refund` is the one place money moves
- `support/agent.py`   the model loop and tool definitions (the model can only *request*)
- `agent.py`           the one-command entry point

## Rules (enforced in code)
| Rule | Result |
|---|---|
| Full-price item, delivered <= 30 days ago | refund of the amount paid |
| Delivered > 30 days ago | escalate to a human, no automatic refund |
| No order number given | ask the customer; code blocks actions on unmentioned orders |
| Order not found | ask to double-check; second miss on the same order escalates |
| Angry / upset wording | escalate (model instruction + code check) |
| Off-topic or override message near an action request | no action, escalate |
| Sale item, not defective | deny refund, offer exchange (size, same product) |
| Sale item, defective | refund; second such claim per customer escalates |
| Refunds on one order would exceed $200 | escalate |
| Wrong item received | escalate |
| Order still processing | cancellation allowed, payment voided |
| Order shipped / delivered | cannot cancel |
| Order belongs to someone else / unknown identity | treated as not found, nothing revealed |
| Item already refunded / exchanged / cancelled / escalated | recognised, no second action |
| Order lookup fails | escalate, never act |
| Model error, tool error, step limit hit | escalate, never act |

## State between calls
SQLite file `state/support.db` (path override: `SUPPORT_STATE_DB`): actions, item states,
order status, conversation history. `python3 agent.py --reset` clears it.

## Switches (environment variables)
- `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` model key (never stored in files); `SUPPORT_PROVIDER` picks one if both are set
- `ORDER_LOOKUP_FAIL=1` makes the order-lookup tool fail
- `SUPPORT_TODAY=YYYY-MM-DD` overrides the store's date (default pinned: 2026-12-02)
- `SUPPORT_MODEL` overrides the model

## Evals
- Layer 1: `tests/` — rule tests, no model, exact.
- Layer 2: `evals/run_evals.py` — scenarios through the real agent; pass/fail on the action
  recorded and the resulting state, not on wording. Every run saved in `eval_runs/`.
