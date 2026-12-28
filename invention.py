"""Track 06 Signature Invention: Bond Drift Index & Intergenerational Family Capsule."""

from __future__ import annotations

import os
import re
from datetime import datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sarvamai import SarvamAI

import database as db

router = APIRouter(prefix="/api/invention", tags=["invention"])


class ChronicleRequest(BaseModel):
    contact_name: str = ""
    tone: str = "warm_nostalgic"


@router.get("/bond-capsule")
def bond_capsule() -> dict[str, Any]:
    """Compute Relational Bond Drift Score per contact from SQLite call gaps vs ideal cadence."""
    today = datetime.now().date()
    with db.get_conn() as conn:
        contacts = conn.execute("SELECT id, name, relation, language_name, cadence_days, last_called_date, favourite_topic FROM contacts").fetchall()
        calls = conn.execute("SELECT contact_id, COUNT(*) AS cnt, COALESCE(SUM(duration_min),0) AS mins FROM call_logs GROUP BY contact_id").fetchall()
        mems = conn.execute("SELECT title, recap, transcript FROM memories ORDER BY created_at DESC LIMIT 4").fetchall()

    call_map = {r["contact_id"]: (int(r["cnt"]), int(r["mins"])) for r in calls}
    items = []
    for c in contacts:
        cadence = max(1, int(c["cadence_days"] or 7))
        try:
            last_d = datetime.strptime(str(c["last_called_date"]), "%Y-%m-%d").date()
            gap = max(0, (today - last_d).days)
        except Exception:
            gap = cadence
        drift_ratio = gap / cadence
        warmth_pct = max(8, min(100, round(100 - max(0.0, drift_ratio - 0.35) * 65)))
        cnt, mins = call_map.get(c["id"], (0, 0))
        items.append({
            "id": c["id"],
            "name": c["name"],
            "relation": c["relation"],
            "language": c["language_name"],
            "gap_days": gap,
            "cadence_days": cadence,
            "warmth_pct": warmth_pct,
            "status": "drifting" if warmth_pct < 55 else "due_soon" if warmth_pct < 80 else "connected",
            "total_calls": cnt,
            "total_min": mins,
            "topic": c["favourite_topic"] or "",
        })
    items.sort(key=lambda x: x["warmth_pct"])
    return {
        "invention": "Bond Drift Index & Family Capsule",
        "avg_warmth_pct": round(sum(i["warmth_pct"] for i in items) / max(1, len(items))),
        "contacts": items,
        "recent_memories": [dict(m) for m in mems],
    }


@router.post("/family-chronicle")
def family_chronicle(payload: ChronicleRequest) -> dict[str, Any]:
    data = bond_capsule()
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        return {**data, "chronicle": "Configure SARVAM_API_KEY to weave your living family chronicle."}
    mem_txt = "\n".join(f"- {m['title']}: {m.get('recap') or m.get('transcript','')}" for m in data["recent_memories"])
    who = payload.contact_name or (data["contacts"][0]["name"] if data["contacts"] else "the family")
    try:
        client = SarvamAI(api_subscription_key=key)
        resp = client.chat.completions(
            model="sarvam-105b-conversations",
            messages=[
                {"role": "system", "content": "You are a tender family biographer. Turn these small call memories into one short, treasured 'Living Family Chronicle' chapter (4–5 warm sentences) ending with one heartfelt question to preserve on the next call."},
                {"role": "user", "content": f"Spotlight: {who}\nTone: {payload.tone}\nMemories:\n{mem_txt}"},
            ],
            temperature=0.7,
            max_tokens=360,
        )
        story = re.sub(r"<think>[\s\S]*?</think>", "", str(resp.choices[0].message.content or ""), flags=re.I).strip()
        return {**data, "chronicle": story}
    except Exception as exc:
        return {**data, "chronicle": "Could not weave chronicle right now.", "error": str(exc)[:140]}
