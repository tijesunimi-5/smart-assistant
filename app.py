import hashlib
import hmac
import io
import shutil
import socket
import sqlite3
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import cloud_backup
import database as db
import exporter
import llm
import transcriber

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
UPLOADS_DIR = BASE_DIR / "uploads"
DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _find_letterhead_path() -> Optional[Path]:
    for ext in ALLOWED_IMAGE_EXTS:
        p = DATA_DIR / f"letterhead{ext}"
        if p.exists():
            return p
    return None


def _find_logo_path() -> Optional[Path]:
    for ext in ALLOWED_IMAGE_EXTS:
        p = DATA_DIR / f"logo{ext}"
        if p.exists():
            return p
    return None

app = FastAPI(title="Home Helper — Orphanage AI Assistant")

db.init_db()

AUTH_COOKIE_NAME = "hh_auth"
PUBLIC_API_PATHS = {"/api/auth/status", "/api/auth/login", "/api/auth/logout"}


def _compute_pin_token(pin: str) -> str:
    return hashlib.sha256(f"home-helper-pin-v1::{pin}".encode("utf-8")).hexdigest()


def _is_authenticated(request: Request) -> bool:
    profile = db.get_profile()
    pin = (profile.get("access_pin") or "").strip()
    if not pin:
        return True
    cookie_val = request.cookies.get(AUTH_COOKIE_NAME, "")
    expected = _compute_pin_token(pin)
    return hmac.compare_digest(cookie_val, expected)


@app.middleware("http")
async def pin_auth_middleware(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and path not in PUBLIC_API_PATHS:
        if not _is_authenticated(request):
            return JSONResponse(status_code=401, content={"detail": "PIN required", "locked": True})
    return await call_next(request)


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


# --- Pydantic Schemas ---

class DonationItemIn(BaseModel):
    item_name: str
    category: str = "Other"
    quantity: float = 1
    unit: str = "pcs"
    notes: str = ""


class DonationIn(BaseModel):
    received_date: Optional[str] = None
    donor_name: str = "Anonymous Visitor"
    donor_org: str = ""
    donor_phone: str = ""
    donor_email: str = ""
    notes: str = ""
    raw_transcript: str = ""
    thank_you_sent: Optional[bool] = False
    items: List[DonationItemIn] = []


class ExtractRequest(BaseModel):
    transcript: str


class LetterDraftRequest(BaseModel):
    letter_type: str = "appreciation"
    prompt_notes: str
    recipient_name: str = ""
    recipient_org: str = ""
    donation_id: Optional[int] = None
    writing_style: str = "auto"
    previous_draft: str = ""


class LetterSaveRequest(BaseModel):
    letter_type: str = "appreciation"
    recipient_name: str = ""
    recipient_org: str = ""
    donation_id: Optional[int] = None
    prompt_notes: str = ""
    subject: str = ""
    body: str
    mark_thank_you_sent: bool = False


class LetterSampleIn(BaseModel):
    letter_type: str = "appreciation"
    title: str
    content: str


class ThankYouUpdate(BaseModel):
    sent: bool


class NarrativeReportRequest(BaseModel):
    date_from: str = ""
    date_to: str = ""
    category: str = ""
    search: str = ""


class PinLoginRequest(BaseModel):
    pin: str


# --- Auth / Optional PIN Lock ---

@app.get("/api/auth/status")
def api_auth_status(request: Request):
    profile = db.get_profile()
    pin_enabled = bool((profile.get("access_pin") or "").strip())
    return {
        "pin_enabled": pin_enabled,
        "authenticated": _is_authenticated(request),
        "home_name": profile.get("home_name") or "Home Helper",
    }


@app.post("/api/auth/login")
def api_auth_login(req: PinLoginRequest, response: Response):
    profile = db.get_profile()
    saved_pin = (profile.get("access_pin") or "").strip()
    if not saved_pin:
        return {"ok": True}
    if not hmac.compare_digest(req.pin.strip(), saved_pin):
        raise HTTPException(status_code=401, detail="Incorrect PIN. Please try again.")
    token = _compute_pin_token(saved_pin)
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        max_age=90 * 24 * 3600,
        httponly=True,
        samesite="lax",
    )
    return {"ok": True}


@app.post("/api/auth/logout")
def api_auth_logout(response: Response):
    response.delete_cookie(AUTH_COOKIE_NAME)
    return {"ok": True}


def _safe_profile(profile: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(profile)
    out["pin_enabled"] = bool((out.pop("access_pin", "") or "").strip())
    return out


# --- Health & System Status ---

@app.get("/api/status")
async def api_status():
    profile = db.get_profile()
    ollama_info = await llm.check_ollama_status(profile.get("ollama_url") or "http://localhost:11434")
    return {
        "ok": True,
        "local_ip": get_local_ip(),
        "categories": db.CATEGORIES,
        "profile": _safe_profile(profile),
        "ollama": ollama_info,
        "has_letterhead": _find_letterhead_path() is not None,
        "has_logo": _find_logo_path() is not None,
        "cloud_backup": cloud_backup.get_safe_cloud_config(),
    }


@app.get("/api/logo")
def api_get_logo():
    path = _find_logo_path()
    if not path:
        raise HTTPException(status_code=404, detail="No logo uploaded yet.")
    return FileResponse(str(path), headers={"Cache-Control": "no-store"})


@app.post("/api/logo")
async def api_upload_logo(image: UploadFile = File(...)):
    suffix = Path(image.filename or "logo.png").suffix.lower()
    if suffix not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(status_code=400, detail="Please upload a PNG, JPG, or WEBP logo.")
    content = await image.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded logo is empty.")
    for ext in ALLOWED_IMAGE_EXTS:
        old = DATA_DIR / f"logo{ext}"
        if old.exists():
            old.unlink()
    target = DATA_DIR / f"logo{suffix}"
    target.write_bytes(content)
    return {"ok": True, "filename": target.name}


@app.delete("/api/logo")
def api_delete_logo():
    removed = False
    for ext in ALLOWED_IMAGE_EXTS:
        old = DATA_DIR / f"logo{ext}"
        if old.exists():
            old.unlink()
            removed = True
    return {"deleted": removed}


@app.get("/api/letterhead")
def api_get_letterhead():
    path = _find_letterhead_path()
    if not path:
        raise HTTPException(status_code=404, detail="No letterhead image uploaded yet.")
    return FileResponse(str(path), headers={"Cache-Control": "no-store"})


@app.post("/api/letterhead")
async def api_upload_letterhead(image: UploadFile = File(...)):
    suffix = Path(image.filename or "letterhead.png").suffix.lower()
    if suffix not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(status_code=400, detail="Please upload a PNG, JPG, or WEBP image.")
    content = await image.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded image is empty.")
    # Remove any old letterhead with a different extension
    for ext in ALLOWED_IMAGE_EXTS:
        old = DATA_DIR / f"letterhead{ext}"
        if old.exists():
            old.unlink()
    target = DATA_DIR / f"letterhead{suffix}"
    target.write_bytes(content)
    return {"ok": True, "filename": target.name}


@app.delete("/api/letterhead")
def api_delete_letterhead():
    removed = False
    for ext in ALLOWED_IMAGE_EXTS:
        old = DATA_DIR / f"letterhead{ext}"
        if old.exists():
            old.unlink()
            removed = True
    return {"deleted": removed}


# --- 100% Offline Backup & Restore + Optional Neon Cloud Sync ---

def _build_backup_zip_bytes() -> tuple[bytes, str]:
    """Creates a consistent ZIP snapshot (SQLite DB + letterhead) and saves a local copy."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    buf = io.BytesIO()
    tmp_db = UPLOADS_DIR / f"backup_{uuid.uuid4().hex}.db"
    try:
        src = sqlite3.connect(db.DB_PATH)
        dst = sqlite3.connect(tmp_db)
        src.backup(dst)
        dst.close()
        src.close()

        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db, arcname="orphanage.db")
            lh = _find_letterhead_path()
            if lh and lh.exists():
                zf.write(lh, arcname=lh.name)
            lg = _find_logo_path()
            if lg and lg.exists():
                zf.write(lg, arcname=lg.name)

        zip_bytes = buf.getvalue()
        backups_dir = DATA_DIR / "backups"
        backups_dir.mkdir(parents=True, exist_ok=True)
        (backups_dir / f"home_helper_backup_{stamp}.zip").write_bytes(zip_bytes)
        return zip_bytes, stamp
    finally:
        if tmp_db.exists():
            try:
                tmp_db.unlink()
            except Exception:
                pass


def _restore_from_zip_bytes(raw: bytes) -> Dict[str, Any]:
    """Validates and restores SQLite DB + letterhead image from ZIP bytes (saving a pre-restore copy)."""
    if not raw:
        raise HTTPException(status_code=400, detail="Backup file is empty.")
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise HTTPException(status_code=400, detail="Invalid ZIP file. Please upload a Home Helper backup .zip.")

    with zf:
        names = zf.namelist()
        if "orphanage.db" not in names:
            raise HTTPException(status_code=400, detail="Backup ZIP is missing orphanage.db.")

        tmp_db = UPLOADS_DIR / f"restore_{uuid.uuid4().hex}.db"
        try:
            tmp_db.write_bytes(zf.read("orphanage.db"))
            check_conn = sqlite3.connect(tmp_db)
            tables = {
                r[0]
                for r in check_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            check_conn.close()
            if "donations" not in tables or "orphanage_profile" not in tables:
                raise HTTPException(status_code=400, detail="Database inside ZIP is not a valid Home Helper backup.")

            backups_dir = DATA_DIR / "backups"
            backups_dir.mkdir(parents=True, exist_ok=True)
            pre_stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            if db.DB_PATH.exists():
                shutil.copy2(db.DB_PATH, backups_dir / f"pre_restore_{pre_stamp}.db")

            shutil.copy2(tmp_db, db.DB_PATH)
            db.init_db()

            restored_letterhead = False
            for name in names:
                p = Path(name)
                if p.stem == "letterhead" and p.suffix.lower() in ALLOWED_IMAGE_EXTS:
                    for ext in ALLOWED_IMAGE_EXTS:
                        old = DATA_DIR / f"letterhead{ext}"
                        if old.exists():
                            old.unlink()
                    (DATA_DIR / f"letterhead{p.suffix.lower()}").write_bytes(zf.read(name))
                    restored_letterhead = True
                elif p.stem == "logo" and p.suffix.lower() in ALLOWED_IMAGE_EXTS:
                    for ext in ALLOWED_IMAGE_EXTS:
                        old = DATA_DIR / f"logo{ext}"
                        if old.exists():
                            old.unlink()
                    (DATA_DIR / f"logo{p.suffix.lower()}").write_bytes(zf.read(name))

            return {"ok": True, "restored_letterhead": restored_letterhead}
        finally:
            if tmp_db.exists():
                try:
                    tmp_db.unlink()
                except Exception:
                    pass


@app.get("/api/backup/download")
def api_download_backup():
    """Creates a clean, consistent offline ZIP backup (database + letterhead image)."""
    zip_bytes, stamp = _build_backup_zip_bytes()
    return StreamingResponse(
        io.BytesIO(zip_bytes),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="home_helper_backup_{stamp}.zip"'},
    )


@app.post("/api/backup/restore")
async def api_restore_backup(backup: UploadFile = File(...)):
    """Restores SQLite database and optional letterhead image from an offline backup ZIP."""
    raw = await backup.read()
    return _restore_from_zip_bytes(raw)


class CloudConfigIn(BaseModel):
    neon_url: str = ""


class CloudBackupPushIn(BaseModel):
    note: str = ""


class CloudRestoreIn(BaseModel):
    snapshot_id: Optional[int] = None


@app.get("/api/cloud/config")
def api_get_cloud_config():
    return cloud_backup.get_safe_cloud_config()


@app.put("/api/cloud/config")
def api_save_cloud_config(req: CloudConfigIn):
    return cloud_backup.save_cloud_config(neon_url=req.neon_url)


@app.post("/api/cloud/test")
def api_test_cloud_connection(req: Optional[CloudConfigIn] = None):
    try:
        override = req.neon_url if (req and req.neon_url.strip()) else None
        return cloud_backup.test_connection(override_url=override)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Could not connect to Neon (app still works offline): {exc}")


@app.post("/api/cloud/backup")
def api_push_cloud_backup(req: Optional[CloudBackupPushIn] = None):
    """Saves a local offline backup AND uploads the snapshot + readable mirror to Neon."""
    zip_bytes, _ = _build_backup_zip_bytes()
    profile = db.get_profile()
    donations = db.list_donations()
    letters = db.list_generated_letters()
    note = req.note if req else ""
    try:
        res = cloud_backup.push_backup_to_neon(
            zip_bytes=zip_bytes,
            profile=profile,
            donations=donations,
            letters=letters,
            note=note,
        )
        res["cloud_backup"] = cloud_backup.get_safe_cloud_config()
        return res
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Local backup succeeded, but cloud upload failed (you may be offline): {exc}",
        )


@app.get("/api/cloud/snapshots")
def api_list_cloud_snapshots():
    try:
        return {"snapshots": cloud_backup.list_neon_snapshots(limit=12)}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Could not load cloud backups (you may be offline): {exc}")


@app.post("/api/cloud/restore")
def api_restore_from_cloud(req: Optional[CloudRestoreIn] = None):
    """Downloads a Neon snapshot and restores it into local offline SQLite + letterhead."""
    snap_id = req.snapshot_id if req else None
    try:
        snap = cloud_backup.fetch_neon_snapshot_zip(snapshot_id=snap_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Could not download cloud backup from Neon: {exc}")
    res = _restore_from_zip_bytes(snap["zip_bytes"])
    res["snapshot_id"] = snap["id"]
    res["snapshot_created_at"] = snap["created_at"]
    return res


@app.get("/api/profile")
def api_get_profile():
    return _safe_profile(db.get_profile())


@app.put("/api/profile")
def api_update_profile(payload: Dict[str, Any], response: Response):
    # Only change access_pin if caller explicitly asked to update it
    data = dict(payload)
    pin_changed = False
    new_pin = ""
    if "new_access_pin" in data:
        new_pin = str(data.pop("new_access_pin") or "").strip()
        data["access_pin"] = new_pin
        pin_changed = True
    else:
        data.pop("access_pin", None)

    updated = db.update_profile(data)
    if pin_changed:
        if new_pin:
            response.set_cookie(
                key=AUTH_COOKIE_NAME,
                value=_compute_pin_token(new_pin),
                max_age=90 * 24 * 3600,
                httponly=True,
                samesite="lax",
            )
        else:
            response.delete_cookie(AUTH_COOKIE_NAME)
    return _safe_profile(updated)


# --- Voice Note Transcription ---

@app.post("/api/transcribe")
async def api_transcribe(audio: UploadFile = File(...)):
    suffix = Path(audio.filename or "voice.ogg").suffix.lower() or ".ogg"
    temp_path = UPLOADS_DIR / f"{uuid.uuid4().hex}{suffix}"
    try:
        content = await audio.read()
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")
        temp_path.write_bytes(content)

        profile = db.get_profile()
        model_size = profile.get("whisper_model") or "base"
        result = transcriber.transcribe_audio(temp_path, model_size=model_size)
        return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not transcribe audio: {exc}")
    finally:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except Exception:
                pass


# --- AI Donation Extraction ---

@app.post("/api/extract-donation")
async def api_extract_donation(req: ExtractRequest):
    if not req.transcript.strip():
        raise HTTPException(status_code=400, detail="Please enter or transcribe a voice note first.")
    profile = db.get_profile()
    try:
        extracted = await llm.extract_donation_from_text(req.transcript.strip(), profile)
        return extracted
    except llm.OllamaError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to extract donation details: {exc}")


# --- Donations CRUD & Reports ---

@app.get("/api/donations")
def api_list_donations(
    search: str = Query(default=""),
    category: str = Query(default=""),
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
    thank_you: str = Query(default=""),
):
    donations = db.list_donations(
        search=search,
        category=category,
        date_from=date_from,
        date_to=date_to,
        thank_you=thank_you,
    )
    stats = db.get_donation_stats(date_from=date_from, date_to=date_to)
    return {"donations": donations, "stats": stats}


@app.post("/api/donations")
def api_create_donation(donation: DonationIn):
    return db.create_donation(donation.model_dump())


@app.get("/api/donations/{donation_id}")
def api_get_donation(donation_id: int):
    record = db.get_donation(donation_id)
    if not record:
        raise HTTPException(status_code=404, detail="Donation record not found.")
    return record


@app.put("/api/donations/{donation_id}")
def api_update_donation(donation_id: int, donation: DonationIn):
    updated = db.update_donation(donation_id, donation.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail="Donation record not found.")
    return updated


@app.patch("/api/donations/{donation_id}/thank-you")
def api_toggle_thank_you(donation_id: int, body: ThankYouUpdate):
    updated = db.set_thank_you_status(donation_id, body.sent)
    if not updated:
        raise HTTPException(status_code=404, detail="Donation record not found.")
    return updated


@app.delete("/api/donations/{donation_id}")
def api_delete_donation(donation_id: int):
    if not db.delete_donation(donation_id):
        raise HTTPException(status_code=404, detail="Donation record not found.")
    return {"deleted": True}


@app.get("/api/reports/export")
def api_export_report(
    fmt: str = Query(default="xlsx"),
    search: str = Query(default=""),
    category: str = Query(default=""),
    date_from: str = Query(default=""),
    date_to: str = Query(default=""),
    thank_you: str = Query(default=""),
):
    donations = db.list_donations(
        search=search,
        category=category,
        date_from=date_from,
        date_to=date_to,
        thank_you=thank_you,
    )
    stamp = datetime.now().strftime("%Y%m%d")
    if fmt.lower() == "csv":
        stream = exporter.export_donations_csv(donations)
        return StreamingResponse(
            stream,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="donations_report_{stamp}.csv"'},
        )
    profile = db.get_profile()
    stream = exporter.export_donations_excel(donations, profile, date_from=date_from, date_to=date_to)
    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="donations_report_{stamp}.xlsx"'},
    )


@app.post("/api/reports/summary")
async def api_narrative_report(req: NarrativeReportRequest):
    donations = db.list_donations(
        search=req.search,
        category=req.category,
        date_from=req.date_from,
        date_to=req.date_to,
    )
    profile = db.get_profile()
    try:
        summary = await llm.generate_narrative_report(
            donations, profile, date_from=req.date_from, date_to=req.date_to
        )
        return {"summary": summary, "count": len(donations)}
    except llm.OllamaError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


# --- Letter Samples (Style Reference) ---

@app.get("/api/letter-samples")
def api_list_samples(letter_type: str = Query(default="")):
    return {"samples": db.list_letter_samples(letter_type=letter_type)}


@app.post("/api/letter-samples")
def api_create_sample(sample: LetterSampleIn):
    if not sample.title.strip() or not sample.content.strip():
        raise HTTPException(status_code=400, detail="Title and sample text are required.")
    return db.create_letter_sample(sample.letter_type, sample.title, sample.content)


@app.delete("/api/letter-samples/{sample_id}")
def api_delete_sample(sample_id: int):
    if not db.delete_letter_sample(sample_id):
        raise HTTPException(status_code=404, detail="Sample not found.")
    return {"deleted": True}


# --- Letter & Newsletter Drafting + History + Word Export ---

@app.post("/api/letters/draft")
async def api_draft_letter(req: LetterDraftRequest):
    if not req.prompt_notes.strip() and not req.donation_id:
        raise HTTPException(
            status_code=400,
            detail="Please speak or type a few words (or link a donation record) to draft the letter.",
        )
    profile = db.get_profile()
    samples = db.list_letter_samples(letter_type=req.letter_type)
    if not samples:
        samples = db.list_letter_samples()

    donation = db.get_donation(req.donation_id) if req.donation_id else None
    recipient_name = req.recipient_name or (donation["donor_name"] if donation else "")
    recipient_org = req.recipient_org or (donation["donor_org"] if donation else "")

    try:
        draft = await llm.draft_letter(
            letter_type=req.letter_type,
            prompt_notes=req.prompt_notes.strip() or "Write a warm appreciation letter for this donation.",
            profile=profile,
            samples=samples,
            donation=donation,
            recipient_name=recipient_name,
            recipient_org=recipient_org,
            writing_style=req.writing_style,
            previous_draft=req.previous_draft,
        )
        return {
            "subject": draft["subject"],
            "body": draft["body"],
            "style_used": draft.get("style_used", ""),
            "recipient_name": recipient_name,
            "recipient_org": recipient_org,
        }
    except llm.OllamaError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.get("/api/letters")
def api_list_letters():
    return {"letters": db.list_generated_letters()}


@app.post("/api/letters")
def api_save_letter(req: LetterSaveRequest):
    return db.save_generated_letter(req.model_dump())


@app.put("/api/letters/{letter_id}")
def api_update_letter(letter_id: int, payload: Dict[str, Any]):
    updated = db.update_generated_letter(letter_id, payload)
    if not updated:
        raise HTTPException(status_code=404, detail="Letter not found.")
    return updated


@app.delete("/api/letters/{letter_id}")
def api_delete_letter(letter_id: int):
    if not db.delete_generated_letter(letter_id):
        raise HTTPException(status_code=404, detail="Letter not found.")
    return {"deleted": True}


@app.post("/api/letters/export-docx")
def api_export_letter_docx_direct(payload: Dict[str, Any]):
    profile = db.get_profile()
    stream = exporter.export_letter_docx(payload, profile)
    safe_type = (payload.get("letter_type") or "letter").replace(" ", "_").lower()
    stamp = datetime.now().strftime("%Y%m%d")
    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{safe_type}_{stamp}.docx"'},
    )


@app.get("/api/letters/{letter_id}/docx")
def api_export_saved_letter_docx(letter_id: int):
    letter = db.get_generated_letter(letter_id)
    if not letter:
        raise HTTPException(status_code=404, detail="Letter not found.")
    profile = db.get_profile()
    stream = exporter.export_letter_docx(letter, profile)
    safe_type = (letter.get("letter_type") or "letter").replace(" ", "_").lower()
    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{safe_type}_{letter_id}.docx"'},
    )


# --- Newsletter Studio Endpoints ---

class NewsletterDraftIn(BaseModel):
    prompt_notes: str
    topic_hint: str = ""
    issue_label: str = ""
    writing_style: str = "auto"
    previous_draft: str = ""


class NewsletterSaveIn(BaseModel):
    issue_label: str = ""
    topic: str = ""
    subtitle: str = ""
    theme: str = "vhh_royal"
    sections_json: str = "[]"
    closing_note: str = ""
    prompt_notes: str = ""


@app.post("/api/newsletters/draft")
async def api_draft_newsletter(req: NewsletterDraftIn):
    if not req.prompt_notes.strip():
        raise HTTPException(status_code=400, detail="Please speak or type a few notes for the newsletter first.")
    profile = db.get_profile()
    samples = db.list_letter_samples(letter_type="newsletter")
    if not samples:
        samples = db.list_letter_samples()
    try:
        return await llm.draft_structured_newsletter(
            prompt_notes=req.prompt_notes.strip(),
            topic_hint=req.topic_hint.strip(),
            issue_label=req.issue_label.strip(),
            profile=profile,
            samples=samples,
            writing_style=req.writing_style,
            previous_draft=req.previous_draft,
        )
    except llm.OllamaError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.get("/api/newsletters")
def api_list_newsletters():
    return {"newsletters": db.list_newsletters()}


@app.post("/api/newsletters")
def api_save_newsletter(req: NewsletterSaveIn):
    return db.save_newsletter(req.model_dump())


@app.delete("/api/newsletters/{newsletter_id}")
def api_delete_newsletter(newsletter_id: int):
    if not db.delete_newsletter(newsletter_id):
        raise HTTPException(status_code=404, detail="Newsletter not found.")
    return {"deleted": True}


@app.post("/api/newsletters/export-docx")
def api_export_newsletter_docx(payload: Dict[str, Any]):
    profile = db.get_profile()
    logo_path = _find_logo_path()
    stream = exporter.export_newsletter_docx(payload, profile, logo_path=logo_path)
    stamp = datetime.now().strftime("%Y%m%d")
    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="vhh_newsletter_{stamp}.docx"'},
    )


# --- Static UI ---

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/manifest.json")
def serve_manifest():
    return FileResponse(str(STATIC_DIR / "manifest.json"), media_type="application/manifest+json")


@app.get("/sw.js")
def serve_sw():
    return FileResponse(
        str(STATIC_DIR / "sw.js"),
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
    )


@app.get("/")
def serve_index():
    return FileResponse(str(STATIC_DIR / "index.html"))


if __name__ == "__main__":
    import uvicorn

    local_ip = get_local_ip()
    print("\n" + "=" * 60)
    print("  Home Helper — Orphanage AI Assistant")
    print("=" * 60)
    print("  Open on this PC:    http://localhost:8000")
    print(f"  Open on your Phone: http://{local_ip}:8000  (same Wi-Fi)")
    print("=" * 60 + "\n")
    uvicorn.run(app, host="0.0.0.0", port=8000)
