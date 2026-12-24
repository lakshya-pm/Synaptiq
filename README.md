# SynaptIQ

**Upload a spreadsheet of leads. One AI agent does the outreach.**

Give it an Excel or CSV file and a sentence about what you sell. The agent cleans the file, designs a workflow for it,
decides who fits, writes every email and stops for a single approval. Then it sends, follows up, answers the replies it is
sure about and brings you the rest. On autopilot it skips the approval too.

> [!NOTE]
> This page describes the new version of SynaptIQ, on the [`production-ready`](https://github.com/lakshya-pm/Synaptiq/tree/production-ready) branch. `main`
> still holds the first version, which also runs the [live site](https://synaptiq-frontend.onrender.com) until the new one
> replaces it.

[![A practice run: upload a file, watch leads move through the workflow, change it halfway, answer a reply](https://github.com/lakshya-pm/Synaptiq/raw/production-ready/docs/images/demo.gif)](https://github.com/lakshya-pm/Synaptiq/blob/production-ready/docs/demo.mp4)

*A practice run at double speed, with made-up leads and template emails. [Watch the full video](https://github.com/lakshya-pm/Synaptiq/blob/production-ready/docs/demo.mp4) (58 seconds).*

[![CI](https://github.com/lakshya-pm/Synaptiq/actions/workflows/ci.yml/badge.svg?branch=production-ready)](https://github.com/lakshya-pm/Synaptiq/actions/workflows/ci.yml)

[What it does](#what-it-does) · [The workflow](#the-workflow-is-what-runs) · [Run it](#run-it) ·
[How it is built](#how-it-is-built) · [Tests](#tests) · [Deploy](#deploy) · [Status](#status)

## What it does

1. **Reads your file.** Columns can be in any order and under any heading. Repeats, broken addresses and people who opted
   out are left out, and it says how many. Columns it does not know become notes for writing.
2. **Designs a workflow.** Emails, waits, questions such as "did they open it?" and handovers to a person, for this file
   and this offer.
3. **Studies each person.** It looks for one recent, sourced fact about their company and suggests who to leave out.
4. **Writes every email** on every path a person could take. You can edit any of them, or say "make them shorter".
5. **Asks you once.** Read, change, approve. Or start with a practice run, in which nothing is sent and a day passes in
   seconds.
6. **Sends from your own mailbox,** in your working hours, with varied pauses and a daily limit.
7. **Handles replies.** It works out what people mean, answers when it is sure, and asks you when it is not.

![The agent has prepared a campaign and asks for approval](https://github.com/lakshya-pm/Synaptiq/raw/production-ready/docs/images/approval.png)

## The workflow is what runs

![The workflow of a running campaign, with the number of people at each step](https://github.com/lakshya-pm/Synaptiq/raw/production-ready/docs/images/workflow.png)

The agent draws a directed graph for each file, and that graph is the only description of the campaign: writing, sending,
the canvas and the approval all read it. During a campaign you see how many people are at each step and which way they
went. Pause, change a step, and only the emails that no longer match are written again. Everyone who is halfway carries on
from where they are.

Before a workflow is saved, code checks that it can run: no circles, no step that leads nowhere, at least a day between two
emails, at most five emails for one person, and no "did they open it?" before anyone had time to. If the AI designs one that
fails, small mistakes are repaired and larger ones go back to it once. Without AI there is a sensible default.

| Results and the agent's diary | A reply that needs a person |
| --- | --- |
| ![Results of a campaign with the agent's diary](https://github.com/lakshya-pm/Synaptiq/raw/production-ready/docs/images/results.png) | ![A reply that needs a person](https://github.com/lakshya-pm/Synaptiq/raw/production-ready/docs/images/inbox.png) |

## Run it

The demo needs no account and no keys, and it comes with a sample Excel file. No real email is sent, and the made-up leads
write back.

```bash
git clone -b production-ready https://github.com/lakshya-pm/Synaptiq.git
cd Synaptiq
docker compose up --build     # then open http://localhost:3000
```

<details>
<summary>Without Docker (Node 20.9 or newer, Python 3.11 or newer)</summary>

```bash
# Terminal 1: the API, on port 8000
cd chronoreach-backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn main:app

# Terminal 2: the web app, on port 3000
npm ci
npm run dev
```

</details>

Without an AI key the agent uses a standard workflow and template emails. For AI-designed workflows and AI-written emails, copy
`.env.example` to `.env` and add a Gemini or Groq key. A Tavily key adds research about each company.

## How it is built

```mermaid
flowchart LR
  B[Browser] -->|same origin, httpOnly cookie| N[Next.js 16]
  N -->|/api proxy| A[FastAPI]
  A --> D[(Postgres)]
  W[Worker loop] --> D
  W --> L[Gemini, then Groq, then templates]
  W --> T[Tavily research]
  W --> M[Customer's mailbox: SMTP and IMAP]
```

| Part | Built with |
| --- | --- |
| Web app | Next.js 16, React 19, TypeScript, Tailwind CSS 4, Radix UI. The canvas is SVG and HTML, laid out by dagre. |
| API and agent | Python, FastAPI, SQLAlchemy 2 (async), Alembic, Pydantic |
| Data | Postgres in production, SQLite on your computer |
| AI and research | Gemini first, Groq when it fails, Tavily for company news |
| Email | SMTP and IMAP, from the customer's own mailbox |
| Checks | pytest, Playwright, GitHub Actions, Docker |

Some decisions worth knowing about:

- **The queue is a table.** Each lead in a campaign is a row with its path through the workflow, a `run_at` time and a
  lock. Workers claim rows with a conditional `UPDATE`, so two of them never take the same lead, and a crash or deploy
  loses nothing.
- **An email goes out at most once.** It is saved as `sending` before it leaves. If the process dies in between, the
  customer is told that it may or may not have arrived. It is not sent again.
- **Safety is in code, not in the prompt.** Opt-outs are recognised by rules, without AI. An automatic answer containing a
  price, number or link that the customer never provided is held back for a person. After three automatic answers the agent
  hands over.
- **Autopilot has stricter checks, not fewer.** Poor fits are left out. An email with a price, number or link that the
  customer never provided goes back to the AI once, and is held back if it is still wrong. Templates are never sent
  unread. Working hours, pacing and the daily limit apply as always.
- **AI can be missing.** If one provider fails the next one is used, and without any the agent falls back to honest
  templates and leaves replies to you.
- **Simulation is the same code.** Only the last step differs: the email is not delivered and a scripted lead answers. So
  the demo exercises the real product.
- **Customers are separate.** Every query is limited to one workspace, and a test tries to reach another customer's data
  through every kind of endpoint. Mailbox passwords are encrypted, and mail servers on private networks are refused.

```
app/, components/, lib/        Next.js pages and components
app/api/[...path]/route.ts     Proxy to the API
chronoreach-backend/app/
  agent/                       prepare, send, replies, simulate, and the queue they share
  services/                    workflow (the graph), writer (prompts), llm, mailbox, spreadsheet import, wording checks
  api/                         HTTP endpoints
  worker.py                    The loop that drives the agent
e2e/                           Whole campaigns in a real browser
```

## Tests

```bash
cd chronoreach-backend && ruff check . && pytest      # the agent, against a local mail server
npm run lint && npm run typecheck
npm run build && npm run e2e                          # from an Excel file to answered replies, in Chrome
```

There are over 100 backend tests and six runs through the product in a real browser. CI also runs the backend tests on
Postgres, checks that migrations match the models, scans dependencies and starts the Docker images.

## Deploy

`render.yaml` sets up both services and a database on [Render](https://render.com) with free plans, which is enough for the
demo. Real sending is off there. To turn it on, use a paid plan for `synaptiq-backend`, because free Render services cannot
open mail connections and go to sleep when nobody visits. Then set `OUTBOUND_ENABLED=true`.

All settings are listed in [.env.example](https://github.com/lakshya-pm/Synaptiq/blob/production-ready/.env.example). If password reset emails are not set up, create a link with
`python manage.py reset-link someone@example.com`.

## Status

Whole campaigns are tested in simulation and against a local mail server. It has not yet run a campaign for a real customer,
and there is no billing.

## Author

**Lakshya Paliwal**, [@lakshya-pm](https://github.com/lakshya-pm)
