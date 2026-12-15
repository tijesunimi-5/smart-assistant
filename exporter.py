import base64
import csv
import io
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


def _fmt_qty(qty: Any) -> str:
    try:
        val = float(qty)
        return str(int(val)) if val.is_integer() else f"{val:.2f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return str(qty)


def export_donations_csv(donations: List[Dict[str, Any]]) -> io.BytesIO:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Donation ID",
            "Date Received",
            "Donor Name",
            "Organization",
            "Phone",
            "Email",
            "Item",
            "Category",
            "Quantity",
            "Unit",
            "Item Notes",
            "Visit Notes",
            "Thank-You Sent",
        ]
    )
    for d in donations:
        items = d.get("items") or []
        if not items:
            writer.writerow(
                [
                    d["id"],
                    d["received_date"],
                    d["donor_name"],
                    d["donor_org"],
                    d["donor_phone"],
                    d["donor_email"],
                    "",
                    "",
                    "",
                    "",
                    "",
                    d["notes"],
                    "Yes" if d["thank_you_sent"] else "No",
                ]
            )
        else:
            for item in items:
                writer.writerow(
                    [
                        d["id"],
                        d["received_date"],
                        d["donor_name"],
                        d["donor_org"],
                        d["donor_phone"],
                        d["donor_email"],
                        item["item_name"],
                        item["category"],
                        _fmt_qty(item["quantity"]),
                        item["unit"],
                        item["notes"],
                        d["notes"],
                        "Yes" if d["thank_you_sent"] else "No",
                    ]
                )
    out = io.BytesIO(buf.getvalue().encode("utf-8-sig"))
    out.seek(0)
    return out


def export_donations_excel(
    donations: List[Dict[str, Any]],
    profile: Dict[str, Any],
    date_from: str = "",
    date_to: str = "",
) -> io.BytesIO:
    wb = Workbook()

    # Styles
    header_fill = PatternFill(start_color="1E4E5F", end_color="1E4E5F", fill_type="solid")
    sub_fill = PatternFill(start_color="E8F1F2", end_color="E8F1F2", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=15, bold=True, color="1E4E5F")
    bold_font = Font(name="Calibri", size=11, bold=True)
    thin_border = Border(
        left=Side(style="thin", color="D1D5DB"),
        right=Side(style="thin", color="D1D5DB"),
        top=Side(style="thin", color="D1D5DB"),
        bottom=Side(style="thin", color="D1D5DB"),
    )

    # --- Sheet 1: Summary ---
    ws_sum = wb.active
    ws_sum.title = "Summary"

    home_name = profile.get("home_name") or "Orphanage Home"
    ws_sum["A1"] = f"{home_name} — Donation & Visitor Report"
    ws_sum["A1"].font = title_font
    period = (
        f"{date_from or 'All time'} to {date_to or 'Present'}"
        if (date_from or date_to)
        else "All Recorded Donations"
    )
    ws_sum["A2"] = f"Period: {period}   |   Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}"

    total_visits = len(donations)
    unique_donors = len({(d["donor_name"] or "").strip().lower() for d in donations if d["donor_name"]})
    total_items = sum(len(d.get("items") or []) for d in donations)
    pending_ty = sum(1 for d in donations if not d.get("thank_you_sent"))

    ws_sum["A4"] = "Key Metrics"
    ws_sum["A4"].font = bold_font
    metrics = [
        ("Total Donor Visits", total_visits),
        ("Unique Donors", unique_donors),
        ("Total Item Entries", total_items),
        ("Pending Thank-You Letters", pending_ty),
    ]
    for idx, (label, val) in enumerate(metrics, start=5):
        ws_sum.cell(row=idx, column=1, value=label).fill = sub_fill
        ws_sum.cell(row=idx, column=1).font = bold_font
        ws_sum.cell(row=idx, column=1).border = thin_border
        c2 = ws_sum.cell(row=idx, column=2, value=val)
        c2.border = thin_border
        c2.alignment = Alignment(horizontal="right")

    # Breakdown by category
    cat_counts: Dict[str, int] = {}
    for d in donations:
        for item in d.get("items") or []:
            cat = item.get("category") or "Other"
            cat_counts[cat] = cat_counts.get(cat, 0) + 1

    start_row = 11
    ws_sum.cell(row=start_row, column=1, value="Category").fill = header_fill
    ws_sum.cell(row=start_row, column=1).font = header_font
    ws_sum.cell(row=start_row, column=2, value="Item Entries").fill = header_fill
    ws_sum.cell(row=start_row, column=2).font = header_font

    for idx, (cat, count) in enumerate(sorted(cat_counts.items(), key=lambda x: -x[1]), start=start_row + 1):
        c1 = ws_sum.cell(row=idx, column=1, value=cat)
        c2 = ws_sum.cell(row=idx, column=2, value=count)
        c1.border = thin_border
        c2.border = thin_border
        c2.alignment = Alignment(horizontal="right")

    ws_sum.column_dimensions["A"].width = 34
    ws_sum.column_dimensions["B"].width = 18

    # --- Sheet 2: Itemized Records ---
    ws_rec = wb.create_sheet("Donation Records")
    headers = [
        "Date",
        "Donor Name",
        "Organization",
        "Phone",
        "Item",
        "Category",
        "Quantity",
        "Unit",
        "Notes",
        "Thank-You Sent",
    ]
    for col_idx, text in enumerate(headers, start=1):
        cell = ws_rec.cell(row=1, column=col_idx, value=text)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")
        cell.border = thin_border

    row_idx = 2
    for d in donations:
        items = d.get("items") or []
        if not items:
            vals = [
                d["received_date"],
                d["donor_name"],
                d["donor_org"],
                d["donor_phone"],
                "(General visit)",
                "Other",
                "",
                "",
                d["notes"],
                "Yes" if d["thank_you_sent"] else "No",
            ]
            for c, val in enumerate(vals, start=1):
                cell = ws_rec.cell(row=row_idx, column=c, value=val)
                cell.border = thin_border
            row_idx += 1
        else:
            for item in items:
                combined_notes = " | ".join(x for x in [item.get("notes", ""), d.get("notes", "")] if x)
                vals = [
                    d["received_date"],
                    d["donor_name"],
                    d["donor_org"],
                    d["donor_phone"],
                    item["item_name"],
                    item["category"],
                    _fmt_qty(item["quantity"]),
                    item["unit"],
                    combined_notes,
                    "Yes" if d["thank_you_sent"] else "No",
                ]
                for c, val in enumerate(vals, start=1):
                    cell = ws_rec.cell(row=row_idx, column=c, value=val)
                    cell.border = thin_border
                row_idx += 1

    ws_rec.freeze_panes = "A2"
    for col_idx in range(1, len(headers) + 1):
        col_letter = get_column_letter(col_idx)
        max_len = max(
            (len(str(ws_rec.cell(row=r, column=col_idx).value or "")) for r in range(1, row_idx)),
            default=10,
        )
        ws_rec.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 42)

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return out


def _add_formatted_runs(paragraph, text: str, font_name: str = "Times New Roman", font_size_pt: float = 12):
    """Render **bold** inline segments cleanly in python-docx."""
    parts = re.split(r"(\*\*.*?\*\*)", text)
    for part in parts:
        if not part:
            continue
        is_bold = part.startswith("**") and part.endswith("**") and len(part) > 4
        clean = part[2:-2] if is_bold else part
        run = paragraph.add_run(clean)
        run.bold = is_bold
        run.font.name = font_name
        run.font.size = Pt(font_size_pt)


def export_letter_docx(letter: Dict[str, Any], profile: Dict[str, Any]) -> io.BytesIO:
    doc = Document()

    for section in doc.sections:
        section.top_margin = Inches(0.85)
        section.bottom_margin = Inches(0.85)
        section.left_margin = Inches(0.85)
        section.right_margin = Inches(0.85)

    # Letterhead
    home_name = profile.get("home_name") or "Our Children's Home"
    p_head = doc.add_paragraph()
    p_head.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_head.paragraph_format.space_after = Pt(2)
    run_home = p_head.add_run(home_name.upper())
    run_home.bold = True
    run_home.font.name = "Times New Roman"
    run_home.font.size = Pt(16)
    run_home.font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)

    contact_parts = [
        p for p in [profile.get("address"), profile.get("phone"), profile.get("email")] if p
    ]
    if contact_parts:
        p_sub = doc.add_paragraph()
        p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_sub.paragraph_format.space_after = Pt(10)
        run_sub = p_sub.add_run("  |  ".join(contact_parts))
        run_sub.font.name = "Times New Roman"
        run_sub.font.size = Pt(9.5)
        run_sub.font.color.rgb = RGBColor(0x37, 0x41, 0x51)

    # Divider line
    p_div = doc.add_paragraph()
    p_div.paragraph_format.space_after = Pt(12)
    run_div = p_div.add_run("_" * 76)
    run_div.font.color.rgb = RGBColor(0x99, 0x1B, 0x1B)

    # Right-aligned bold date (e.g., 8 December 2026)
    now = datetime.now()
    date_str = f"{now.day} {now.strftime('%B %Y')}"
    p_date = doc.add_paragraph()
    p_date.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_date.paragraph_format.space_after = Pt(10)
    r_date = p_date.add_run(date_str)
    r_date.bold = True
    r_date.font.name = "Times New Roman"
    r_date.font.size = Pt(12)

    # Bold Recipient Address Block + Salutation
    recipient_org = (letter.get("recipient_org") or "").strip()
    recipient_name = (letter.get("recipient_name") or "").strip()
    if recipient_org:
        for line in recipient_org.splitlines():
            ln = line.strip()
            if ln:
                p_org = doc.add_paragraph()
                p_org.paragraph_format.space_after = Pt(4)
                r_org = p_org.add_run(ln)
                r_org.bold = True
                r_org.font.name = "Times New Roman"
                r_org.font.size = Pt(12)
    if recipient_name:
        p_rec = doc.add_paragraph()
        p_rec.paragraph_format.space_after = Pt(14)
        salutation = recipient_name if recipient_name.endswith(",") else f"{recipient_name},"
        r_rec = p_rec.add_run(salutation)
        r_rec.font.name = "Times New Roman"
        r_rec.font.size = Pt(12)

    # Centered, ALL CAPS, Bold, Underlined Subject Line
    subject = (letter.get("subject") or "").strip()
    if subject:
        p_subj = doc.add_paragraph()
        p_subj.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_subj.paragraph_format.space_before = Pt(4)
        p_subj.paragraph_format.space_after = Pt(12)
        r_subj = p_subj.add_run(subject.upper())
        r_subj.bold = True
        r_subj.underline = True
        r_subj.font.name = "Times New Roman"
        r_subj.font.size = Pt(12.5)

    # Body paragraphs with **bold** inline support
    body = (letter.get("body") or "").strip()
    for para in body.split("\n\n"):
        cleaned = para.strip()
        if cleaned:
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            p.paragraph_format.space_after = Pt(10)
            p.paragraph_format.line_spacing = 1.2
            _add_formatted_runs(p, cleaned)

    # Signature block
    founder_name = (profile.get("founder_name") or "").strip()
    founder_title = (profile.get("founder_title") or "").strip()
    sign_off = (profile.get("sign_off") or "Best regards,").strip()
    if founder_name and founder_name.lower() not in body.lower()[-200:]:
        p_sig = doc.add_paragraph()
        p_sig.paragraph_format.space_before = Pt(16)
        r_so = p_sig.add_run(f"{sign_off}\n\n")
        r_so.font.name = "Times New Roman"
        r_so.font.size = Pt(12)
        r_name = p_sig.add_run(founder_name)
        r_name.bold = True
        r_name.font.name = "Times New Roman"
        r_name.font.size = Pt(12)
        if founder_title:
            r_t = p_sig.add_run(f"\n{founder_title}\n{home_name}")
            r_t.font.name = "Times New Roman"
            r_t.font.size = Pt(12)

    out = io.BytesIO()
    doc.save(out)
    out.seek(0)
    return out


NEWSLETTER_THEMES = {
    "vhh_royal": {
        "primary_hex": "3B1E7A",
        "primary_rgb": RGBColor(0x3B, 0x1E, 0x7A),
        "accent_rgb": RGBColor(0x16, 0x65, 0x34),
        "soft_hex": "F3F0FA",
    },
    "teal_warm": {
        "primary_hex": "1E4E5F",
        "primary_rgb": RGBColor(0x1E, 0x4E, 0x5F),
        "accent_rgb": RGBColor(0xD9, 0x77, 0x06),
        "soft_hex": "EDF4F6",
    },
    "crimson_heritage": {
        "primary_hex": "8B1E1E",
        "primary_rgb": RGBColor(0x8B, 0x1E, 0x1E),
        "accent_rgb": RGBColor(0x16, 0x65, 0x34),
        "soft_hex": "FDF2F2",
    },
}


def _set_cell_shading(cell, fill_hex: str):
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_margins(cell, top=140, bottom=140, left=180, right=180):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for m, val in [("top", top), ("bottom", bottom), ("left", left), ("right", right)]:
        node = OxmlElement(f"w:{m}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def _decode_data_url(data_url: str) -> Optional[bytes]:
    if not data_url or "," not in data_url:
        return None
    try:
        _, b64 = data_url.split(",", 1)
        return base64.b64decode(b64)
    except Exception:
        return None


def export_newsletter_docx(
    payload: Dict[str, Any],
    profile: Dict[str, Any],
    logo_path: Optional[Path] = None,
) -> io.BytesIO:
    """Exports a formatted, photo-rich official newsletter to editable Word (.docx)."""
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.6)
        section.bottom_margin = Inches(0.65)
        section.left_margin = Inches(0.7)
        section.right_margin = Inches(0.7)

    theme_key = payload.get("theme") or "vhh_royal"
    theme = NEWSLETTER_THEMES.get(theme_key, NEWSLETTER_THEMES["vhh_royal"])

    home_name = (profile.get("home_name") or "Our Children's Home").strip()
    motto = (profile.get("motto") or "").strip()
    issue_label = (payload.get("issue_label") or datetime.now().strftime("%B %Y Edition")).strip()
    topic = (payload.get("topic") or f"{home_name} Newsletter").strip()
    subtitle = (payload.get("subtitle") or "").strip()
    sections = payload.get("sections") or []
    images = payload.get("images") or []
    closing_note = (payload.get("closing_note") or "").strip()

    # --- Official Colored Banner Table ---
    banner_tbl = doc.add_table(rows=1, cols=1)
    banner_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    banner_tbl.autofit = False
    banner_cell = banner_tbl.cell(0, 0)
    banner_cell.width = Inches(7.1)
    _set_cell_shading(banner_cell, theme["primary_hex"])
    _set_cell_margins(banner_cell, top=180, bottom=180, left=220, right=220)

    p_top = banner_cell.paragraphs[0]
    p_top.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_top.paragraph_format.space_after = Pt(4)
    if logo_path and logo_path.exists():
        try:
            r_logo = p_top.add_run()
            r_logo.add_picture(str(logo_path), width=Inches(0.85))
            p_top.add_run("\n")
        except Exception:
            pass

    r_home = p_top.add_run(home_name.upper())
    r_home.bold = True
    r_home.font.name = "Georgia"
    r_home.font.size = Pt(17)
    r_home.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    if motto:
        p_motto = banner_cell.add_paragraph()
        p_motto.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_motto.paragraph_format.space_after = Pt(4)
        r_m = p_motto.add_run(motto)
        r_m.italic = True
        r_m.font.name = "Georgia"
        r_m.font.size = Pt(10.5)
        r_m.font.color.rgb = RGBColor(0xE5, 0xE7, 0xEB)

    p_issue = banner_cell.add_paragraph()
    p_issue.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_issue.paragraph_format.space_after = Pt(2)
    r_iss = p_issue.add_run(f"OFFICIAL NEWSLETTER  •  {issue_label.upper()}")
    r_iss.bold = True
    r_iss.font.name = "Calibri"
    r_iss.font.size = Pt(9.5)
    r_iss.font.color.rgb = RGBColor(0xFD, 0xE6, 0x8A)

    # Contact strip
    contact_bits = [
        x for x in [profile.get("address"), profile.get("phone"), profile.get("email"), profile.get("website")] if x
    ]
    if contact_bits:
        p_con = doc.add_paragraph()
        p_con.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_con.paragraph_format.space_before = Pt(6)
        p_con.paragraph_format.space_after = Pt(10)
        r_con = p_con.add_run("  |  ".join(contact_bits))
        r_con.font.name = "Calibri"
        r_con.font.size = Pt(8.5)
        r_con.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

    # --- Topic / Main Headline ---
    p_topic = doc.add_paragraph()
    p_topic.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_topic.paragraph_format.space_before = Pt(4)
    p_topic.paragraph_format.space_after = Pt(4)
    r_t = p_topic.add_run(topic.upper())
    r_t.bold = True
    r_t.font.name = "Georgia"
    r_t.font.size = Pt(16)
    r_t.font.color.rgb = theme["primary_rgb"]

    if subtitle:
        p_sub = doc.add_paragraph()
        p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_sub.paragraph_format.space_after = Pt(12)
        r_s = p_sub.add_run(subtitle)
        r_s.italic = True
        r_s.font.name = "Georgia"
        r_s.font.size = Pt(11)
        r_s.font.color.rgb = RGBColor(0x37, 0x41, 0x51)

    # --- Hero Photo (first uploaded image) ---
    gallery_imgs = []
    if images:
        hero = images[0]
        hero_bytes = _decode_data_url(hero.get("dataUrl", ""))
        if hero_bytes:
            try:
                p_img = doc.add_paragraph()
                p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_img.paragraph_format.space_after = Pt(3)
                p_img.add_run().add_picture(io.BytesIO(hero_bytes), width=Inches(6.2))
                cap = (hero.get("caption") or "").strip()
                if cap:
                    p_cap = doc.add_paragraph()
                    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_cap.paragraph_format.space_after = Pt(12)
                    r_c = p_cap.add_run(cap)
                    r_c.italic = True
                    r_c.font.size = Pt(9.5)
                    r_c.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)
            except Exception:
                pass
        gallery_imgs = images[1:]

    # --- Story Sections ---
    gallery_inserted = False
    for idx, sec in enumerate(sections):
        heading = (sec.get("heading") or "").strip()
        body = (sec.get("body") or "").strip()
        if heading:
            p_h = doc.add_paragraph()
            p_h.paragraph_format.space_before = Pt(10)
            p_h.paragraph_format.space_after = Pt(4)
            r_h = p_h.add_run(heading)
            r_h.bold = True
            r_h.font.name = "Georgia"
            r_h.font.size = Pt(13)
            r_h.font.color.rgb = theme["primary_rgb"]

        for para in body.split("\n\n"):
            cleaned = para.strip()
            if cleaned:
                p = doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                p.paragraph_format.space_after = Pt(8)
                p.paragraph_format.line_spacing = 1.2
                _add_formatted_runs(p, cleaned, font_name="Times New Roman", font_size_pt=11.5)

        # Place gallery photos nicely after the first or second section
        if gallery_imgs and not gallery_inserted and (idx == 1 or idx == len(sections) - 1):
            gallery_inserted = True
            cols = min(2, len(gallery_imgs))
            rows = (len(gallery_imgs) + cols - 1) // cols
            g_tbl = doc.add_table(rows=rows, cols=cols)
            g_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            for g_idx, img_obj in enumerate(gallery_imgs):
                r_i, c_i = divmod(g_idx, cols)
                cell = g_tbl.cell(r_i, c_i)
                _set_cell_margins(cell, top=60, bottom=80, left=80, right=80)
                img_bytes = _decode_data_url(img_obj.get("dataUrl", ""))
                if img_bytes:
                    try:
                        p_g = cell.paragraphs[0]
                        p_g.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        p_g.paragraph_format.space_after = Pt(3)
                        p_g.add_run().add_picture(io.BytesIO(img_bytes), width=Inches(3.15 if cols == 2 else 5.5))
                        cap = (img_obj.get("caption") or "").strip()
                        if cap:
                            p_gc = cell.add_paragraph()
                            p_gc.alignment = WD_ALIGN_PARAGRAPH.CENTER
                            r_gc = p_gc.add_run(cap)
                            r_gc.italic = True
                            r_gc.font.size = Pt(9)
                            r_gc.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)
                    except Exception:
                        pass

    # --- Closing Note Box ---
    if closing_note:
        close_tbl = doc.add_table(rows=1, cols=1)
        close_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        c_cell = close_tbl.cell(0, 0)
        c_cell.width = Inches(7.1)
        _set_cell_shading(c_cell, theme["soft_hex"])
        _set_cell_margins(c_cell, top=120, bottom=120, left=180, right=180)
        p_cl = c_cell.paragraphs[0]
        p_cl.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cl.paragraph_format.space_after = Pt(4)
        _add_formatted_runs(p_cl, closing_note, font_name="Georgia", font_size_pt=11)

        founder = (profile.get("founder_name") or "").strip()
        ftitle = (profile.get("founder_title") or "").strip()
        if founder:
            p_sig = c_cell.add_paragraph()
            p_sig.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r_sig = p_sig.add_run(f"— {founder}" + (f", {ftitle}" if ftitle else ""))
            r_sig.bold = True
            r_sig.font.name = "Georgia"
            r_sig.font.size = Pt(10.5)
            r_sig.font.color.rgb = theme["primary_rgb"]

    out = io.BytesIO()
    doc.save(out)
    out.seek(0)
    return out
