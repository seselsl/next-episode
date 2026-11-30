# Traveller Packages Specification

## Status

- Scope: Platform 13 SMS adventure packages
- Owner: Product / Business
- Audience: Engineering, design, support, marketing
- Currency: GBP
- Implemented decision: The free entitlement is Episode 1 only, matching the
  business-analyst recommendation and the updated product copy.

## Product promise

Platform 13 is a mystery adventure delivered by SMS. Children and parents can
enjoy approximately 10 minutes of shared reading and puzzle-solving each
evening while following the story one episode at a time. No app download is
required.

## Package definitions

### Start Free

**Price:** £0

**Customer-facing promise:**

- Access immediately
- No commitment required
- Free content is explicitly limited and does not grant a full-season licence

**Implemented boundary:**

- Episodes: Episode 1 only
- Purpose: validate curiosity and Episode 1 completion
- Purchase prompt: after the Episode 1 reveal

### Standard Traveller

**Price:** £1.99 per world and season

**Entitlement:**

- Full selected season
- Best for building the daily 10-minute routine
- One newly available episode per day
- All scenes in an unlocked episode may be completed immediately
- Reading, vocabulary, and puzzle challenges included

**Release rule:**

- Purchasing records a `paid_at` date and unlocks the next eligible episode.
- Each family selects 17:00, 18:00, 19:13, or 20:00 in an automatically
  detected IANA timezone, falling back to `Europe/London`.
- The next episode is released at the selected local time on the next eligible
  calendar day, with DST handled by the timezone.
- A standard player may not use `NEXT` to bypass the release timer.
- At the daily release point, send the opening scene of the episode if the
  player is consented and not opted out.

### Priority Traveller

**Price:** £3.99 per world and season

**Entitlement:**

- Full selected season
- Best for weekends, holidays, and car journeys
- All episodes available immediately
- Player may continue at their own pace
- Everything included in Standard Traveller

**Release rule:**

- No daily schedule restriction.
- After completing an episode, sending `NEXT` starts the next unlocked episode.
- The system must not auto-send all episode openings at purchase time.
- The selected delivery schedule is ignored for Priority Traveller.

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
delivery_target
delivery_time
delivery_timezone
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

### P0: Resolve product contract (implemented)

- Use Episode 1 as the free boundary.
- Align home page, Terms, README, Twilio copy, and engine paywall logic.

### P0: Package model and checkout (implemented)

- Add package selection to `BUY`/`NEXT`.
- Add `standard` and `priority` prices.
- Persist package and Stripe payment identifiers.
- Prevent repeat checkout for an existing entitlement.

### P0: Episode lifecycle (implemented)

- Add episode-to-episode progression.
- Record the current episode and next release timestamp.
- Replace the scene-level Episode 1-only paywall with season entitlement logic.

### P1: Standard release scheduler (implemented)

- Schedule one Standard episode per day.
- Send due episode openings.
- Implement retries and idempotency.

### P1: Priority bypass (implemented)

- Allow `NEXT` to start any available episode immediately.
- Keep the same story engine and scene rules for both packages.

### P1: Admin and analytics (implemented)

- Expose package, entitlement, and release date in admin views.
- Segment conversion and completion metrics by package.

### P1: Deployment reliability (partially implemented)

- PostgreSQL driver and schema migrations are included. The deployment owner
  must set a persistent PostgreSQL `DATABASE_URL`.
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
- Standard and Priority package records are persisted with server-owned prices.
- Priority Checkout charges £3.99; Standard Checkout charges £1.99.
- Signed purchase links provide Standard/Priority selection.
- Episode 1 is the explicit free boundary.
- Episode completion transitions into package entitlement and next-episode
  lifecycle state.
- Standard releases one episode per day with an atomic scheduler claim.
- Priority `NEXT` starts the next episode without waiting.
- Episode completion and package conversion metrics are exposed.
- PostgreSQL driver support is installed in project dependencies.

### Remaining deployment/commercial work

- Configure a persistent PostgreSQL `DATABASE_URL` in Render.
- Run migration 002 and 003 against production before deployment.
- Decide and publish the production refund policy.
- Add child/guardian purchase copy and an emailed/SMS purchase receipt.
- Add full support/data-deletion workflows to the admin UI.
