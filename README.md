# SynaptIQ

**Upload a spreadsheet of leads. One AI agent does the outreach.**

It cleans the file, researches each person, decides who fits, writes every email and stops for a single approval. Then it
sends from your own mailbox, follows up, and answers the replies it is sure about. The rest it brings to you. Switch on
autopilot and it skips the approval too: upload a file, and the next thing you see is replies.

[![A practice run: upload a file, watch leads move through the workflow, change it halfway, answer a reply](docs/images/demo.gif)](docs/demo.mp4)

*A practice run at double speed, with made-up leads and template emails. [Watch the full video](docs/demo.mp4) (58 seconds).*

[![CI](https://github.com/lakshya-pm/Synaptiq/actions/workflows/ci.yml/badge.svg)](https://github.com/lakshya-pm/Synaptiq/actions/workflows/ci.yml)

## Try it

The demo needs no account and no keys. It comes with a sample Excel file. Nothing is sent: a day of waiting passes in five
seconds, and the made-up leads write back.

```bash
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

To get AI-written emails instead of a template, copy `.env.example` to `.env` and add a Gemini or Groq key. A Tavily key
adds research about each company.

## What the agent does

| Step | How it works |
| --- | --- |
| Reads the file | Finds the columns in any order and under any heading, in `.xlsx` or `.csv`. Unknown columns become notes for writing. Repeats, broken addresses and people who opted out are left out, and it says how many. |
| Designs the workflow | A graph of emails, waits, questions such as "did they open it?" or "is this a founder?", and handovers to a person, made for this file and offer. |
| Researches and judges | Looks for one recent, sourced fact about the company. Suggests leaving out people the offer cannot help. |
| Writes | Every email on every path the person could take. Drafts with an unfilled placeholder are thrown away. |
| Asks once | You can change the workflow on the canvas, edit any email, or say "make them shorter" and it rewrites them. |
| Sends | From your mailbox, in your working hours, with varied pauses and a daily limit. |
| Handles replies | Takes them out of the workflow, works out what they mean, and answers or asks you. |

![The agent has prepared a campaign and asks for approval](docs/images/approval.png)

| | |
| --- | --- |
| ![Results of a campaign with the agent's diary](docs/images/results.png) | ![A reply that needs a person](docs/images/inbox.png) |

## The workflow is what runs

![The workflow of a running campaign, with the number of people at each step](docs/images/workflow.png)

The agent draws a directed graph for each file, and that graph is the only description of the campaign: writing, sending,
the canvas and the approval all read it. During a campaign you see how many people are at each step and which way they
went. Pause, change a step, and only the emails that no longer match are written again. Everyone who is halfway carries on
from where they are.

Before a workflow is saved, code checks that it can run: no circles, no step that leads nowhere, at least a day between two
emails, at most five emails for one person, and no "did they open it?" before anyone had time to. If the AI designs one that
fails, small mistakes are repaired and larger ones go back to it once. Without AI there is a sensible default.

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

CI also runs the backend tests on Postgres, checks that migrations match the models, scans dependencies and starts the
Docker images.

## Deploy

`render.yaml` sets up both services and a database on [Render](https://render.com) with free plans, which is enough for the
demo. Real sending is off there. To turn it on, use a paid plan for `synaptiq-backend`, because free Render services cannot
open mail connections and go to sleep when nobody visits. Then set `OUTBOUND_ENABLED=true`.

All settings are listed in [.env.example](.env.example). If password reset emails are not set up, create a link with
`python manage.py reset-link someone@example.com`.
