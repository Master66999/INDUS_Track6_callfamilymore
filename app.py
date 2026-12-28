"""
Sūtra Circle v2 — Family Connection OS (Track 06 · Call Family More)
Warm multilingual family connection journal, cadence tracker, Polaroid memory jar & voice-postcard studio.
Powered by Sarvam AI: Sarvam 105B, Sarvam Prism, Mayura v1, Transliterate, Bulbul v3 TTS (cached), Saaras v4 STT.
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
from pathlib import Path
from typing import Any, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sarvamai import SarvamAI

import database as db

# ---------------------------------------------------------------------------
# Environment loading (stdlib only — never prints or hardcodes keys)
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"


def _load_env_file(env_path: Path) -> None:
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and value:
                os.environ.setdefault(key, value)
    except OSError:
        pass


_load_env_file(BASE_DIR / ".env")
_load_env_file(BASE_DIR.parent / ".env")
db.init_db()


def _get_api_key() -> Optional[str]:
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    return key or None


def _get_client() -> SarvamAI:
    api_key = _get_api_key()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail=(
                "SARVAM_API_KEY is not configured. Add it to your environment "
                "or to .env in the project root, then restart the server."
            ),
        )
    return SarvamAI(api_subscription_key=api_key)


# ---------------------------------------------------------------------------
# Constants & helpers
# ---------------------------------------------------------------------------
SUPPORTED_LANGUAGES = dict(db.SUPPORTED_LANGUAGES)  # 10 Indian languages
ALLOWED_SPEAKERS = {"priya", "roopa", "shubh", "anand", "kavitha", "ritu", "rohan"}
MAX_AUDIO_BYTES = 20 * 1024 * 1024  # 20 MB

ALLOWED_AUDIO_EXTENSIONS = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".webm": "audio/webm",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
}

PRODUCTS = [
    {"name": "Sarvam 105B", "model": "sarvam-105b-conversations", "role": "Call starters, Wish composer, Family Journal RAG, Polaroid recaps"},
    {"name": "Sarvam Prism", "model": "sarvam-prism", "role": "Reach-Out Urgency Advisor (call_today / best_format / warmth_priority)"},
    {"name": "Mayura Translate", "model": "mayura:v1", "role": "10 Indic languages (modern-colloquial) + Roman phonetic guide"},
    {"name": "Bulbul TTS", "model": "bulbul:v3", "role": "Spoken audio greeting postcards (SHA-256 SQLite cached)"},
    {"name": "Saaras STT", "model": "saaras:v4", "role": "Regional voice notes → transcript + English translation + Polaroid"},
]


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = (raw_text or "").strip()
    if not text:
        return {}
    text = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(text[start : end + 1])
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _extract_chat_text(response: Any) -> str:
    try:
        choices = getattr(response, "choices", None) or []
        if not choices:
            return ""
        content = getattr(choices[0].message, "content", "") or ""
        text = str(content).strip()
        return re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()
    except Exception:
        return ""


def _safe_error_message(exc: Exception) -> str:
    msg = str(exc).strip() or exc.__class__.__name__
    api_key = _get_api_key()
    if api_key and api_key in msg:
        msg = msg.replace(api_key, "[redacted]")
    msg = re.sub(r"sk_[A-Za-z0-9_\-]{6,}", "[redacted]", msg)
    if len(msg) > 280:
        msg = msg[:280].rstrip() + "…"
    return msg


def _normalize_speaker(speaker: Optional[str]) -> str:
    s = (speaker or "priya").strip().lower()
    return s if s in ALLOWED_SPEAKERS else "priya"


def _normalize_lang(code: Optional[str], default: str = "hi-IN") -> str:
    c = (code or default).strip()
    return c if c in SUPPORTED_LANGUAGES else default


def _dump_obj(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "dict"):
        return obj.dict()
    if isinstance(obj, dict):
        return {k: _dump_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_dump_obj(i) for i in obj]
    return obj


def _normalize_prism_answers(answers_raw: Any) -> dict[str, Any]:
    answers = _dump_obj(answers_raw) or {}
    out: dict[str, Any] = {}
    for qid, val in answers.items():
        if not isinstance(val, dict):
            continue
        probs = val.get("probabilities") or val.get("distribution") or {}
        if isinstance(probs, list):
            probs = {str(i): float(p) for i, p in enumerate(probs)}
        out[qid] = {
            "type": val.get("type", ""),
            "answer": val.get("answer", val.get("value", val.get("label"))),
            "confidence": val.get("confidence", val.get("probability")),
            "probabilities": probs,
        }
    return out


def _translate_colloquial(
    client: SarvamAI,
    text_en: str,
    target_code: str,
    speaker_gender: Optional[str] = None,
) -> dict[str, Any]:
    lang_name = SUPPORTED_LANGUAGES[target_code]
    translate_kwargs: dict[str, Any] = {
        "input": text_en[:1000],
        "source_language_code": "en-IN",
        "target_language_code": target_code,
        "model": "mayura:v1" if target_code != "od-IN" else "sarvam-translate:v1",
    }
    if target_code != "od-IN":
        translate_kwargs["mode"] = "modern-colloquial"
    if speaker_gender in {"Male", "Female"} and target_code != "od-IN":
        translate_kwargs["speaker_gender"] = speaker_gender

    try:
        tr_resp = client.text.translate(**translate_kwargs)
        model_used = translate_kwargs["model"]
    except Exception:
        # Safe fallback to sarvam-translate:v1 if Mayura rejects a specific language/mode
        tr_resp = client.text.translate(
            input=text_en[:1000],
            source_language_code="en-IN",
            target_language_code=target_code,
            model="sarvam-translate:v1",
        )
        model_used = "sarvam-translate:v1"

    translated_text = (getattr(tr_resp, "translated_text", "") or "").strip()
    if not translated_text:
        raise RuntimeError("Translation returned empty text.")

    transliterated_text = ""
    transliteration_note: Optional[str] = None

    if target_code != "od-IN":
        try:
            tl_resp = client.text.transliterate(
                input=translated_text[:1000],
                source_language_code=target_code,
                target_language_code="en-IN",
            )
            transliterated_text = (getattr(tl_resp, "transliterated_text", "") or "").strip()
        except Exception:
            transliterated_text = ""

        if not transliterated_text or transliterated_text == translated_text:
            try:
                roman_kwargs = dict(translate_kwargs)
                roman_kwargs["output_script"] = "roman"
                roman_kwargs["model"] = "mayura:v1"
                roman_resp = client.text.translate(**roman_kwargs)
                candidate = (getattr(roman_resp, "translated_text", "") or "").strip()
                if candidate:
                    transliterated_text = candidate
                    transliteration_note = "Phonetic Roman guide rendered via Mayura script conditioning."
            except Exception:
                pass

    if not transliterated_text:
        transliteration_note = (
            f"Direct Roman guide wasn't available for {lang_name} — use the Bulbul voice preview to hear it!"
        )

    return {
        "translated_text": translated_text,
        "transliterated_text": transliterated_text,
        "language_code": target_code,
        "language_name": lang_name,
        "mode": "modern-colloquial" if model_used == "mayura:v1" else "formal",
        "model": model_used,
        "transliteration_note": transliteration_note,
    }


# ---------------------------------------------------------------------------
# FastAPI app & Pydantic Schemas
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Sūtra Circle v2 — Family Connection OS",
    description="Warm multilingual family connection journal, cadence tracker, Polaroid memory jar & voice-postcard studio",
    version="2.0.0",
)


class ContactCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    relation: str = Field(default="Family", max_length=60)
    language_code: str = Field(default="hi-IN", max_length=16)
    language_name: Optional[str] = Field(default=None, max_length=40)
    speaker: str = Field(default="priya", max_length=32)
    cadence_days: int = Field(default=7, ge=1, le=90)
    last_called_date: Optional[str] = None
    city: str = Field(default="", max_length=80)
    birthday_md: str = Field(default="", max_length=10)
    favourite_topic: str = Field(default="", max_length=240)
    notes: str = Field(default="", max_length=800)
    avatar_color: Optional[str] = None


class ContactUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    relation: Optional[str] = None
    language_code: Optional[str] = None
    language_name: Optional[str] = None
    speaker: Optional[str] = None
    cadence_days: Optional[int] = Field(default=None, ge=1, le=90)
    last_called_date: Optional[str] = None
    city: Optional[str] = None
    birthday_md: Optional[str] = None
    favourite_topic: Optional[str] = None
    notes: Optional[str] = None
    avatar_color: Optional[str] = None


class CallCreateRequest(BaseModel):
    contact_id: str
    duration_min: int = Field(default=12, ge=1, le=300)
    mood: str = Field(default="Warm", max_length=40)
    summary: str = Field(default="", max_length=1000)
    call_date: Optional[str] = None
    pin_polaroid: bool = True


class StartersRequest(BaseModel):
    contact_id: Optional[str] = None
    name: str = Field(..., min_length=1, max_length=80)
    relation: str = Field(default="Family", max_length=60)
    language_name: str = Field(default="Hindi", max_length=40)
    last_topic: str = Field(default="", max_length=800)
    occasion: str = Field(default="Just checking in", max_length=100)


class StarterItem(BaseModel):
    en: str
    tone: str


class StartersResponse(BaseModel):
    starters: List[StarterItem]
    greeting_en: str
    reminder_tip: str
    grounded_calls: int = 0


class PostcardRequest(BaseModel):
    contact_id: Optional[str] = None
    text_en: str = Field(..., min_length=1, max_length=1000)
    target_language_code: str = Field(..., min_length=2, max_length=16)
    speaker_gender: Optional[str] = Field(default=None)
    occasion: str = Field(default="Just checking in", max_length=100)
    save: bool = True


class PostcardResponse(BaseModel):
    id: Optional[str] = None
    translated_text: str
    transliterated_text: str
    language_code: str
    language_name: str
    mode: str = "modern-colloquial"
    model: str = "mayura:v1"
    transliteration_note: Optional[str] = None
    saved: bool = False


class PostcardSaveRequest(BaseModel):
    contact_id: Optional[str] = None
    text_en: str = Field(..., min_length=1, max_length=1000)
    translated_text: str = Field(..., min_length=1, max_length=2000)
    transliterated_text: str = Field(default="", max_length=2000)
    language_code: str = Field(default="hi-IN")
    occasion: str = Field(default="Just checking in")


class SpeakRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    language_code: str = Field(..., min_length=2, max_length=16)
    speaker: str = Field(default="priya")
    pace: Optional[float] = Field(default=0.95, ge=0.5, le=1.5)


class SpeakResponse(BaseModel):
    audio_base64: str
    content_type: str = "audio/wav"
    speaker: str
    language_code: str
    cache_hit: bool = False


class MemoryCreateRequest(BaseModel):
    contact_id: Optional[str] = None
    title: str = Field(..., min_length=1, max_length=120)
    transcript: str = Field(default="", max_length=4000)
    translation: str = Field(default="", max_length=4000)
    recap: str = Field(default="", max_length=1000)
    follow_up: str = Field(default="", max_length=500)
    source: str = Field(default="note", max_length=20)
    language_code: str = Field(default="hi-IN", max_length=16)


class OccasionCreateRequest(BaseModel):
    contact_id: Optional[str] = None
    title: str = Field(..., min_length=1, max_length=120)
    date_md: str = Field(..., min_length=4, max_length=5)
    kind: str = Field(default="festival")
    reminder_note: str = Field(default="", max_length=500)


class OccasionUpdateRequest(BaseModel):
    contact_id: Optional[str] = None
    title: Optional[str] = None
    date_md: Optional[str] = None
    kind: Optional[str] = None
    reminder_note: Optional[str] = None


class PrismUrgencyRequest(BaseModel):
    contact_id: Optional[str] = None


class AskJournalRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)
    contact_id: Optional[str] = None


# ---------------------------------------------------------------------------
# Health & Overview
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "app": "Sūtra Circle v2",
        "version": "2.0.0",
        "track": "06-call-family-more",
        "port": 8006,
        "db_path": db.DB_PATH.name,
        "sarvam_configured": bool(_get_api_key()),
        "languages": SUPPORTED_LANGUAGES,
        "speakers": sorted(ALLOWED_SPEAKERS),
        "products": PRODUCTS,
        "models": {
            "chat": "sarvam-105b-conversations",
            "prism": "sarvam-prism",
            "translate": "mayura:v1",
            "tts": "bulbul:v3",
            "stt": "saaras:v4",
        },
    }


@app.get("/api/overview")
def overview() -> dict[str, Any]:
    return db.get_overview()


# ---------------------------------------------------------------------------
# Contacts CRUD
# ---------------------------------------------------------------------------
@app.get("/api/contacts")
def get_contacts() -> dict[str, Any]:
    return {"contacts": db.list_contacts()}


@app.post("/api/contacts")
def create_contact(payload: ContactCreateRequest) -> dict[str, Any]:
    data = payload.model_dump()
    data["language_code"] = _normalize_lang(data.get("language_code"))
    data["speaker"] = _normalize_speaker(data.get("speaker"))
    return db.create_contact(data)


@app.get("/api/contacts/{contact_id}")
def get_contact(contact_id: str) -> dict[str, Any]:
    detail = db.get_contact_detail(contact_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Contact not found")
    return detail


@app.patch("/api/contacts/{contact_id}")
def patch_contact(contact_id: str, payload: ContactUpdateRequest) -> dict[str, Any]:
    patch = payload.model_dump(exclude_none=True)
    if "language_code" in patch:
        patch["language_code"] = _normalize_lang(patch["language_code"])
    if "speaker" in patch:
        patch["speaker"] = _normalize_speaker(patch["speaker"])
    updated = db.update_contact(contact_id, patch)
    if not updated:
        raise HTTPException(status_code=404, detail="Contact not found")
    return updated


@app.delete("/api/contacts/{contact_id}")
def delete_contact(contact_id: str) -> dict[str, Any]:
    if not db.delete_contact(contact_id):
        raise HTTPException(status_code=404, detail="Contact not found")
    return {"deleted": True, "id": contact_id}


# ---------------------------------------------------------------------------
# Call Logs
# ---------------------------------------------------------------------------
@app.get("/api/calls")
def get_calls(contact_id: Optional[str] = None, limit: int = 40) -> dict[str, Any]:
    return {"calls": db.list_calls(contact_id=contact_id, limit=min(limit, 200))}


@app.post("/api/calls")
def create_call(payload: CallCreateRequest) -> dict[str, Any]:
    try:
        return db.log_call(
            contact_id=payload.contact_id,
            duration_min=payload.duration_min,
            mood=payload.mood,
            summary=payload.summary,
            call_date=payload.call_date,
            pin_polaroid=payload.pin_polaroid,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.delete("/api/calls/{call_id}")
def remove_call(call_id: str) -> dict[str, Any]:
    if not db.delete_call(call_id):
        raise HTTPException(status_code=404, detail="Call log not found")
    return {"deleted": True, "id": call_id}


# ---------------------------------------------------------------------------
# Warm Call Starters (Sarvam 105B grounded in SQLite call history)
# ---------------------------------------------------------------------------
@app.post("/api/starters", response_model=StartersResponse)
def generate_starters(payload: StartersRequest) -> StartersResponse:
    client = _get_client()
    name = payload.name.strip()
    relation = payload.relation.strip() or "loved one"
    language_name = payload.language_name.strip() or "Hindi"
    occasion = payload.occasion.strip() or "Just checking in"

    history_lines: list[str] = []
    grounded_count = 0
    if payload.contact_id:
        detail = db.get_contact_detail(payload.contact_id)
        if detail:
            if detail.get("favourite_topic"):
                history_lines.append(f"Favourite topics: {detail['favourite_topic']}")
            if detail.get("city"):
                history_lines.append(f"City: {detail['city']}")
            for cl in (detail.get("call_logs") or [])[:4]:
                history_lines.append(f"- Call on {cl['call_date']} ({cl['mood']}, {cl['duration_min']}m): {cl['summary']}")
                grounded_count += 1
            for mem in (detail.get("memories") or [])[:2]:
                if mem.get("follow_up"):
                    history_lines.append(f"- Memory whisper '{mem['title']}': {mem['follow_up']}")

    last_topic = payload.last_topic.strip() or "No extra note added."
    history_context = "\n".join(history_lines) if history_lines else "No earlier SQLite logs yet."

    system_prompt = (
        "You are Sūtra Circle, a warm, culturally sensitive Indian family connection coach. "
        "Help someone call their loved one with genuine affection and zero awkwardness. "
        "Use specific details from their real call history and memory jar whenever available. "
        "Respond ONLY with valid JSON (no markdown fences, no extra prose) matching:\n"
        "{\n"
        '  "starters": [\n'
        '    {"en": "1-2 short warm sentences you could say aloud on a call or WhatsApp", "tone": "Affectionate|Playful|Careful|Nostalgic|Celebratory"},\n'
        "    ... (exactly 4 varied starters)\n"
        "  ],\n"
        '  "greeting_en": "One heartfelt opening line (under 18 words) ready to translate",\n'
        '  "reminder_tip": "One cozy, practical 1-sentence tip for making this call extra special"\n'
        "}"
    )

    user_prompt = (
        f"I want to call {name} ({relation}). They speak {language_name}.\n"
        f"Occasion: {occasion}\n"
        f"Current note / focus: {last_topic}\n\n"
        f"Recent SQLite call history & memories:\n{history_context}\n\n"
        "Craft 4 personal, natural conversation starters that pick up warmly on these real details."
    )

    try:
        response = client.chat.completions(
            model="sarvam-105b-conversations",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.72,
            max_tokens=720,
        )
        raw_content = _extract_chat_text(response)
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Could not generate starters from Sarvam 105B: {_safe_error_message(exc)}",
        )

    parsed = _extract_json_object(raw_content)
    starters: List[StarterItem] = []
    if isinstance(parsed.get("starters"), list):
        for item in parsed["starters"][:4]:
            if isinstance(item, dict) and str(item.get("en", "")).strip():
                starters.append(
                    StarterItem(
                        en=str(item["en"]).strip(),
                        tone=str(item.get("tone", "Affectionate")).strip() or "Affectionate",
                    )
                )

    if not starters:
        starters = [
            StarterItem(en=f"Thinking of you today, {name}! How has your week felt so far?", tone="Affectionate"),
            StarterItem(en="I remembered our last chat and just wanted to hear your voice for a few minutes.", tone="Nostalgic"),
            StarterItem(en="Tell me one small lovely thing that happened to you since we last spoke!", tone="Playful"),
            StarterItem(en="Hope you've been resting well — have you had time for your tea and walk today?", tone="Careful"),
        ]

    return StartersResponse(
        starters=starters,
        greeting_en=str(parsed.get("greeting_en", "")).strip() or f"Missing you, {name}! Call me whenever you have a few cozy minutes.",
        reminder_tip=str(parsed.get("reminder_tip", "")).strip() or f"Start with one gentle question and give {name} space to tell the full story.",
        grounded_calls=grounded_count,
    )


# ---------------------------------------------------------------------------
# Multilingual Postcard Studio (Mayura v1 + Transliterate) & Archive
# ---------------------------------------------------------------------------
@app.post("/api/postcard", response_model=PostcardResponse)
def create_postcard(payload: PostcardRequest) -> PostcardResponse:
    client = _get_client()
    text_en = payload.text_en.strip()
    target_code = _normalize_lang(payload.target_language_code)

    try:
        res = _translate_colloquial(client, text_en, target_code, payload.speaker_gender)
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Translation failed with Mayura v1: {_safe_error_message(exc)}",
        )

    saved_id = None
    if payload.save:
        saved = db.save_postcard(
            contact_id=payload.contact_id,
            text_en=text_en,
            translated_text=res["translated_text"],
            transliterated_text=res["transliterated_text"],
            language_code=target_code,
            occasion=payload.occasion,
        )
        saved_id = saved["id"]

    return PostcardResponse(
        id=saved_id,
        translated_text=res["translated_text"],
        transliterated_text=res["transliterated_text"],
        language_code=res["language_code"],
        language_name=res["language_name"],
        mode=res["mode"],
        model=res["model"],
        transliteration_note=res["transliteration_note"],
        saved=bool(saved_id),
    )


@app.get("/api/postcards")
def get_postcards(contact_id: Optional[str] = None) -> dict[str, Any]:
    return {"postcards": db.list_postcards(contact_id=contact_id)}


@app.post("/api/postcards")
def store_postcard(payload: PostcardSaveRequest) -> dict[str, Any]:
    return db.save_postcard(
        contact_id=payload.contact_id,
        text_en=payload.text_en,
        translated_text=payload.translated_text,
        transliterated_text=payload.transliterated_text,
        language_code=_normalize_lang(payload.language_code),
        occasion=payload.occasion,
    )


@app.delete("/api/postcards/{postcard_id}")
def remove_postcard(postcard_id: str) -> dict[str, Any]:
    if not db.delete_postcard(postcard_id):
        raise HTTPException(status_code=404, detail="Postcard not found")
    return {"deleted": True, "id": postcard_id}


# ---------------------------------------------------------------------------
# Bulbul v3 TTS (SQLite Audio-Cached)
# ---------------------------------------------------------------------------
@app.post("/api/speak", response_model=SpeakResponse)
def speak_postcard(payload: SpeakRequest) -> SpeakResponse:
    text = payload.text.strip()[:1000]
    language_code = _normalize_lang(payload.language_code)
    speaker = _normalize_speaker(payload.speaker)
    pace = payload.pace if payload.pace is not None else 0.95

    cache_tag = f"{text}|pace={pace:.2f}"
    cached = db.get_cached_audio(cache_tag, language_code, speaker)
    if cached:
        return SpeakResponse(
            audio_base64=cached,
            content_type="audio/wav",
            speaker=speaker,
            language_code=language_code,
            cache_hit=True,
        )

    client = _get_client()
    try:
        tts_resp = client.text_to_speech.convert(
            text=text,
            language_code=language_code,
            speaker=speaker,
            model="bulbul:v3",
            pace=pace,
            output_audio_codec="wav",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Voice postcard generation failed with Bulbul v3: {_safe_error_message(exc)}",
        )

    audios = getattr(tts_resp, "audios", None) or []
    if not audios or not audios[0]:
        raise HTTPException(status_code=502, detail="Bulbul returned no audio for this text.")

    db.put_cached_audio(cache_tag, language_code, speaker, audios[0])
    return SpeakResponse(
        audio_base64=audios[0],
        content_type="audio/wav",
        speaker=speaker,
        language_code=language_code,
        cache_hit=False,
    )


# ---------------------------------------------------------------------------
# Saaras v4 STT → Polaroid Memory Card persisted to SQLite
# ---------------------------------------------------------------------------
@app.post("/api/voice-note")
async def transcribe_voice_note(
    file: UploadFile = File(...),
    source_hint: Optional[str] = Form(default="unknown"),
    contact_id: Optional[str] = Form(default=""),
    contact_name: Optional[str] = Form(default=""),
    save_memory: bool = Form(default=True),
) -> dict[str, Any]:
    client = _get_client()

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="The uploaded voice note is empty.")
    if len(raw_bytes) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Voice note exceeds the 20 MB limit.")

    original_name = (file.filename or "voice-note.webm").strip()
    ext = Path(original_name).suffix.lower()
    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if not content_type or content_type == "application/octet-stream":
        content_type = ALLOWED_AUDIO_EXTENSIONS.get(
            ext, mimetypes.guess_type(original_name)[0] or "audio/webm"
        )
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        reverse_map = {
            "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/mpeg": ".mp3",
            "audio/mp4": ".m4a", "audio/ogg": ".ogg", "audio/opus": ".opus",
            "audio/webm": ".webm", "audio/flac": ".flac", "audio/aac": ".aac",
        }
        original_name = f"voice-note{reverse_map.get(content_type, '.webm')}"

    stt_kwargs: dict[str, Any] = {
        "file": (original_name, raw_bytes, content_type),
        "model": "saaras:v4",
        "mode": "translate",
    }
    cleaned_hint = (source_hint or "").strip()
    if cleaned_hint in SUPPORTED_LANGUAGES:
        stt_kwargs["language_code"] = cleaned_hint

    try:
        stt_resp = client.speech_to_text.transcribe(**stt_kwargs)
        transcript = (getattr(stt_resp, "transcript", "") or "").strip()
        detected_lang = getattr(stt_resp, "language_code", None) or (cleaned_hint if cleaned_hint in SUPPORTED_LANGUAGES else "hi-IN")
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Voice transcription failed with Saaras v4: {_safe_error_message(exc)}",
        )

    if not transcript:
        raise HTTPException(status_code=422, detail="No clear speech was detected in that clip.")

    who = (contact_name or "").strip() or "a loved one"
    keepsake_title = ""
    memory_recap = ""
    follow_up = ""
    try:
        recap_resp = client.chat.completions(
            model="sarvam-105b-conversations",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You preserve cherished family voice notes in a warm keepsake scrapbook. "
                        "Respond ONLY with valid JSON:\n"
                        '{"keepsake_title":"Sweet 3-5 word Polaroid caption",'
                        '"memory_recap":"One cozy affectionate sentence capturing what was shared",'
                        '"follow_up":"One thoughtful question to bring up on the next call"}'
                    ),
                },
                {
                    "role": "user",
                    "content": f'Voice update from {who} (translated transcript):\n"{transcript[:1500]}"',
                },
            ],
            temperature=0.6,
            max_tokens=360,
        )
        parsed = _extract_json_object(_extract_chat_text(recap_resp))
        keepsake_title = str(parsed.get("keepsake_title", "")).strip()
        memory_recap = str(parsed.get("memory_recap", "")).strip()
        follow_up = str(parsed.get("follow_up", "")).strip()
    except Exception:
        pass

    keepsake_title = keepsake_title or f"A note from {who}"
    memory_recap = memory_recap or (transcript if len(transcript) <= 160 else transcript[:157].rstrip() + "…")
    follow_up = follow_up or f"Ask {who} how things unfolded since this voice note."

    saved_memory = None
    if save_memory:
        saved_memory = db.create_memory(
            contact_id=contact_id or None,
            title=keepsake_title,
            transcript=transcript,
            translation=transcript,
            recap=memory_recap,
            follow_up=follow_up,
            source="voice",
            language_code=detected_lang,
        )

    return {
        "transcript": transcript,
        "translation": transcript,
        "language_code": detected_lang,
        "memory_recap": memory_recap,
        "follow_up": follow_up,
        "keepsake_title": keepsake_title,
        "memory": saved_memory,
    }


# ---------------------------------------------------------------------------
# Polaroid Memories CRUD
# ---------------------------------------------------------------------------
@app.get("/api/memories")
def get_memories(contact_id: Optional[str] = None) -> dict[str, Any]:
    return {"memories": db.list_memories(contact_id=contact_id)}


@app.post("/api/memories")
def add_memory(payload: MemoryCreateRequest) -> dict[str, Any]:
    return db.create_memory(
        contact_id=payload.contact_id,
        title=payload.title,
        transcript=payload.transcript,
        translation=payload.translation or payload.transcript,
        recap=payload.recap or payload.transcript[:160],
        follow_up=payload.follow_up,
        source=payload.source,
        language_code=_normalize_lang(payload.language_code),
    )


@app.delete("/api/memories/{memory_id}")
def remove_memory(memory_id: str) -> dict[str, Any]:
    if not db.delete_memory(memory_id):
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"deleted": True, "id": memory_id}


# ---------------------------------------------------------------------------
# Occasions Calendar & 1-Click Translated Wish Generator
# ---------------------------------------------------------------------------
@app.get("/api/occasions")
def get_occasions() -> dict[str, Any]:
    return {"occasions": db.list_occasions()}


@app.post("/api/occasions")
def add_occasion(payload: OccasionCreateRequest) -> dict[str, Any]:
    return db.create_occasion(
        contact_id=payload.contact_id,
        title=payload.title,
        date_md=payload.date_md,
        kind=payload.kind,
        reminder_note=payload.reminder_note,
    )


@app.patch("/api/occasions/{occasion_id}")
def edit_occasion(occasion_id: str, payload: OccasionUpdateRequest) -> dict[str, Any]:
    updated = db.update_occasion(occasion_id, payload.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail="Occasion not found")
    return updated


@app.delete("/api/occasions/{occasion_id}")
def remove_occasion(occasion_id: str) -> dict[str, Any]:
    if not db.delete_occasion(occasion_id):
        raise HTTPException(status_code=404, detail="Occasion not found")
    return {"deleted": True, "id": occasion_id}


@app.post("/api/occasions/{occasion_id}/wish")
def generate_occasion_wish(occasion_id: str) -> dict[str, Any]:
    occasions = db.list_occasions()
    occ = next((o for o in occasions if o["id"] == occasion_id), None)
    if not occ:
        raise HTTPException(status_code=404, detail="Occasion not found")

    client = _get_client()
    who = occ["contact_name"]
    lang_code = _normalize_lang(occ["language_code"])
    lang_name = SUPPORTED_LANGUAGES[lang_code]

    try:
        resp = client.chat.completions(
            model="sarvam-105b-conversations",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Write one short, deeply affectionate Indian family wish (2 sentences max, under 38 words) "
                        "suitable for translating into their native language and sending on WhatsApp or reading aloud. "
                        "Return ONLY the English wish text, no quotes or commentary."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Occasion: {occ['title']} ({occ['kind']})\n"
                        f"Recipient: {who} (speaks {lang_name})\n"
                        f"Note: {occ.get('reminder_note', '')}"
                    ),
                },
            ],
            temperature=0.75,
            max_tokens=180,
        )
        wish_en = _extract_chat_text(resp).strip().strip('"')
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Wish composer failed: {_safe_error_message(exc)}")

    if not wish_en:
        wish_en = f"Warmest wishes for {occ['title']}, {who}! Sending you lots of love and calling you soon."

    try:
        tr = _translate_colloquial(client, wish_en, lang_code)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Wish translation failed: {_safe_error_message(exc)}")

    saved_pc = db.save_postcard(
        contact_id=occ.get("contact_id"),
        text_en=wish_en,
        translated_text=tr["translated_text"],
        transliterated_text=tr["transliterated_text"],
        language_code=lang_code,
        occasion=occ["title"],
    )

    return {
        "occasion": occ,
        "wish_en": wish_en,
        "translated_text": tr["translated_text"],
        "transliterated_text": tr["transliterated_text"],
        "language_code": lang_code,
        "language_name": lang_name,
        "postcard_id": saved_pc["id"],
    }


# ---------------------------------------------------------------------------
# Sarvam Prism — Reach-Out Urgency Advisor (with graceful 105B fallback)
# ---------------------------------------------------------------------------
def _compute_prism_urgency(contact_id: Optional[str] = None) -> dict[str, Any]:
    contacts = db.list_contacts()
    if not contacts:
        raise HTTPException(status_code=404, detail="No contacts in your circle yet.")

    if contact_id:
        target = next((c for c in contacts if c["id"] == contact_id), contacts[0])
    else:
        target = contacts[0]  # already sorted most overdue first

    occasions = [o for o in db.list_occasions() if o.get("contact_id") == target["id"] and (o.get("days_away") or 999) <= 14]
    occ_line = (
        f"Upcoming milestone: {occasions[0]['title']} in {occasions[0]['days_away']} days ({occasions[0]['kind']})."
        if occasions
        else "No milestone in the next 14 days."
    )
    cad = target["cadence"]
    state_text = (
        f"Person: {target['name']} ({target['relation']}), lives in {target['city'] or 'India'}, speaks {target['language_name']}.\n"
        f"Cadence goal: every {cad['cadence_days']} days. Last called {cad['days_ago']} days ago ({cad['label']}).\n"
        f"Last call summary: {target.get('last_call_summary') or target.get('notes') or 'None'}\n"
        f"Last call mood: {target.get('last_call_mood') or 'Warm'}\n"
        f"{occ_line}"
    )

    prism_answers: dict[str, Any] = {}
    prism_fallback = False
    prism_note = "Live Sarvam Prism calibrated probabilities"

    if _get_api_key():
        try:
            client = _get_client()
            p_resp = client.decisions.create(
                model="sarvam-prism",
                state=state_text,
                questions={
                    "call_today": {
                        "type": "noul",
                        "instructions": "Should the user prioritize reaching out to this family member or close friend today?",
                        "criteria": {
                            "true": "Overdue, upcoming health/milestone check-in, or emotionally meaningful moment to reach out now",
                            "false": "Recently called and no urgent occasion or warmth drop",
                        },
                    },
                    "best_format": {
                        "type": "choice",
                        "instructions": "Which reach-out format feels warmest and most practical right now?",
                        "criteria": {
                            "video_call": "Warm face-to-face catch-up (elders, birthdays, overdue parents)",
                            "voice_call": "Classic unhurried phone call while walking or relaxing",
                            "audio_postcard": "Short spoken native-language greeting clip via Bulbul/voice note",
                            "whatsapp_note": "Quick loving text note to bridge until a weekend call",
                        },
                    },
                    "warmth_priority": {
                        "type": "score",
                        "instructions": "Rate the urgency of reconnecting to keep the bond warm.",
                        "criteria": ["relaxed", "gentle", "soon", "priority"],
                    },
                },
            )
            prism_answers = _normalize_prism_answers(getattr(p_resp, "answers", None))
        except Exception as exc:
            prism_fallback = True
            prism_note = f"105B fallback ({_safe_error_message(exc)[:80]})"
    else:
        prism_fallback = True
        prism_note = "Offline cadence heuristic (add SARVAM_API_KEY for live Prism)"

    # Build a cozy one-line rationale via 105B fallback or deterministic rule
    rationale = ""
    if prism_fallback and _get_api_key():
        try:
            client = _get_client()
            fb = client.chat.completions(
                model="sarvam-105b-conversations",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Evaluate family reach-out urgency. Respond ONLY with valid JSON:\n"
                            '{"call_prob":0.82,"best_format":"video_call|voice_call|audio_postcard|whatsapp_note",'
                            '"warmth_priority":"relaxed|gentle|soon|priority","reason":"One warm sentence explaining why"}'
                        ),
                    },
                    {"role": "user", "content": state_text},
                ],
                temperature=0.3,
                max_tokens=220,
            )
            parsed = _extract_json_object(_extract_chat_text(fb))
            cp = max(0.1, min(0.98, float(parsed.get("call_prob", 0.78 if cad["status"] == "overdue" else 0.55))))
            bf = str(parsed.get("best_format", "video_call" if cad["status"] == "overdue" else "audio_postcard"))
            if bf not in {"video_call", "voice_call", "audio_postcard", "whatsapp_note"}:
                bf = "voice_call"
            wp = str(parsed.get("warmth_priority", "priority" if cad["status"] == "overdue" else "soon"))
            if wp not in {"relaxed", "gentle", "soon", "priority"}:
                wp = "soon"
            rationale = str(parsed.get("reason", "")).strip()
            prism_answers = {
                "call_today": {"type": "noul", "answer": cp >= 0.6, "probabilities": {"true": round(cp, 3), "false": round(1 - cp, 3)}},
                "best_format": {"type": "choice", "answer": bf, "probabilities": {
                    "video_call": 0.48 if bf == "video_call" else 0.18,
                    "voice_call": 0.48 if bf == "voice_call" else 0.2,
                    "audio_postcard": 0.46 if bf == "audio_postcard" else 0.16,
                    "whatsapp_note": 0.4 if bf == "whatsapp_note" else 0.1,
                }},
                "warmth_priority": {"type": "score", "answer": wp, "probabilities": {
                    "relaxed": 0.08, "gentle": 0.18, "soon": 0.34, "priority": 0.4 if wp == "priority" else 0.22,
                }},
            }
        except Exception:
            pass

    if not prism_answers:
        base_prob = min(0.95, max(0.18, 0.45 + cad["delta"] * 0.12 + (0.15 if occasions else 0.0)))
        bf = "video_call" if ("mother" in target["relation"].lower() or "grand" in target["relation"].lower() or cad["delta"] >= 2) else "voice_call"
        wp = "priority" if cad["delta"] >= 2 else "soon" if cad["delta"] >= 0 else "gentle" if cad["ratio"] >= 0.6 else "relaxed"
        prism_answers = {
            "call_today": {"type": "noul", "answer": base_prob >= 0.58, "probabilities": {"true": round(base_prob, 3), "false": round(1 - base_prob, 3)}},
            "best_format": {"type": "choice", "answer": bf, "probabilities": {"video_call": 0.45 if bf == "video_call" else 0.22, "voice_call": 0.45 if bf == "voice_call" else 0.24, "audio_postcard": 0.2, "whatsapp_note": 0.1}},
            "warmth_priority": {"type": "score", "answer": wp, "probabilities": {"relaxed": 0.1, "gentle": 0.2, "soon": 0.3, "priority": 0.4 if wp == "priority" else 0.18}},
        }

    if not rationale:
        if cad["status"] == "overdue":
            rationale = f"You're {cad['delta']} day{'s' if cad['delta'] != 1 else ''} past your {cad['cadence_days']}-day rhythm with {target['name']} — even a 5-minute hello will brighten their evening."
        elif occasions:
            rationale = f"{occasions[0]['title']} is just {occasions[0]['days_away']} days away — a great moment to send warmth first."
        else:
            rationale = f"Your rhythm with {target['name']} is cozy right now. A quick audio postcard keeps the thread glowing."

    return {
        "contact": target,
        "prism": prism_answers,
        "prism_fallback": prism_fallback,
        "prism_note": prism_note,
        "rationale": rationale,
        "upcoming_occasion": occasions[0] if occasions else None,
        "ranked_preview": [
            {"id": c["id"], "name": c["name"], "relation": c["relation"], "status": c["cadence"]["status"], "label": c["cadence"]["label"], "delta": c["cadence"]["delta"]}
            for c in contacts[:4]
        ],
    }


@app.post("/api/prism/urgency")
def prism_urgency_post(payload: PrismUrgencyRequest = PrismUrgencyRequest()) -> dict[str, Any]:
    return _compute_prism_urgency(payload.contact_id)


@app.get("/api/prism/urgency")
def prism_urgency_get(contact_id: Optional[str] = None) -> dict[str, Any]:
    return _compute_prism_urgency(contact_id)


# ---------------------------------------------------------------------------
# Ask Your Family Journal (SQLite FTS5 BM25 RAG + Sarvam 105B)
# ---------------------------------------------------------------------------
@app.get("/api/search")
def search_family_route(q: str, limit: int = 16) -> dict[str, Any]:
    return {"query": q, "results": db.search_family(q, limit=min(limit, 30))}


@app.post("/api/ask-journal")
def ask_journal(payload: AskJournalRequest) -> dict[str, Any]:
    hits = db.search_family(payload.question, limit=10)
    if payload.contact_id:
        scoped = [h for h in hits if h.get("contact_id") == payload.contact_id]
        if scoped:
            hits = scoped

    # Enrich with latest Polaroid memories / calls if FTS returned few matches
    if len(hits) < 3:
        overview_data = db.get_overview()
        for m in overview_data["memories"][:4]:
            hits.append({
                "entity_type": "memory",
                "entity_id": m["id"],
                "contact_id": m.get("contact_id") or "",
                "contact_name": m["contact_name"],
                "title": m["title"],
                "content": f"{m['recap']} {m['transcript']} Follow-up: {m['follow_up']}",
                "snippet": m["recap"],
            })
        for cl in overview_data["recent_calls"][:4]:
            hits.append({
                "entity_type": "call",
                "entity_id": cl["id"],
                "contact_id": cl["contact_id"],
                "contact_name": cl["contact_name"],
                "title": f"Call with {cl['contact_name']} ({cl['call_date']})",
                "content": f"{cl['mood']} {cl['duration_min']} min. {cl['summary']}",
                "snippet": cl["summary"],
            })

    context_blocks: list[str] = []
    citations: list[dict[str, Any]] = []
    seen: set[str] = set()
    for h in hits:
        eid = h["entity_id"]
        if eid in seen:
            continue
        seen.add(eid)
        idx = len(citations) + 1
        label = f"[{idx}] {h['contact_name']} — {h['title']} ({h['entity_type']})"
        context_blocks.append(f"{label}\n{str(h['content'])[:700]}")
        citations.append({
            "index": idx,
            "entity_type": h["entity_type"],
            "entity_id": eid,
            "contact_id": h.get("contact_id") or "",
            "contact_name": h["contact_name"],
            "title": h["title"],
            "snippet": re.sub(r"<[^>]+>", "", str(h.get("snippet") or h["content"][:180])),
        })
        if len(citations) >= 6:
            break

    client = _get_client()
    system_prompt = (
        "You are Sūtra Circle's private Family Journal assistant. Answer warmly and accurately using ONLY "
        "the retrieved family memories, call logs, postcards, and occasions below. "
        "Cite sources inline using [1], [2], etc. End with one gentle suggestion for the user's next call."
    )
    user_prompt = f"Question: {payload.question}\n\nRetrieved Family Journal Entries:\n" + "\n\n".join(context_blocks)

    try:
        resp = client.chat.completions(
            model="sarvam-105b-conversations",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.35,
            max_tokens=900,
        )
        answer = _extract_chat_text(resp)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Ask Journal failed: {_safe_error_message(exc)}")

    return {
        "answer": answer,
        "citations": citations,
        "retrieval": "sqlite_fts5_bm25",
        "model": "sarvam-105b-conversations",
    }


# ---------------------------------------------------------------------------
# Analytics & Exports
# ---------------------------------------------------------------------------
@app.get("/api/analytics")
def analytics() -> dict[str, Any]:
    return db.get_analytics()


@app.get("/api/export/markdown")
def export_md() -> PlainTextResponse:
    return PlainTextResponse(
        content=db.export_markdown(),
        media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="sutra-circle-scrapbook.md"'},
    )


@app.get("/api/export/csv")
def export_calls_csv() -> PlainTextResponse:
    return PlainTextResponse(
        content=db.export_csv(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sutra-circle-call-history.csv"'},
    )


# ---------------------------------------------------------------------------
# Static files & root conveniences
# ---------------------------------------------------------------------------
if STATIC_DIR.exists():
    from invention import router as invention_router
app.include_router(invention_router)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def index() -> FileResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.is_file():
        raise HTTPException(status_code=404, detail="static/index.html is missing.")
    return FileResponse(str(index_path))


@app.get("/styles.css")
def root_styles() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "styles.css"), media_type="text/css")


@app.get("/app.js")
def root_app_js() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "app.js"), media_type="application/javascript")


@app.get("/studio.js")
def root_studio_js() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "studio.js"), media_type="application/javascript")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8006)
