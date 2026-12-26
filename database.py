"""SQLite WAL persistence layer + FTS5 search + Audio Cache for Sūtra Circle v2."""

from __future__ import annotations

import csv
import hashlib
import io
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, List, Optional

DB_PATH = Path(__file__).resolve().parent / "sutracircle.db"

SUPPORTED_LANGUAGES: dict[str, str] = {
    "hi-IN": "Hindi",
    "ta-IN": "Tamil",
    "te-IN": "Telugu",
    "ml-IN": "Malayalam",
    "bn-IN": "Bengali",
    "mr-IN": "Marathi",
    "kn-IN": "Kannada",
    "gu-IN": "Gujarati",
    "pa-IN": "Punjabi",
    "od-IN": "Odia",
}

TAPE_PALETTE = [
    "rgba(234, 88, 12, 0.28)",   # marigold
    "rgba(15, 118, 110, 0.26)",  # forest teal
    "rgba(225, 29, 72, 0.22)",   # rose blush
    "rgba(217, 119, 6, 0.28)",   # saffron gold
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def today_date() -> date:
    return datetime.now().date()


def today_str() -> str:
    return today_date().strftime("%Y-%m-%d")


def days_ago_str(days: int) -> str:
    return (today_date() - timedelta(days=days)).strftime("%Y-%m-%d")


def md_days_from_now(days: int) -> str:
    return (today_date() + timedelta(days=days)).strftime("%m-%d")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def audio_cache_key(text: str, language_code: str, speaker: str) -> str:
    raw = f"{language_code.strip()}|{speaker.strip().lower()}|{text.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_days_since(iso_date: Optional[str]) -> int:
    if not iso_date:
        return 0
    try:
        parsed = date.fromisoformat(iso_date[:10])
    except ValueError:
        return 0
    return max(0, (today_date() - parsed).days)


def days_until_md(date_md: Optional[str]) -> Optional[int]:
    if not date_md or len(date_md) != 5 or date_md[2] != "-":
        return None
    try:
        m = int(date_md[:2])
        d = int(date_md[3:])
        today = today_date()
        candidate = date(today.year, m, min(d, 28 if m == 2 else 30 if m in (4, 6, 9, 11) else 31))
        if candidate < today:
            candidate = date(today.year + 1, m, min(d, 28 if m == 2 else 30 if m in (4, 6, 9, 11) else 31))
        return (candidate - today).days
    except ValueError:
        return None


def compute_cadence(last_called_date: Optional[str], cadence_days: int) -> dict[str, Any]:
    cadence = max(1, int(cadence_days or 7))
    days_ago = compute_days_since(last_called_date)
    delta = days_ago - cadence
    ratio = round(min(1.0, days_ago / cadence), 3)

    if delta > 0:
        status = "overdue"
        label = f"Overdue {delta}d"
        detail = f"Overdue by {delta} day{'s' if delta != 1 else ''} · every {cadence} days"
    elif delta == 0:
        status = "soon"
        label = "Due today"
        detail = f"Due for a warm call today · every {cadence} days"
    elif cadence - days_ago <= 1:
        status = "soon"
        label = "Due tomorrow"
        detail = f"Due tomorrow · every {cadence} days"
    else:
        status = "fresh"
        label = "Called today" if days_ago == 0 else f"Due in {cadence - days_ago}d"
        detail = (
            f"Freshly connected today · every {cadence} days"
            if days_ago == 0
            else f"Last called {days_ago}d ago · every {cadence} days"
        )

    return {
        "days_ago": days_ago,
        "cadence_days": cadence,
        "delta": delta,
        "ratio": ratio,
        "status": status,
        "label": label,
        "detail": detail,
    }


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS contacts (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                relation TEXT DEFAULT 'Family',
                language_name TEXT NOT NULL DEFAULT 'Hindi',
                language_code TEXT NOT NULL DEFAULT 'hi-IN',
                speaker TEXT NOT NULL DEFAULT 'priya',
                cadence_days INTEGER NOT NULL DEFAULT 7,
                last_called_date TEXT NOT NULL,
                city TEXT DEFAULT '',
                birthday_md TEXT DEFAULT '',
                favourite_topic TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                avatar_color TEXT DEFAULT '#EA580C',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS call_logs (
                id TEXT PRIMARY KEY,
                contact_id TEXT NOT NULL,
                duration_min INTEGER DEFAULT 10,
                mood TEXT DEFAULT 'Warm',
                summary TEXT DEFAULT '',
                call_date TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (contact_id) REFERENCES contacts(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS postcards (
                id TEXT PRIMARY KEY,
                contact_id TEXT,
                text_en TEXT NOT NULL,
                translated_text TEXT NOT NULL,
                transliterated_text TEXT DEFAULT '',
                language_code TEXT NOT NULL,
                occasion TEXT DEFAULT 'Just checking in',
                created_at TEXT NOT NULL,
                FOREIGN KEY (contact_id) REFERENCES contacts(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY,
                contact_id TEXT,
                title TEXT NOT NULL,
                transcript TEXT DEFAULT '',
                translation TEXT DEFAULT '',
                recap TEXT DEFAULT '',
                follow_up TEXT DEFAULT '',
                tilt_deg REAL DEFAULT 0.0,
                tape_color TEXT DEFAULT 'rgba(234, 88, 12, 0.28)',
                source TEXT DEFAULT 'voice',
                language_code TEXT DEFAULT 'hi-IN',
                created_at TEXT NOT NULL,
                FOREIGN KEY (contact_id) REFERENCES contacts(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS occasions (
                id TEXT PRIMARY KEY,
                contact_id TEXT,
                title TEXT NOT NULL,
                date_md TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'festival',
                reminder_note TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (contact_id) REFERENCES contacts(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS audio_cache (
                id TEXT PRIMARY KEY,
                cache_key TEXT UNIQUE NOT NULL,
                language_code TEXT NOT NULL,
                speaker TEXT NOT NULL,
                audio_base64 TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_calls_contact ON call_logs(contact_id);
            CREATE INDEX IF NOT EXISTS idx_calls_date ON call_logs(call_date);
            CREATE INDEX IF NOT EXISTS idx_postcards_contact ON postcards(contact_id);
            CREATE INDEX IF NOT EXISTS idx_memories_contact ON memories(contact_id);
            CREATE INDEX IF NOT EXISTS idx_occasions_date ON occasions(date_md);
            """
        )

        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS family_fts USING fts5(
                entity_type,
                entity_id UNINDEXED,
                contact_id UNINDEXED,
                contact_name,
                title,
                content
            );
            """
        )

        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('theme', 'linen')")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('weekly_call_goal', '5')")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('audio_cache_hits', '0')")

        count = conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
        if count == 0:
            _seed_circle(conn)


def _index_fts(
    conn: sqlite3.Connection,
    entity_type: str,
    entity_id: str,
    contact_id: str,
    contact_name: str,
    title: str,
    content: str,
) -> None:
    conn.execute("DELETE FROM family_fts WHERE entity_id = ?", (entity_id,))
    conn.execute(
        "INSERT INTO family_fts (entity_type, entity_id, contact_id, contact_name, title, content) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (entity_type, entity_id, contact_id or "", contact_name or "Family", title or "", content or ""),
    )


def _delete_fts(conn: sqlite3.Connection, entity_id: str) -> None:
    conn.execute("DELETE FROM family_fts WHERE entity_id = ?", (entity_id,))


def _contact_name(conn: sqlite3.Connection, contact_id: Optional[str]) -> str:
    if not contact_id:
        return "Family"
    row = conn.execute("SELECT name FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    return row["name"] if row else "Family"


def _seed_circle(conn: sqlite3.Connection) -> None:
    now = utc_now_iso()

    contacts = [
        {
            "id": "ct_amma",
            "name": "Amma",
            "relation": "Mother",
            "language_name": "Tamil",
            "language_code": "ta-IN",
            "speaker": "kavitha",
            "cadence_days": 3,
            "last_called_date": days_ago_str(5),
            "city": "Chennai",
            "birthday_md": md_days_from_now(19),
            "favourite_topic": "Balcony garden, Carnatic mornings & temple walks",
            "notes": "Her jasmine plant finally bloomed; knee felt slightly stiff after her evening temple walk.",
            "avatar_color": "#EA580C",
        },
        {
            "id": "ct_dadi",
            "name": "Dadi",
            "relation": "Grandmother",
            "language_name": "Hindi",
            "language_code": "hi-IN",
            "speaker": "roopa",
            "cadence_days": 5,
            "last_called_date": days_ago_str(4),
            "city": "Jaipur",
            "birthday_md": md_days_from_now(68),
            "favourite_topic": "Pickles, terrace sunshine & old family recipes",
            "notes": "Making fresh lemon pickle before winter; mentioned her knees ache when mornings get chilly.",
            "avatar_color": "#0F766E",
        },
        {
            "id": "ct_baba",
            "name": "Baba",
            "relation": "Father",
            "language_name": "Bengali",
            "language_code": "bn-IN",
            "speaker": "anand",
            "cadence_days": 7,
            "last_called_date": days_ago_str(8),
            "city": "Kolkata",
            "birthday_md": md_days_from_now(112),
            "favourite_topic": "Satyajit Ray films, cricket nostalgia & adda",
            "notes": "Finished re-reading Satyajit Ray essays; proud of his new brass-rimmed spectacles.",
            "avatar_color": "#B45309",
        },
        {
            "id": "ct_vikram",
            "name": "Vikram",
            "relation": "Younger Brother",
            "language_name": "Marathi",
            "language_code": "mr-IN",
            "speaker": "shubh",
            "cadence_days": 10,
            "last_called_date": days_ago_str(6),
            "city": "Pune",
            "birthday_md": md_days_from_now(41),
            "favourite_topic": "Weekend Sahyadri treks, misal pav & guitar",
            "notes": "Just unpacked boxes in his new Pune flat; excited about his Sunday Sinhagad trek.",
            "avatar_color": "#C2410C",
        },
        {
            "id": "ct_ananya",
            "name": "Ananya",
            "relation": "Childhood Friend",
            "language_name": "Telugu",
            "language_code": "te-IN",
            "speaker": "priya",
            "cadence_days": 14,
            "last_called_date": days_ago_str(11),
            "city": "Hyderabad",
            "birthday_md": md_days_from_now(144),
            "favourite_topic": "Silk sarees, wedding playlists & Irani chai",
            "notes": "Helping plan her sister's engagement in Hyderabad; hunting for a deep teal silk saree.",
            "avatar_color": "#E11D48",
        },
        {
            "id": "ct_priya",
            "name": "Priya",
            "relation": "Cousin Sister",
            "language_name": "Kannada",
            "language_code": "kn-IN",
            "speaker": "kavitha",
            "cadence_days": 10,
            "last_called_date": days_ago_str(13),
            "city": "Bengaluru",
            "birthday_md": md_days_from_now(86),
            "favourite_topic": "Filter coffee, Sunday pottery & Mysore trips",
            "notes": "Started Saturday morning wheel-throwing pottery class near Indiranagar.",
            "avatar_color": "#0D9488",
        },
    ]

    for c in contacts:
        conn.execute(
            """
            INSERT INTO contacts
              (id, name, relation, language_name, language_code, speaker, cadence_days,
               last_called_date, city, birthday_md, favourite_topic, notes, avatar_color, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                c["id"], c["name"], c["relation"], c["language_name"], c["language_code"],
                c["speaker"], c["cadence_days"], c["last_called_date"], c["city"],
                c["birthday_md"], c["favourite_topic"], c["notes"], c["avatar_color"], now,
            ),
        )
        _index_fts(
            conn, "contact", c["id"], c["id"], c["name"],
            f"{c['name']} · {c['relation']} ({c['city']})",
            f"{c['language_name']} {c['favourite_topic']} {c['notes']}",
        )

    # Rich call history spread across 45 days for heatmap, charts & RAG
    call_seeds = [
        ("ct_amma", 5, 22, "Warm", "Counted seven new jasmine buds on the balcony; knee felt slightly stiff after the evening temple walk."),
        ("ct_amma", 9, 18, "Joyful", "Shared her mother's pepper rasam secret ratio over video while cooking lunch."),
        ("ct_amma", 14, 15, "Nostalgic", "Found an old photo album from our Mahabalipuram trip with sticky yellow tape."),
        ("ct_amma", 20, 26, "Warm", "Chatted about monsoon rains cooling down Mylapore and Appa's old radio songs."),
        ("ct_amma", 27, 19, "Gentle", "Slow Sunday catch-up; reminded me to soak almonds overnight."),
        ("ct_amma", 34, 24, "Joyful", "Hosted neighbours for evening filter coffee and showed off her curry leaf sapling."),
        ("ct_amma", 41, 20, "Warm", "Celebrated her friend's granddaughter scoring well in music exams."),

        ("ct_dadi", 4, 28, "Nostalgic", "Dadi set three jars of kagzi lemon pickle on the terrace; knees ached slightly in the morning breeze."),
        ("ct_dadi", 10, 32, "Warm", "Told the story of her very first train ride to Jaipur with a brass tiffin box."),
        ("ct_dadi", 18, 25, "Gentle", "Asked about my sleep schedule and told me to massage warm mustard oil on her knees before winter."),
        ("ct_dadi", 28, 30, "Joyful", "Laughed heartily remembering when my cousins hid the besan laddoo tin."),
        ("ct_dadi", 38, 22, "Warm", "Doctor said her blood pressure looks steady; walking fifteen minutes on the terrace daily."),

        ("ct_baba", 8, 24, "Thoughtful", "Finished re-reading Satyajit Ray essays; proud of his new brass-rimmed spectacles."),
        ("ct_baba", 15, 20, "Playful", "Debated the best Test match innings of the 90s over evening Darjeeling tea."),
        ("ct_baba", 23, 27, "Warm", "Fixed the squeaky bookshelf latch himself and sketched a plan for his study corner."),
        ("ct_baba", 33, 18, "Nostalgic", "Recalled listening to Rabindra Sangeet on Sunday mornings during power cuts."),
        ("ct_baba", 43, 21, "Thoughtful", "Recommended reading Feluda short stories again when work feels rushed."),

        ("ct_vikram", 6, 17, "Playful", "Unpacked his Pune kitchen boxes and planned a sunrise Sinhagad Fort trek with friends."),
        ("ct_vikram", 16, 14, "Joyful", "Sent photos of his new acoustic guitar strap and asked for chord tips."),
        ("ct_vikram", 29, 19, "Warm", "Celebrated finishing his first sprint at the new engineering team."),
        ("ct_vikram", 40, 12, "Playful", "Complained lovingly about finding the spiciest misal pav near Deccan."),

        ("ct_ananya", 11, 34, "Joyful", "Brainstormed lehenga colors and deep teal silk sarees for her sister's engagement in Hyderabad."),
        ("ct_ananya", 26, 29, "Nostalgic", "Laughed about our college canteen Irani chai runs and rainy bus stops."),

        ("ct_priya", 13, 21, "Warm", "Showed her first slightly wobbly stoneware mug from Saturday pottery class in Indiranagar."),
        ("ct_priya", 31, 25, "Joyful", "Planned a weekend drive to Mysore for dosas and the sandalwood soap store."),
    ]

    for idx, (cid, ago, dur, mood, summary) in enumerate(call_seeds):
        call_id = f"call_seed_{idx+1:02d}"
        cdate = days_ago_str(ago)
        ts = (datetime.now(timezone.utc) - timedelta(days=ago)).replace(microsecond=0).isoformat()
        conn.execute(
            """
            INSERT INTO call_logs (id, contact_id, duration_min, mood, summary, call_date, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (call_id, cid, dur, mood, summary, cdate, ts),
        )
        cname = _contact_name(conn, cid)
        _index_fts(
            conn, "call", call_id, cid, cname,
            f"Call with {cname} ({cdate})",
            f"{mood} {dur} min. {summary}",
        )

    # 3 saved postcards
    postcard_seeds = [
        (
            "pc_seed_1", "ct_amma",
            "Amma, I miss your morning filter coffee and your laugh. Call me when your feet are up tonight.",
            "அம்மா, உங்க காலை ஃபில்டர் காபியையும் சிரிப்பையும் ரொம்ப மிஸ் பண்றேன். இன்னைக்கு ராத்திரி ஓய்வெடுக்கும்போது எனக்கு போன் பண்ணுங்க.",
            "Amma, unga kaalai filter kaapiyaiyum sirippaiyum romba miss panren. Innaikku raathiri oyvedukkumbothu enakku phone pannunga.",
            "ta-IN", "Just checking in warmly",
            days_ago_str(5) + "T10:15:00+00:00",
        ),
        (
            "pc_seed_2", "ct_dadi",
            "Dadi, save one jar of lemon pickle for me! Thinking of your sunny terrace today.",
            "दादी, मेरे लिए नींबू के अचार का एक डिब्बा बचाकर रखना! आज आपकी धूप वाली छत बहुत याद आ रही है।",
            "Dadi, mere liye neembu ke achaar ka ek dibba bachakar rakhna! Aaj aapki dhoop wali chhat bahut yaad aa rahi hai.",
            "hi-IN", "Missing home and old memories",
            days_ago_str(4) + "T09:30:00+00:00",
        ),
        (
            "pc_seed_3", "ct_baba",
            "Baba, how are those new brass spectacles? Tell me what you're reading over tea this evening.",
            "বাবা, তোমার নতুন পিতলের চশমাটা কেমন লাগছে? আজ সন্ধেয় চায়ের সঙ্গে কী পড়ছ জানিও।",
            "Baba, tomar notun pitoler choshmata kemon lagche? Aaj sondhey chayer songe ki porcho janio.",
            "bn-IN", "Lazy weekend catch-up",
            days_ago_str(8) + "T17:00:00+00:00",
        ),
    ]
    for pid, cid, en, tr, roman, lang, occ, ts in postcard_seeds:
        conn.execute(
            """
            INSERT INTO postcards (id, contact_id, text_en, translated_text, transliterated_text, language_code, occasion, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (pid, cid, en, tr, roman, lang, occ, ts),
        )
        cname = _contact_name(conn, cid)
        _index_fts(conn, "postcard", pid, cid, cname, f"Postcard to {cname}", f"{en} {tr} {roman} {occ}")

    # 4 Polaroid memories
    mem_seeds = [
        (
            "mem_seed_1", "ct_amma", "Jasmine on the balcony",
            "The little jasmine creeper we planted last monsoon finally opened seven buds this morning! My knee was a little stiff after the walk, nothing warm turmeric milk won't fix.",
            "Seven jasmine buds bloomed on the balcony creeper; Amma's knee was mildly stiff after the walk.",
            "She excitedly counted seven new jasmine buds on the railing and promised to send a garland photo.",
            "Ask if the fragrance filled the kitchen this morning and how her knee feels today.",
            -1.4, TAPE_PALETTE[0], "call", "ta-IN", days_ago_str(5) + "T11:00:00+00:00",
        ),
        (
            "mem_seed_2", "ct_dadi", "Sun-cured lemon pickle",
            "Beta, I squeezed fresh kagzi lemons today with ajwain and black salt. My knees are a bit creaky in this cool wind, so I sat on the low stool while filling the jars.",
            "Dadi prepared three jars of kagzi lemon pickle on the terrace while resting her knees on a low stool.",
            "Dadi set three glass jars on the terrace wall to catch the afternoon sun and joked about hiding one for you.",
            "Ask how her knees are feeling this week and whether the pickle jars are ready to taste.",
            1.2, TAPE_PALETTE[1], "voice", "hi-IN", days_ago_str(4) + "T15:20:00+00:00",
        ),
        (
            "mem_seed_3", "ct_baba", "Brass spectacles & Feluda",
            "You should see these new frames, just like a 1970s Calcutta editor! I finished Ray's essays and started thinking about that small hill town trip we never took.",
            "Baba loves his new brass-rimmed spectacles and finished re-reading Satyajit Ray essays.",
            "Baba beamed over his new brass spectacles and said Ray's prose feels even sharper now.",
            "Ask which essay he'd recommend reading first and suggest planning a slow train trip together.",
            -0.8, TAPE_PALETTE[3], "voice", "bn-IN", days_ago_str(8) + "T18:10:00+00:00",
        ),
        (
            "mem_seed_4", "ct_priya", "First wobbly coffee mug",
            "Okay, don't laugh — the handle leaned slightly left, like it's waving hello! Still, drinking Indiranagar filter coffee out of my own clay mug felt weirdly magical.",
            "Priya glazed her first handmade stoneware coffee mug in Saturday pottery class.",
            "She laughed about the tilted handle on her very first clay mug and wants to glaze a matching pair for you.",
            "Ask to see the kiln-fired mug and pick a glazing color for yours.",
            1.5, TAPE_PALETTE[2], "call", "kn-IN", days_ago_str(13) + "T12:40:00+00:00",
        ),
    ]
    for mid, cid, title, transcript, translation, recap, follow_up, tilt, tape, src, lang, ts in mem_seeds:
        conn.execute(
            """
            INSERT INTO memories
              (id, contact_id, title, transcript, translation, recap, follow_up,
               tilt_deg, tape_color, source, language_code, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (mid, cid, title, transcript, translation, recap, follow_up, tilt, tape, src, lang, ts),
        )
        cname = _contact_name(conn, cid)
        _index_fts(
            conn, "memory", mid, cid, cname,
            title,
            f"{recap} {transcript} {translation} Follow-up: {follow_up}",
        )

    # 6 upcoming family birthdays / festivals / anniversaries / health check-ins
    occasion_seeds = [
        ("occ_1", "ct_dadi", "Dadi's Knee Physio Check-in", md_days_from_now(4), "health", "Ask if the warm mustard oil compress and afternoon terrace walk helped."),
        ("occ_2", "ct_amma", "Pongal / Family Harvest Call", md_days_from_now(11), "festival", "Send a spoken Tamil voice postcard early morning before she starts sweet pongal."),
        ("occ_3", "ct_amma", "Amma's Birthday", md_days_from_now(19), "birthday", "Plan a surprise video call with Vikram and Dadi joined in."),
        ("occ_4", "ct_vikram", "Vikram's Birthday", md_days_from_now(41), "birthday", "Send a playful Marathi postcard & order his favorite Pune bakery cake."),
        ("occ_5", "ct_ananya", "Sister's Engagement Celebration", md_days_from_now(54), "anniversary", "Record a warm Telugu good-luck voice note before the muhurtham."),
        ("occ_6", "ct_baba", "Poila Boishakh / Poetry Evening", md_days_from_now(72), "festival", "Read a short Tagore poem aloud together on video call."),
    ]
    for oid, cid, title, md, kind, rnote in occasion_seeds:
        conn.execute(
            """
            INSERT INTO occasions (id, contact_id, title, date_md, kind, reminder_note, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (oid, cid, title, md, kind, rnote, now),
        )
        cname = _contact_name(conn, cid)
        _index_fts(conn, "occasion", oid, cid, cname, title, f"{kind} {md} {rnote}")


# ── Row serializers ────────────────────────────────────────────────────────────

def _serialize_contact(row: sqlite3.Row, conn: sqlite3.Connection) -> dict[str, Any]:
    d = dict(row)
    cadence = compute_cadence(d.get("last_called_date"), d.get("cadence_days", 7))
    call_stats = conn.execute(
        "SELECT COUNT(*) AS cnt, COALESCE(SUM(duration_min), 0) AS mins FROM call_logs WHERE contact_id = ?",
        (d["id"],),
    ).fetchone()
    mem_cnt = conn.execute(
        "SELECT COUNT(*) AS cnt FROM memories WHERE contact_id = ?",
        (d["id"],),
    ).fetchone()["cnt"]
    last_call = conn.execute(
        "SELECT summary, mood, call_date, duration_min FROM call_logs WHERE contact_id = ? ORDER BY call_date DESC, created_at DESC LIMIT 1",
        (d["id"],),
    ).fetchone()
    d["cadence"] = cadence
    d["call_count"] = int(call_stats["cnt"])
    d["total_minutes"] = int(call_stats["mins"])
    d["memory_count"] = int(mem_cnt)
    d["last_call_summary"] = last_call["summary"] if last_call else d.get("notes", "")
    d["last_call_mood"] = last_call["mood"] if last_call else ""
    d["next_birthday_days"] = days_until_md(d.get("birthday_md"))
    return d


def _serialize_memory(row: sqlite3.Row, contact_map: dict[str, str]) -> dict[str, Any]:
    d = dict(row)
    d["contact_name"] = contact_map.get(d.get("contact_id") or "", "Family")
    d["date_label"] = (d.get("created_at") or "")[:10]
    return d


def _serialize_occasion(row: sqlite3.Row, contact_map: dict[str, dict[str, Any]]) -> dict[str, Any]:
    d = dict(row)
    c = contact_map.get(d.get("contact_id") or "")
    d["contact_name"] = c["name"] if c else "Whole Circle"
    d["language_code"] = c["language_code"] if c else "hi-IN"
    d["language_name"] = c["language_name"] if c else "Hindi"
    d["speaker"] = c["speaker"] if c else "priya"
    d["days_away"] = days_until_md(d.get("date_md"))
    return d


# ── Overview & Contacts CRUD ───────────────────────────────────────────────────

def get_overview() -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM contacts ORDER BY name ASC").fetchall()
        contacts = [_serialize_contact(r, conn) for r in rows]
        contacts.sort(key=lambda c: (-c["cadence"]["delta"], -c["cadence"]["ratio"], c["name"]))

        contact_names = {c["id"]: c["name"] for c in contacts}
        contact_full = {c["id"]: c for c in contacts}

        calls = [
            {**dict(r), "contact_name": contact_names.get(r["contact_id"], "Family")}
            for r in conn.execute("SELECT * FROM call_logs ORDER BY call_date DESC, created_at DESC LIMIT 20").fetchall()
        ]
        postcards = [
            {**dict(r), "contact_name": contact_names.get(r["contact_id"] or "", "Family")}
            for r in conn.execute("SELECT * FROM postcards ORDER BY created_at DESC LIMIT 25").fetchall()
        ]
        memories = [
            _serialize_memory(r, contact_names)
            for r in conn.execute("SELECT * FROM memories ORDER BY created_at DESC").fetchall()
        ]
        occasions = [
            _serialize_occasion(r, contact_full)
            for r in conn.execute("SELECT * FROM occasions").fetchall()
        ]
        occasions.sort(key=lambda o: (o["days_away"] if o["days_away"] is not None else 999, o["title"]))

        overdue = [c for c in contacts if c["cadence"]["status"] == "overdue"]
        due_soon = [c for c in contacts if c["cadence"]["status"] == "soon"]
        month_cutoff = days_ago_str(30)
        mins_30d = conn.execute(
            "SELECT COALESCE(SUM(duration_min), 0) FROM call_logs WHERE call_date >= ?", (month_cutoff,)
        ).fetchone()[0]
        calls_30d = conn.execute(
            "SELECT COUNT(*) FROM call_logs WHERE call_date >= ?", (month_cutoff,)
        ).fetchone()[0]
        cache_count = conn.execute("SELECT COUNT(*) FROM audio_cache").fetchone()[0]
        cache_hits_row = conn.execute("SELECT value FROM settings WHERE key = 'audio_cache_hits'").fetchone()

        return {
            "contacts": contacts,
            "recent_calls": calls,
            "postcards": postcards,
            "memories": memories,
            "occasions": occasions,
            "stats": {
                "circle_count": len(contacts),
                "overdue_count": len(overdue),
                "due_soon_count": len(due_soon),
                "memory_count": len(memories),
                "postcard_count": len(postcards),
                "occasion_count": len(occasions),
                "calls_30d": int(calls_30d),
                "minutes_30d": int(mins_30d),
                "audio_cache_entries": int(cache_count),
                "audio_cache_hits": int(cache_hits_row["value"]) if cache_hits_row else 0,
            },
            "next_urgent": contacts[0] if contacts else None,
            "next_occasion": occasions[0] if occasions else None,
        }


def list_contacts() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM contacts ORDER BY name ASC").fetchall()
        items = [_serialize_contact(r, conn) for r in rows]
        items.sort(key=lambda c: (-c["cadence"]["delta"], -c["cadence"]["ratio"], c["name"]))
        return items


def get_contact_detail(contact_id: str) -> Optional[dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
        if not row:
            return None
        c = _serialize_contact(row, conn)
        c["call_logs"] = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM call_logs WHERE contact_id = ? ORDER BY call_date DESC, created_at DESC LIMIT 20",
                (contact_id,),
            ).fetchall()
        ]
        c["memories"] = [
            _serialize_memory(r, {contact_id: c["name"]})
            for r in conn.execute(
                "SELECT * FROM memories WHERE contact_id = ? ORDER BY created_at DESC",
                (contact_id,),
            ).fetchall()
        ]
        c["postcards"] = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM postcards WHERE contact_id = ? ORDER BY created_at DESC",
                (contact_id,),
            ).fetchall()
        ]
        c["occasions"] = [
            _serialize_occasion(r, {contact_id: c})
            for r in conn.execute(
                "SELECT * FROM occasions WHERE contact_id = ? ORDER BY date_md ASC",
                (contact_id,),
            ).fetchall()
        ]
        return c


def create_contact(data: dict[str, Any]) -> dict[str, Any]:
    cid = new_id("ct")
    now = utc_now_iso()
    lang_code = data.get("language_code") or "hi-IN"
    if lang_code not in SUPPORTED_LANGUAGES:
        lang_code = "hi-IN"
    lang_name = data.get("language_name") or SUPPORTED_LANGUAGES[lang_code]
    colors = ["#EA580C", "#0F766E", "#B45309", "#E11D48", "#0D9488", "#C2410C"]
    color = data.get("avatar_color") or colors[hash(data.get("name", "")) % len(colors)]

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO contacts
              (id, name, relation, language_name, language_code, speaker, cadence_days,
               last_called_date, city, birthday_md, favourite_topic, notes, avatar_color, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cid,
                str(data["name"]).strip(),
                str(data.get("relation") or "Loved One").strip(),
                lang_name,
                lang_code,
                str(data.get("speaker") or "priya").strip().lower(),
                max(1, min(90, int(data.get("cadence_days") or 7))),
                str(data.get("last_called_date") or today_str())[:10],
                str(data.get("city") or "").strip(),
                str(data.get("birthday_md") or "").strip()[:5],
                str(data.get("favourite_topic") or "").strip(),
                str(data.get("notes") or "").strip(),
                color,
                now,
            ),
        )
        _index_fts(
            conn, "contact", cid, cid, str(data["name"]).strip(),
            f"{data['name']} · {data.get('relation') or 'Loved One'}",
            f"{lang_name} {data.get('city', '')} {data.get('favourite_topic', '')} {data.get('notes', '')}",
        )
        row = conn.execute("SELECT * FROM contacts WHERE id = ?", (cid,)).fetchone()
        return _serialize_contact(row, conn)


def update_contact(contact_id: str, patch: dict[str, Any]) -> Optional[dict[str, Any]]:
    allowed = {
        "name", "relation", "language_name", "language_code", "speaker", "cadence_days",
        "last_called_date", "city", "birthday_md", "favourite_topic", "notes", "avatar_color",
    }
    updates = {k: v for k, v in patch.items() if k in allowed and v is not None}
    if "language_code" in updates and updates["language_code"] in SUPPORTED_LANGUAGES:
        updates.setdefault("language_name", SUPPORTED_LANGUAGES[updates["language_code"]])
    if "cadence_days" in updates:
        updates["cadence_days"] = max(1, min(90, int(updates["cadence_days"])))
    if not updates:
        return get_contact_detail(contact_id)

    with get_conn() as conn:
        existing = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
        if not existing:
            return None
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(f"UPDATE contacts SET {set_clause} WHERE id = ?", [*updates.values(), contact_id])
        row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
        _index_fts(
            conn, "contact", contact_id, contact_id, row["name"],
            f"{row['name']} · {row['relation']} ({row['city']})",
            f"{row['language_name']} {row['favourite_topic']} {row['notes']}",
        )
        return _serialize_contact(row, conn)


def delete_contact(contact_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
        conn.execute("DELETE FROM family_fts WHERE contact_id = ?", (contact_id,))
        return cur.rowcount > 0


# ── Call Logs ──────────────────────────────────────────────────────────────────

def list_calls(contact_id: Optional[str] = None, limit: int = 40) -> list[dict[str, Any]]:
    with get_conn() as conn:
        cnames = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM contacts").fetchall()}
        if contact_id:
            rows = conn.execute(
                "SELECT * FROM call_logs WHERE contact_id = ? ORDER BY call_date DESC, created_at DESC LIMIT ?",
                (contact_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM call_logs ORDER BY call_date DESC, created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [{**dict(r), "contact_name": cnames.get(r["contact_id"], "Family")} for r in rows]


def log_call(
    contact_id: str,
    duration_min: int = 12,
    mood: str = "Warm",
    summary: str = "",
    call_date: Optional[str] = None,
    pin_polaroid: bool = True,
) -> dict[str, Any]:
    now = utc_now_iso()
    cdate = (call_date or today_str())[:10]
    call_id = new_id("call")
    dur = max(1, min(300, int(duration_min or 12)))
    clean_summary = (summary or "").strip() or "Warm catch-up call — felt good to hear their voice."

    with get_conn() as conn:
        c_row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
        if not c_row:
            raise ValueError("Contact not found")

        conn.execute(
            """
            INSERT INTO call_logs (id, contact_id, duration_min, mood, summary, call_date, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (call_id, contact_id, dur, mood.strip() or "Warm", clean_summary, cdate, now),
        )
        # Update last_called_date if newer or equal
        new_last = max(c_row["last_called_date"] or "", cdate)
        conn.execute(
            "UPDATE contacts SET last_called_date = ?, notes = ? WHERE id = ?",
            (new_last, clean_summary, contact_id),
        )
        _index_fts(
            conn, "call", call_id, contact_id, c_row["name"],
            f"Call with {c_row['name']} ({cdate})",
            f"{mood} {dur} min. {clean_summary}",
        )
        _index_fts(
            conn, "contact", contact_id, contact_id, c_row["name"],
            f"{c_row['name']} · {c_row['relation']} ({c_row['city']})",
            f"{c_row['language_name']} {c_row['favourite_topic']} {clean_summary}",
        )

        created_memory = None
        if pin_polaroid and summary and summary.strip():
            mem_id = new_id("mem")
            count_m = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            tilt = [-1.5, 1.2, -0.9, 1.4, -1.1, 0.8][count_m % 6]
            tape = TAPE_PALETTE[count_m % len(TAPE_PALETTE)]
            title = f"Catch-up with {c_row['name']}"
            recap = clean_summary if len(clean_summary) <= 180 else clean_summary[:177].rstrip() + "…"
            follow_up = f"Pick up this thread on your next call with {c_row['name']}."
            conn.execute(
                """
                INSERT INTO memories
                  (id, contact_id, title, transcript, translation, recap, follow_up,
                   tilt_deg, tape_color, source, language_code, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (mem_id, contact_id, title, clean_summary, clean_summary, recap, follow_up,
                 tilt, tape, "call", c_row["language_code"], now),
            )
            _index_fts(conn, "memory", mem_id, contact_id, c_row["name"], title, f"{recap} {follow_up}")
            m_row = conn.execute("SELECT * FROM memories WHERE id = ?", (mem_id,)).fetchone()
            created_memory = _serialize_memory(m_row, {contact_id: c_row["name"]})

        updated_c = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
        return {
            "call": {
                "id": call_id,
                "contact_id": contact_id,
                "contact_name": c_row["name"],
                "duration_min": dur,
                "mood": mood.strip() or "Warm",
                "summary": clean_summary,
                "call_date": cdate,
                "created_at": now,
            },
            "contact": _serialize_contact(updated_c, conn),
            "memory": created_memory,
        }


def delete_call(call_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM call_logs WHERE id = ?", (call_id,))
        _delete_fts(conn, call_id)
        return cur.rowcount > 0


# ── Postcards ──────────────────────────────────────────────────────────────────

def list_postcards(contact_id: Optional[str] = None, limit: int = 30) -> list[dict[str, Any]]:
    with get_conn() as conn:
        cnames = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM contacts").fetchall()}
        if contact_id:
            rows = conn.execute(
                "SELECT * FROM postcards WHERE contact_id = ? ORDER BY created_at DESC LIMIT ?",
                (contact_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM postcards ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [{**dict(r), "contact_name": cnames.get(r["contact_id"] or "", "Family")} for r in rows]


def save_postcard(
    contact_id: Optional[str],
    text_en: str,
    translated_text: str,
    transliterated_text: str,
    language_code: str,
    occasion: str = "Just checking in",
) -> dict[str, Any]:
    pid = new_id("pc")
    now = utc_now_iso()
    with get_conn() as conn:
        valid_cid = None
        cname = "Family"
        if contact_id:
            row = conn.execute("SELECT id, name FROM contacts WHERE id = ?", (contact_id,)).fetchone()
            if row:
                valid_cid = row["id"]
                cname = row["name"]
        conn.execute(
            """
            INSERT INTO postcards
              (id, contact_id, text_en, translated_text, transliterated_text, language_code, occasion, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (pid, valid_cid, text_en.strip(), translated_text.strip(), transliterated_text.strip(),
             language_code, occasion.strip(), now),
        )
        _index_fts(
            conn, "postcard", pid, valid_cid or "", cname,
            f"Postcard to {cname}",
            f"{text_en} {translated_text} {transliterated_text} {occasion}",
        )
        return {
            "id": pid,
            "contact_id": valid_cid,
            "contact_name": cname,
            "text_en": text_en.strip(),
            "translated_text": translated_text.strip(),
            "transliterated_text": transliterated_text.strip(),
            "language_code": language_code,
            "occasion": occasion.strip(),
            "created_at": now,
        }


def delete_postcard(postcard_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM postcards WHERE id = ?", (postcard_id,))
        _delete_fts(conn, postcard_id)
        return cur.rowcount > 0


# ── Polaroid Memories ──────────────────────────────────────────────────────────

def list_memories(contact_id: Optional[str] = None) -> list[dict[str, Any]]:
    with get_conn() as conn:
        cnames = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM contacts").fetchall()}
        if contact_id:
            rows = conn.execute(
                "SELECT * FROM memories WHERE contact_id = ? ORDER BY created_at DESC",
                (contact_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM memories ORDER BY created_at DESC").fetchall()
        return [_serialize_memory(r, cnames) for r in rows]


def create_memory(
    contact_id: Optional[str],
    title: str,
    transcript: str,
    translation: str,
    recap: str,
    follow_up: str,
    source: str = "voice",
    language_code: str = "hi-IN",
) -> dict[str, Any]:
    mid = new_id("mem")
    now = utc_now_iso()
    with get_conn() as conn:
        valid_cid = None
        cname = "Family"
        if contact_id:
            row = conn.execute("SELECT id, name FROM contacts WHERE id = ?", (contact_id,)).fetchone()
            if row:
                valid_cid = row["id"]
                cname = row["name"]
        count_m = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        tilt = [-1.6, 1.3, -0.9, 1.5, -1.2, 0.8][count_m % 6]
        tape = TAPE_PALETTE[count_m % len(TAPE_PALETTE)]

        conn.execute(
            """
            INSERT INTO memories
              (id, contact_id, title, transcript, translation, recap, follow_up,
               tilt_deg, tape_color, source, language_code, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (mid, valid_cid, title.strip(), transcript.strip(), translation.strip(),
             recap.strip(), follow_up.strip(), tilt, tape, source, language_code, now),
        )
        _index_fts(
            conn, "memory", mid, valid_cid or "", cname,
            title.strip(),
            f"{recap} {transcript} {translation} Follow-up: {follow_up}",
        )
        row = conn.execute("SELECT * FROM memories WHERE id = ?", (mid,)).fetchone()
        return _serialize_memory(row, {valid_cid or "": cname})


def delete_memory(memory_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        _delete_fts(conn, memory_id)
        return cur.rowcount > 0


# ── Occasions (Birthdays / Festivals / Anniversaries / Health) ────────────────

def list_occasions() -> list[dict[str, Any]]:
    with get_conn() as conn:
        cfull = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM contacts").fetchall()}
        rows = conn.execute("SELECT * FROM occasions").fetchall()
        items = [_serialize_occasion(r, cfull) for r in rows]
        items.sort(key=lambda o: (o["days_away"] if o["days_away"] is not None else 999, o["title"]))
        return items


def create_occasion(
    contact_id: Optional[str],
    title: str,
    date_md: str,
    kind: str = "festival",
    reminder_note: str = "",
) -> dict[str, Any]:
    oid = new_id("occ")
    now = utc_now_iso()
    clean_kind = kind if kind in ("birthday", "festival", "anniversary", "health") else "festival"
    with get_conn() as conn:
        cfull = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM contacts").fetchall()}
        valid_cid = contact_id if contact_id in cfull else None
        conn.execute(
            """
            INSERT INTO occasions (id, contact_id, title, date_md, kind, reminder_note, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (oid, valid_cid, title.strip(), date_md.strip()[:5], clean_kind, reminder_note.strip(), now),
        )
        cname = cfull[valid_cid]["name"] if valid_cid else "Whole Circle"
        _index_fts(conn, "occasion", oid, valid_cid or "", cname, title.strip(), f"{clean_kind} {date_md} {reminder_note}")
        row = conn.execute("SELECT * FROM occasions WHERE id = ?", (oid,)).fetchone()
        return _serialize_occasion(row, cfull)


def update_occasion(occasion_id: str, patch: dict[str, Any]) -> Optional[dict[str, Any]]:
    allowed = {"contact_id", "title", "date_md", "kind", "reminder_note"}
    updates = {k: v for k, v in patch.items() if k in allowed and v is not None}
    if "kind" in updates and updates["kind"] not in ("birthday", "festival", "anniversary", "health"):
        updates["kind"] = "festival"
    with get_conn() as conn:
        existing = conn.execute("SELECT * FROM occasions WHERE id = ?", (occasion_id,)).fetchone()
        if not existing:
            return None
        if updates:
            set_clause = ", ".join(f"{k} = ?" for k in updates)
            conn.execute(f"UPDATE occasions SET {set_clause} WHERE id = ?", [*updates.values(), occasion_id])
        cfull = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM contacts").fetchall()}
        row = conn.execute("SELECT * FROM occasions WHERE id = ?", (occasion_id,)).fetchone()
        cname = cfull[row["contact_id"]]["name"] if row["contact_id"] in cfull else "Whole Circle"
        _index_fts(conn, "occasion", occasion_id, row["contact_id"] or "", cname, row["title"], f"{row['kind']} {row['date_md']} {row['reminder_note']}")
        return _serialize_occasion(row, cfull)


def delete_occasion(occasion_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM occasions WHERE id = ?", (occasion_id,))
        _delete_fts(conn, occasion_id)
        return cur.rowcount > 0


# ── Audio Cache (SHA-256 lang|speaker|text) ────────────────────────────────────

def get_cached_audio(text: str, language_code: str, speaker: str) -> Optional[str]:
    key = audio_cache_key(text, language_code, speaker)
    with get_conn() as conn:
        row = conn.execute("SELECT audio_base64 FROM audio_cache WHERE cache_key = ?", (key,)).fetchone()
        if row:
            conn.execute(
                "UPDATE settings SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT) WHERE key = 'audio_cache_hits'"
            )
            return row["audio_base64"]
    return None


def put_cached_audio(text: str, language_code: str, speaker: str, audio_base64: str) -> None:
    key = audio_cache_key(text, language_code, speaker)
    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO audio_cache (id, cache_key, language_code, speaker, audio_base64, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (new_id("aud"), key, language_code, speaker, audio_base64, utc_now_iso()),
        )


# ── FTS5 Search & RAG Retrieval ────────────────────────────────────────────────

def search_family(query: str, limit: int = 16) -> list[dict[str, Any]]:
    q = (query or "").strip()
    if not q:
        return []
    tokens = [t for t in "".join(ch if ch.isalnum() else " " for ch in q).split() if len(t) >= 2]
    results: list[dict[str, Any]] = []

    with get_conn() as conn:
        if tokens:
            fts_query = " OR ".join(f"{t}*" for t in tokens[:8])
            try:
                rows = conn.execute(
                    """
                    SELECT entity_type, entity_id, contact_id, contact_name, title, content,
                           snippet(family_fts, 5, '<mark>', '</mark>', '…', 20) AS snippet,
                           bm25(family_fts) AS rank
                    FROM family_fts
                    WHERE family_fts MATCH ?
                    ORDER BY rank
                    LIMIT ?
                    """,
                    (fts_query, limit),
                ).fetchall()
                results = [dict(r) for r in rows]
            except sqlite3.OperationalError:
                results = []

        if not results:
            like = f"%{q}%"
            rows = conn.execute(
                """
                SELECT entity_type, entity_id, contact_id, contact_name, title, content,
                       substr(content, 1, 180) AS snippet, 0.0 AS rank
                FROM family_fts
                WHERE contact_name LIKE ? OR title LIKE ? OR content LIKE ?
                LIMIT ?
                """,
                (like, like, like, limit),
            ).fetchall()
            results = [dict(r) for r in rows]

    return results


# ── Analytics (16-week Heatmap, Minutes Bar, Relationship Balance) ────────────

def get_analytics() -> dict[str, Any]:
    with get_conn() as conn:
        contacts = [_serialize_contact(r, conn) for r in conn.execute("SELECT * FROM contacts").fetchall()]
        call_rows = conn.execute("SELECT * FROM call_logs ORDER BY call_date ASC").fetchall()

        # 16-week heatmap (112 days ending today)
        today = today_date()
        start_day = today - timedelta(days=111)
        day_counts: dict[str, int] = {}
        day_mins: dict[str, int] = {}
        for r in call_rows:
            d = r["call_date"]
            day_counts[d] = day_counts.get(d, 0) + 1
            day_mins[d] = day_mins.get(d, 0) + int(r["duration_min"] or 0)

        heatmap = []
        for i in range(112):
            cur = start_day + timedelta(days=i)
            ds = cur.strftime("%Y-%m-%d")
            cnt = day_counts.get(ds, 0)
            mins = day_mins.get(ds, 0)
            heatmap.append({
                "date": ds,
                "count": cnt,
                "minutes": mins,
                "weekday": cur.weekday(),
                "level": 0 if cnt == 0 else 1 if mins < 18 else 2 if mins < 28 else 3,
            })

        # Minutes per contact
        per_contact = sorted(
            [
                {
                    "id": c["id"],
                    "name": c["name"],
                    "relation": c["relation"],
                    "minutes": c["total_minutes"],
                    "calls": c["call_count"],
                    "color": c["avatar_color"],
                    "language_name": c["language_name"],
                    "status": c["cadence"]["status"],
                }
                for c in contacts
            ],
            key=lambda x: -x["minutes"],
        )

        # Relationship balance groups
        def _bucket(rel: str) -> str:
            r = (rel or "").lower()
            if any(k in r for k in ("mother", "father", "amma", "baba", "parent", "brother", "sister", "sibling")):
                return "Immediate Family"
            if any(k in r for k in ("grand", "dadi", "nani", "dada", "nana", "aunt", "uncle", "cousin")):
                return "Extended Family"
            return "Dear Friends"

        balance_map: dict[str, int] = {}
        for c in contacts:
            grp = _bucket(c["relation"])
            balance_map[grp] = balance_map.get(grp, 0) + max(c["total_minutes"], 1)
        balance_colors = {
            "Immediate Family": "#EA580C",
            "Extended Family": "#0F766E",
            "Dear Friends": "#E11D48",
        }
        relationship_balance = [
            {"label": k, "minutes": v, "color": balance_colors.get(k, "#B45309")}
            for k, v in balance_map.items()
        ]

        # Mood distribution
        mood_map: dict[str, int] = {}
        for r in call_rows:
            m = (r["mood"] or "Warm").strip()
            mood_map[m] = mood_map.get(m, 0) + 1
        moods = sorted([{"mood": k, "count": v} for k, v in mood_map.items()], key=lambda x: -x["count"])

        # Weekly streak (consecutive weeks with >=1 call)
        streak_weeks = 0
        for w in range(16):
            w_end = today - timedelta(days=w * 7)
            w_start = w_end - timedelta(days=6)
            has_call = any(
                w_start.strftime("%Y-%m-%d") <= r["call_date"] <= w_end.strftime("%Y-%m-%d")
                for r in call_rows
            )
            if has_call:
                streak_weeks += 1
            elif w > 0:
                break

        total_mins = sum(int(r["duration_min"] or 0) for r in call_rows)
        total_calls = len(call_rows)
        mem_cnt = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        pc_cnt = conn.execute("SELECT COUNT(*) FROM postcards").fetchone()[0]
        cache_cnt = conn.execute("SELECT COUNT(*) FROM audio_cache").fetchone()[0]
        cache_hits_row = conn.execute("SELECT value FROM settings WHERE key = 'audio_cache_hits'").fetchone()

        return {
            "summary": {
                "total_calls": total_calls,
                "total_minutes": total_mins,
                "avg_duration": round(total_mins / total_calls, 1) if total_calls else 0,
                "streak_weeks": streak_weeks,
                "memory_count": int(mem_cnt),
                "postcard_count": int(pc_cnt),
                "overdue_count": sum(1 for c in contacts if c["cadence"]["status"] == "overdue"),
                "on_track_count": sum(1 for c in contacts if c["cadence"]["status"] == "fresh"),
                "audio_cache_entries": int(cache_cnt),
                "audio_cache_hits": int(cache_hits_row["value"]) if cache_hits_row else 0,
            },
            "heatmap": heatmap,
            "minutes_by_contact": per_contact,
            "relationship_balance": relationship_balance,
            "moods": moods,
        }


# ── Exports ────────────────────────────────────────────────────────────────────

def export_markdown() -> str:
    data = get_overview()
    lines = [
        "---",
        "title: Sūtra Circle — Family Memory Scrapbook",
        f"exported_at: {today_str()}",
        f"circle_count: {data['stats']['circle_count']}",
        f"memories: {data['stats']['memory_count']}",
        f"postcards: {data['stats']['postcard_count']}",
        "---",
        "",
        "# Sūtra Circle — Family Memory Scrapbook",
        "",
        f"> Exported on **{today_str()}** · {data['stats']['circle_count']} loved ones · "
        f"{data['stats']['calls_30d']} calls ({data['stats']['minutes_30d']} min) in the last 30 days.",
        "",
        "## Your Circle",
        "",
    ]
    for c in data["contacts"]:
        cad = c["cadence"]
        lines.extend([
            f"### {c['name']} ({c['relation']})",
            f"- **City:** {c['city'] or '—'} · **Language:** {c['language_name']} (`{c['language_code']}`) · **Voice:** `{c['speaker']}`",
            f"- **Cadence:** Every {c['cadence_days']} days · Last called: `{c['last_called_date']}` ({cad['label']})",
            f"- **Favourite topics:** {c['favourite_topic'] or '—'}",
            f"- **Notes:** {c['notes'] or '—'}",
            "",
        ])

    lines.extend(["## Voice Memory Jar (Polaroids)", ""])
    for m in data["memories"]:
        lines.extend([
            f"### 📸 {m['title']} — *{m['contact_name']}* ({m['date_label']})",
            f"- **Recap:** {m['recap']}",
            f"- **Transcript:** {m['transcript']}",
            f"- **Next call whisper:** {m['follow_up']}",
            "",
        ])

    lines.extend(["## Saved Postcards", ""])
    for p in data["postcards"]:
        lines.extend([
            f"### ✉ To {p['contact_name']} (`{p['language_code']}` · {p['occasion']})",
            f"> {p['translated_text']}",
            f"> *{p['transliterated_text']}*",
            f"- English: {p['text_en']}",
            "",
        ])

    lines.extend(["## Upcoming Occasions", ""])
    for o in data["occasions"]:
        lines.append(f"- **{o['date_md']}** — **{o['title']}** ({o['kind']}, {o['contact_name']}): {o['reminder_note']}")

    lines.append("")
    return "\n".join(lines)


def export_csv() -> str:
    calls = list_calls(limit=500)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["call_id", "call_date", "contact_name", "contact_id", "duration_min", "mood", "summary"])
    for c in calls:
        writer.writerow([
            c["id"], c["call_date"], c["contact_name"], c["contact_id"],
            c["duration_min"], c["mood"], c["summary"],
        ])
    return buf.getvalue()
