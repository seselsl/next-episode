# Episode Pass Entitlement Specification

## Products

| Product | Price | Episode entitlement |
|---|---:|---:|
| Episode 1 | Free | 1 episode |
| 7 Episode Pass | £2.99 | 7 delivered episodes |
| 30 Episode Pass | £8.99 | 30 delivered episodes |
| Full Season Pass | £20.99 | Unlimited episodes in the selected season |

Episode 1 is free and does not decrement a pass. Finite passes decrement once
when a new episode is delivered. A Full Season Pass has no remaining-count
decrement and only applies to its selected story season. A 7 or 30 Episode
Pass applies to episodes in its story world until the quota is exhausted.

## Delivery

- `NEXT` immediately delivers the next episode when pass access is available.
- If no episode entitlement remains, `NEXT` directs the player to the Adventure
  Centre purchase screen.
- At the scheduled daily delivery time, an eligible next episode is delivered
  and finite quota is decremented.
- If the pass is exhausted at the scheduled time, the adventure pauses and a
  renewal offer is sent instead.
- Scheduled delivery continues to observe the player's selected timezone and
  quiet hours. Player-requested `NEXT` messages are not delayed by quiet hours.
- Repeated delivery attempts for the same episode must not decrement quota
  twice. Failed SMS delivery rolls back the quota update so the release can be
  retried.

## Checkout and payment

The Adventure Centre offers exactly the three paid products listed above.
Prices are owned by the server, not accepted from browser input. Stripe
metadata identifies the pass product, phone, story world, season, and expected
amount. The webhook validates the signed event, payment status, customer,
product, currency, and amount before creating an entitlement.

Webhook retries are idempotent by Stripe Checkout Session ID. A new paid pass
replaces the customer's prior pass for that story world. A pass with remaining
episode access cannot be replaced through checkout.

## Persistence

`episode_passes` stores the product, story scope, amount, Stripe identifiers,
and finite remaining quota. `remaining` is `NULL` for unlimited Full Season
Pass access. `episode_unlocks` records each episode delivered using a pass and
ensures that retrying an episode does not charge it twice. The partial unique
index allows one active pass per phone number and story world.

Alembic revision `005` creates the pass and unlock tables. Existing
`season_purchases` records remain available for compatibility but are not used
to authorize the new pass products.
