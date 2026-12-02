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

#### Season Pass - £2.99 per season

- Best for building a daily 10-minute routine
- One episode each day at your chosen time
- Full season included
- Reading and puzzle challenges

- Reply `NEXT` after an episode to continue immediately
- Otherwise, receive the next episode on the daily schedule

Families can choose Parent's Phone or Child's Phone and a daily delivery time
of 5:00 PM, 6:00 PM, 7:13 PM, or 8:00 PM. The browser detects the family's
timezone automatically, and the Season Pass uses that local time each day.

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
each evening across a week-long adventure. Season Pass holders receive one
episode per day and can reply `NEXT` to continue immediately.

## How do the packages differ?

The Season Pass costs £2.99 and includes the full season. It delivers one
episode daily, while `NEXT` lets families continue immediately.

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

Players have two opportunities per question. The first wrong answer returns a
hint and the same question immediately. A second wrong answer reveals the
correct answer and continues the story. Story-choice scenes accept every valid
choice and all paths converge.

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
"episode_id": "platform13_ep1",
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
options and hint. Platform 13 Season 1 contains Episodes 1-5, with six scenes
per episode: story choice, pattern puzzle, advanced maths, logic, vocabulary,
and story reveal.

Episode 1 is free. Completing it pauses the adventure at a package paywall.
`BUY` or `NEXT` directs unpaid families to the website Adventure Centre. A
verified £2.99 payment creates the season entitlement. After payment, `NEXT`
starts the next episode immediately; without a reply, daily delivery continues.

Scenes progress in the order they appear in the `scenes` array. Puzzle scenes
declare a `question_type` and `difficulty`; the engine randomizes a question
without repeating one the player has already used. Story choices use a fixed
`question_id`. A reveal scene has no question and completes the episode.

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
NO → Hint + Retry
Hint Flow

Correct Answer:

Plain Text
Send next scene immediately

Wrong Answer:

Plain Text
First wrong answer: send hint + same question, then retry immediately.

Second wrong answer: send the correct answer + story continuation, then move
to the next scene.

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

Episodes 1-5 each contain six scenes and use the shared question bank.

The five episodes are stored as `platform13_ep1.json` through
`platform13_ep5.json`.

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
Hint on first wrong answer
 
Immediate retry
 
Continuation after second wrong answer
 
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
Hint sent
↓
Immediate retry
↓
Second miss reveals answer and continues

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
- Story SMS character and segment counts: `GET /api/episodes/message-lengths`. The response
  lists each scene's standalone, transition, retry, reminder, and completion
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

For final delivery tracking, set `TWILIO_STATUS_CALLBACK_URL` to the public
HTTPS URL of `/twilio/status` and keep `TWILIO_AUTH_TOKEN` configured. The app
verifies Twilio callback signatures and records queued/delivered/failed states.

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
Adventure Centre at `/checkout`; SMS replies direct families to the website
without sending payment links. Server-owned prices are £2.99 per standard
season and £4.99 for a Christmas season. Configure the
Stripe webhook at `<PUBLIC_BASE_URL>/stripe/webhook` for
`checkout.session.completed` and `checkout.session.async_payment_succeeded`.
The Adventure Centre groups available seasons by story and excludes seasons
already owned by the customer. Multi-season collection checkout uses one Stripe
session with one line item per remaining season; the webhook grants each season
as a separate idempotent entitlement.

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