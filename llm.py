import json
import random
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
    top_p: float = 0.9,
    repeat_penalty: float = 1.1,
    seed: Optional[int] = None,
) -> str:
    url = f"{ollama_url.rstrip('/')}/api/chat"
    opts: Dict[str, Any] = {
        "temperature": temperature,
        "top_p": top_p,
        "repeat_penalty": repeat_penalty,
        "num_ctx": 4096,
    }
    if seed is not None:
        opts["seed"] = seed
    payload: Dict[str, Any] = {
        "model": model,
        "stream": False,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "options": opts,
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


WRITING_STYLES = {
    "auto": None,
    "heartfelt_story": {
        "name": "Warm & Story-Driven",
        "temp": 0.84,
        "first_sentence_rule": (
            "Your VERY FIRST sentence MUST paint a vivid, joyful scene at the home (smiles, laughter, excitement "
            "among the children) because of the gift. NEVER start with 'I am writing', 'We write', 'Dear', or 'On behalf of'."
        ),
        "instruction": (
            "Write like a warm human storyteller sharing real joy from the home. Show how the gift brightened "
            "the children's day, filled their hearts, and lifted the spirits of the caregivers."
        ),
    },
    "formal_vip": {
        "name": "Formal & Dignified (VIP / Official)",
        "temp": 0.72,
        "first_sentence_rule": (
            "Begin with stately, courteous official foundation protocol (for example, opening on behalf of the "
            "Management, Staff, and Beneficiaries of the home). NEVER start with 'I am writing to'."
        ),
        "instruction": (
            "Write in polished, stately, official Nigerian foundation protocol tone suitable for dignitaries, "
            "government offices, embassies, or corporate boards. Keep diction elevated, respectful, and crisp."
        ),
    },
    "faith_blessing": {
        "name": "Faith-Filled & Prayerful",
        "temp": 0.84,
        "first_sentence_rule": (
            "Your VERY FIRST sentence MUST begin with thanksgiving to God for touching the recipient's heart "
            "to remember our children. NEVER start with 'I am writing', 'Dear', or 'On behalf of'."
        ),
        "instruction": (
            "Write with deep spiritual gratitude, warmth, and heartfelt prayerful blessings. Acknowledge the donor's "
            "compassion as a reflection of God's love for children in need, and close with a rich blessing."
        ),
    },
    "crisp_modern": {
        "name": "Short, Crisp & Modern",
        "temp": 0.85,
        "first_sentence_rule": (
            "Start with a punchy, direct, friendly thank-you sentence (e.g., 'What a wonderful surprise it was...' "
            "or 'Thank you so much for...'). Keep the whole letter to 2–3 short, breezy paragraphs."
        ),
        "instruction": (
            "Write in a fresh, modern, direct, and friendly voice (~100–135 words) with zero stiff clichés or filler. "
            "Warm, personal, conversational yet respectful — ideal for WhatsApp."
        ),
    },
    "poetic_moving": {
        "name": "Expressive & Deeply Moving",
        "temp": 0.86,
        "first_sentence_rule": (
            "Your VERY FIRST sentence MUST open with a graceful, touching metaphor about kindness, light, or planting "
            "seeds of hope in a child's life before naming the gift. NEVER start with 'I am writing', 'Dear', or 'On behalf of'."
        ),
        "instruction": (
            "Write with lyrical, emotionally resonant, memorable prose that truly moves the reader's heart "
            "and makes them proud to stand with the children."
        ),
    },
}

CREATIVE_OPENING_ANGLES = [
    "Begin by painting the immediate joy or relief the children felt when the visit/gift arrived.",
    "Begin with a direct, personal word of thanks straight from the heart before describing the impact.",
    "Begin with a short reflection on how kindness shapes a child's future, then connect it directly to the recipient.",
    "Begin warmly by recalling the exact moment or gesture of generosity and what it meant to our large family of children.",
    "Begin with gratitude for partnership and community — reminding the reader that raising 230+ children takes compassionate hearts like theirs.",
    "Begin with an uplifting, hopeful tone celebrating the children's growth and thanking the recipient for being part of their story.",
]

CREATIVE_CLOSING_ANGLES = [
    "Close with an open invitation to visit the home again and see the children's smiles firsthand.",
    "Close with a rich, heartfelt prayer for peace, abundance, and joy in the recipient's own home and work.",
    "Close with a memorable one-line reminder that every child here carries their kindness forward into tomorrow.",
    "Close simply and warmly, expressing how honored the home feels to call them a cherished friend and partner.",
]


def _pick_style(style_key: str) -> tuple[str, Dict[str, Any]]:
    key = (style_key or "auto").strip().lower()
    if key == "auto" or key not in WRITING_STYLES or WRITING_STYLES[key] is None:
        choices = [k for k in WRITING_STYLES.keys() if k != "auto"]
        key = random.choice(choices)
    return key, WRITING_STYLES[key]


LETTER_TYPE_GUIDANCE = {
    "appreciation": (
        "Write an authentic, memorable Appreciation Letter.\n"
        "- Subject line: SHORT, FORMAL, ALL CAPS, creative and specific to what was given (avoid repeating the exact same generic title every time).\n"
        "- Clearly reference the specific items or kindness donated and the real difference it makes for the children.\n"
        "- Use **double asterisks** sparingly ONLY around the recipient's name/title or partnering organization name."
    ),
    "request": (
        "Write a compelling, dignified, heartfelt Support / Request Letter.\n"
        "- Subject line: SHORT, FORMAL, ALL CAPS, clearly naming the specific cause or need.\n"
        "- Paint a clear, respectful picture of the children's current need and why partnering now creates lasting impact.\n"
        "- Invite support graciously without sounding demanding, and thank them warmly for considering the children."
    ),
    "newsletter": (
        "Write an uplifting, creative Orphanage Home Newsletter / Update.\n"
        "- Subject line: CLEAR, ALL CAPS, inviting edition headline.\n"
        "- 3 to 4 vivid, varied paragraphs covering life at the home, recent blessings, gratitude, and upcoming hopes."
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
    writing_style: str = "auto",
    previous_draft: str = "",
) -> Dict[str, str]:
    guidance = LETTER_TYPE_GUIDANCE.get(letter_type, LETTER_TYPE_GUIDANCE["appreciation"])
    chosen_key, style_cfg = _pick_style(writing_style)
    opening_angle = random.choice(CREATIVE_OPENING_ANGLES)
    closing_angle = random.choice(CREATIVE_CLOSING_ANGLES)

    home_name = profile.get("home_name") or "Our Children's Home"
    founder_name = profile.get("founder_name") or "The Founder"
    founder_title = profile.get("founder_title") or "Founder & Director"
    kids_count = profile.get("kids_count") or "230+"
    mission = profile.get("mission") or ""

    # Only include formal sample letters when formal_vip style is chosen so other styles stay genuinely fresh!
    style_block = ""
    if samples and chosen_key == "formal_vip":
        chosen = random.sample(samples, min(1, len(samples)))
        snippet = chosen[0]["content"][:800]
        style_block = (
            f"\n\nREFERENCE FOR PROTOCOL TONE ONLY (do not copy verbatim):\n{snippet}"
        )

    donation_block = ""
    if donation:
        items_text = ", ".join(
            f"{int(i['quantity']) if float(i['quantity']).is_integer() else i['quantity']} {i['unit']} of {i['item_name']}"
            for i in (donation.get("items") or [])
        )
        donation_block = (
            "\n\nLINKED DONATION RECORD (use these exact facts accurately):\n"
            f"- Date Received: {donation.get('received_date')}\n"
            f"- Donor: {donation.get('donor_name')}"
            + (f" ({donation.get('donor_org')})" if donation.get("donor_org") else "")
            + f"\n- Items Donated: {items_text or 'General support'}\n"
            + (f"- Visit Notes: {donation.get('notes')}\n" if donation.get("notes") else "")
        )

    avoid_repeat_block = ""
    if previous_draft.strip():
        avoid_repeat_block = (
            "\n\nCRITICAL VARIATION RULE: The user asked for a FRESH creative version! "
            "Write a COMPLETELY DIFFERENT opening, fresh phrasing, different paragraph flow, and new subject line — "
            "do NOT reuse sentences from this previous draft:\n"
            f'"""\n{previous_draft.strip()[:900]}\n"""'
        )

    system_prompt = (
        f"You are a creative, articulate correspondence writer for {home_name} (caring for {kids_count} children), "
        f"writing on behalf of {founder_name} ({founder_title}).\n"
        f"Home mission: {mission}\n\n"
        f"REQUESTED WRITING STYLE ({style_cfg['name']}):\n{style_cfg['instruction']}\n"
        f"Creative Direction for THIS draft:\n"
        f"- Opening idea: {opening_angle}\n"
        f"- Closing idea: {closing_angle}\n\n"
        f"Document Goal:\n{guidance}\n\n"
        "Strict rules:\n"
        "- The founder's input may be brief, casual, or partly in Pidgin English. Turn it into rich, natural, original English.\n"
        "- FORBIDDEN generic clichés: NEVER write 'I am writing to extend our deepest gratitude' or 'I am writing to express'.\n"
        "- Do NOT start the body with 'Dear ...,' or bold labels like '**Scene:**' — flow straight into natural letter paragraphs.\n"
        "- Do NOT invent fake statistics, fake events, or fake donor gifts not mentioned.\n"
        "- Do NOT include the letterhead, date, recipient postal address, or closing sign-off/signature ('Best regards, ...').\n"
        "- Keep it concise enough to fit cleanly on ONE A4 page (3–4 paragraphs, ~130–190 words).\n"
        "- Return ONLY valid JSON with two keys:\n"
        '{"subject": "Clear, meaningful uppercase letter subject (5–10 words)", "body": "Natural letter paragraphs separated by blank lines"}'
        + style_block
        + avoid_repeat_block
    )

    recipient_line = ""
    if recipient_name or recipient_org:
        recipient_line = f"Recipient: {recipient_name}" + (f" ({recipient_org})" if recipient_org else "") + "\n"

    user_prompt = (
        f"STYLE TO USE: {style_cfg['name']}\n"
        f"FIRST-SENTENCE REQUIREMENT: {style_cfg['first_sentence_rule']}\n"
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
        temperature=style_cfg["temp"],
        top_p=0.93,
        repeat_penalty=1.18,
        seed=random.randint(1, 99999999),
    )

    try:
        parsed = _extract_json_object(raw)
        subject = str(parsed.get("subject") or "").strip().upper()
        body = str(parsed.get("body") or "").strip()
        if body:
            return {"subject": subject, "body": body, "style_used": style_cfg["name"]}
    except Exception:
        pass

    return {
        "subject": f"{letter_type.title()} from {home_name}".upper(),
        "body": raw.strip(),
        "style_used": style_cfg["name"],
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


async def draft_structured_newsletter(
    prompt_notes: str,
    topic_hint: str,
    issue_label: str,
    profile: Dict[str, Any],
    samples: List[Dict[str, Any]],
    writing_style: str = "auto",
    previous_draft: str = "",
) -> Dict[str, Any]:
    """Drafts a magazine-style structured orphanage newsletter with creative style variety."""
    _, style_cfg = _pick_style(writing_style)
    nl_structures = [
        "Use a warm, magazine-storytelling flow with creative, human section titles (not generic labels).",
        "Use a joyful celebration & milestone spotlight flow that opens with the children's voices/moments.",
        "Use a reflective, heartfelt letter-from-the-founder flow mixed with crisp highlight spotlights.",
        "Use an inspiring vision-and-gratitude flow connecting recent kindness directly to the children's future.",
    ]
    chosen_flow = random.choice(nl_structures)

    home_name = profile.get("home_name") or "Our Children's Home"
    founder_name = profile.get("founder_name") or "The Founder"
    founder_title = profile.get("founder_title") or "Head of Operations"
    kids_count = profile.get("kids_count") or "230+"
    mission = profile.get("mission") or ""

    style_block = ""
    if samples:
        chosen = random.sample(samples, min(2, len(samples)))
        snippets = "\n\n".join(f"--- Sample: {s['title']} ---\n{s['content'][:800]}" for s in chosen)
        style_block = f"\n\nBACKGROUND TONE EXAMPLES (do NOT copy verbatim; write freshly!):\n{snippets}"

    avoid_repeat = ""
    if previous_draft.strip():
        avoid_repeat = (
            "\n\nVARIATION RULE: Write a brand-new creative edition with fresh section headings and phrasing — "
            "do NOT repeat this previous draft:\n"
            f'"""\n{previous_draft.strip()[:900]}\n"""'
        )

    system_prompt = (
        f"You are a creative, engaging newsletter editor for {home_name}, a children's home caring for {kids_count} children.\n"
        f"Leadership: {founder_name} ({founder_title}).\n"
        f"Mission: {mission}\n\n"
        f"REQUESTED WRITING STYLE ({style_cfg['name']}):\n{style_cfg['instruction']}\n"
        f"Editorial Structure: {chosen_flow}\n\n"
        "Turn the brief notes (which may be short, casual, or partly in Nigerian Pidgin) into a vivid, original, "
        "heartfelt newsletter ready for supporters, churches, and partners.\n"
        "Strict rules:\n"
        "- NEVER invent fake donor names, fake numbers, or fake events that were not mentioned in the notes.\n"
        "- Create 3 to 4 crisp, readable sections (each 60–110 words) with ORIGINAL, engaging section headings (avoid repeating boring stock headings).\n"
        "- Return ONLY valid JSON matching this exact schema:\n"
        "{\n"
        '  "topic": "Compelling, original Newsletter Headline / Topic",\n'
        '  "subtitle": "Short warm 1-sentence subtitle or edition summary",\n'
        '  "sections": [\n'
        '    {"heading": "Original Section Heading", "body": "1-2 clean paragraphs separated by a blank line"}\n'
        "  ],\n"
        '  "closing_note": "Short heartfelt blessing and invitation to visit or partner with the home"\n'
        "}"
        + style_block
        + avoid_repeat
    )

    user_prompt = (
        f"STYLE TO USE: {style_cfg['name']}\n"
        f"OPENING RULE: {style_cfg['first_sentence_rule']}\n"
        f"Edition / Issue: {issue_label or 'Current Edition'}\n"
        + (f"Suggested Topic: {topic_hint}\n" if topic_hint else "")
        + f"Notes / Stories to include:\n\"\"\"\n{prompt_notes}\n\"\"\""
    )

    raw = await _ollama_chat(
        ollama_url=profile.get("ollama_url") or "http://localhost:11434",
        model=profile.get("ollama_model") or "qwen2.5:3b",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        json_mode=True,
        temperature=style_cfg["temp"],
        top_p=0.93,
        repeat_penalty=1.18,
        seed=random.randint(1, 99999999),
    )

    try:
        parsed = _extract_json_object(raw)
        sections = []
        for s in parsed.get("sections") or []:
            if isinstance(s, dict):
                h = str(s.get("heading") or "").strip()
                b = str(s.get("body") or "").strip()
                if h or b:
                    sections.append({"heading": h or "Update", "body": b})
        if sections:
            return {
                "topic": str(parsed.get("topic") or topic_hint or f"{home_name} Newsletter").strip(),
                "subtitle": str(parsed.get("subtitle") or "").strip(),
                "sections": sections,
                "closing_note": str(parsed.get("closing_note") or "").strip(),
                "style_used": style_cfg["name"],
            }
    except Exception:
        pass

    return {
        "topic": topic_hint or f"{home_name} Newsletter",
        "subtitle": f"Updates from our {kids_count} children",
        "sections": [{"heading": "Home Update", "body": raw.strip()}],
        "closing_note": f"May God Almighty continue to bless you abundantly for standing with {home_name}.",
        "style_used": style_cfg["name"],
    }
