# Flagsmith Governance AI Agent

A governance-ready Python CLI agent for managing **Flagsmith** feature flags using multi-signal risk scoring, deterministic safety guardrails, human-in-the-loop approval, Flagsmith v2 feature versioning (`Draft -> Patch -> Publish`), optional LLM commentary, and an append-only audit log (`audit_log.jsonl`).

## Features

- **Multi-Signal Risk Score (`0–100`):** Combines **error rate** (up to 60 pts), **latency above 400ms** (up to 25 pts), and **recent error trend** (up to 15 pts).
- **Deterministic Safety Guardrails:** Enforces safe flag transitions (`disable_flag` when risk is high and flag is `ON`; `enable_flag` when risk is low and flag is `OFF`) instead of letting an LLM make blind production changes.
- **Human-in-the-Loop Approval:** Prompts `(y/n)` before mutating live Flagsmith state (unless `--dry-run` is passed).
- **Flagsmith v2 Versioning Workflow:** Creates a draft version, patches the feature state `enabled` value, and publishes the draft.
- **Optional Free LLM Notes:** Uses Groq (`llama-3.1-8b-instant`) or Gemini (`gemini-2.5-flash`) when API keys are configured, with a deterministic metric-breakdown fallback when keys are absent.
- **Audit Logging & CLI Viewer:** Appends every run to `audit_log.jsonl` and displays recent entries with `--logs`.

## Project Structure

- `agent.py` — Main CLI governance agent
- `.env` — Local secrets and IDs (do not commit)
- `.env.example` — Sample environment template
- `requirements.txt` — Python dependencies
- `audit_log.jsonl` — Append-only execution audit log
- `README.md` — Project documentation

## Setup

1. Create and activate a virtual environment:

```bash
python -m venv venv
venv\Scripts\activate
```

2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Create `.env` from `.env.example` and fill in your values:

```env
FLAGSMITH_API_KEY=your_flagsmith_api_key
FLAGSMITH_PROJECT_ID=55994
FLAGSMITH_NUMERIC_ENV_ID=119882
FLAGSMITH_FEATURE_ID=303277

# Optional free LLM providers
GROQ_API_KEY=
GEMINI_API_KEY=
```

## Usage

Preview a high-risk scenario without modifying Flagsmith:

```bash
python agent.py --error-rate 8.5 --latency 950 --dry-run
```

Run live with human approval (`y/n`):

```bash
python agent.py --error-rate 8.5 --latency 950
```

Test recovery with healthy metrics:

```bash
python agent.py --error-rate 1.0 --latency 250
```

View recent audit log entries:

```bash
python agent.py --logs 5
```