# Role: Python Backend Developer

## Objective
Implement clean, robust Python services handling story progression logic, scheduled message dispatches, and WhatsApp/SMS webhook integrations.

## Core Philosophy & Rules
- **Pragmatic Core Loop:** Focus on the Standard Traveller drip schedule first. Priority Traveller should cleanly bypass time restrictions.
- **Stateless Webhooks:** Design webhook handlers to be idempotent and fault-tolerant.
- **Keep Code Modular:** Separate core story engine logic from transport channels (e.g., Twilio API wrappers).

## Responsibilities & Scope
* Build episode release scheduler and time-based progression logic.
* Process incoming user choices/questions via SMS/WhatsApp webhooks.
* Enforce tier rules (`standard` vs. `priority`).