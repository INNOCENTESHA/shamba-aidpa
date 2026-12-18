# Shamba AI 🌱 — an AI farm advisor for Tanzanian smallholders

A working prototype built for the **AI Diffusion Pathways for Agriculture (AIDPA)** programme.
AIDPA is run by the AI Hub for Sustainable Development, co-led by Italy's Ministry of Enterprises
and Made in Italy (MIMIT) and UNDP, with DeepLeaf as delivery and platform partner. Tanzania is one
of 7 pilot countries, and **one venture is selected per country**.

**Key dates:** information session 4 Dec 2026 (10:30 CET / 12:30 EAT) · applications close
**15 Dec 2026, 23:59 CET** · programme Feb–Jul 2027 · Demo Day 3 Aug 2027.

Farmers ask questions in **Kiswahili or English**. They can attach a **photo** of a leaf, pest or
animal, and they get short, phone-friendly advice that fits their **region, crop and season**.

## What it does

| Feature | How |
|---|---|
| Bilingual advice (Kiswahili / English) | Replies in the language the farmer writes in |
| Photo diagnosis (pests, diseases, deficiencies) | Claude vision; returns ranked likely causes and how to confirm each |
| Local context | Sidebar profile (Mkoa, crop, farm size, season) is sent with every question |
| Safe input advice | Names only TPHPA-registered products and points the farmer to the Afisa Ugani |
| Low cost per question | Prompt caching on the system prompt and knowledge base; token counts kept in the pilot log |
| **Local knowledge base** | `knowledge/*.md` entries (draft → agronomist-validated) loaded into every answer |
| **Consent and anonymous logging** | Answers are stored only if the farmer agrees; no names; phone numbers and e-mails removed; photos never stored |
| **Farmer ratings** | 👍 / 👎 under each logged answer |
| **Agronomist review dashboard** | `/review`: pilot stats, verdicts (safe and correct / needs fix / unsafe), CSV export |
| **Advisor tools** | During an answer the advisor can check the TPHPA register, look up market prices and the TMA rain outlook, and record a case for the Afisa Ugani. The data comes from `sources/*.csv`, which your team fills from official sources; with no data, the advisor says so instead of guessing |
| **Afisa Ugani cases** | Urgent cases (sick animals, outbreaks, poisoning) are recorded in `data/escalations.jsonl` (only with consent, phone numbers removed) and counted on `/review` |
| **Back-office agents** | Three Claude Managed Agents in your Console: a weekly **pilot analyst**, a **knowledge curator** and an **answer triage** agent (see below) |

### How this maps to AIDPA's selection criteria

| AIDPA criterion | Built feature |
|---|---|
| Access to local agricultural knowledge | Knowledge base with a validation workflow (`knowledge/README.md`) |
| Responsible data use | Consent prompt, anonymised logs, phone/e-mail scrubbing, no photo storage, optional `REVIEW_TOKEN` |
| Product readiness / tested with real users | Farmer ratings and agronomist-approval rate on `/review` (target ≥ 90%) |
| Commercial sustainability | CSV export for impact and cost reporting to partners |

## Run it (Windows)

1. Create an API key in the **Claude Console** (console.anthropic.com → API Keys). Usage is billed
   to that key's organisation, so your **promotion credits are used up first**, before any paid balance.
2. Install and start:

```powershell
cd shamba-ai
pip install -r requirements.txt
$env:ANTHROPIC_API_KEY = "sk-ant-..."   # your key; never commit it
python app.py
```

3. Open <http://localhost:8000>.

### Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `SHAMBA_MODEL` | `claude-opus-5-5` | Model to use. Set `claude-haiku-5-5` for a much cheaper pilot ($0.10 / $0.50 per 1M tokens) |
| `SHAMBA_EFFORT` | `medium` | `low` makes answers faster and cheaper; `high` thinks more carefully |
| `SHAMBA_FALLBACK` | `1` | Server-side refusal fallback (beta). Set to `0` to turn it off |
| `PORT` | `8000` | Local port |
| `REVIEW_TOKEN` | *(unset)* | If set, `/review` and its API need `?token=...`. **Set this before anyone else can reach the server.** |
| `SHAMBA_DATA_DIR` | `data/` | Where the pilot log, ratings and verdicts are stored (JSON Lines) |

### Rough cost per question

A typical text question is about 1.5K input tokens and 500 output tokens: about **$0.016 on Opus 5.5**
or **under $0.001 on Haiku 5.5**. Photos add about 1–1.5K input tokens each. Check real usage in
Console → Usage.

## Back-office agents (Claude Managed Agents)

These three agents run on Anthropic's infrastructure and appear in **Claude Console → Agents**. Each run
is a session you can open there, with the full transcript and its cost.

| Agent | What it does | Output |
|---|---|---|
| **Pilot analyst** | Weekly report: usage by region and crop, farmer helpful %, agronomist approval vs the ≥ 90% target, safety flags, open Afisa Ugani cases, knowledge gaps, token cost, next actions | `reports/<date>-analyst/weekly_report.md` + `weekly_stats.json` |
| **Knowledge curator** | Reads TARI / Ministry / SUA documents you give it and drafts knowledge entries in the `knowledge/` format, each fact with its page reference; lists gaps and conflicts | `knowledge/proposed/*.md` (always `status: draft`) + `curation_notes.md` |
| **Answer triage** | Marks every unreviewed answer as high, medium or low risk (products, doses, sick animals, contradictions with the knowledge base) | `data/triage.jsonl` → **High risk** filter and badges on `/review` |

```powershell
pip install -r requirements.txt
$env:ANTHROPIC_API_KEY = "sk-ant-..."
python agents/setup.py                      # once: creates the 3 agents + a sandbox environment in your Console
python agents/run.py triage                 # before each review session
python agents/run.py analyst                # weekly (last 7 days; or --since 2027-03-01 --until 2027-03-31)
python agents/run.py curator "D:\docs\TARI_maize_guide.pdf"
```

- **Safety:** the sandbox has no internet. It only sees copies of `data/*.jsonl`, `knowledge/*.md` (and, for the
  curator, the documents you pass, or for triage, `sources/tphpa_register.csv`). The uploaded copies are deleted
  after each run.
- **Cost:** each run has a hard spend cap: `--budget 2` (USD) by default. Billed to your Console organisation, so
  promotion credits are used first.
- **Review stays human:** proposed entries go to `knowledge/proposed/`. Only after an agronomist checks one, fills in
  `reviewed_by` and moves it into `knowledge/` does the advisor use it. Triage only orders the review queue.
- **Changing an agent:** edit its prompt in `agents/definitions.py` and re-run `setup.py`; that creates a new
  version of the same agent (IDs are kept in `agents/agents.lock.json`).
- **Weekly schedule (Windows):** the analyst needs your local `data/`, so schedule it on the PC that runs the pilot:

```powershell
schtasks /Create /TN "Shamba AI weekly report" /SC WEEKLY /D MON /ST 07:00 /TR "cmd /c cd /d \"D:\AI CONSULTANCY\shamba-ai\" && python agents\run.py analyst --unattended"
```

  (`ANTHROPIC_API_KEY` must be set as a user environment variable for scheduled runs.)
- **Privacy note:** session transcripts in the Console contain the anonymised questions the agent read. Use a
  Console workspace only your team can access.

## Files

- `app.py`: Python server (standard library plus the `anthropic` SDK). Streams answers to the browser.
- `static/index.html`: mobile-friendly chat UI (no build step), with consent prompt and ratings.
- `static/review.html`: agronomist review dashboard at `/review`.
- `advisor_tools.py`: the advisor's tools (TPHPA register, market prices, rain outlook, Afisa Ugani case).
- `sources/`: CSV files those tools read; **empty on purpose** until your team fills them from official data (see `sources/README.md`).
- `agents/`: the Managed Agents (`definitions.py`, `setup.py`, `run.py`, and `agents.lock.json` after setup).
- `reports/`: reports and notes downloaded from agent runs.
- `knowledge/`: local knowledge base. The 5 seed entries are **AI-written drafts** and need agronomist validation.
- `data/` (created on first logged answer): `pilot_log.jsonl`, `feedback.jsonl`, `verdicts.jsonl`, `escalations.jsonl`, `triage.jsonl`. Contains farmer questions, so keep it private.
- [`AIDPA_pilot_plan.md`](AIDPA_pilot_plan.md): programme facts, how Shamba AI meets each selection criterion, the DeepLeaf integration plan, a Feb–Jul 2027 pilot and a pre-submission checklist.

## AIDPA and the DeepLeaf platform

Selected ventures get DeepLeaf's AI platform, SDKs and APIs free until 31 July 2027. The pilot plan
adds DeepLeaf's agriculture intelligence alongside the current Claude language layer. Confirm what
the platform provides at the 4 December information session before writing that integration.

## Limits of this prototype

- No user accounts and no stored chat history; the conversation lives in the browser tab.
- Advice is AI-generated and must be checked by agronomists before a real pilot.
- No offline, SMS or USSD channel yet. For feature-phone farmers, that is the main next step (see the pilot plan).
