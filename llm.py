import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

from database import CATEGORIES


class OllamaError(Exception):
    pass


async def check_ollama_status(ollama_url: str = "http://localhost:11434") -> Dict[str, Any]:
    url = ollama_url.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.get(f"{url}/api/tags")
            resp.raise_for_status()
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
            return {
                "online": True,
                "models": models,
                "url": url,
            }
    except Exception as exc:
        return {
            "online": False,
            "models": [],
            "url": url,
            "error": str(exc),
        }


async def _ollama_chat(
    ollama_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    json_mode: bool = False,
    temperature: float = 0.2,
) -> str:
    url = f"{ollama_url.rstrip('/')}/api/chat"
    payload: Dict[str, Any] = {
        "model": model,
        "stream": False,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "options": {
            "temperature": temperature,
            "num_ctx": 4096,
        },
    }
    if json_mode:
        payload["format"] = "json"

    try:
        async with httpx.AsyncClient(timeout=180.0) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code == 404:
                raise OllamaError(
                    f"Model '{model}' is not installed in Ollama yet. "
                    f"Open Command Prompt and run: ollama pull {model}"
                )
            resp.raise_for_status()
            data = resp.json()
            return (data.get("message", {}).get("content") or "").strip()
    except httpx.ConnectError:
        raise OllamaError(
            "Ollama is not running yet. Once Ollama finishes installing, open it (or run 'ollama serve') "
            f"and make sure you pull a model like: ollama pull {model}"
        )
    except OllamaError:
        raise
    except Exception as exc:
        raise OllamaError(f"Ollama request failed: {exc}")


def _extract_json_object(raw: str) -> Dict[str, Any]:
    raw = raw.strip()
    # Strip markdown code fences if present
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Try finding outermost braces
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end != -1 and end > start:
            return json.loads(raw[start : end + 1])
        raise


async def extract_donation_from_text(
    transcript: str,
    profile: Dict[str, Any],
) -> Dict[str, Any]:
    today = datetime.now().strftime("%Y-%m-%d")
    categories_str = ", ".join(CATEGORIES)

    system_prompt = (
        "You are a careful record-keeping assistant for an orphanage home. "
        "Staff send voice note transcripts (in English or Nigerian/West African Pidgin) describing "
        "visitors and items donated to the home. "
        "Extract the donation record into clean, formal English JSON.\n"
        f"Today's date is {today}.\n"
        f"Allowed item categories (pick the closest one): {categories_str}.\n"
        "Rules:\n"
        "- Never invent items or quantities that were not mentioned.\n"
        "- If date is 'today' or not stated, use today's date (YYYY-MM-DD).\n"
        "- If donor name is not mentioned, use 'Anonymous Visitor'.\n"
        "- Translate any Pidgin descriptions into clear standard English (e.g. 'pikin clothes' -> 'Children's Clothes', 'indomie' -> 'Indomie Noodles').\n"
        "- For cash donations, put item_name as 'Cash Donation', category as 'Cash / Financial', quantity as the amount number, and unit as the currency (e.g. 'NGN' or 'Naira').\n"
        "- Return ONLY valid JSON with this exact schema:\n"
        "{\n"
        '  "received_date": "YYYY-MM-DD",\n'
        '  "donor_name": "string",\n'
        '  "donor_org": "string",\n'
        '  "donor_phone": "string",\n'
        '  "donor_email": "string",\n'
        '  "notes": "string",\n'
        '  "items": [\n'
        "    {\n"
        '      "item_name": "string",\n'
        '      "category": "one of the allowed categories",\n'
        '      "quantity": 1,\n'
        '      "unit": "bags/cartons/packs/pcs/etc",\n'
        '      "notes": "string"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    user_prompt = f"Voice note transcript:\n\"\"\"\n{transcript}\n\"\"\""

    raw = await _ollama_chat(
        ollama_url=profile.get("ollama_url") or "http://localhost:11434",
        model=profile.get("ollama_model") or "qwen2.5:3b",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        json_mode=True,
        temperature=0.1,
    )

    parsed = _extract_json_object(raw)

    # Normalize safely
    items = []
    for item in parsed.get("items") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("item_name") or "").strip()
        if not name:
            continue
        cat = str(item.get("category") or "Other").strip()
        if cat not in CATEGORIES:
            cat = "Other"
        try:
            qty = float(item.get("quantity", 1))
        except (TypeError, ValueError):
            qty = 1.0
        items.append(
            {
                "item_name": name,
                "category": cat,
                "quantity": qty,
                "unit": str(item.get("unit") or "pcs").strip() or "pcs",
                "notes": str(item.get("notes") or "").strip(),
            }
        )

    return {
        "received_date": str(parsed.get("received_date") or today).strip(),
        "donor_name": str(parsed.get("donor_name") or "Anonymous Visitor").strip(),
        "donor_org": str(parsed.get("donor_org") or "").strip(),
        "donor_phone": str(parsed.get("donor_phone") or "").strip(),
        "donor_email": str(parsed.get("donor_email") or "").strip(),
        "notes": str(parsed.get("notes") or "").strip(),
        "items": items,
    }


LETTER_TYPE_GUIDANCE = {
    "appreciation": (
        "Write a formal, warm, dignified Official Appreciation Letter.\n"
        "Structure:\n"
        "- Subject line: SHORT, FORMAL, ALL CAPS (e.g., 'APPRECIATION FOR GENEROUS DONATION OF FOOD ITEMS').\n"
        "- Salutation line (e.g., 'Dear Mrs. Ade,' or 'Your Excellency,' or 'Dear Pastor John,').\n"
        "- Paragraph 1: Open with 'On behalf of the Management, Staff, and Beneficiaries of <Home Name>, we wish to express our heartfelt appreciation to **<Recipient>**...' and warmly acknowledge their support.\n"
        "- Paragraph 2: Mention the EXACT donated items/support and explain the real impact and joy they bring to the children's wellbeing, care, or education.\n"
        "- Paragraph 3: Offer a sincere blessing (e.g., 'May God Almighty continue to bless **<Recipient>** abundantly for your compassion, generosity, and unwavering support.').\n"
        "- Closing sentence: A brief warm closing like 'Thank you once again for standing with us.'\n"
        "- Use **double asterisks** sparingly ONLY around the recipient's name/title or partnering organization name for subtle official emphasis."
    ),
    "request": (
        "Write a polite, dignified, persuasive Official Request / Support Letter.\n"
        "Structure:\n"
        "- Subject line: SHORT, FORMAL, ALL CAPS (e.g., 'REQUEST FOR SUPPORT TOWARDS CHILDREN''S EDUCATION').\n"
        "- Salutation line.\n"
        "- Paragraph 1: Greet warmly on behalf of the Management, Staff, and Beneficiaries of the home and briefly introduce our mission caring for the children.\n"
        "- Paragraph 2: Clearly and respectfully explain the specific need and how their kind support will directly bless the children.\n"
        "- Paragraph 3: Express sincere gratitude in advance and offer a warm blessing ('May God Almighty continue to bless **<Recipient>** abundantly...').\n"
        "- Brief closing line inviting them to visit or reach out."
    ),
    "newsletter": (
        "Write an uplifting, well-structured Orphanage Home Newsletter / Update.\n"
        "- Subject line: CLEAR, FORMAL, ALL CAPS (e.g., 'QUARTERLY HOME UPDATE & NEWSLETTER').\n"
        "- Warm greeting ('Dear Friends and Partners,'), followed by 2-4 concise, joyful paragraphs covering life at the home, recent blessings, gratitude to supporters, and upcoming needs, ending with a warm blessing."
    ),
}


async def draft_letter(
    letter_type: str,
    prompt_notes: str,
    profile: Dict[str, Any],
    samples: List[Dict[str, Any]],
    donation: Optional[Dict[str, Any]] = None,
    recipient_name: str = "",
    recipient_org: str = "",
) -> Dict[str, str]:
    guidance = LETTER_TYPE_GUIDANCE.get(letter_type, LETTER_TYPE_GUIDANCE["appreciation"])

    home_name = profile.get("home_name") or "Our Children's Home"
    founder_name = profile.get("founder_name") or "The Founder"
    founder_title = profile.get("founder_title") or "Founder & Director"
    kids_count = profile.get("kids_count") or "230+"
    mission = profile.get("mission") or ""
    sign_off = profile.get("sign_off") or "With heartfelt gratitude,"

    # Build style reference block from saved past letters
    style_block = ""
    if samples:
        chosen = samples[:3]
        parts = []
        for idx, s in enumerate(chosen, start=1):
            snippet = s["content"][:1400]
            parts.append(f"--- Sample {idx}: {s['title']} ---\n{snippet}")
        style_block = (
            "\n\nMATCH THE VOICE AND TONE OF THESE PAST LETTERS FROM THE FOUNDER:\n"
            + "\n\n".join(parts)
        )

    donation_block = ""
    if donation:
        items_text = ", ".join(
            f"{int(i['quantity']) if float(i['quantity']).is_integer() else i['quantity']} {i['unit']} of {i['item_name']}"
            for i in (donation.get("items") or [])
        )
        donation_block = (
            "\n\nLINKED DONATION RECORD (use these exact details accurately):\n"
            f"- Date Received: {donation.get('received_date')}\n"
            f"- Donor: {donation.get('donor_name')}"
            + (f" ({donation.get('donor_org')})" if donation.get("donor_org") else "")
            + f"\n- Items Donated: {items_text or 'General support'}\n"
            + (f"- Visit Notes: {donation.get('notes')}\n" if donation.get("notes") else "")
        )

    system_prompt = (
        f"You are the official correspondence writer for {home_name} (caring for {kids_count} children), "
        f"writing on behalf of {founder_name} ({founder_title}).\n"
        f"Home mission: {mission}\n"
        f"Task:\n{guidance}\n"
        "Strict rules:\n"
        "- The founder's input may be very brief, tired, or partly in Pidgin English. "
        "Turn those few words into a crisp, polished, dignified, heartfelt official English letter.\n"
        "- Do NOT invent fake statistics, fake events, or fake donor gifts that were not mentioned.\n"
        "- Do NOT include the letterhead, date, recipient postal address, or closing sign-off/signature ('Best regards, ...') — the official letterhead template already prints the header, date, recipient address, and scanned signature automatically!\n"
        "- Keep the letter concise enough to fit comfortably on ONE single A4 page (3 to 4 crisp paragraphs, ~130–200 words total).\n"
        "- Do NOT put the subject line inside the body (put it ONLY in the 'subject' JSON key in ALL CAPS).\n"
        "- Start the 'body' directly with the first paragraph (e.g., 'On behalf of the Management, Staff, and Beneficiaries of ...') — put any salutation like 'Dear Mrs. Ade,' ONLY if appropriate, or keep the opening crisp.\n"
        "- Return ONLY valid JSON with two keys:\n"
        '{"subject": "ALL CAPS SUBJECT LINE", "body": "Letter paragraphs separated by blank lines (no date, no address, no sign-off)"}'
        + style_block
    )

    recipient_line = ""
    if recipient_name or recipient_org:
        recipient_line = f"Recipient: {recipient_name}" + (f" ({recipient_org})" if recipient_org else "") + "\n"

    user_prompt = (
        f"{recipient_line}"
        f"Founder's brief words / instructions:\n\"\"\"\n{prompt_notes}\n\"\"\""
        + donation_block
    )

    raw = await _ollama_chat(
        ollama_url=profile.get("ollama_url") or "http://localhost:11434",
        model=profile.get("ollama_model") or "qwen2.5:3b",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        json_mode=True,
        temperature=0.55,
    )

    try:
        parsed = _extract_json_object(raw)
        subject = str(parsed.get("subject") or "").strip()
        body = str(parsed.get("body") or "").strip()
        if body:
            return {"subject": subject, "body": body}
    except Exception:
        pass

    # Graceful fallback if model returned plain text
    return {
        "subject": f"{letter_type.title()} from {home_name}",
        "body": raw.strip(),
    }


async def generate_narrative_report(
    donations: List[Dict[str, Any]],
    profile: Dict[str, Any],
    date_from: str = "",
    date_to: str = "",
) -> str:
    home_name = profile.get("home_name") or "Our Children's Home"
    period = (
        f"{date_from or 'the beginning'} to {date_to or 'today'}"
        if (date_from or date_to)
        else "all recorded donations"
    )

    # Summarize data compactly so it fits cleanly in 4k context
    lines = []
    for d in donations[:60]:
        items_str = ", ".join(
            f"{int(i['quantity']) if float(i['quantity']).is_integer() else i['quantity']} {i['unit']} {i['item_name']} [{i['category']}]"
            for i in (d.get("items") or [])
        )
        org = f" ({d['donor_org']})" if d.get("donor_org") else ""
        lines.append(f"- {d['received_date']} | {d['donor_name']}{org}: {items_str or d['notes']}")

    if len(donations) > 60:
        lines.append(f"... plus {len(donations) - 60} more earlier visits.")

    system_prompt = (
        f"You are an assistant for {home_name}. Write a clear, concise, factual Donation Summary Report "
        "based ONLY on the records provided below. Include:\n"
        "1. Brief Overview (total visits, key highlights)\n"
        "2. Main Categories of Support Received\n"
        "3. Notable Donors & Visits\n"
        "4. Follow-Up Reminders (e.g. thank-you letters pending)\n"
        "Never invent items or numbers not present in the records."
    )
    pending = sum(1 for d in donations if not d.get("thank_you_sent"))
    user_prompt = (
        f"Period: {period}\n"
        f"Total visits in selection: {len(donations)}\n"
        f"Pending thank-you letters: {pending}\n\n"
        "Records:\n" + ("\n".join(lines) if lines else "No donations recorded in this period.")
    )

    return await _ollama_chat(
        ollama_url=profile.get("ollama_url") or "http://localhost:11434",
        model=profile.get("ollama_model") or "qwen2.5:3b",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        json_mode=False,
        temperature=0.3,
    )
