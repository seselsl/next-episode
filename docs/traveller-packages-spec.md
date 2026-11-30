# Traveller Packages Specification

## Status

- Scope: Platform 13 SMS adventure packages
- Owner: Product / Business
- Audience: Engineering, design, support, marketing
- Currency: GBP
- Current decision required: The free entitlement is inconsistent. The home
  page promises Episodes 1-3 free, while the business-analyst rule and current
  engine allow only the first two scenes of Episode 1 before a paywall.

## Product promise

Platform 13 is a mystery adventure delivered by SMS. A player follows story
clues, answers puzzles, and progresses through a season. No app download is
required.

## Package definitions

### Start Free

**Price:** £0

**Customer-facing promise:**

- Access immediately
- No commitment required
- Free content is explicitly limited and does not grant a full-season licence

**Product boundary to approve:**

Choose exactly one before development proceeds:

1. **Recommended: Business-analyst rule**
   - Episodes: Episode 1 only
   - Purpose: validate curiosity and Episode 1 completion
   - Purchase prompt: after the Episode 1 reveal
2. **Current marketing rule**
   - Episodes: Episodes 1-3
   - Purchase prompt: after the Episode 3 reveal
   - This has a higher content cost and a lower early conversion opportunity.

The current "first two scenes of Episode 1" implementation does not match
either package promise and should be replaced.

### Standard Traveller

**Price:** £1.99 per world and season

**Entitlement:**

- Full selected season
- One newly available episode per day
- All scenes in an unlocked episode may be completed immediately
- Reading, vocabulary, and puzzle challenges included

**Release rule:**

- Purchasing records a `paid_at` date and unlocks the next eligible episode.
- The next episode becomes available 24 hours after the previous episode
  became available, or at a configured daily UTC/local delivery time.
- A standard player may not use `NEXT` to bypass the release timer.
- At the daily release point, send the opening scene of the episode if the
  player is consented and not opted out.

### Priority Traveller

**Price:** £3.99 per world and season

**Entitlement:**

- Full selected season
- All episodes available immediately
- Player may continue at their own pace
- Everything included in Standard Traveller

**Release rule:**

- No daily schedule restriction.
- After completing an episode, sending `NEXT` starts the next unlocked episode.
- The system must not auto-send all episode openings at purchase time.

## Purchase comparison

| Capability | Start Free | Standard | Priority |
|---|---:|---:|---:|
| Introductory access | Yes | Yes | Yes |
| Price | £0 | £1.99 | £3.99 |
| Full season | No | Yes | Yes |
| Daily episode release | Not applicable | Yes | No |
| Instant full-season access | No | No | Yes |
| Story/puzzle support | Included content | Yes | Yes |
| Marketing SMS opt-in | Required | Required | Required |

## User journeys

### Standard purchase

1. Player completes the configured free boundary.
2. Player sends `BUY` or `NEXT`.
3. The system presents Standard (£1.99) and Priority (£3.99).
4. Player selects Standard.
5. Stripe Checkout confirms payment through a signed webhook.
6. A season entitlement is created once.
7. The next episode opens immediately if it is already due; otherwise the
   player receives a release date/time confirmation.
8. Later episodes are released by the scheduler at one per day.

### Priority purchase

1. The player follows the same purchase prompt.
2. Player selects Priority.
3. Stripe confirms £3.99 payment.
4. The entitlement records `priority` as the package.
5. All season episodes become available immediately.
6. `NEXT` opens the next episode without a waiting period.

### Repeat purchase

- `BUY` and `NEXT` from a player who already owns the season must not create a
  new charge.
- Reply with the existing entitlement and the next available action.
- Stripe webhook processing must remain idempotent.

## Command behaviour

| Command | Current entitlement | Expected result |
|---|---|---|
| `START` / form submit | No adventure | Start the free experience |
| `BUY` | No entitlement | Send package-selection page/link |
| `NEXT` before purchase | No entitlement | Same as `BUY` |
| `NEXT` | Standard, next episode not due | Send remaining wait and release time |
| `NEXT` | Standard, next episode due | Start next episode |
| `NEXT` | Priority | Start next episode immediately |
| `STOP` | Any | Opt out and prevent all scheduled messages |
| `HELP` | Any | Send support and opt-out instructions |

## Data requirements

### `season_purchases`

Add or retain:

```text
id
phone_number
world
season
package              # free, standard, priority
amount_pence
currency             # gbp
stripe_session_id
stripe_payment_id
paid_at
```

The unique entitlement remains `(phone_number, world, season)`.

### `adventures`

Add:

```text
episode_number
next_episode_available_at
episode_available_at
last_episode_sent_at
```

`purchased` should be replaced by entitlement lookup rather than acting as the
source of truth for season access.

## API and payment requirements

Checkout must accept a package choice, for example:

```json
{
  "world": "platform13",
  "season": 1,
  "package": "priority"
}
```

The server owns prices:

- `standard`: 199 pence
- `priority`: 399 pence

The browser, SMS command, or API must never supply a trusted amount.

Stripe metadata must include:

- adventure ID
- phone number
- world
- season
- package

## Scheduling requirements

- A scheduler discovers standard players whose next episode is due.
- Due work is selected idempotently and marked before sending.
- A failed send is rescheduled or retained for retry.
- Opted-out players are excluded.
- Priority players are excluded from timed release work.
- The release job must be timezone-aware and safe if multiple workers run.

## Success metrics

Track the following by package:

1. Trial starts
2. Episode 1 completion rate (primary acquisition metric)
3. Purchase prompt views
4. Standard checkout starts/conversions
5. Priority checkout starts/conversions
6. Overall purchase conversion
7. Episode completion by episode number
8. Hint usage
9. Reminder usage
10. Season completion
11. Time from purchase to first paid episode
12. STOP rate after purchase

Business validation milestones:

- 20 children
- 100 children
- 500 children

## Acceptance criteria

- A fresh user receives exactly the approved free entitlement.
- The purchase prompt presents two prices and identifies current-season access.
- Standard charges £1.99 and cannot bypass the daily release rule.
- Priority charges £3.99 and can advance immediately.
- A player cannot be charged twice for the same world/season.
- Signed Stripe webhooks are the only source of paid access.
- STOP prevents all automatic releases and reminders.
- The package and entitlement survive redeployment on PostgreSQL.
- Player support can identify package, paid season, and next release time.

## Required development work

### P0: Resolve product contract

- Decide Episode 1 versus Episodes 1-3 as the free boundary.
- Align home page, Terms, README, Twilio copy, and engine paywall logic.

### P0: Package model and checkout

- Add package selection to `BUY`/`NEXT`.
- Add `standard` and `priority` prices.
- Persist package and Stripe payment identifiers.
- Prevent repeat checkout for an existing entitlement.

### P0: Episode lifecycle

- Add episode-to-episode progression.
- Record the current episode and next release timestamp.
- Replace the scene-level Episode 1-only paywall with season entitlement logic.

### P1: Standard release scheduler

- Schedule one Standard episode per day.
- Send due episode openings.
- Implement retries and idempotency.

### P1: Priority bypass

- Allow `NEXT` to start any available episode immediately.
- Keep the same story engine and scene rules for both packages.

### P1: Admin and analytics

- Expose package, entitlement, and release date in admin views.
- Segment conversion and completion metrics by package.

### P1: Deployment reliability

- Replace ephemeral SQLite on Render with PostgreSQL.
- Add real schema migrations for entitlement fields.
- Run migration validation before deployment.

### P2: Commercial hardening

- Define refunds and failed/duplicate payment support.
- Add child/guardian purchase copy and a purchased-product receipt.
- Add support and data-deletion workflows to the admin UI.

## Gap summary

### Completed

- Two package prices are displayed on the home page.
- £1.99 Stripe Checkout is implemented.
- Season purchase persistence exists.
- Signed payment webhooks unlock paid access.
- `BUY` and `NEXT` both request checkout.
- SMS consent, STOP, HELP, and Terms/Privacy links exist.

### Missing

- No `standard` versus `priority` package model exists.
- Priority has no £3.99 checkout or immediate-access implementation.
- Standard has no one-episode-per-day release scheduler.
- Completion of an episode does not start or schedule the next episode.
- Free marketing promises Episodes 1-3, but the engine gates after two
  scenes of Episode 1.
- Checkout sends one fixed £1.99 link without package selection.
- Entitlement does not yet persist package, amount, currency, or payment ID.
- Metrics are not segmented by package.
- SQLite remains a production data-loss risk on Render.
- The original five-episode Season 1 plan now coexists with Season 2 Episode
  files, but no season ordering/transition model is implemented.
