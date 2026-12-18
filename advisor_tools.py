"""Tools the farmer advisor can call during an answer (Claude API tool use).

Each tool reads a CSV in sources/ that people fill from official data (TPHPA, TMA, price
bulletins). The files ship empty: when nothing matches, the tool says so plainly, so the
advisor points the farmer to the right office instead of inventing a product, price or forecast.
"""

import csv
import json
import threading
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

SOURCES = Path(__file__).parent / "sources"

TOOLS = [
    {
        "name": "check_tphpa_register",
        "description": (
            "Check whether a pesticide, herbicide or fungicide product (or active ingredient) is on the "
            "TPHPA register loaded by the Shamba AI team. Call this BEFORE naming any product to a farmer. "
            "Only recommend products this tool reports as registered for that use."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "product": {"type": "string", "description": "Product or active-ingredient name, e.g. 'emamectin benzoate'"},
                "crop": {"type": "string", "description": "Crop it would be used on, if known"},
            },
            "required": ["product"],
        },
    },
    {
        "name": "get_market_price",
        "description": (
            "Look up recent market prices for a crop from bulletins the Shamba AI team has entered. "
            "Use for any question about prices or when to sell. Never state a price that this tool did not return."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "crop": {"type": "string", "description": "Crop, in English or Kiswahili, e.g. 'maize' or 'mahindi'"},
                "market_or_region": {"type": "string", "description": "Market town or region, if known"},
            },
            "required": ["crop"],
        },
    },
    {
        "name": "get_rain_forecast",
        "description": (
            "Get the TMA seasonal rainfall outlook for a Tanzanian region, as entered by the Shamba AI team. "
            "Use for planting-time, drought or flood questions."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"region": {"type": "string", "description": "Region (Mkoa), e.g. 'Dodoma'"}},
            "required": ["region"],
        },
    },
    {
        "name": "escalate_to_afisa_ugani",
        "description": (
            "Record a case for follow-up by an agricultural or livestock extension officer (Afisa Ugani). "
            "Use when the case is urgent (suspected notifiable animal disease, fast-spreading outbreak, "
            "poisoning), when a photo is unclear and the crop is at risk, or when the farmer asks for a visit. "
            "Do not include names or phone numbers."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "summary": {"type": "string", "description": "Short description of the problem, no personal details"},
                "urgency": {"type": "string", "enum": ["routine", "urgent"]},
                "region": {"type": "string"},
            },
            "required": ["summary", "urgency"],
        },
    },
]

# Kiswahili -> English crop names so 'mahindi' matches a 'maize' row.
CROP_ALIASES = {
    "mahindi": "maize", "maharage": "beans", "mpunga": "rice", "mchele": "rice", "korosho": "cashew",
    "kahawa": "coffee", "chai": "tea", "pamba": "cotton", "muhogo": "cassava", "mtama": "sorghum",
    "uwele": "millet", "alizeti": "sunflower", "karanga": "groundnuts", "nyanya": "tomato",
    "vitunguu": "onion", "ndizi": "banana", "viazi": "potato", "ufuta": "sesame", "mbaazi": "pigeon pea",
}


def _norm(s) -> str:
    return " ".join(str(s or "").lower().split())


def _crop(s) -> str:
    s = _norm(s)
    return CROP_ALIASES.get(s, s)


def _rows(name: str) -> list:
    path = SOURCES / name
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]


def _not_loaded(what: str, where: str) -> str:
    return json.dumps({
        "found": False,
        "note": f"No {what} has been loaded into Shamba AI yet. Do not guess. Tell the farmer to check {where}.",
    })


def check_tphpa_register(product: str, crop: str = "") -> str:
    rows = _rows("tphpa_register.csv")
    if not rows:
        return _not_loaded("TPHPA register", "with the Afisa Ugani or a licensed agro-dealer that the product is TPHPA-registered")
    p = _norm(product)
    hits = [r for r in rows if p and (p in _norm(r.get("product")) or p in _norm(r.get("active_ingredient")))]
    if not hits:
        return json.dumps({"found": False, "note": f"'{product}' is not on the loaded register. Do not recommend it; "
                                                   "refer the farmer to the Afisa Ugani."})
    today = date.today().isoformat()
    out = []
    for r in hits[:5]:
        crops = _norm(r.get("crops"))
        out.append({**r,
                    "expired": bool(r.get("valid_until")) and r["valid_until"] < today,
                    "crop_listed": (not crop) or (not crops) or _crop(crop) in crops or _norm(crop) in crops})
    return json.dumps({"found": True, "matches": out,
                       "note": "Mention the label dose, protective gear and pre-harvest interval."}, ensure_ascii=False)


def get_market_price(crop: str, market_or_region: str = "") -> str:
    rows = _rows("market_prices.csv")
    if not rows:
        return _not_loaded("market price data", "prices at the local market, their cooperative (AMCOS) or the ward extension office")
    c, m = _crop(crop), _norm(market_or_region)
    hits = [r for r in rows if _crop(r.get("crop")) == c]
    if m:
        local = [r for r in hits if m in _norm(r.get("market")) or m in _norm(r.get("region"))]
        hits = local or hits
    if not hits:
        return _not_loaded(f"price data for {crop}", "the local market or cooperative")
    hits.sort(key=lambda r: r.get("date", ""), reverse=True)
    today = date.today()
    out = []
    for r in hits[:5]:
        try:
            age = (today - date.fromisoformat(r["date"])).days
        except (KeyError, ValueError):
            age = None
        out.append({**r, "days_old": age, "possibly_out_of_date": age is None or age > 30})
    return json.dumps({"found": True, "prices": out,
                       "note": "Quote the date and source. Prices change; advise checking locally before selling."},
                      ensure_ascii=False)


def get_rain_forecast(region: str) -> str:
    rows = _rows("seasonal_forecast.csv")
    if not rows:
        return _not_loaded("TMA seasonal forecast", "the latest TMA seasonal outlook (radio, TMA website) or the Afisa Ugani")
    r_ = _norm(region)
    hits = [r for r in rows if _norm(r.get("region")) == r_]
    if not hits:
        return _not_loaded(f"TMA forecast for {region}", "the latest TMA seasonal outlook")
    hits.sort(key=lambda r: r.get("issued", ""), reverse=True)
    return json.dumps({"found": True, "forecasts": hits[:3]}, ensure_ascii=False)


_esc_lock = threading.Lock()


def escalate_to_afisa_ugani(summary: str, urgency: str, region: str = "", *, consent: bool,
                            data_dir: Path, scrub=lambda s: s) -> str:
    if not consent:
        return json.dumps({"recorded": False, "note": "The farmer has not agreed to data saving, so nothing was "
                                                      "recorded. Advise them to contact or visit their Afisa Ugani directly."})
    case_id = "esc-" + uuid.uuid4().hex[:8]
    rec = {"id": case_id, "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "urgency": "urgent" if urgency == "urgent" else "routine",
           "region": scrub(str(region))[:60], "summary": scrub(str(summary))[:1000], "status": "open"}
    with _esc_lock:
        data_dir.mkdir(exist_ok=True)
        with (data_dir / "escalations.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return json.dumps({"recorded": True, "case_id": case_id,
                       "note": "Tell the farmer the case was recorded for the extension team, and that for "
                               "anything urgent they should also contact their Afisa Ugani directly."})


LABELS = {
    "check_tphpa_register": "Checking the TPHPA register",
    "get_market_price": "Looking up market prices",
    "get_rain_forecast": "Checking the TMA rain outlook",
    "escalate_to_afisa_ugani": "Recording a case for the Afisa Ugani",
}


def run_tool(name: str, args, *, consent: bool, data_dir: Path, scrub) -> tuple:
    """Validate the model's input and run one tool. Returns (result_text, is_error)."""
    if not isinstance(args, dict):
        return "Invalid input: expected a JSON object.", True
    spec = next((t for t in TOOLS if t["name"] == name), None)
    if spec is None:
        return f"Unknown tool: {name}", True
    props = spec["input_schema"]["properties"]
    for req in spec["input_schema"].get("required", []):
        if not isinstance(args.get(req), str) or not args[req].strip():
            return f"Invalid input: '{req}' (string) is required.", True
    clean = {k: str(v)[:500] for k, v in args.items() if k in props and isinstance(v, (str, int, float))}
    try:
        if name == "check_tphpa_register":
            return check_tphpa_register(**clean), False
        if name == "get_market_price":
            return get_market_price(**clean), False
        if name == "get_rain_forecast":
            return get_rain_forecast(**clean), False
        if name == "escalate_to_afisa_ugani":
            return escalate_to_afisa_ugani(**clean, consent=consent, data_dir=data_dir, scrub=scrub), False
    except (OSError, csv.Error) as e:
        return f"Tool failed to read its data: {e}", True
    return f"Unknown tool: {name}", True
