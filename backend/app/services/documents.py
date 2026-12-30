"""Generated document rendering (Phase 4.5): PDF (fpdf2) + DOCX (python-docx).

Documents are rendered deterministically from the tailored resume / cover
letter using built-in Helvetica (latin-1) so no external font files are
required. Every write happens atomically inside
``GENERATED_DOCS_DIR/<user_id>/`` and download paths are validated to stay
inside that user's directory (defence against path traversal).
"""

from __future__ import annotations

import io
import os
import re
import unicodedata
from pathlib import Path

from app.config import settings

_TRANSLATIONS = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"',
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
    "\u2014": "-", "\u2015": "-", "\u2212": "-",
    "\u2022": "-", "\u2023": "-", "\u25aa": "-", "\u25cf": "-",
    "\u2026": "...", "\u00a0": " ", "\u2007": " ", "\u202f": " ",
    "\u200b": "", "\u200c": "", "\u200d": "", "\ufeff": "",
    "\u2192": "->", "\u20b9": "INR ", "\u2018": "'",
})


def sanitize_latin1(text) -> str:
    """Make text safe for fpdf2's core Helvetica (latin-1) fonts."""
    if text is None:
        return ""
    value = str(text).translate(_TRANSLATIONS)
    cleaned = "".join(
        ch for ch in value if ch in ("\n", "\t") or ord(ch) >= 32
    )
    out: list[str] = []
    for ch in cleaned:
        try:
            ch.encode("latin-1")
            out.append(ch)
        except UnicodeEncodeError:
            fallback = (
                unicodedata.normalize("NFKD", ch)
                .encode("latin-1", "ignore")
                .decode("latin-1")
            )
            out.append(fallback if fallback else "?")
    return "".join(out)


def safe_component(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", str(value or ""))
    cleaned = cleaned.strip("._") or "user"
    return cleaned[:120]


def _as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _join_nonempty(values, sep: str = " | ") -> str:
    return sep.join(v for v in (_as_text(x) for x in values) if v)


def _resume_name(tailored: dict) -> str:
    return _as_text(
        tailored.get("name") or tailored.get("full_name")
        or (tailored.get("contact") or {}).get("name")
    ) or "Resume"


def _contact_line(tailored: dict) -> str:
    contact = tailored.get("contact") if isinstance(tailored.get("contact"), dict) else {}
    parts = [
        tailored.get("email") or contact.get("email"),
        tailored.get("phone") or contact.get("phone"),
        tailored.get("location") or contact.get("location"),
        tailored.get("linkedin") or contact.get("linkedin"),
    ]
    links = tailored.get("links")
    if isinstance(links, list):
        parts.extend(links)
    return _join_nonempty(parts)


def _skill_list(tailored: dict) -> list[str]:
    skills = tailored.get("skills")
    if isinstance(skills, str):
        skills = [s.strip() for s in skills.split(",")]
    if not isinstance(skills, list):
        return []
    return [_as_text(s) for s in skills if _as_text(s)]


def _experience_block(entry) -> tuple[str, list[str]]:
    """Return (heading_line, detail_lines) for one experience entry."""
    if isinstance(entry, str):
        return entry.strip(), []
    if not isinstance(entry, dict):
        return _as_text(entry), []
    role = _as_text(entry.get("role") or entry.get("title") or entry.get("position"))
    org = _as_text(
        entry.get("company") or entry.get("employer") or entry.get("organization")
    )
    dates = _as_text(
        entry.get("dates") or entry.get("duration") or entry.get("period")
        or entry.get("date_range")
        or " ".join(
            x for x in (
                _as_text(entry.get("start_date")),
                _as_text(entry.get("end_date")),
            ) if x
        )
    )
    location = _as_text(entry.get("location"))
    head_parts = []
    if role and org:
        head_parts.append(f"{role} - {org}")
    elif role or org:
        head_parts.append(role or org)
    meta = _join_nonempty([dates, location], sep=", ")
    if meta:
        head_parts.append(f"({meta})" if head_parts else meta)
    heading = " ".join(head_parts) or _as_text(entry.get("name"))
    details: list[str] = []
    desc = entry.get("description") or entry.get("summary")
    if _as_text(desc):
        details.append(_as_text(desc))
    bullets = entry.get("bullets") or entry.get("highlights") or []
    if isinstance(bullets, list):
        for bullet in bullets:
            text = _as_text(bullet)
            if text:
                details.append(f"- {text}")
    return heading, details


def _project_block(entry) -> tuple[str, list[str]]:
    if isinstance(entry, str):
        return entry.strip(), []
    if not isinstance(entry, dict):
        return _as_text(entry), []
    name = _as_text(entry.get("name") or entry.get("title") or entry.get("project"))
    details: list[str] = []
    desc = entry.get("description") or entry.get("summary")
    if _as_text(desc):
        details.append(_as_text(desc))
    tech = entry.get("technologies") or entry.get("skills") or entry.get("tech_stack")
    if isinstance(tech, list):
        tech_text = ", ".join(_as_text(t) for t in tech if _as_text(t))
    else:
        tech_text = _as_text(tech)
    if tech_text:
        details.append(f"Technologies: {tech_text}")
    link = _as_text(entry.get("link") or entry.get("url"))
    if link:
        details.append(link)
    bullets = entry.get("bullets") or entry.get("highlights") or []
    if isinstance(bullets, list):
        for bullet in bullets:
            text = _as_text(bullet)
            if text:
                details.append(f"- {text}")
    return name, details


def _education_block(entry) -> str:
    if isinstance(entry, str):
        return entry.strip()
    if not isinstance(entry, dict):
        return _as_text(entry)
    degree = _as_text(entry.get("degree") or entry.get("qualification"))
    field = _as_text(entry.get("field") or entry.get("major") or entry.get("specialization"))
    if degree and field and field.lower() not in degree.lower():
        degree = f"{degree} in {field}"
    institution = _as_text(
        entry.get("institution") or entry.get("school") or entry.get("college")
        or entry.get("university")
    )
    year = _as_text(
        entry.get("year") or entry.get("graduation_year") or entry.get("end_year")
        or entry.get("dates") or entry.get("duration")
    )
    gpa = _as_text(entry.get("gpa") or entry.get("grade") or entry.get("cgpa"))
    head = _join_nonempty([degree, institution], sep=" - ") or _as_text(entry.get("name"))
    tail = _join_nonempty([year, f"GPA: {gpa}" if gpa else ""], sep=", ")
    if head and tail:
        return f"{head} ({tail})"
    return head or tail


def _simple_item(item) -> str:
    if isinstance(item, dict):
        name = _as_text(
            item.get("name") or item.get("title") or item.get("certification")
            or item.get("award")
        )
        issuer = _as_text(item.get("issuer") or item.get("organization") or item.get("institution"))
        year = _as_text(item.get("year") or item.get("date"))
        desc = _as_text(item.get("description") or item.get("summary"))
        head = _join_nonempty([name, issuer], sep=" - ")
        if year:
            head = f"{head} ({year})" if head else year
        if desc:
            head = f"{head}: {desc}" if head else desc
        return head or _as_text(item)
    return _as_text(item)


def resume_sections(tailored: dict) -> list[tuple[str, list[str]]]:
    """Structured resume content shared by PDF/DOCX/plain-text renderers."""
    tail = tailored if isinstance(tailored, dict) else {}
    sections: list[tuple[str, list[str]]] = []

    summary = _as_text(tail.get("summary"))
    if summary:
        sections.append(("Professional Summary", [summary]))

    skills = _skill_list(tail)
    if skills:
        sections.append(("Skills", [", ".join(skills)]))

    experience = tail.get("experience") or []
    if isinstance(experience, list) and experience:
        lines: list[str] = []
        for entry in experience:
            heading, details = _experience_block(entry)
            if heading:
                lines.append(heading)
            lines.extend(details)
        if lines:
            sections.append(("Experience", lines))

    projects = tail.get("projects") or []
    if isinstance(projects, list) and projects:
        lines = []
        for entry in projects:
            heading, details = _project_block(entry)
            if heading:
                lines.append(heading)
            lines.extend(details)
        if lines:
            sections.append(("Projects", lines))

    education = tail.get("education") or []
    if isinstance(education, list) and education:
        lines = [line for line in (_education_block(e) for e in education) if line]
        if lines:
            sections.append(("Education", lines))

    for key, label in (
        ("certifications", "Certifications"),
        ("achievements", "Achievements"),
        ("awards", "Awards"),
        ("languages", "Languages"),
        ("publications", "Publications"),
    ):
        items = tail.get(key) or []
        if isinstance(items, list):
            lines = [line for line in (_simple_item(i) for i in items) if line]
            if lines:
                sections.append((label, lines))

    return sections


# --------------------------------------------------------------- PDF (fpdf2)

def _new_pdf():
    from fpdf import FPDF

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(15, 15, 15)
    pdf.add_page()
    return pdf


def _pdf_line(pdf, text: str, *, size: float = 10, bold: bool = False,
              space_before: float = 0.0, height: float = 5.5) -> None:
    if space_before:
        pdf.ln(space_before)
    pdf.set_font("Helvetica", "B" if bold else "", size)
    safe = sanitize_latin1(text) or " "
    pdf.multi_cell(0, height, safe, new_x="LMARGIN", new_y="NEXT")


def render_resume_pdf(tailored: dict) -> bytes:
    pdf = _new_pdf()
    pdf.set_font("Helvetica", "B", 18)
    pdf.multi_cell(
        0, 9, sanitize_latin1(_resume_name(tailored)) or "Resume",
        new_x="LMARGIN", new_y="NEXT", align="C",
    )
    contact = _contact_line(tailored)
    if contact:
        pdf.set_font("Helvetica", "", 9.5)
        pdf.multi_cell(
            0, 5, sanitize_latin1(contact), new_x="LMARGIN", new_y="NEXT", align="C"
        )
    for title, lines in resume_sections(tailored):
        _pdf_line(pdf, title, size=12, bold=True, space_before=4, height=7)
        for line in lines:
            _pdf_line(pdf, line, size=10)
    return bytes(pdf.output())


def render_cover_letter_pdf(cover_letter: str) -> bytes:
    pdf = _new_pdf()
    text = cover_letter or ""
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            pdf.ln(4)
            continue
        _pdf_line(pdf, line, size=10.5, height=6)
    return bytes(pdf.output())


# ----------------------------------------------------------- DOCX (python-docx)

def _new_doc():
    from docx import Document

    doc = Document()
    return doc


def _doc_paragraph(doc, text: str, *, bold: bool = False, style: str | None = None):
    paragraph = doc.add_paragraph(style=style) if style else doc.add_paragraph()
    run = paragraph.add_run(text)
    run.bold = bold
    return paragraph


def render_resume_docx(tailored: dict) -> bytes:
    doc = _new_doc()
    doc.add_heading(_resume_name(tailored) or "Resume", level=0)
    contact = _contact_line(tailored)
    if contact:
        _doc_paragraph(doc, contact)
    for title, lines in resume_sections(tailored):
        doc.add_heading(title, level=1)
        for line in lines:
            if line.startswith("- "):
                doc.add_paragraph(line[2:], style="List Bullet")
            else:
                _doc_paragraph(doc, line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def render_cover_letter_docx(cover_letter: str) -> bytes:
    doc = _new_doc()
    for raw_line in (cover_letter or "").splitlines():
        line = raw_line.strip()
        if line:
            _doc_paragraph(doc, line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def render_answers_pdf(items: list[dict], title: str = "Application Answers") -> bytes:
    pdf = _new_pdf()
    _pdf_line(pdf, title, size=16, bold=True, height=9)
    for item in items:
        question = _as_text(item.get("question"))
        answer = _as_text(item.get("effective_answer") or item.get("generated_answer"))
        if not answer:
            answer = "(To be completed by the applicant)"
        _pdf_line(pdf, question, size=11, bold=True, space_before=4, height=6.5)
        _pdf_line(pdf, answer, size=10)
    return bytes(pdf.output())


def render_answers_docx(items: list[dict], title: str = "Application Answers") -> bytes:
    doc = _new_doc()
    doc.add_heading(title, level=0)
    for item in items:
        question = _as_text(item.get("question"))
        answer = _as_text(item.get("effective_answer") or item.get("generated_answer"))
        if not answer:
            answer = "(To be completed by the applicant)"
        doc.add_heading(question or "Question", level=2)
        _doc_paragraph(doc, answer)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------- storage helpers

def docs_root() -> Path:
    return Path(settings.GENERATED_DOCS_DIR).expanduser()


def user_docs_dir(user_id: str) -> Path:
    path = docs_root() / safe_component(user_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _relative_to_root(path: Path) -> str:
    try:
        return path.resolve().relative_to(docs_root().resolve()).as_posix()
    except ValueError:
        return path.name


def save_resume_documents(
    user_id: str,
    variant_id: str,
    tailored: dict,
) -> dict:
    """Render PDF + DOCX for a resume variant and store them atomically.

    Returns paths relative to GENERATED_DOCS_DIR (e.g. ``<user>/<file>``).
    """
    directory = user_docs_dir(user_id)
    stem = f"resume_variant_{safe_component(variant_id)}"
    pdf_path = directory / f"{stem}.pdf"
    docx_path = directory / f"{stem}.docx"
    _atomic_write(pdf_path, render_resume_pdf(tailored))
    _atomic_write(docx_path, render_resume_docx(tailored))
    if not pdf_path.exists() or not docx_path.exists():  # pragma: no cover
        raise RuntimeError("document generation failed")
    return {
        "pdf_path": _relative_to_root(pdf_path),
        "docx_path": _relative_to_root(docx_path),
    }


def save_cover_letter_documents(
    user_id: str,
    application_id: str,
    cover_letter: str,
) -> dict:
    directory = user_docs_dir(user_id)
    stem = f"cover_letter_{safe_component(application_id)}"
    pdf_path = directory / f"{stem}.pdf"
    docx_path = directory / f"{stem}.docx"
    _atomic_write(pdf_path, render_cover_letter_pdf(cover_letter))
    _atomic_write(docx_path, render_cover_letter_docx(cover_letter))
    return {
        "pdf_path": _relative_to_root(pdf_path),
        "docx_path": _relative_to_root(docx_path),
    }


def resolve_document_path(user_id: str, stored_path: str | None) -> Path | None:
    """Resolve a stored relative path, refusing anything outside the user dir."""
    if not stored_path:
        return None
    root = docs_root().resolve()
    user_dir = (root / safe_component(user_id)).resolve()
    candidate = Path(stored_path)
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        resolved = candidate.resolve()
        resolved.relative_to(user_dir)
    except (ValueError, OSError):
        return None
    if not resolved.is_file():
        return None
    return resolved


def document_media_type(fmt: str) -> str:
    return (
        "application/pdf"
        if fmt == "pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
