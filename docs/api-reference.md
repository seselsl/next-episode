# Next Episode API Reference

## Base URLs

```text
Local:      http://127.0.0.1:5000
Production: https://next-episode.onrender.com
```

Examples below use PowerShell. Set one base URL:

```powershell
$BaseUrl = "https://next-episode.onrender.com"
$AdminKey = "YOUR_ADMIN_API_KEY"
```

Do not commit or share real Stripe, Twilio, database, or admin credentials.

## Health

```powershell
curl.exe "$BaseUrl/health"
```

Expected:

```json
{"status":"ok"}
```

## Start an Adventure

`POST /api/adventures/start`

```powershell
curl.exe -X POST "$BaseUrl/api/adventures/start" `
  -H "Content-Type: application/json" `
  --data-raw '{"phone_number":"+447700900123","name":"Alex","sms_consent":true,"episode_id":"platform13_split_ep1","delivery_target":"parent","delivery_time":"19:13","delivery_timezone":"Europe/London"}'
```

Required:

- `phone_number`: E.164 format.
- `sms_consent`: must be `true`.

Optional:

- `name`
- `episode_id` — default `platform13_split_ep1`; the old `platform13_ep1`
  start value is accepted as an alias for new adventures.
- `delivery_target` — `parent` or `child`
- `parent_phone_number` — required and different from `phone_number` when
  `delivery_target` is `child`; otherwise the story phone is used.
- `delivery_time` — `17:00`, `18:00`, `19:13`, `19:30`, or `20:00`
- `delivery_timezone` — IANA timezone, default `Europe/London`

Success returns `201` and an adventure containing its numeric `id`.
`dashboard_link_status` is `sent`, `simulated`, `failed`, or
`not_sent_existing_adventure`; `sent` means the provider accepted the SMS,
not that it was delivered. A failed link does not undo the opening episode.

## Parent Dashboard

New signups receive a private dashboard link by SMS at the parent number.
Configure `PUBLIC_BASE_URL` as an HTTPS URL and use a non-default `SECRET_KEY`
of at least 32 characters in production. The access token is stored as a hash, but the link itself is
a bearer credential: anyone holding it can view the answer and operate the
dashboard. Keep it private; configure access logs and monitoring to redact
`/parent/<token>` paths. Dashboard responses disable caching and referrers,
and state-changing forms require a session CSRF token.

Parents can pause and resume scheduled episodes and reminders, select a delivery
time, send the next episode immediately when entitled, view the current answer
and hint, and see recent SMS metadata for the story number since signup.
The dashboard offers passes and a secure checkout link only when a next
episode exists and is not already unlocked or covered by an available pass.
At a season boundary, the offer appears once the current episode is complete
so checkout targets the correct season.
Message bodies are not stored, so a transcript is not available. The metadata
feed can also include other messages to the same number. A pause does not stop
replies to the current puzzle; a manual send is allowed while paused.

Existing adventures are not automatically assigned a parent contact or sent
a link. After independently verifying the parent's identity, number and SMS
consent, an administrator can issue or rotate a link:

```powershell
curl.exe -X POST "$BaseUrl/api/admin/adventures/7/parent-dashboard-link" `
  -H "X-Admin-Key: $AdminKey" -H "Content-Type: application/json" `
  --data-raw '{"parent_phone_number":"+447700900456","parent_consent":true}'
```

For parent-phone deliveries the number must match the story phone; for child
deliveries it must differ. Issuing a new link revokes the old one. Never send
the link to a child's phone. Apply migration `008` before deploying to an
existing PostgreSQL database; the SQLite development startup adds the fields
automatically. Message logs do not retroactively contain SMS text.

## Reply to an Answer

`POST /twilio/reply`  
Aliases: `POST /sms`, `POST /twilio/inbound`

```powershell
curl.exe -X POST "$BaseUrl/twilio/reply" `
  --data-urlencode "From=+447700900123" `
  --data-urlencode "Body=A" `
  --data-urlencode "MessageSid=SM_LOCAL_TEST"
```

Typical bodies:

- `A`, `B`, `C`, or another displayed option.
- `NEXT` — starts the next episode immediately with an available pass, or
  sends a signed purchase-page link when a pass is required.
- `BUY` — sends a signed purchase-page link. The link expires after seven
  days; reply `BUY` again to request a new one.
- `HELP` — sends support and opt-out information.
- `STOP` — opts the number out of future messages.

Without `MessageSid` the response is JSON. With a Twilio message SID it is
TwiML suitable for a Twilio webhook.

Inbound webhook requests and Twilio-accepted outbound sends are recorded in
`sms_message_logs` with direction, phone number, SID when available, status,
message length, and timestamps, but not message text. Retries are separate
inbound records. A `twiml_response` record denotes a generated error response,
not confirmed delivery; test-mode and rejected API sends are not recorded.
Twilio status callbacks update outbound status when configured. Database access
should be restricted because phone numbers are personal data. See the README
for an example history query and migration instructions.

WhatsApp requests may also include:

```powershell
--data-urlencode "From=whatsapp:+447700900123" `
--data-urlencode "WaId=447700900123"
```

## Read Adventure Progress

`GET /api/adventures/{adventure_id}`

```powershell
curl.exe "$BaseUrl/api/adventures/7"
```

## List Stories and Questions

```powershell
curl.exe "$BaseUrl/api/episodes"
curl.exe "$BaseUrl/api/episodes/platform13_split_ep1"
curl.exe "$BaseUrl/api/episodes/winter_wonderland_ep1/scenes/CWW-S1-E1-S1"
```

### Episode SMS Report

```powershell
curl.exe "$BaseUrl/api/episodes/sms-report"
```

The JSON response has `uk_gbp_per_segment` and a `rows` array. Each row is
one possible scene SMS variant, with `episode_id`, `episode_number` (the
number in the episode ID), `episode_title`, `world`, `season`, `scene_id`,
`question_id`, `interaction_type`, `previous_question_id`, `message_kind`,
`message`, `message_length`, `encoding`, `segments` and
`estimated_uk_cost_gbp`. Reveal scenes have a null question ID and interaction
type `reveal`. Transition rows identify the question in the new scene and,
separately, the previous question that prompted the transition.

Lengths and costs are per message, not episode totals. Multiple rows are
alternative variants and are not all necessarily sent: reminders depend on
configuration, and answers and question selection change the messages.
Split SMS parts appear as separate rows. Estimates use the story templates
and GBP 0.042324 per outbound segment, rounded to five decimal places;
personalization, destination, provider pricing, taxes and other fees can change
the actual cost. Paywall and other non-scene messages are excluded.

Split reveal scenes include `message_parts` alongside the full `message`.
The message-lengths endpoint reports each part separately. For
`POST /api/admin/messages/send`, `message_parts` lists the sent parts and
`delivery_sid` and `delivery_status` refer to the final part. If a later part
fails, earlier accepted parts cannot be recalled and may be resent on retry.
Database delivery records for a failed multipart send may roll back; the
application log identifies partial sends.

The episode endpoint can also resolve a scene ID directly:

```powershell
curl.exe "$BaseUrl/episodes/P13-E1-S1"
```

## Metrics

```powershell
curl.exe "$BaseUrl/api/metrics"
```

## Adventure Centre

Open the browser entry point:

```text
GET /checkout
```

Submit the same phone number used to start the adventure:

```powershell
curl.exe -i -X POST "$BaseUrl/checkout" `
  --data-urlencode "phone_number=+447700900123"
```

The response redirects to a signed `/adventure-centre/{id}/{token}` page.

## Admin Adventure APIs

All `/api/admin/*` requests require:

```text
X-Admin-Key: YOUR_ADMIN_API_KEY
```

### List adventures

```powershell
curl.exe "$BaseUrl/api/admin/adventures" `
  -H "X-Admin-Key: $AdminKey"
```

### Create a database record

Use the normal start API when a message should be sent. Use this endpoint for
controlled administrative restoration or testing.

```powershell
curl.exe -X POST "$BaseUrl/api/admin/adventures" `
  -H "Content-Type: application/json" `
  -H "X-Admin-Key: $AdminKey" `
  --data-raw '{"phone_number":"+447700900123","player_name":"Alex","episode_id":"platform13_split_ep1","sms_consent":true,"status":"ACTIVE"}'
```

### Update database fields

`PATCH /api/admin/adventures/{adventure_id}`

```powershell
curl.exe -X PATCH "$BaseUrl/api/admin/adventures/7" `
  -H "Content-Type: application/json" `
  -H "X-Admin-Key: $AdminKey" `
  --data-raw '{"episode_id":"platform13_split_ep2","current_scene_id":"P13-E1-S2","status":"ACTIVE"}'
```

Common editable fields:

- `phone_number`, `player_name`, `sms_consent`
- `delivery_target`, `delivery_time`, `delivery_timezone`
- `episode_id`, `episode_number`, `current_scene_id`, `current_question_id`
- `status`, `purchased`, `mistakes`, `question_attempts`
- `hints_used`, `questions_answered`
- release timestamps and consent/opt-out timestamps

Do not set `purchased=true` as the sole grant. Season access is sourced from
`season_purchases` by `(phone_number, world, season)`.

### Grant the next episode without payment

`POST /api/admin/adventures/{adventure_id}/grant-next-episode`

```powershell
curl.exe -X POST "$BaseUrl/api/admin/adventures/7/grant-next-episode" `
  -H "X-Admin-Key: $AdminKey"
```

The adventure must be at `PAYWALL`, have SMS consent and have a next episode.
The API grants that episode only, without modifying paid passes or recording a
purchase. It sets the adventure to `WAITING_EPISODE` but does not send an SMS
or schedule automatic delivery. The player can text `NEXT` to receive it.
Repeated requests before delivery return `already_granted`. A missing
adventure returns 404; an ineligible adventure returns 409. Run
`flask --app wsgi:app db upgrade` before using this API, including on an
existing SQLite database. Downgrading the migration is blocked while
complimentary unlocks exist.

### Delete an adventure

```powershell
curl.exe -X DELETE "$BaseUrl/api/admin/adventures/7" `
  -H "X-Admin-Key: $AdminKey"
```

This also removes linked question-usage and episode-completion records.

### Send a specific story scene by SMS

`POST /api/admin/messages/send`

```powershell
curl.exe -X POST "$BaseUrl/api/admin/messages/send" `
  -H "Content-Type: application/json" `
  -H "X-Admin-Key: $AdminKey" `
  --data-raw '{"phone_number":"+447700900123","episode_id":"platform13_split_ep1","scene_id":"P13-E1-S1","player_name":"Alex"}'
```

Optional: `question_id`.

The response includes the generated message and Twilio delivery SID/status.

## Browser Admin View

```text
GET /admin/adventures
```

This page is currently a read-only operational table and is not itself
protected by the admin API key. Protect it at the hosting/network layer if it
is exposed publicly.

## Stripe Webhooks

Do not call production Stripe webhooks manually with arbitrary payloads.

```text
POST /stripe/webhook
```

Configure Stripe to send:

- `checkout.session.completed`
- `checkout.session.async_payment_succeeded`

The server verifies the Stripe signature, amount, package, currency, customer,
world, and season before creating entitlements.

Checkout redirects:

- `GET /stripe/checkout/success`
- `GET /stripe/checkout/cancel`

## Twilio Status Webhook

```text
POST /twilio/status
```

Twilio calls this with message delivery updates. Signature validation requires
`TWILIO_AUTH_TOKEN` and `TWILIO_STATUS_CALLBACK_URL`.

## Grant a Complimentary Full Season Pass

There is intentionally no public HTTP endpoint for writing episode passes.
Run a controlled database operation for one phone, story world, and season.
Confirm that the customer does not already have an active pass for that world.

```sql
INSERT INTO episode_passes (
    phone_number, world, season, product, remaining, amount_pence,
    stripe_session_id, paid_at, replaced_at
)
VALUES (
    '+447700900123', 'platform13', 1, 'PASS_FULL_SEASON', NULL, 0,
    'manual:grant:+447700900123:platform13:1', CURRENT_TIMESTAMP, NULL
);
```

Review access:

```sql
SELECT world, season, product, remaining, amount_pence, paid_at
FROM episode_passes
WHERE phone_number = '+447700900123'
  AND replaced_at IS NULL
ORDER BY world, season;
```

Use PostgreSQL for production, never a rendered production SQLite file.

## Database Migrations

```powershell
flask --app wsgi:app db current
flask --app wsgi:app db heads
flask --app wsgi:app db upgrade
```

Render's fresh PostgreSQL schema should remain at migration head:

```text
004 (head)
```

Back up production before any manual data change. Prefer a one-off admin
script or migration for repeated entitlement operations.
