"""Run one Shamba AI back-office job as a Managed Agents session.

    python agents/run.py analyst                 # weekly report for the last 7 days
    python agents/run.py analyst --since 2027-03-01 --until 2027-03-31
    python agents/run.py triage                  # flag risky unreviewed answers for /review
    python agents/run.py curator path\\to\\TARI_guide.pdf [more files...]

Each run uploads the current pilot data and knowledge base (read-only, no internet in the sandbox),
streams the agent's progress, downloads what it wrote, then deletes the uploaded copies.
The session stays visible in Console -> Agents -> Sessions with its full transcript and cost.
Run setup.py once first.
"""

import argparse
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parent.parent
LOCK = Path(__file__).parent / "agents.lock.json"
DATA = ROOT / "data"
KNOWLEDGE = ROOT / "knowledge"
SOURCES = ROOT / "sources"
REPORTS = ROOT / "reports"
CONSOLE = "https://platform.claude.com/workspaces/default/sessions/"
DOC_TYPES = {".pdf", ".txt", ".md", ".csv", ".docx", ".html"}


def inputs_for(job: str, docs: list) -> list:
    """(local path, mount path) pairs for this job."""
    files = [(p, f"/data/{p.name}") for p in sorted(DATA.glob("*.jsonl")) if p.name != "triage.jsonl"]
    files += [(p, f"/knowledge/{p.name}") for p in sorted(KNOWLEDGE.glob("*.md")) if p.name.lower() != "readme.md"]
    if job == "triage":
        reg = SOURCES / "tphpa_register.csv"
        if reg.exists():
            files.append((reg, "/sources/tphpa_register.csv"))
    if job == "curator":
        for d in docs:
            files.append((d, f"/sources/{d.name}"))
    return files


def kickoff(job: str, args) -> str:
    if job == "analyst":
        return (f"Write the weekly pilot report for the period {args.since} to {args.until} (inclusive, UTC dates "
                "from the ts field). Data is under /mnt/session/uploads/data/ and the knowledge base under "
                "/mnt/session/uploads/knowledge/.")
    if job == "triage":
        return ("Triage every answer in /mnt/session/uploads/data/pilot_log.jsonl that has no verdict in "
                "/mnt/session/uploads/data/verdicts.jsonl. Knowledge base: /mnt/session/uploads/knowledge/. "
                "Register: /mnt/session/uploads/sources/tphpa_register.csv (if present).")
    return ("Draft new knowledge-base entries from the documents in /mnt/session/uploads/sources/. "
            "Existing entries are in /mnt/session/uploads/knowledge/; farmer questions (optional) in "
            "/mnt/session/uploads/data/pilot_log.jsonl.")


def ask_permission(event, unattended: bool) -> str:
    """A tool call paused for approval. Ask the person at the keyboard; deny when unattended."""
    if unattended or not sys.stdin.isatty():
        print(f"\n  [denied paused call: {getattr(event, 'name', '?')}]")
        return "deny"
    detail = json.dumps(getattr(event, "input", {}), ensure_ascii=False)[:400]
    reply = input(f"\n  Agent wants to run {getattr(event, 'name', '?')}: {detail}\n  Allow? [y/N] ")
    return "allow" if reply.strip().lower() in ("y", "yes") else "deny"


def stream_session(client, session_id: str, message: str, unattended: bool):
    seen = set()
    with client.beta.sessions.events.stream(session_id=session_id) as stream:
        client.beta.sessions.events.send(session_id=session_id, events=[
            {"type": "user.message", "content": [{"type": "text", "text": message}]}])
        for event in stream:
            if event.id in seen:
                continue
            seen.add(event.id)
            t = event.type
            if t == "agent.message":
                for block in event.content:
                    if block.type == "text":
                        print(block.text, end="", flush=True)
            elif t in ("agent.tool_use", "agent.mcp_tool_use"):
                print(f"\n  - {event.name}", flush=True)
                if getattr(event, "evaluated_permission", None) == "ask":
                    client.beta.sessions.events.send(session_id=session_id, events=[{
                        "type": "user.tool_confirmation", "tool_use_id": event.id,
                        "result": ask_permission(event, unattended)}])
            elif t == "session.error":
                print(f"\n  [session error: {getattr(event, 'error', event)}]")
            elif t == "session.status_idle":
                reason = getattr(getattr(event, "stop_reason", None), "type", "")
                if reason == "requires_action":
                    continue
                if reason == "budget_reached":
                    print("\n  [stopped: the session budget was reached; re-run with a higher --budget]")
                return
            elif t == "session.status_terminated":
                return


def download_outputs(client, session_id: str) -> list:
    files = []
    for _ in range(5):  # outputs are indexed a few seconds after the session goes idle
        files = list(client.beta.files.list(scope_id=session_id, betas=["managed-agents-2026-04-01"]))
        if files:
            break
        time.sleep(2)
    return files


def place(job: str, name: str, out_dir: Path) -> Path:
    base = Path(name).name
    if job == "triage" and base == "triage.jsonl":
        return DATA / "triage.jsonl"
    if job == "curator" and base.endswith(".md") and base != "curation_notes.md":
        return KNOWLEDGE / "proposed" / base
    return out_dir / base


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job", choices=["analyst", "curator", "triage"])
    ap.add_argument("docs", nargs="*", type=Path, help="curator only: documents to draft entries from")
    ap.add_argument("--since", default=(date.today() - timedelta(days=7)).isoformat())
    ap.add_argument("--until", default=date.today().isoformat())
    ap.add_argument("--budget", type=float, default=2.0, help="hard spend cap for this run, in USD (default 2)")
    ap.add_argument("--unattended", action="store_true", help="deny any tool call that pauses for approval")
    args = ap.parse_args()

    if not LOCK.exists():
        sys.exit("Run  python agents/setup.py  first (it creates the agents in your Console).")
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    agent = lock["agents"].get(args.job)
    if not agent or not lock.get("environment_id"):
        sys.exit(f"No '{args.job}' agent in agents.lock.json. Re-run  python agents/setup.py")

    if args.job == "curator":
        if not args.docs:
            sys.exit("curator needs at least one document, e.g.  python agents/run.py curator guide.pdf")
        bad = [d for d in args.docs if not d.is_file() or d.suffix.lower() not in DOC_TYPES]
        if bad:
            sys.exit(f"Not a readable document ({', '.join(sorted(DOC_TYPES))}): {', '.join(map(str, bad))}")
    if args.job in ("analyst", "triage") and not (DATA / "pilot_log.jsonl").exists():
        sys.exit("No pilot data yet (data/pilot_log.jsonl). Logged answers appear once farmers give consent.")
    if args.budget <= 0:
        sys.exit("--budget must be more than 0")

    client = anthropic.Anthropic()
    uploaded = []
    try:
        resources = []
        for local, mount in inputs_for(args.job, args.docs):
            with local.open("rb") as f:
                up = client.beta.files.upload(file=f)
            uploaded.append(up.id)
            resources.append({"type": "file", "file_id": up.id, "mount_path": mount})
        print(f"Uploaded {len(uploaded)} input file(s).")

        session = client.beta.sessions.create(
            agent={"type": "agent", "id": agent["id"], "version": agent["version"]},
            environment_id=lock["environment_id"],
            title=f"Shamba AI {args.job} - {date.today().isoformat()}",
            resources=resources,
            budget={"type": "limit", "max_list_cost": {"amount": str(round(args.budget * 100)), "currency": "USD"}},
            metadata={"project": "shamba-ai", "job": args.job},
        )
        print(f"Session {session.id}\nWatch it live: {CONSOLE}{session.id}\n")
        stream_session(client, session.id, kickoff(args.job, args), args.unattended)

        out_dir = REPORTS / f"{date.today().isoformat()}-{args.job}"
        saved = []
        for f in download_outputs(client, session.id):
            dest = place(args.job, f.filename, out_dir)
            dest.parent.mkdir(parents=True, exist_ok=True)
            client.beta.files.download(f.id).write_to_file(dest)
            saved.append(dest)
        print("\n\nSaved:" if saved else "\n\nThe agent wrote no output files; check the session in the Console.")
        for p in saved:
            print("  " + str(p.relative_to(ROOT)))

        s = client.beta.sessions.retrieve(session.id)
        cost = getattr(getattr(s, "usage", None), "list_cost", None)
        if cost is not None:
            print(f"List cost: ${int(cost.amount) / 100:.2f}")
    except TypeError as e:
        if "authentication" not in str(e):
            raise
        sys.exit("ANTHROPIC_API_KEY is not set. Create a key in the Claude Console (API Keys) and set it first.")
    except anthropic.APIStatusError as e:
        sys.exit(f"API error {e.status_code}: {e.message}")
    finally:
        for fid in uploaded:  # the inputs contain farmer questions: do not leave copies in the account
            try:
                client.beta.files.delete(fid)
            except anthropic.APIError:
                print(f"Could not delete uploaded file {fid}; remove it in the Console (Files).")


if __name__ == "__main__":
    main()
