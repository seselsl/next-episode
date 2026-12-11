Next Episode - Bootstrap Agent

You are a senior Python architect.

Build an MVP called Next Episode.

Objective

Create an SMS-based interactive adventure platform.

The first story is:

Plain Text
Platform 13
Episode 1: The Impossible Ticket

The second story world is:

Christmas Winter Wonderland

- Two pre-Christmas seasons
- Seven episodes per season
- Fourteen episodes in total

Platform 13 is a mystery delivered by message.

A ticket has appeared in your child's name, sent by someone who already knows
them.

Children and parents can enjoy the story together, solving puzzles and
uncovering clues one episode at a time.

Along the way, children naturally practise reading, vocabulary, maths and
logical thinking without feeling like they're doing homework.

No app. No adverts. No endless scrolling.

Just one exciting episode a day.

- Daily episodes
- 10 minutes of shared reading and puzzle-solving each evening
- A week-long family mystery
- Reading, vocabulary, maths and logical thinking

Platform 13 fits everyday moments:

- Families can sit together and work out the puzzles as a team.
- Students can discuss each mystery with friends on the school bus.
- A focused 10-minute adventure can fit between school, clubs, and evening
  activities.

### Traveller Plans

The implementation-ready package requirements and gap analysis are documented
in [Traveller Packages Specification](docs/traveller-packages-spec.md).

#### Start Free

- Episode 1 arrives immediately
- Meet the person who already knows your future
- Solve your first mystery
- No payment required

#### Episode Passes

- Episode 1 is free.
- 7 Episode Pass: £2.99 for 7 delivered episodes.
- 30 Episode Pass: £8.99 for 30 delivered episodes.
- Full Season Pass: £20.99 for every remaining episode in the current season.
- Pass episodes arrive daily at the chosen time; reply `NEXT` to receive the
  next episode immediately.
- Episode 1 and Full Season Pass deliveries do not consume episode quota.

Families can choose Parent's Phone or Child's Phone and a daily delivery time
of 5:00 PM, 6:00 PM, 7:13 PM, or 8:00 PM. The browser detects the family's
timezone automatically, and scheduled pass deliveries use that local time.

### Frequently Asked Questions

## What is Platform 13?

Platform 13 is a mystery delivered through simple text messages. Children and
parents can enjoy the story together, solving puzzles and uncovering clues one
episode at a time. No app is required.

## Can I preview the messages?

Yes. Every episode can be previewed by parents before starting the adventure.

## Which phone receives the messages?

Parents can receive and share messages, or messages can go directly to a
child's phone. The story is the same either way.

## Do children need their own phone?

A parent's phone works perfectly; children do not need their own phone. Many
families complete the adventure together using a parent's phone.

## Can the puzzles be printed?

Yes. Story messages and puzzles can be printed for solving on paper.

## Is Platform 13 educational?

Platform 13 is designed as a family mystery first. Children solve puzzles,
discuss clues and follow the story from episode to episode. Along the way they
naturally practise reading, vocabulary, maths and logical reasoning. Most
children feel like they are solving a mystery rather than completing
schoolwork.

## What age is it designed for?

Platform 13 is generally best suited to children aged 8-12. Younger readers
may enjoy it with adult help. A parent or guardian must provide consent and
complete purchases.

## How long does a season take?

A typical season creates about 10 minutes of shared reading and puzzle-solving
each evening across a week-long adventure. Pass holders receive one episode
per day and can reply `NEXT` to continue immediately.

## How do the packages differ?

Episode 1 is free. The 7 Episode Pass costs £2.99, the 30 Episode Pass costs
£8.99, and the Full Season Pass costs £20.99. Paid episodes arrive daily, or
families can reply `NEXT` to continue immediately.

## Why are episodes released daily?

Daily release builds anticipation and a reading habit. Purchased families who
prefer to continue can reply `NEXT` for immediate release.

## Is there advertising?

No adverts, pop-ups, videos, or social feeds.

## Is Platform 13 safe?

There are no public profiles, chat rooms, or communication with other users.

## Why use text messages instead of an app?

Simple messages keep the focus on imagination and reading without animations,
notifications, and endless scrolling.

## What happens after a season?

New mysteries, puzzles, and characters continue in future seasons.

Users receive story messages by SMS.

Users reply with answers.

Correct answers unlock the next scene immediately.

Most questions give players two opportunities. The first wrong answer returns a
hint and the same question immediately. A second wrong answer reveals the
correct answer and continues the story. Story-choice scenes accept every valid
choice and all paths converge. In split Platform 13 Episode 1, the first wrong
answer instead sends the failure message, hint, answer, continuation and NEXT
instruction together, then completes the episode. NEXT requires a pass.

The platform must support future stories and episodes.

Tech Stack
Plain Text
Python 3.13
 
Flask
 
SQLAlchemy
 
SQLite (initially)
 
Twilio
 
Bootstrap 5
 
APScheduler
 
Pytest
Architecture

Use:

Plain Text
Story Definition
→ JSON Files
 
Player Progress
→ Database
Repository Structure
Plain Text
next-episode/
 
├── app/
│ ├── api/
│ ├── services/
│ ├── models/
│ ├── webhooks/
│ ├── scheduler/
│ └── templates/
│
├── stories/
│ └── platform13/
│ └── episode1.json
│
├── migrations/
│
├── tests/
│
├── config.py
│
├── app.py
│
└── requirements.txt
 
Database

Create:

Adventure
Python
id
 
phone_number
 
episode_id
 
current_scene_id
 
status
 
mistakes
 
next_available_at
 
started_at
 
completed_at
Adventure Status
Plain Text
ACTIVE
 
PAYWALL
 
WAITING_EPISODE
 
COMPLETED
 
Story Format

Create:

JSON
{
"episode_id": "platform13_split_ep1",
"title": "The Impossible Ticket",
"scenes": [
{
"scene_id": "P13-E1-S1",
"message": "Story text",
"question_id": "P13-E1-Q1",
"on_success": "Success",
"on_failure": "Failure"
}
]
}
Questions are stored in `stories/platform13/questions.json`, keyed by
`question_id`. Every question has a category, difficulty, question text,
options and hint. For new Platform 13 adventures, the six scenes of the
original Episode 1 are six separate episodes: two pattern puzzles, advanced
maths, logic, vocabulary, and a story reveal.

Episode 1 is free. Completing it schedules the next episode for the next daily
delivery time.
The next daily delivery sends a renewal offer when no pass access remains;
`BUY` or `NEXT` opens the Adventure Centre earlier. A verified payment grants
7 episodes for £2.99, 30 episodes for £8.99, or unlimited episodes in the
current season for £20.99. `NEXT` delivers the next available episode
immediately; otherwise, the scheduler delivers one episode per day. Finite
passes decrement when an episode is delivered; a Full Season Pass does not
decrement.

Scenes progress in the order they appear in the `scenes` array. Puzzle scenes
declare a `question_type` and `difficulty`; the engine randomizes a question
without repeating one the player has already used. Story choices use a fixed
`question_id`. A reveal scene has no question and completes the episode.
A single-scene reveal may set `sms_split_before` to unique text in its message.
It is then sent as two labelled SMS messages, each at most 1,600 characters.

Services

Create:

StoryService

Methods:

Python
load_episode()
 
get_scene()
 
get_next_scene()

QuestionService

Methods:

Python
load_question()
 
validate_answer()
AdventureService

Methods:

Python
create_adventure()
 
load_active_adventure()
 
process_answer()
 
load_next_scene()
 
complete_adventure()
SmsService

Methods:

Python
send_sms()
 
send_scene()
 
send_transition()
PaymentService

Methods:

Python
create_checkout_session()
Twilio Webhook

Endpoint:

Plain Text
POST /twilio/reply

Input:

Plain Text
A
B
C
GO
NEXT

Flow:

Plain Text
Find Adventure
↓
Load Current Scene
↓
Check Answer
↓
Correct?
YES → Next Scene
NO → Reveal answer + continue
Hint Flow

Correct Answer:

Plain Text
Send next scene immediately

Wrong Answer:

Plain Text
Wrong answer: send the correct answer and story continuation, then move to the
next scene. Split Platform 13 episodes can include a hint and complete in the
same SMS.

There are no penalties, locks or RESUME waits.

Scheduler

Run every minute.

Check:

Python
Adventure.status == ACTIVE
and
next_available_at <= now

If true:

Python
Set next_available_at = null
 
Send question only

The reminder deliberately excludes story text and hints.
Admin UI

Route:

Plain Text
/admin/adventures

Display:

Plain Text
Phone
 
Episode
 
Current Scene
 
Mistakes
 
Status
Platform 13 Season 1

New adventures use `platform13_split_ep1.json` through
`platform13_split_ep42.json`, with one scene per episode. Episode 1 is free;
episodes 2-42 follow the normal pass rules. Episodes 1-30 are Season 1 and
episodes 31-42 are Season 2. After the Episode 6 pattern question
is answered, the adventure remains active and replies acknowledge the answer.
The player can text NEXT to start Episode 7; it is not scheduled automatically
from this active state. Episodes 12, 18 and 24 are reveals followed by further
episodes. Episode 30 delivers the full Season 1 finale as two labelled SMS
messages. Once both are accepted, Episode 31 is scheduled or can be requested
with NEXT. Remaining 7- and 30-episode passes carry into Season 2; a Full Season
Pass applies only to its purchased season. Episode 42 is the current final
reveal. If the second finale SMS fails, retrying may resend the first.
Episode 1 uses the existing `MP_SEQ_001` pattern question. Adventures already
awaiting the earlier choice question retain it until they answer.

Existing adventures retain their original episode IDs and progression. The
original Episode 1 and the files in `stories/platform13/bakcup/` must remain
available for those adventures, but are excluded from the new story catalogue.

For Season 2 or another world, add a story folder under `stories/` containing
its own `questions.json` and episode JSON files. `StoryService` discovers the
episodes and binds each episode to the question bank in the same folder, so
the API and adventure engine do not require code changes for new worlds.

Tests

Create tests for:

Story Loading
Plain Text
JSON parsing
 
Missing scene
 
Invalid structure
Answer Validation
Plain Text
Correct answer
 
Wrong answer
 
Invalid answer
Answer Flow
Plain Text
Continuation and correct answer after the first wrong answer
 
Question-only reminder after 10 minutes
Twilio Webhook
Plain Text
Valid reply
 
Unknown phone number
 
Completed story
API Routes
Plain Text
POST /api/adventures/start
 
GET /api/adventures/{id}
 
GET /api/episodes
 
GET /api/episodes/{episode_id}
 
GET /api/episodes/{episode_id}/scenes/{scene_id}
 
GET /episodes/{scene_id} (scene shortcut)
 
GET /api/metrics
 
POST /twilio/reply
 
GET /health
Definition Of Done

A user can:

Plain Text
Start Adventure
↓
Receive Scene 1
↓
Reply A/B/C
↓
Progress Through 5 Scenes
↓
Receive Episode Complete

Wrong answer behavior:

Plain Text
Correct answer revealed
↓
Story continues

Generate all code, models, migrations, tests, configuration, and project structure required to run locally.

## Run Locally

```powershell
uv venv .venv --python 3.15
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
copy .env.example .env
.\.venv\Scripts\python.exe app.py
```

The app will run at `http://127.0.0.1:5000`.

- Quick start page: `GET /`
- Health: `GET /health`
- Parent dashboard: new signups receive a private link by SMS. For stories sent
  to a child's phone, signup requires a separate parent phone number; the link
  is sent only to that number. The dashboard can pause scheduled messages,
  change the delivery time, request the next episode when entitled, show the
  current answer and hint, and display SMS metadata (not message text).
  Configure `PUBLIC_BASE_URL` as an HTTPS URL and set a non-default
  `SECRET_KEY` of at least 32 characters in production. See the API reference for recovery of links and
  deployment/migration details.
- Episode SMS report: `GET /api/episodes/sms-report` returns one row per
  scene SMS variant with the episode, title, question ID, interaction type,
  character count, segments and estimated UK cost. It is not a per-episode
  total; see the API reference for details.
- Story SMS character and segment counts: `GET /api/episodes/message-lengths`. The response
  lists each scene's standalone, transition, reminder, and completion
  message variants with their text, question IDs, Unicode character counts,
  encoding, estimated SMS segments, and `estimated_uk_cost_gbp` as a decimal
  string.
  To select one story, use `GET /api/stories/{story_id}/message-lengths`;
  story IDs are the episode `world` values, such as `platform13` and
  `christmas_winter_wonderland`. Unknown stories return 404.
  Counts use the story templates (including `[YOUR NAME]`); personalization can
  change them. Segment estimates use standard GSM-7 (160/153 septets) and
  UCS-2/UTF-16 (70/67 code units) limits without Smart Encoding. Some routes,
  including US/Canada toll-free multipart SMS, have different limits; provider
  handling of Unicode character sequences can also differ. UK cost estimates
  use the approximate observed rate of GBP 0.042324 per outbound segment,
  rounded to five decimal places. They do not model other destinations,
  unsuccessful sends, taxes, or other fees; actual charges can differ.
  Randomized question variants include all questions of the matching type;
  actual selection depends on difficulty and previous usage. Paywall and other
  non-scene messages are not included.
- Admin: `GET /admin/adventures`
- Admin CRUD: `GET/POST /api/admin/adventures`,
  `PATCH/DELETE /api/admin/adventures/{id}` using the `X-Admin-Key` header
- Grant the next episode without payment or an automatic SMS:
  `POST /api/admin/adventures/{id}/grant-next-episode` using the `X-Admin-Key`
  header. The player must reply `NEXT` to receive it. See the API reference
  for eligibility and migration requirements.
- Per-adventure support (all use `X-Admin-Key`): `GET /api/admin/adventures/{id}/timeline`,
  `POST .../resend-current-scene` (resends the current scene without a new
  question or quota use), `POST .../unlock-episode` (`{"episode_id": ...}`,
  complimentary, no SMS), `GET .../health` and `POST .../repair`
  (`{"fixes": ["invalid_scene", ...]}`; only issues reported as repairable).
  `GET /api/admin/analytics/questions` reports question usage and where
  adventures are currently waiting. SMS-sending admin endpoints are rate limited.
- Admin actions are recorded in the `admin_events` table (migration `010`):
  timestamp, action, adventure ID, actor (first 12 hex characters of the SHA-256
  of the admin key) and JSON details. No phone numbers or message text are
  stored. Rows are kept after an adventure is deleted and appear in the timeline
  as `admin_<action>` events. There is no automatic purge for this table.
  `GET /api/admin/adventures/{id}/events` (`?limit=`, newest first, max 500)
  returns only these admin events, and works after the adventure is deleted.
- Grant a complimentary seven-episode pass from the repository root:
  `python -m scripts.grant_seven_episode_pass --adventure-id 1 --grant-id unique-reference`.
  The command uses the configured `DATABASE_URL`, records a zero-cost pass, and
  sends no SMS. Reuse the same grant ID for retries. It refuses to replace a
  usable pass; a paywalled adventure is scheduled using its usual delivery time.
- Send an episode scene by SMS: `POST /api/admin/messages/send` using the
  `X-Admin-Key` header and a JSON `phone_number`, `episode_id`, and `scene_id`.
  Optional fields are `player_name` and `question_id`.
- Start an adventure: `POST /api/adventures/start`
- Twilio reply webhook: `POST /twilio/reply`
- Twilio-compatible reply alias: `POST /sms`
- Twilio delivery status webhook: `POST /twilio/status`
- Stripe webhook: `POST /stripe/webhook`
- Inbound SMS echo test: `POST /twilio/inbound`

For inbound SMS, configure your Twilio number's "A message comes in" webhook to
`https://<public-host>/twilio/reply` using `POST`. The compatibility route
`/twilio/inbound` processes replies identically. Twilio cannot reach a local
`127.0.0.1` address; use a public deployment or HTTPS tunnel. Replies are matched
to the active adventure by normalized E.164 phone number.

To send an opt-in real SMS integration test, set `TWILIO_TEST_TO_NUMBER` in
your private `.env` using E.164 format, then run:

```powershell
$env:RUN_TWILIO_SMS_INTEGRATION = "1"
.\.venv\Scripts\python.exe -m pytest tests\test_twilio_integration.py -q
$env:RUN_TWILIO_SMS_INTEGRATION = $null
```

This sends a billable SMS. The test is skipped by default.

For an interactive, local-only SMS simulation, run:

```powershell
.\.venv\Scripts\python.exe -m scripts.simulate_sms
```

Enter a phone number, player name, and an episode ID or exact title from the
displayed list. The simulator prints the opening message and the result of each
reply; enter `/quit` to exit. You can start at any listed episode for testing,
but normal pass rules still apply to `NEXT`. At the paywall, enter `PAID` or
`/pay` to simulate buying a 7 Episode Pass; then reply `NEXT` to continue.
These are simulator commands, not real SMS payment commands. The simulator
uses a temporary in-memory database, does not send SMS or process payments,
and discards progress on exit.
Scheduled deliveries and reminders do not run in the simulator.

For final delivery tracking, set `TWILIO_STATUS_CALLBACK_URL` to the public
HTTPS URL of `/twilio/status` and keep `TWILIO_AUTH_TOKEN` configured. The app
verifies Twilio callback signatures and records queued/delivered/failed states.

The `sms_message_logs` database table records inbound webhook requests and
outbound Twilio-accepted sends: direction, phone number, Twilio SID (when
available), status, message length, and timestamps. It does not store message
text. Phone numbers are personal data; restrict database access. Each inbound
request is recorded, including Twilio retries. For error replies returned as
TwiML, `twiml_response` means the response was generated, not that delivery
was confirmed. Simulated test-mode sends and rejected Twilio API sends are not
recorded as outbound messages. History starts when this feature is deployed;
older deliveries are not backfilled. Outbound history is committed with the
associated application transaction: if that transaction fails after Twilio
accepts a send, the database record may be missing. Check Twilio for definitive
provider history.

Run `flask --app wsgi:app db upgrade` before deploying against PostgreSQL.
To inspect history with a database client, run:

```sql
SELECT created_at, direction, phone_number, twilio_sid, status, body_length
FROM sms_message_logs
ORDER BY created_at DESC
LIMIT 100;
```

Automated reminders and scheduled episode releases observe quiet hours from
21:00 to 08:00 in each family's `delivery_timezone`. A due automated message is
not sent during that interval; its database timestamp is moved to 08:00 local
time. Replies sent immediately by a player remain user-initiated and are not
deferred.

Question reminders are disabled by default. Set `REMINDERS_ENABLED=true` in the
environment to create 10-minute reminder deadlines and schedule reminder
delivery. Daily episode releases remain active independently.

Stripe Checkout requires `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, and
`PUBLIC_BASE_URL` in the private `.env`. Purchases are initiated from the web
Adventure Centre at `/checkout`; BUY and NEXT when a pass is required send a
signed purchase-page link by SMS. The link expires after seven days; reply BUY
again to get a new link. Server-owned prices are £2.99 for a 7 Episode
Pass, £8.99 for a 30 Episode Pass, and £20.99 for a Full Season Pass. Configure the
Stripe webhook at `<PUBLIC_BASE_URL>/stripe/webhook` for
`checkout.session.completed` and `checkout.session.async_payment_succeeded`.
The webhook grants each pass idempotently and validates its server-owned
product and amount before updating the episode quota.

Production persistence should use a PostgreSQL `DATABASE_URL`; the included
`psycopg` driver supports Render PostgreSQL and avoids ephemeral SQLite data
loss. Configure `flask --app wsgi:app db upgrade` as the Render pre-deploy/release command so
all Alembic revisions run before the web service starts. Application startup
rejects SQLite when the environment is production.

See [Production Database Persistence Plan](docs/production-database-plan.md)
for the staged, low-risk migration, backup, rollback, and cost-control plan.

Season 1

The Mystery of Traveller 4517

Season 2

The Memory Thief

Season 3

The Twelve Hidden Platforms

Season 4

The Archivist's War

Season 5

The Final Departure