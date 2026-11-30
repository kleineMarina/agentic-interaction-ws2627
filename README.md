# agentic-interaction-ws2627

Exercise for the course Agentic Human-AI Interaction (Ulm University, WS 2026/27).

## What it does

A command-line agent that answers questions about a mock calendar, the weather
and train connections, and can create appointments. The language model decides
which tools to call (model → tools → model). Creating an appointment is an
irreversible action: depending on `CONDITION`, the agent asks first or reports
afterwards. Every run writes a JSONL log to `logs/`.

## Setup

Requires Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Create a `.env` file in the repository root:

```
OPENAI_BASE_URL=https://api.groq.com/openai/v1
MODEL=openai/gpt-oss-20b
OPENAI_API_KEY=your-key
DATA_BASE_URL=https://jhbelz.github.io/agentic-interaction-data/v1
```

Environment variables override values in `.env`.

## Run

From the repository root. `CONDITION` is required for every run (see below):

```bash
CONDITION=direct python -m agent "Was steht am 29.10.2026 im Kalender?"
CONDITION=direct python -m agent "How do I get to Munich on 29 Oct 2026, and do I need an umbrella?"
```

The answer is printed to standard output. The log for the run is in `logs/`.

## Conditions: plan preview and direct execution

`CONDITION` must be set for every run; without it, or with another value, the agent stops with an error.

```bash
CONDITION=preview python -m agent "Block one hour of buffer for me on 29 Oct 2026 at 17:00."
CONDITION=direct  python -m agent "Block one hour of buffer for me on 29 Oct 2026 at 17:00."
```

- `preview`: before every irreversible action (creating an appointment) the agent shows the plan and asks.
  `y` (or `yes`, `j`, `ja`) approves; `n`, an empty answer or no input means not approved.
  After a denial the action is not carried out and the run ends normally.
- `direct`: the agent carries out the action and reports afterwards.
- `AUTO_APPROVE=1` approves without asking, e.g. for automated tests:
  `CONDITION=preview AUTO_APPROVE=1 python -m agent "…"`

Lookups (calendar, weather, trains) are never asked about; only irreversible
actions are (defined in `IRREVERSIBLE_TOOLS` in `agent/tools.py`). The condition
is used only in the code, never in the system prompt, so the model does not know
which condition it runs in.

Plan, question and report go to standard error, the answer to standard output.
Created appointments are written to `var/calendar.jsonl`.

## Which Amershi guideline the approval dialog violates

My approval dialog violates Amershi et al.'s guideline G9, "Support efficient correction": in the preview condition the user can only approve or reject the planned appointment with y/n. To change a detail such as the time or the title, they have to reject the action and start a new run with a corrected request, instead of editing the proposed appointment directly.
