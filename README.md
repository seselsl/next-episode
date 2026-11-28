Next Episode - Bootstrap Agent

You are a senior Python architect.

Build an MVP called Next Episode.

Objective

Create an SMS-based interactive adventure platform.

The first story is:

Plain Text
Platform 13
Episode 1: The Impossible Ticket

Users receive story messages by SMS.

Users reply with answers.

Correct answers unlock the next scene immediately.

Wrong answers apply a 10-minute penalty before the next scene is released.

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
 
PENALTY
 
COMPLETED
 
Story Format

Create:

JSON
{
"episode_id": "platform13_ep1",
"title": "The Impossible Ticket",
"trial_scene_count": 2,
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
`question_id`. Episodes 1–3 use this format; Episodes 4–5 are deferred until
their story content is available.

After the configured trial scenes, the adventure pauses at a paywall. Replying
`BUY` creates a Stripe Checkout session; a verified paid webhook unlocks the
next scene. The checkout success redirect alone does not unlock content.

Scenes progress in the order they appear in the `scenes` array. After a
correct answer, the player receives `on_success` followed by the next scene's
`message` in a single SMS. The final scene's `on_success` is sent before the
adventure is marked complete.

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
 
apply_penalty()
 
resume_adventure()
 
complete_adventure()
SmsService

Methods:

Python
send_sms()
 
send_scene()
 
send_transition()
 
send_failure()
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
NO → Penalty
Penalty Logic

Correct Answer:

Plain Text
Send next scene immediately

Wrong Answer:

Plain Text
Increment mistakes
 
Set next_available_at
= now + 10 minutes
 
Status = PENALTY
 

Send:

Plain Text
❌ Not quite.
 
The train is not ready for you.
 
The next clue arrives in 10 minutes.

While in PENALTY, replying `RESUME` clears the wait and resends the current
scene immediately. The mistake count is retained.

Scheduler

Run every minute.

Check:

Python
Adventure.status == PENALTY
 
and
 
next_available_at <= now

If true:

Python
Status = ACTIVE
 
Send scene again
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
Episode 1

Implement five scenes.

Use placeholder text.

We'll write polished story content later.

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
Penalty System
Plain Text
10-minute delay
 
Resume flow
 
Multiple mistakes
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
Penalty applied
↓
10-minute wait
↓
Scene resent

Generate all code, models, migrations, tests, configuration, and project structure required to run locally.

## Run Locally

```powershell
uv venv .venv --python 3.15
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
copy .env.example .env
.\.venv\Scripts\python.exe app.py
```

The app will run at `http://127.0.0.1:5000`.

- Health: `GET /health`
- Admin: `GET /admin/adventures`
- Start an adventure: `POST /api/adventures/start`
- Twilio reply webhook: `POST /twilio/reply`
- Stripe webhook: `POST /stripe/webhook`
- Inbound SMS echo test: `POST /twilio/inbound`

For inbound SMS testing, configure your Twilio number's "A message comes in"
webhook to `https://<public-host>/twilio/inbound` using `POST`. Twilio cannot
reach a local `127.0.0.1` address; use a public deployment or HTTPS tunnel.
The route logs the incoming message in the Flask console and responds with
TwiML containing an acknowledgment.

To send an opt-in real SMS integration test, set `TWILIO_TEST_TO_NUMBER` in
your private `.env` using E.164 format, then run:

```powershell
$env:RUN_TWILIO_SMS_INTEGRATION = "1"
.\.venv\Scripts\python.exe -m pytest tests\test_twilio_integration.py -q
$env:RUN_TWILIO_SMS_INTEGRATION = $null
```

This sends a billable SMS. The test is skipped by default.

Stripe Checkout requires `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`,
`STRIPE_PRICE_ID`, and `PUBLIC_BASE_URL` in the private `.env`. Configure the
Stripe webhook at `<PUBLIC_BASE_URL>/stripe/webhook` for
`checkout.session.completed` and `checkout.session.async_payment_succeeded`.