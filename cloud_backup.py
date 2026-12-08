import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
CLOUD_CONFIG_PATH = DATA_DIR / "cloud_config.json"


def _normalize_dsn(raw: str) -> str:
    """Accepts either a plain postgresql:// URL or a pasted `psql 'postgresql://...'` command."""
    s = (raw or "").strip()
    if s.lower().startswith("psql "):
        s = s[5:].strip()
    if (s.startswith("'") and s.endswith("'")) or (s.startswith('"') and s.endswith('"')):
        s = s[1:-1].strip()
    return s


def mask_dsn(dsn: str) -> str:
    """Returns a safe display version hiding the password."""
    if not dsn:
        return ""
    return re.sub(r"://([^:]+):([^@]+)@", r"://\1:****@", dsn)


def get_cloud_config() -> Dict[str, Any]:
    if not CLOUD_CONFIG_PATH.exists():
        return {"neon_url": "", "last_sync_at": "", "last_sync_status": ""}
    try:
        data = json.loads(CLOUD_CONFIG_PATH.read_text(encoding="utf-8"))
        return {
            "neon_url": data.get("neon_url", ""),
            "last_sync_at": data.get("last_sync_at", ""),
            "last_sync_status": data.get("last_sync_status", ""),
        }
    except Exception:
        return {"neon_url": "", "last_sync_at": "", "last_sync_status": ""}


def get_safe_cloud_config() -> Dict[str, Any]:
    cfg = get_cloud_config()
    dsn = cfg.get("neon_url", "")
    return {
        "configured": bool(dsn),
        "masked_url": mask_dsn(dsn),
        "last_sync_at": cfg.get("last_sync_at", ""),
        "last_sync_status": cfg.get("last_sync_status", ""),
    }


def save_cloud_config(neon_url: Optional[str] = None, last_sync_at: Optional[str] = None, last_sync_status: Optional[str] = None) -> Dict[str, Any]:
    cfg = get_cloud_config()
    if neon_url is not None:
        cfg["neon_url"] = _normalize_dsn(neon_url)
    if last_sync_at is not None:
        cfg["last_sync_at"] = last_sync_at
    if last_sync_status is not None:
        cfg["last_sync_status"] = last_sync_status
    CLOUD_CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return get_safe_cloud_config()


def _connect(dsn: str):
    if not dsn:
        raise RuntimeError("No Neon database URL configured yet. Paste your Neon connection string in Tab 4 first.")
    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError(
            "Cloud backup driver (psycopg) is not installed. Run: .venv\\Scripts\\pip install psycopg[binary]"
        ) from exc
    return psycopg.connect(dsn, connect_timeout=12)


def _ensure_tables(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS home_helper_snapshots (
                id SERIAL PRIMARY KEY,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                home_name TEXT NOT NULL DEFAULT '',
                donations_count INTEGER NOT NULL DEFAULT 0,
                letters_count INTEGER NOT NULL DEFAULT 0,
                size_bytes INTEGER NOT NULL DEFAULT 0,
                note TEXT NOT NULL DEFAULT '',
                zip_data BYTEA NOT NULL
            );

            CREATE TABLE IF NOT EXISTS home_helper_donations_mirror (
                local_id INTEGER PRIMARY KEY,
                received_date TEXT,
                donor_name TEXT,
                donor_org TEXT,
                donor_phone TEXT,
                items_summary TEXT,
                notes TEXT,
                thank_you_sent BOOLEAN,
                synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );

            CREATE TABLE IF NOT EXISTS home_helper_letters_mirror (
                local_id INTEGER PRIMARY KEY,
                letter_type TEXT,
                recipient_name TEXT,
                recipient_org TEXT,
                subject TEXT,
                body TEXT,
                created_at TEXT,
                synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
    conn.commit()


def test_connection(override_url: Optional[str] = None) -> Dict[str, Any]:
    dsn = _normalize_dsn(override_url) if override_url else get_cloud_config().get("neon_url", "")
    with _connect(dsn) as conn:
        _ensure_tables(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM home_helper_snapshots")
            count = cur.fetchone()[0]
    return {"ok": True, "snapshots_count": count, "masked_url": mask_dsn(dsn)}


def push_backup_to_neon(
    zip_bytes: bytes,
    profile: Dict[str, Any],
    donations: List[Dict[str, Any]],
    letters: List[Dict[str, Any]],
    note: str = "",
) -> Dict[str, Any]:
    dsn = get_cloud_config().get("neon_url", "")
    home_name = profile.get("home_name") or "Home Helper"

    with _connect(dsn) as conn:
        _ensure_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO home_helper_snapshots (
                    home_name, donations_count, letters_count, size_bytes, note, zip_data
                ) VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id, created_at
                """,
                (
                    home_name,
                    len(donations),
                    len(letters),
                    len(zip_bytes),
                    note.strip(),
                    zip_bytes,
                ),
            )
            snap_id, created_at = cur.fetchone()

            # Keep latest 25 snapshots so Neon free tier storage stays tiny forever
            cur.execute(
                """
                DELETE FROM home_helper_snapshots
                WHERE id NOT IN (
                    SELECT id FROM home_helper_snapshots ORDER BY id DESC LIMIT 25
                )
                """
            )

            # Update readable mirror tables so records can also be browsed inside Neon Console
            cur.execute("TRUNCATE TABLE home_helper_donations_mirror")
            for d in donations:
                items_str = ", ".join(
                    f"{int(i['quantity']) if float(i['quantity']).is_integer() else i['quantity']} {i['unit']} {i['item_name']}"
                    for i in (d.get("items") or [])
                )
                cur.execute(
                    """
                    INSERT INTO home_helper_donations_mirror (
                        local_id, received_date, donor_name, donor_org, donor_phone,
                        items_summary, notes, thank_you_sent
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        d["id"],
                        d["received_date"],
                        d["donor_name"],
                        d["donor_org"],
                        d["donor_phone"],
                        items_str,
                        d["notes"],
                        bool(d["thank_you_sent"]),
                    ),
                )

            cur.execute("TRUNCATE TABLE home_helper_letters_mirror")
            for l in letters:
                cur.execute(
                    """
                    INSERT INTO home_helper_letters_mirror (
                        local_id, letter_type, recipient_name, recipient_org, subject, body, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        l["id"],
                        l["letter_type"],
                        l["recipient_name"],
                        l["recipient_org"],
                        l["subject"],
                        l["body"],
                        l["created_at"],
                    ),
                )
        conn.commit()

    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    save_cloud_config(last_sync_at=ts, last_sync_status=f"Synced snapshot #{snap_id} ({len(zip_bytes) // 1024} KB)")
    return {
        "ok": True,
        "snapshot_id": snap_id,
        "created_at": str(created_at),
        "size_bytes": len(zip_bytes),
        "donations_count": len(donations),
        "letters_count": len(letters),
    }


def list_neon_snapshots(limit: int = 10) -> List[Dict[str, Any]]:
    dsn = get_cloud_config().get("neon_url", "")
    with _connect(dsn) as conn:
        _ensure_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, created_at, home_name, donations_count, letters_count, size_bytes, note
                FROM home_helper_snapshots
                ORDER BY id DESC
                LIMIT %s
                """,
                (limit,),
            )
            rows = cur.fetchall()
    return [
        {
            "id": r[0],
            "created_at": r[1].strftime("%Y-%m-%d %H:%M UTC") if hasattr(r[1], "strftime") else str(r[1]),
            "home_name": r[2],
            "donations_count": r[3],
            "letters_count": r[4],
            "size_kb": round((r[5] or 0) / 1024, 1),
            "note": r[6],
        }
        for r in rows
    ]


def fetch_neon_snapshot_zip(snapshot_id: Optional[int] = None) -> Dict[str, Any]:
    dsn = get_cloud_config().get("neon_url", "")
    with _connect(dsn) as conn:
        _ensure_tables(conn)
        with conn.cursor() as cur:
            if snapshot_id:
                cur.execute(
                    "SELECT id, created_at, zip_data FROM home_helper_snapshots WHERE id = %s",
                    (snapshot_id,),
                )
            else:
                cur.execute(
                    "SELECT id, created_at, zip_data FROM home_helper_snapshots ORDER BY id DESC LIMIT 1"
                )
            row = cur.fetchone()
    if not row:
        raise RuntimeError("No cloud backup snapshot found in Neon yet.")
    return {
        "id": row[0],
        "created_at": str(row[1]),
        "zip_bytes": bytes(row[2]),
    }
