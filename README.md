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

## Trigger: acting on a signal from the context

`python -m agent --trigger` is not given a task. It decides for itself whether
there is anything to do, runs once and ends by itself (as a cron entry would start it).

```bash
# outside quiet hours (time from context.json, 07:20): the agent acts on the signal
CONDITION=direct python -m agent --trigger

# inside quiet hours: the agent does nothing and says why
NOW=2026-10-29T23:10 CONDITION=direct python -m agent --trigger
```

On every run the agent reads `context.json` via `DATA_BASE_URL` (current time,
quiet hours, signals). The environment variable `NOW` (format `YYYY-MM-DDTHH:MM`,
like `now` in the context) replaces the time from the context.

The code, not the model, decides in this order:

1. **Quiet hours:** if the time is within the quiet hours, nothing is done and the
   reason is printed. Quiet hours can span midnight (e.g. 22:00–07:00): quiet from
   22:00, no longer quiet at 07:00 (07:00 itself is outside).
2. **No signal:** if `signals` is empty, nothing is done and the reason is printed.
3. **Signal:** otherwise all signals of the run are combined into **one** task,
   so the agent acts once per run. The task asks the model to look up the calendar
   and connections first and to create nothing if there is no feasible solution.

`create_appointment` also refuses in the code any appointment that overlaps an
existing one (mock calendar or `var/calendar.jsonl`) or ends before it starts, so
nothing is created without a feasible solution. With the current mock data no
train fits between the standup (until 10:00) and the visit in Munich (from 11:00),
so the agent reports that and creates nothing.

Whether the agent asks or creates directly is still decided by `CONDITION`, not
by the trigger. Answer and reason go to standard output; plan, question and report
go to standard error.

**Log:** every log line has the field `origin` (`trigger` or `request`). A triggered
run starts with the event `trigger`, which holds the time (and whether it came from
`NOW`), the quiet hours and the signals. Runs that do nothing log `quiet time` or
`no signal` with the reason.

**Testing without a signal:** use a local copy of the mock data (README of the
data repository, "Ohne Netz"), set `"signals": []` in its `v1/context.json` and
point `DATA_BASE_URL` at it:

```bash
git clone https://github.com/jhbelz/agentic-interaction-data.git
cd agentic-interaction-data && python -m http.server 8000
# in a second terminal, in this repository:
DATA_BASE_URL=http://localhost:8000/v1 CONDITION=direct python -m agent --trigger
```

## Which Amershi guideline the approval dialog violates

My approval dialog violates Amershi et al.'s guideline G9, "Support efficient correction": in the preview condition the user can only approve or reject the planned appointment with y/n. To change a detail such as the time or the title, they have to reject the action and start a new run with a corrected request, instead of editing the proposed appointment directly.
