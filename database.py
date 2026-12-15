import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "orphanage.db"

CATEGORIES = [
    "Food & Groceries",
    "Clothing & Shoes",
    "Toiletries & Hygiene",
    "School Supplies & Books",
    "Medical & Health",
    "Cash / Financial",
    "Household & Bedding",
    "Toys & Recreation",
    "Other",
]


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS orphanage_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                home_name TEXT NOT NULL DEFAULT 'Our Children''s Home',
                founder_name TEXT NOT NULL DEFAULT 'The Founder',
                founder_title TEXT NOT NULL DEFAULT 'Founder & Director',
                kids_count TEXT NOT NULL DEFAULT '230+',
                address TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL DEFAULT '',
                mission TEXT NOT NULL DEFAULT 'Providing a loving home, care, nutrition, and education for over 230 children.',
                sign_off TEXT NOT NULL DEFAULT 'With heartfelt gratitude,',
                ollama_url TEXT NOT NULL DEFAULT 'http://localhost:11434',
                ollama_model TEXT NOT NULL DEFAULT 'qwen2.5:3b',
                whisper_model TEXT NOT NULL DEFAULT 'base',
                letterhead_config TEXT NOT NULL DEFAULT '',
                access_pin TEXT NOT NULL DEFAULT '',
                website TEXT NOT NULL DEFAULT '',
                motto TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS donations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                received_date TEXT NOT NULL,
                donor_name TEXT NOT NULL,
                donor_org TEXT NOT NULL DEFAULT '',
                donor_phone TEXT NOT NULL DEFAULT '',
                donor_email TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                raw_transcript TEXT NOT NULL DEFAULT '',
                thank_you_sent INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS donation_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                donation_id INTEGER NOT NULL,
                item_name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'Other',
                quantity REAL NOT NULL DEFAULT 1,
                unit TEXT NOT NULL DEFAULT 'pcs',
                notes TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (donation_id) REFERENCES donations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS letter_samples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                letter_type TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS generated_letters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                letter_type TEXT NOT NULL,
                recipient_name TEXT NOT NULL DEFAULT '',
                recipient_org TEXT NOT NULL DEFAULT '',
                donation_id INTEGER,
                prompt_notes TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (donation_id) REFERENCES donations(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS newsletters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_label TEXT NOT NULL DEFAULT '',
                topic TEXT NOT NULL DEFAULT '',
                subtitle TEXT NOT NULL DEFAULT '',
                theme TEXT NOT NULL DEFAULT 'vhh_royal',
                sections_json TEXT NOT NULL DEFAULT '[]',
                closing_note TEXT NOT NULL DEFAULT '',
                prompt_notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            """
        )
        # Ensure singleton profile exists
        row = conn.execute("SELECT id FROM orphanage_profile WHERE id = 1").fetchone()
        if not row:
            conn.execute(
                "INSERT INTO orphanage_profile (id, updated_at) VALUES (1, ?)",
                (datetime.now().isoformat(timespec="seconds"),),
            )
        # Migrate existing DBs to include letterhead_config if missing
        cols = {r[1] for r in conn.execute("PRAGMA table_info(orphanage_profile)").fetchall()}
        if "letterhead_config" not in cols:
            conn.execute("ALTER TABLE orphanage_profile ADD COLUMN letterhead_config TEXT NOT NULL DEFAULT ''")
        if "access_pin" not in cols:
            conn.execute("ALTER TABLE orphanage_profile ADD COLUMN access_pin TEXT NOT NULL DEFAULT ''")
        if "website" not in cols:
            conn.execute("ALTER TABLE orphanage_profile ADD COLUMN website TEXT NOT NULL DEFAULT ''")
        if "motto" not in cols:
            conn.execute("ALTER TABLE orphanage_profile ADD COLUMN motto TEXT NOT NULL DEFAULT ''")


def get_profile() -> Dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM orphanage_profile WHERE id = 1").fetchone()
        return dict(row) if row else {}


def update_profile(data: Dict[str, Any]) -> Dict[str, Any]:
    allowed = {
        "home_name",
        "founder_name",
        "founder_title",
        "kids_count",
        "address",
        "phone",
        "email",
        "mission",
        "sign_off",
        "ollama_url",
        "ollama_model",
        "whisper_model",
        "letterhead_config",
        "access_pin",
        "website",
        "motto",
    }
    updates = {k: str(v).strip() for k, v in data.items() if k in allowed and v is not None}
    if not updates:
        return get_profile()

    updates["updated_at"] = datetime.now().isoformat(timespec="seconds")
    set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
    values = list(updates.values())

    with get_conn() as conn:
        conn.execute(f"UPDATE orphanage_profile SET {set_clause} WHERE id = 1", values)
    return get_profile()


def create_donation(payload: Dict[str, Any]) -> Dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    received_date = (payload.get("received_date") or datetime.now().strftime("%Y-%m-%d")).strip()
    donor_name = (payload.get("donor_name") or "Anonymous Visitor").strip()
    donor_org = (payload.get("donor_org") or "").strip()
    donor_phone = (payload.get("donor_phone") or "").strip()
    donor_email = (payload.get("donor_email") or "").strip()
    notes = (payload.get("notes") or "").strip()
    raw_transcript = (payload.get("raw_transcript") or "").strip()
    items = payload.get("items") or []

    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO donations (
                received_date, donor_name, donor_org, donor_phone, donor_email,
                notes, raw_transcript, thank_you_sent, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                received_date,
                donor_name,
                donor_org,
                donor_phone,
                donor_email,
                notes,
                raw_transcript,
                now,
            ),
        )
        donation_id = cur.lastrowid
        for item in items:
            item_name = str(item.get("item_name") or "").strip()
            if not item_name:
                continue
            category = str(item.get("category") or "Other").strip() or "Other"
            try:
                quantity = float(item.get("quantity", 1))
            except (TypeError, ValueError):
                quantity = 1.0
            unit = str(item.get("unit") or "pcs").strip() or "pcs"
            item_notes = str(item.get("notes") or "").strip()
            conn.execute(
                """
                INSERT INTO donation_items (donation_id, item_name, category, quantity, unit, notes)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (donation_id, item_name, category, quantity, unit, item_notes),
            )
    return get_donation(donation_id)


def get_donation(donation_id: int) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM donations WHERE id = ?", (donation_id,)).fetchone()
        if not row:
            return None
        donation = dict(row)
        items = conn.execute(
            "SELECT * FROM donation_items WHERE donation_id = ? ORDER BY id ASC",
            (donation_id,),
        ).fetchall()
        donation["items"] = [dict(i) for i in items]
        return donation


def list_donations(
    search: str = "",
    category: str = "",
    date_from: str = "",
    date_to: str = "",
    thank_you: str = "",
) -> List[Dict[str, Any]]:
    clauses = ["1=1"]
    params: List[Any] = []

    if date_from:
        clauses.append("d.received_date >= ?")
        params.append(date_from)
    if date_to:
        clauses.append("d.received_date <= ?")
        params.append(date_to)
    if thank_you in ("0", "1"):
        clauses.append("d.thank_you_sent = ?")
        params.append(int(thank_you))
    if category:
        clauses.append(
            "EXISTS (SELECT 1 FROM donation_items di WHERE di.donation_id = d.id AND di.category = ?)"
        )
        params.append(category)
    if search:
        like = f"%{search.strip()}%"
        clauses.append(
            """(
                d.donor_name LIKE ? OR d.donor_org LIKE ? OR d.notes LIKE ?
                OR EXISTS (
                    SELECT 1 FROM donation_items di
                    WHERE di.donation_id = d.id AND (di.item_name LIKE ? OR di.notes LIKE ?)
                )
            )"""
        )
        params.extend([like, like, like, like, like])

    where_sql = " AND ".join(clauses)
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT d.* FROM donations d WHERE {where_sql} ORDER BY d.received_date DESC, d.id DESC",
            params,
        ).fetchall()
        result = []
        for row in rows:
            d = dict(row)
            items = conn.execute(
                "SELECT * FROM donation_items WHERE donation_id = ? ORDER BY id ASC",
                (d["id"],),
            ).fetchall()
            d["items"] = [dict(i) for i in items]
            result.append(d)
        return result


def update_donation(donation_id: int, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    existing = get_donation(donation_id)
    if not existing:
        return None

    with get_conn() as conn:
        conn.execute(
            """
            UPDATE donations
            SET received_date = ?, donor_name = ?, donor_org = ?,
                donor_phone = ?, donor_email = ?, notes = ?, raw_transcript = ?, thank_you_sent = ?
            WHERE id = ?
            """,
            (
                (payload.get("received_date") or existing["received_date"]).strip(),
                (payload.get("donor_name") or existing["donor_name"]).strip(),
                (payload.get("donor_org") if payload.get("donor_org") is not None else existing["donor_org"]).strip(),
                (payload.get("donor_phone") if payload.get("donor_phone") is not None else existing["donor_phone"]).strip(),
                (payload.get("donor_email") if payload.get("donor_email") is not None else existing["donor_email"]).strip(),
                (payload.get("notes") if payload.get("notes") is not None else existing["notes"]).strip(),
                (payload.get("raw_transcript") if payload.get("raw_transcript") is not None else existing["raw_transcript"]).strip(),
                int(bool(payload.get("thank_you_sent", existing["thank_you_sent"]))),
                donation_id,
            ),
        )
        if "items" in payload and isinstance(payload["items"], list):
            conn.execute("DELETE FROM donation_items WHERE donation_id = ?", (donation_id,))
            for item in payload["items"]:
                item_name = str(item.get("item_name") or "").strip()
                if not item_name:
                    continue
                category = str(item.get("category") or "Other").strip() or "Other"
                try:
                    quantity = float(item.get("quantity", 1))
                except (TypeError, ValueError):
                    quantity = 1.0
                unit = str(item.get("unit") or "pcs").strip() or "pcs"
                item_notes = str(item.get("notes") or "").strip()
                conn.execute(
                    """
                    INSERT INTO donation_items (donation_id, item_name, category, quantity, unit, notes)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (donation_id, item_name, category, quantity, unit, item_notes),
                )
    return get_donation(donation_id)


def set_thank_you_status(donation_id: int, sent: bool) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        conn.execute(
            "UPDATE donations SET thank_you_sent = ? WHERE id = ?",
            (1 if sent else 0, donation_id),
        )
    return get_donation(donation_id)


def delete_donation(donation_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM donations WHERE id = ?", (donation_id,))
        return cur.rowcount > 0


def get_donation_stats(
    date_from: str = "",
    date_to: str = "",
) -> Dict[str, Any]:
    donations = list_donations(date_from=date_from, date_to=date_to)
    total_visits = len(donations)
    pending_thank_you = sum(1 for d in donations if not d["thank_you_sent"])
    unique_donors = len({(d["donor_name"] or "").strip().lower() for d in donations if d["donor_name"]})
    total_item_entries = sum(len(d["items"]) for d in donations)

    by_category: Dict[str, int] = {}
    for d in donations:
        for item in d["items"]:
            cat = item["category"] or "Other"
            by_category[cat] = by_category.get(cat, 0) + 1

    return {
        "total_visits": total_visits,
        "unique_donors": unique_donors,
        "total_item_entries": total_item_entries,
        "pending_thank_you": pending_thank_you,
        "by_category": by_category,
    }


# --- Letter Samples (Style Reference Library) ---

def list_letter_samples(letter_type: str = "") -> List[Dict[str, Any]]:
    with get_conn() as conn:
        if letter_type:
            rows = conn.execute(
                "SELECT * FROM letter_samples WHERE letter_type = ? ORDER BY id DESC",
                (letter_type,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM letter_samples ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


def create_letter_sample(letter_type: str, title: str, content: str) -> Dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO letter_samples (letter_type, title, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (letter_type.strip(), title.strip(), content.strip(), now),
        )
        row = conn.execute("SELECT * FROM letter_samples WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


def delete_letter_sample(sample_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM letter_samples WHERE id = ?", (sample_id,))
        return cur.rowcount > 0


# --- Generated Letters History ---

def list_generated_letters() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM generated_letters ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


def get_generated_letter(letter_id: int) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM generated_letters WHERE id = ?", (letter_id,)).fetchone()
        return dict(row) if row else None


def save_generated_letter(payload: Dict[str, Any]) -> Dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    donation_id = payload.get("donation_id")
    if donation_id in ("", 0, "0"):
        donation_id = None
    elif donation_id is not None:
        donation_id = int(donation_id)

    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO generated_letters (
                letter_type, recipient_name, recipient_org, donation_id,
                prompt_notes, subject, body, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                (payload.get("letter_type") or "appreciation").strip(),
                (payload.get("recipient_name") or "").strip(),
                (payload.get("recipient_org") or "").strip(),
                donation_id,
                (payload.get("prompt_notes") or "").strip(),
                (payload.get("subject") or "").strip(),
                (payload.get("body") or "").strip(),
                now,
            ),
        )
        letter_id = cur.lastrowid
        # If linked to a donation and it's an appreciation letter, optionally mark thank-you sent
        if donation_id and payload.get("mark_thank_you_sent"):
            conn.execute("UPDATE donations SET thank_you_sent = 1 WHERE id = ?", (donation_id,))
        row = conn.execute("SELECT * FROM generated_letters WHERE id = ?", (letter_id,)).fetchone()
        return dict(row)


def update_generated_letter(letter_id: int, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    existing = get_generated_letter(letter_id)
    if not existing:
        return None
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE generated_letters
            SET recipient_name = ?, recipient_org = ?, subject = ?, body = ?
            WHERE id = ?
            """,
            (
                (payload.get("recipient_name") if payload.get("recipient_name") is not None else existing["recipient_name"]).strip(),
                (payload.get("recipient_org") if payload.get("recipient_org") is not None else existing["recipient_org"]).strip(),
                (payload.get("subject") if payload.get("subject") is not None else existing["subject"]).strip(),
                (payload.get("body") if payload.get("body") is not None else existing["body"]).strip(),
                letter_id,
            ),
        )
    return get_generated_letter(letter_id)


def delete_generated_letter(letter_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM generated_letters WHERE id = ?", (letter_id,))
        return cur.rowcount > 0


# --- Newsletters History ---

def list_newsletters() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM newsletters ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


def get_newsletter(newsletter_id: int) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM newsletters WHERE id = ?", (newsletter_id,)).fetchone()
        return dict(row) if row else None


def save_newsletter(payload: Dict[str, Any]) -> Dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO newsletters (
                issue_label, topic, subtitle, theme, sections_json, closing_note, prompt_notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                (payload.get("issue_label") or "").strip(),
                (payload.get("topic") or "").strip(),
                (payload.get("subtitle") or "").strip(),
                (payload.get("theme") or "vhh_royal").strip(),
                (payload.get("sections_json") or "[]").strip(),
                (payload.get("closing_note") or "").strip(),
                (payload.get("prompt_notes") or "").strip(),
                now,
            ),
        )
        row = conn.execute("SELECT * FROM newsletters WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


def delete_newsletter(newsletter_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM newsletters WHERE id = ?", (newsletter_id,))
        return cur.rowcount > 0
