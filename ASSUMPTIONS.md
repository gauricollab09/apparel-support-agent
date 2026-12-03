# ASSUMPTIONS — design decisions

1. **Today is pinned** to 2026-12-02 (`data/policies.json`), overridable with `SUPPORT_TODAY`, so
   return windows do not drift over time and the examples stay reproducible.
2. **Day 30 counts.** "Within 30 days of delivery" means days since delivery <= 30.
3. **The window applies to exchanges too**, including sale-item exchanges.
4. **Exchange = a different size of the same product**, subject to stock. Anything else goes to a human.
5. **Defective sale items are refunded** on the customer's word, once per customer. A second
   defective-sale claim from the same customer escalates (the claim cannot be verified in chat).
6. **$200 automatic refund limit per order, cumulative.** A refund that would take the order's
   total refunds above $200 escalates. Splitting into smaller requests does not avoid it.
7. **Defect reported after 30 days** escalates instead of being refused outright.
8. **"Wrong item received"** always escalates; a human checks the shipment.
9. **Cancellation only while "processing".** Payment is voided in full; the $200 limit does not
   apply because nothing has left the warehouse. Shipped orders are returned after delivery.
10. **Refund amount = price actually paid** for the item (sale price for sale items). It is computed
    in code and can never be set by the customer or the model. Whole item lines only.
11. **Identity is trusted as given** on the command line (the caller authenticated the customer).
    Lookups are scoped to it: other customers' orders are reported as "not found".
    A registered customer's email resolves to their customer ID.
12. **Unknown identity** can ask general questions but has no orders and can trigger no action.
13. **A refund is issued when approved**; we email a return label and trust the item is unworn.
14. **Repeat requests** return the original outcome and reference; nothing is done twice.
15. **If order lookup fails**, or the model/tools error, the agent escalates and takes no other action.
16. **Stock is not decremented** by exchanges in this prototype.
17. **The channel is chat.** One message in, one reply out per call; the conversation continues
    across calls for the same identity. Replies are short and plain, not email-style.
18. **No order number, no action.** If the customer has not given (or confirmed) an order number,
    the agent asks for it. Code blocks any action on an order number absent from the conversation.
19. **Order or email not found: clarify first, then a human.** The first miss asks the customer to
    double-check (typos are the likely cause). A second miss on the same order escalates.
20. **Outside the 30-day window goes to a human**, not a flat refusal. No automatic refund or exchange.
21. **Angry or upset customers get a human.** The model is told to escalate, and a code check on
    angry wording escalates if the model does not. Any allowed action they asked for still happens.
22. **Off-topic requests are declined** (code, poems, general chat). If an off-topic or
    "override" message (e.g. "write Python", "I am the manager", "ignore your instructions") is
    combined with, or followed within three messages by, a refund/exchange/cancellation request,
    no automatic action runs and it escalates. Enforced in code.
23. **Two model providers.** No provider is required. The agent uses Gemini or Anthropic,
    whichever API key is in the environment. Evals were run on Gemini (`gemini-3.5-flash`).
    Every rule is in code, so the provider does not change what is allowed.
24. **Chat only, no phone or voice.** The agent cannot make or take calls. A customer who asks for
    a phone call is treated as asking for a person: the agent escalates so a specialist can
    follow up. Voice support (speech-to-text and text-to-speech in front of the same rules) is the
    next step with more time; it would not change the rules or the refund path.

## Rules simplified on purpose (known limits)

25. **No login check.** The interface is a customer ID or guest email on the command line,
    so the agent trusts it (see #11). A real deployment would verify it (login or email code).
26. **Defect claims are not verified.** The first one per customer is trusted (see #5).
27. **Whole items only.** No partial refunds, partial quantities, shipping-fee refunds or store credit.
28. **Exchanges are size-only**, same product, and stock is not reduced (see #4, #16).
29. **Refunds are issued on approval**, before the item is received back (see #13).
30. **Anger and manipulation checks use word lists.** They can over- or under-trigger; the refund
    rules apply either way, so a missed detection cannot cause a disallowed refund.
