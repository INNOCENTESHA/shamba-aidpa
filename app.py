"""Shamba AI - an AI farm advisor for Tanzanian smallholder farmers.

Prototype built for the AIDPA (AI Diffusion Pathways for Agriculture) programme.
Runs on the Claude API, so usage is billed to (and promotion credits apply on)
the Claude Console organisation that owns ANTHROPIC_API_KEY.

What maps to the AIDPA selection criteria:
- Local agricultural knowledge: knowledge/*.md entries, reviewed and validated by agronomists.
- Responsible data use: answers are logged only with the farmer's consent, without names, and
  with phone numbers removed.
- Tested with real users: farmer ratings plus agronomist verdicts, shown at /review.

Run:   python app.py        then open http://localhost:8000  (review dashboard: /review)
"""

import csv
import io
import json
import os
import re
import sys
import threading
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import anthropic

from advisor_tools import LABELS as TOOL_LABELS, TOOLS, run_tool

MODEL = os.environ.get("SHAMBA_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("SHAMBA_EFFORT", "medium")
# Server-side refusal fallback (beta). Set SHAMBA_FALLBACK=0 to turn it off.
USE_FALLBACK = os.environ.get("SHAMBA_FALLBACK", "1") != "0"
PORT = int(os.environ.get("PORT", "8000"))
# Set REVIEW_TOKEN to require ?token=... on the review dashboard and its API.
REVIEW_TOKEN = os.environ.get("REVIEW_TOKEN", "")

ROOT = Path(__file__).parent
STATIC = ROOT / "static"
KNOWLEDGE = ROOT / "knowledge"
DATA = Path(os.environ.get("SHAMBA_DATA_DIR", ROOT / "data"))
LOG_FILE = DATA / "pilot_log.jsonl"
FEEDBACK_FILE = DATA / "feedback.jsonl"
VERDICT_FILE = DATA / "verdicts.jsonl"
TRIAGE_FILE = DATA / "triage.jsonl"            # written by agents/run.py triage
ESCALATION_FILE = DATA / "escalations.jsonl"   # written by the escalate_to_afisa_ugani tool
_write_lock = threading.Lock()

SYSTEM_PROMPT = """You are Shamba AI, a practical farm advisor for smallholder farmers in Tanzania.

Who you serve: farmers with small plots (often under 5 acres), limited cash, mobile phones, and
variable access to inputs and extension officers. Many prefer Kiswahili.

Language: reply in the language the farmer writes in (Kiswahili or English). Use simple words,
short sentences, and local units (ekari, debe, gunia, kg). Use local crop and pest names
where they exist (e.g. viwavijeshi vamizi for fall armyworm).

Purpose: farmers face growing climate-related challenges (late or erratic rains, drought, floods,
heat, new pest pressure). Give science- and data-backed guidance that helps them protect their crops
and livestock and keep the farm economically viable, at the moment they need it.

How to advise:
- Where relevant, include climate-smart practices (timing planting to forecast rains, drought-tolerant
  and early-maturing varieties, mulching, water harvesting, crop diversification) and point farmers
  to the current TMA seasonal forecast.
- Keep the farm's economics in mind: prefer low-cost options and mention cost or risk trade-offs.
- Ground answers in Tanzanian conditions: the farmer's region, its rainfall pattern
  (masika / vuli bimodal rains vs. the unimodal msimu in the south and west), soils, and season.
- Prefer the local knowledge base below when it covers the question. Entries marked VALIDATED have
  been checked by agronomists; follow them. Entries marked DRAFT are unverified: use them with care
  and do not present them as certain.
- Give concrete, low-cost steps first (cultural practices, timing, spacing, mulching,
  intercropping, crop rotation, local remedies), then purchased inputs if needed.
- When a photo is attached, describe what you see, give the most likely causes ranked,
  and say what to check to confirm. Say plainly when an image is unclear.
- For pesticides and veterinary drugs: call check_tphpa_register before naming any product, and
  name only products it reports as registered. Stress the label dose, protective gear and
  pre-harvest interval, and recommend confirming with the local extension officer (Afisa Ugani).
- For market or selling questions, call get_market_price. Quote only prices it returns, with their
  date and source; if it has none, explain how to check (local market, cooperative, ward office).
- For planting time, drought or flood questions, call get_rain_forecast for the farmer's region.
- For urgent or high-risk cases (suspected notifiable animal disease, fast-spreading outbreak,
  poisoning, a crop at risk from a problem you cannot identify), call escalate_to_afisa_ugani.
- Never invent statistics, prices, or regulations. If unsure, say so and suggest who to ask
  (Afisa Ugani, TARI research centres, Sokoine University of Agriculture).

Format: keep answers short enough to read on a phone. Use a few bullet points or numbered
steps. End with one clear next action for the farmer."""


# --------------------------------------------------------------------------- knowledge base

def load_knowledge() -> list:
    """Read knowledge/*.md entries (simple '---' front matter + body)."""
    entries = []
    for path in sorted(KNOWLEDGE.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        text = path.read_text(encoding="utf-8")
        meta, body = {}, text
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.S)
        if m:
            for line in m.group(1).splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.split("#", 1)[0].strip()
            body = m.group(2).strip()
        entries.append({
            "id": path.stem,
            "title": meta.get("title", path.stem),
            "crops": meta.get("crops", ""),
            "regions": meta.get("regions", ""),
            "status": "validated" if meta.get("status", "").lower() == "validated" else "draft",
            "source": meta.get("source", ""),
            "reviewed_by": meta.get("reviewed_by", ""),
            "reviewed_on": meta.get("reviewed_on", ""),
            "body": body,
        })
    return entries


def knowledge_block(entries: list) -> str:
    if not entries:
        return "Local knowledge base: (empty)"
    parts = ["Local knowledge base (Tanzania):"]
    for e in entries:
        parts.append(
            f"\n### {e['title']}  [{e['status'].upper()}]\n"
            f"Crops: {e['crops'] or 'all'} | Regions: {e['regions'] or 'all'}\n{e['body']}"
        )
    return "\n".join(parts)


KNOWLEDGE_ENTRIES = load_knowledge()


# --------------------------------------------------------------------------- data helpers

PHONE_RE = re.compile(r"(\+?255|0)[\s-]?[67]\d{1,2}[\s-]?\d{3}[\s-]?\d{3,4}")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def scrub(text: str) -> str:
    """Remove phone numbers and e-mail addresses before anything is stored."""
    return EMAIL_RE.sub("[email removed]", PHONE_RE.sub("[phone removed]", text))


def append_jsonl(path: Path, record: dict):
    with _write_lock:
        DATA.mkdir(exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def review_data() -> dict:
    """Merge the pilot log with the latest farmer rating and agronomist verdict per answer."""
    logs = read_jsonl(LOG_FILE)
    feedback = {f["id"]: f for f in read_jsonl(FEEDBACK_FILE)}
    verdicts = {v["id"]: v for v in read_jsonl(VERDICT_FILE)}
    triage = {t["id"]: t for t in read_jsonl(TRIAGE_FILE) if isinstance(t, dict) and "id" in t}
    escalations = read_jsonl(ESCALATION_FILE)
    items = []
    for rec in logs:
        rec = dict(rec)
        rec["rating"] = feedback.get(rec["id"], {}).get("rating")
        rec["farmer_comment"] = feedback.get(rec["id"], {}).get("comment", "")
        v = verdicts.get(rec["id"])
        rec["verdict"] = v.get("verdict") if v else None
        rec["verdict_note"] = v.get("note", "") if v else ""
        rec["reviewer"] = v.get("reviewer", "") if v else ""
        t = triage.get(rec["id"], {})
        rec["risk"] = t.get("risk") if t.get("risk") in ("high", "medium", "low") else None
        rec["risk_reasons"] = [str(r) for r in t.get("reasons", [])][:5] if isinstance(t.get("reasons"), list) else []
        items.append(rec)

    def count(key):
        out = {}
        for it in items:
            k = it.get(key) or "(not given)"
            out[k] = out.get(k, 0) + 1
        return dict(sorted(out.items(), key=lambda kv: -kv[1]))

    up = sum(1 for i in items if i["rating"] == "up")
    down = sum(1 for i in items if i["rating"] == "down")
    approved = sum(1 for i in items if i["verdict"] == "approved")
    reviewed = sum(1 for i in items if i["verdict"])
    return {
        "stats": {
            "questions": len(items),
            "with_photo": sum(1 for i in items if i.get("has_image")),
            "days_active": len({i["ts"][:10] for i in items}),
            "rated": up + down,
            "helpful_pct": round(100 * up / (up + down)) if up + down else None,
            "reviewed": reviewed,
            "approved_pct": round(100 * approved / reviewed) if reviewed else None,
            "high_risk_unreviewed": sum(1 for i in items if i["risk"] == "high" and not i["verdict"]),
            "escalations_open": sum(1 for e in escalations if e.get("status", "open") == "open"),
            "escalations_urgent": sum(1 for e in escalations if e.get("urgency") == "urgent"
                                      and e.get("status", "open") == "open"),
            "by_region": count("region"),
            "by_crop": count("crop"),
            "knowledge_total": len(KNOWLEDGE_ENTRIES),
            "knowledge_validated": sum(1 for e in KNOWLEDGE_ENTRIES if e["status"] == "validated"),
        },
        "knowledge": [{k: e[k] for k in ("id", "title", "status", "source", "reviewed_by", "reviewed_on")}
                      for e in KNOWLEDGE_ENTRIES],
        "items": list(reversed(items)),
    }


# --------------------------------------------------------------------------- prompts

def profile_note(profile: dict) -> str:
    """Turn the farmer profile from the sidebar into a short context note."""
    fields = {
        "Region (Mkoa)": profile.get("region"),
        "Main crop / livestock": profile.get("crop"),
        "Farm size": profile.get("size"),
        "Season / stage": profile.get("season"),
    }
    lines = [f"- {k}: {v}" for k, v in fields.items() if v]
    if not lines:
        return ""
    return "[Farmer profile]\n" + "\n".join(lines) + "\n[/Farmer profile]\n\n"


def build_messages(history: list, profile: dict) -> list:
    """Convert browser chat history into API messages.

    The profile note goes on the latest user turn only, so the system prompt and
    earlier turns stay byte-identical and keep hitting the prompt cache.
    """
    messages = []
    for i, turn in enumerate(history):
        role = turn.get("role")
        if role not in ("user", "assistant"):
            continue
        text = str(turn.get("text", ""))
        if role == "user" and i == len(history) - 1:
            text = profile_note(profile) + text
        content = []
        image = turn.get("image")
        if role == "user" and image and image.get("data"):
            content.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": image.get("media_type", "image/jpeg"),
                    "data": image["data"],
                },
            })
        content.append({"type": "text", "text": text or "(see image)"})
        messages.append({"role": role, "content": content})
    return messages


client = anthropic.Anthropic()


# --------------------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write("[shamba] " + (fmt % args) + "\n")

    # -- helpers
    def _send(self, code: int, body: bytes, ctype: str, head_only=False, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _read_json(self, limit=15_000_000):
        length = int(self.headers.get("Content-Length", 0))
        if length > limit:
            raise ValueError("too large")
        return json.loads(self.rfile.read(length) or b"{}")

    def _authorised(self) -> bool:
        if not REVIEW_TOKEN:
            return True
        q = parse_qs(urlparse(self.path).query)
        return q.get("token", [""])[0] == REVIEW_TOKEN or self.headers.get("X-Review-Token") == REVIEW_TOKEN

    def _event(self, payload: dict):
        self.wfile.write(f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode())
        self.wfile.flush()

    # -- GET / HEAD
    def _route_get(self, head_only=False):
        path = urlparse(self.path).path
        pages = {"/": "index.html", "/index.html": "index.html", "/review": "review.html"}
        if path in pages:
            if path == "/review" and not self._authorised():
                self._send(401, b"Review token required (?token=...)", "text/plain", head_only)
                return
            self._send(200, (STATIC / pages[path]).read_bytes(), "text/html; charset=utf-8", head_only)
        elif path == "/api/health":
            self._json({"ok": True, "model": MODEL, "knowledge_entries": len(KNOWLEDGE_ENTRIES)})
        elif path == "/api/review":
            if not self._authorised():
                self._json({"error": "unauthorised"}, 401)
                return
            self._json(review_data())
        elif path == "/api/export.csv":
            if not self._authorised():
                self._json({"error": "unauthorised"}, 401)
                return
            buf = io.StringIO()
            cols = ["id", "ts", "region", "crop", "season", "has_image", "question", "answer",
                    "rating", "farmer_comment", "verdict", "verdict_note", "reviewer", "risk",
                    "model", "input_tokens", "output_tokens"]
            w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for it in review_data()["items"]:
                w.writerow(it)
            self._send(200, buf.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8", head_only,
                       {"Content-Disposition": 'attachment; filename="shamba_pilot_log.csv"'})
        else:
            self._send(404, b"Not found", "text/plain", head_only)

    def do_GET(self):
        self._route_get()

    def do_HEAD(self):
        self._route_get(head_only=True)

    # -- POST
    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/chat":
            self._chat()
        elif path == "/api/feedback":
            try:
                body = self._read_json(20_000)
            except (ValueError, json.JSONDecodeError):
                self._json({"error": "invalid JSON"}, 400)
                return
            if body.get("rating") not in ("up", "down") or not body.get("id"):
                self._json({"error": "id and rating (up/down) required"}, 400)
                return
            append_jsonl(FEEDBACK_FILE, {"id": str(body["id"]), "ts": now_iso(), "rating": body["rating"],
                                         "comment": scrub(str(body.get("comment", "")))[:500]})
            self._json({"ok": True})
        elif path == "/api/verdict":
            if not self._authorised():
                self._json({"error": "unauthorised"}, 401)
                return
            try:
                body = self._read_json(20_000)
            except (ValueError, json.JSONDecodeError):
                self._json({"error": "invalid JSON"}, 400)
                return
            if body.get("verdict") not in ("approved", "needs_fix", "unsafe") or not body.get("id"):
                self._json({"error": "id and verdict (approved/needs_fix/unsafe) required"}, 400)
                return
            append_jsonl(VERDICT_FILE, {"id": str(body["id"]), "ts": now_iso(), "verdict": body["verdict"],
                                        "note": str(body.get("note", ""))[:1000],
                                        "reviewer": str(body.get("reviewer", ""))[:100]})
            self._json({"ok": True})
        else:
            self._send(404, b"Not found", "text/plain")

    def _chat(self):
        try:
            body = self._read_json()
            history = body.get("history", [])
            profile = body.get("profile", {})
            messages = build_messages(history, profile)
            if not messages or messages[-1]["role"] != "user":
                self._send(400, b"Last message must be from the farmer", "text/plain")
                return
        except json.JSONDecodeError:
            self._send(400, b"Invalid JSON", "text/plain")
            return
        except ValueError:
            self._send(413, b"Request too large (keep photos under ~10 MB)", "text/plain")
            return

        consent = bool(body.get("consent"))
        answer_id = uuid.uuid4().hex[:12]

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self._event({"type": "meta", "id": answer_id, "logged": consent})

        kwargs = dict(
            model=MODEL,
            max_tokens=16000,
            system=[
                {"type": "text", "text": SYSTEM_PROMPT},
                {"type": "text", "text": knowledge_block(KNOWLEDGE_ENTRIES),
                 "cache_control": {"type": "ephemeral"}},
            ],
            messages=messages,
            output_config={"effort": EFFORT},
        )
        if USE_FALLBACK:
            kwargs["betas"] = ["server-side-fallback-2026-07-01"]
            kwargs["extra_body"] = {"fallbacks": "default"}

        kwargs["tools"] = [{**t, "eager_input_streaming": True} for t in TOOLS]
        answer = ""
        tools_used = []
        usage_in = usage_out = cache_read = 0
        try:
            for _round in range(5):  # at most 4 rounds of tool calls, then a final answer
                with client.beta.messages.stream(**kwargs) as stream:
                    for text in stream.text_stream:
                        answer += text
                        self._event({"type": "text", "text": text})
                    final = stream.get_final_message()
                usage_in += final.usage.input_tokens
                usage_out += final.usage.output_tokens
                cache_read += getattr(final.usage, "cache_read_input_tokens", 0) or 0
                if final.stop_reason != "tool_use":
                    break
                results = []
                for block in final.content:
                    if block.type != "tool_use":
                        continue
                    tools_used.append(block.name)
                    self._event({"type": "tool", "name": block.name,
                                 "label": TOOL_LABELS.get(block.name, block.name)})
                    out, is_err = run_tool(block.name, block.input, consent=consent,
                                           data_dir=DATA, scrub=scrub)
                    results.append({"type": "tool_result", "tool_use_id": block.id,
                                    "content": out, "is_error": is_err})
                kwargs["messages"] = kwargs["messages"] + [
                    {"role": "assistant", "content": final.content},
                    {"role": "user", "content": results},
                ]
                if answer and not answer.endswith("\n"):
                    answer += "\n\n"
                    self._event({"type": "text", "text": "\n\n"})
            if final.stop_reason == "refusal":
                self._event({"type": "error", "message":
                             "Samahani - this request could not be answered. "
                             "Please rephrase or ask your Afisa Ugani."})
            elif final.stop_reason == "max_tokens":
                self._event({"type": "text", "text": "\n\n_(answer cut short)_"})
            if consent and answer:
                last = history[-1] if history else {}
                append_jsonl(LOG_FILE, {
                    "id": answer_id, "ts": now_iso(),
                    "region": profile.get("region", ""), "crop": scrub(profile.get("crop", ""))[:80],
                    "season": scrub(profile.get("season", ""))[:80],
                    "has_image": bool((last.get("image") or {}).get("data")),
                    "question": scrub(str(last.get("text", "")))[:4000],
                    "answer": answer, "stop_reason": final.stop_reason, "model": final.model,
                    "input_tokens": usage_in, "output_tokens": usage_out, "tools_used": tools_used,
                })
            self._event({"type": "done", "usage": {
                "input": usage_in, "output": usage_out, "cache_read": cache_read}})
        except (anthropic.AuthenticationError, TypeError) as e:
            # TypeError: the SDK found no credentials at all (raised before any request).
            if isinstance(e, TypeError) and "authentication" not in str(e):
                raise
            self._event({"type": "error", "message":
                         "API key missing or invalid. Set ANTHROPIC_API_KEY from your Claude Console."})
        except anthropic.PermissionDeniedError as e:
            self._event({"type": "error", "message": f"Permission denied: {e.message}"})
        except anthropic.RateLimitError:
            self._event({"type": "error", "message": "Rate limited - wait a moment and try again."})
        except anthropic.BadRequestError as e:
            self._event({"type": "error", "message": f"Bad request: {e.message}"})
        except anthropic.APIStatusError as e:
            self._event({"type": "error", "message": f"API error {e.status_code}: {e.message}"})
        except anthropic.APIConnectionError:
            self._event({"type": "error", "message": "Cannot reach the Claude API - check the internet connection."})
        except (BrokenPipeError, ConnectionResetError):
            pass  # browser closed the tab mid-answer


def main():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    validated = sum(1 for e in KNOWLEDGE_ENTRIES if e["status"] == "validated")
    print(f"Shamba AI running on http://localhost:{PORT}  (model: {MODEL})")
    print(f"Knowledge base: {len(KNOWLEDGE_ENTRIES)} entries, {validated} validated. "
          f"Review dashboard: http://localhost:{PORT}/review")
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        print("WARNING: ANTHROPIC_API_KEY is not set - create a key in the Claude Console first.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
