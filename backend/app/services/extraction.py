"""Modular resume document extraction engine (resume-intelligence Phase 1).

Design goals
------------
* Layout-aware extraction with reading order that survives two-column
  resumes (the old ``pdfplumber`` page dump interleaved columns).
* A quality gate decides when OCR is worth running: empty text, abnormally
  low text density, or image-dominant pages. Normal text PDFs never pay the
  OCR cost.
* Every extraction returns rich metadata (method, per-page stats, warnings,
  quality score) so downstream parsing can reason about reliability.
* Pure functions over bytes; no DB, no network. OCR is optional and
  guarded: missing Tesseract degrades to a warning, never a crash.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

from app.config import settings

# ---------------------------------------------------------------------------
# Result containers
# ---------------------------------------------------------------------------


@dataclass
class PageInfo:
    """Per-page extraction statistics (kept small — one row per page)."""

    page_number: int  # 1-based
    char_count: int
    image_count: int
    image_coverage: float  # fraction of the page covered by images (0-1)
    width: float | None = None
    height: float | None = None
    ocr_used: bool = False


@dataclass
class ExtractionResult:
    """Everything downstream needs to know about one extraction run."""

    text: str
    file_type: str  # pdf | docx | txt
    method: str  # pymupdf | pdfplumber | ocr | docx | txt
    page_count: int
    pages: list[PageInfo] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    quality: float = 0.0  # 0-1 heuristic extraction quality
    layout: dict = field(default_factory=dict)  # columns per page, etc.

    def to_metadata(self) -> dict:
        """JSON-serializable metadata for persistence."""
        return {
            "file_type": self.file_type,
            "method": self.method,
            "page_count": self.page_count,
            "quality": round(self.quality, 4),
            "warnings": list(self.warnings),
            "layout": dict(self.layout),
            "pages": [
                {
                    "page_number": p.page_number,
                    "char_count": p.char_count,
                    "image_count": p.image_count,
                    "image_coverage": round(p.image_coverage, 4),
                    "ocr_used": p.ocr_used,
                }
                for p in self.pages
            ],
        }


class UnsupportedFileTypeError(ValueError):
    pass


class DocumentExtractionError(ValueError):
    """Raised when no engine could produce usable output."""


# ---------------------------------------------------------------------------
# Quality heuristics
# ---------------------------------------------------------------------------

# Characters that suggest a broken/binary encoding or a scanner artifact.
_GARBLED_RE = re.compile(r"[^\x09\x0a\x0d\x20-\x7e\u00a0-\uffff]")
_WORD_RE = re.compile(r"[A-Za-z]{2,}")


def compute_extraction_quality(text: str, page_count: int) -> float:
    """Heuristic 0-1 extraction quality score.

    Combines text density, garbled-character ratio and dictionary-ish word
    share. Deterministic and cheap; used only to steer fallbacks and to
    annotate confidence downstream.
    """
    if not text or not text.strip():
        return 0.0
    cleaned = text.strip()
    total = len(cleaned)
    garbled = len(_GARBLED_RE.findall(cleaned)) / total
    alnum = sum(c.isalnum() or c.isspace() for c in cleaned) / total
    words = _WORD_RE.findall(cleaned)
    # Real prose averages ~4.5 chars/word; token soup scores lower.
    avg_word_len = (sum(len(w) for w in words) / len(words)) if words else 0.0
    word_factor = min(1.0, avg_word_len / 4.0) if words else 0.0
    density = 1.0
    if page_count > 0:
        density = min(1.0, (total / page_count) / 600.0)  # 600 chars/page is healthy
    score = (
        0.35 * (1.0 - min(1.0, garbled * 8))
        + 0.20 * alnum
        + 0.25 * word_factor
        + 0.20 * density
    )
    return max(0.0, min(1.0, score))


def _needs_ocr(result: ExtractionResult) -> bool:
    """Quality gate: should we attempt OCR for this document?"""
    if result.text and len(result.text.strip()) >= settings.RESUME_MIN_CHARS_PER_PAGE * max(1, result.page_count):
        return False
    if not result.text or not result.text.strip():
        return True
    # Image-dominant document with little text.
    if result.pages:
        image_dominant = any(p.image_coverage > 0.5 for p in result.pages)
        avg_chars = len(result.text.strip()) / max(1, result.page_count)
        if image_dominant and avg_chars < settings.RESUME_MIN_CHARS_PER_PAGE:
            return True
    return False


# ---------------------------------------------------------------------------
# PDF extraction (PyMuPDF primary, pdfplumber fallback, OCR last resort)
# ---------------------------------------------------------------------------


def _detect_columns(blocks: list[tuple[float, float, float, float]], page_width: float) -> int:
    """Detect 1 vs 2 column layout from block x-ranges.

    A gutter is a vertical band around the middle that no block crosses.
    Requires at least 3 blocks and blocks clearly on both sides, otherwise
    single column is assumed (resumes are often 1-column; false positives
    here would scramble reading order).
    """
    if len(blocks) < 3 or page_width <= 0:
        return 1
    mid_lo, mid_hi = page_width * 0.40, page_width * 0.60
    left = [b for b in blocks if b[2] <= mid_hi]
    right = [b for b in blocks if b[0] >= mid_lo]
    crossing = [b for b in blocks if b[0] < mid_lo and b[2] > mid_hi]
    if len(left) >= 2 and len(right) >= 2 and len(crossing) == 0:
        return 2
    return 1


def _pymupdf_page_text(page) -> tuple[str, int]:
    """Reading-order text for one page via PyMuPDF blocks + column sort."""
    raw = page.get_text("blocks")  # (x0, y0, x1, y1, text, block_no, block_type)
    text_blocks = [b for b in raw if b[6] == 0]  # type 0 = text
    rects = [(b[0], b[1], b[2], b[3]) for b in text_blocks]
    columns = _detect_columns(rects, page.rect.width)
    if columns == 2:
        mid = page.rect.width / 2
        left = sorted((b for b in text_blocks if b[2] <= mid), key=lambda b: (round(b[1], 1), b[0]))
        right = sorted((b for b in text_blocks if b[0] > mid), key=lambda b: (round(b[1], 1), b[0]))
        ordered = left + right
    else:
        ordered = sorted(text_blocks, key=lambda b: (round(b[1], 1), b[0]))
    parts = [str(b[4]).strip() for b in ordered if str(b[4]).strip()]
    return "\n".join(parts), columns


def _page_image_coverage(page) -> tuple[int, float]:
    """Count images and the fraction of the page they cover."""
    page_area = abs(page.rect.width * page.rect.height) or 1.0
    covered = 0.0
    count = 0
    try:
        for info in page.get_image_info():
            bbox = info.get("bbox")
            count += 1
            if bbox:
                w = max(0.0, bbox[2] - bbox[0])
                h = max(0.0, bbox[3] - bbox[1])
                covered += w * h
    except Exception:  # noqa: BLE001 — image info is advisory only
        return 0, 0.0
    return count, min(1.0, covered / page_area)


def _import_pymupdf():
    try:
        import pymupdf  # PyMuPDF >= 1.24 exposes the modern name
        return pymupdf
    except ImportError:  # pragma: no cover — older installs
        import fitz
        return fitz


def _extract_pdf_pymupdf(content: bytes) -> ExtractionResult:
    fitz = _import_pymupdf()

    doc = fitz.open(stream=content, filetype="pdf")
    try:
        pages: list[PageInfo] = []
        chunks: list[str] = []
        columns_per_page: list[int] = []
        for i, page in enumerate(doc):
            text, columns = _pymupdf_page_text(page)
            image_count, image_coverage = _page_image_coverage(page)
            pages.append(
                PageInfo(
                    page_number=i + 1,
                    char_count=len(text),
                    image_count=image_count,
                    image_coverage=image_coverage,
                    width=float(page.rect.width),
                    height=float(page.rect.height),
                )
            )
            columns_per_page.append(columns)
            chunks.append(text)
        text = "\n\n".join(c for c in chunks if c)
        return ExtractionResult(
            text=text,
            file_type="pdf",
            method="pymupdf",
            page_count=doc.page_count,
            pages=pages,
            layout={"columns_per_page": columns_per_page},
        )
    finally:
        doc.close()


def _extract_pdf_pdfplumber(content: bytes) -> ExtractionResult:
    import pdfplumber

    pages: list[PageInfo] = []
    chunks: list[str] = []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for i, page in enumerate(pdf.pages):
            text = page.extract_text(x_tolerance=1.5, y_tolerance=3) or ""
            images = getattr(page, "images", []) or []
            page_area = abs(float(page.width) * float(page.height)) or 1.0
            covered = 0.0
            for img in images:
                try:
                    w = max(0.0, float(img.get("x1", 0)) - float(img.get("x0", 0)))
                    h = max(0.0, float(img.get("bottom", 0)) - float(img.get("top", 0)))
                    covered += w * h
                except (TypeError, ValueError):
                    continue
            pages.append(
                PageInfo(
                    page_number=i + 1,
                    char_count=len(text),
                    image_count=len(images),
                    image_coverage=min(1.0, covered / page_area),
                    width=float(page.width),
                    height=float(page.height),
                )
            )
            chunks.append(text)
        page_count = len(pdf.pages)
    text = "\n\n".join(c for c in chunks if c)
    return ExtractionResult(
        text=text,
        file_type="pdf",
        method="pdfplumber",
        page_count=page_count,
        pages=pages,
        layout={"columns_per_page": [1] * page_count},
    )


def _ocr_available() -> tuple[bool, str]:
    try:
        import pytesseract
    except ImportError:
        return False, "pytesseract not installed"
    try:
        pytesseract.get_tesseract_version()
    except Exception:  # noqa: BLE001 — missing binary or broken install
        return False, "Tesseract binary not available"
    return True, ""


def _extract_pdf_ocr(content: bytes, max_pages: int | None = None) -> ExtractionResult:
    """Rasterize pages with PyMuPDF and OCR them with Tesseract.

    Resource-limited: at most ``max_pages`` pages at OCR_DPI, each rendered
    into a bounded pixmap, so a hostile 500-page scan cannot exhaust memory.
    """
    fitz = _import_pymupdf()
    import pytesseract
    from PIL import Image

    limit = max_pages or settings.RESUME_OCR_MAX_PAGES
    doc = fitz.open(stream=content, filetype="pdf")
    pages: list[PageInfo] = []
    chunks: list[str] = []
    warnings: list[str] = []
    try:
        total_pages = doc.page_count
        pages_to_ocr = min(total_pages, limit)
        if total_pages > limit:
            warnings.append(
                f"OCR page limit reached: processed {limit} of {total_pages} pages"
            )
        for i in range(pages_to_ocr):
            page = doc[i]
            pix = page.get_pixmap(dpi=settings.RESUME_OCR_DPI)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            text = pytesseract.image_to_string(img) or ""
            image_count, image_coverage = _page_image_coverage(page)
            pages.append(
                PageInfo(
                    page_number=i + 1,
                    char_count=len(text),
                    image_count=image_count,
                    image_coverage=image_coverage,
                    width=float(page.rect.width),
                    height=float(page.rect.height),
                    ocr_used=True,
                )
            )
            chunks.append(text)
            img.close()
            pix = None
        text = "\n\n".join(c for c in chunks if c)
        result = ExtractionResult(
            text=text,
            file_type="pdf",
            method="ocr",
            page_count=pages_to_ocr,
            pages=pages,
            warnings=warnings,
            layout={"columns_per_page": [1] * pages_to_ocr},
        )
        return result
    finally:
        doc.close()


def _extract_pdf(content: bytes) -> ExtractionResult:
    """PDF pipeline: PyMuPDF -> (quality gate) -> pdfplumber -> OCR."""
    warnings: list[str] = []
    primary: ExtractionResult | None = None
    try:
        primary = _extract_pdf_pymupdf(content)
    except Exception as exc:  # noqa: BLE001 — fall through to pdfplumber
        warnings.append(f"PyMuPDF extraction failed: {type(exc).__name__}")

    if primary is not None and not _needs_ocr(primary):
        primary.warnings.extend(warnings)
        primary.quality = compute_extraction_quality(primary.text, primary.page_count)
        return primary

    # Supplement / fallback engine before paying for OCR.
    fallback: ExtractionResult | None = None
    try:
        fallback = _extract_pdf_pdfplumber(content)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"pdfplumber extraction failed: {type(exc).__name__}")

    candidates = [r for r in (primary, fallback) if r is not None]
    for cand in candidates:
        cand.quality = compute_extraction_quality(cand.text, cand.page_count)

    best = max(candidates, key=lambda r: (r.quality, len(r.text)), default=None)
    if best is not None and not _needs_ocr(best):
        best.warnings.extend(warnings)
        return best

    # Last resort: OCR.
    if settings.RESUME_OCR_ENABLED:
        ok, reason = _ocr_available()
        if ok:
            try:
                ocr = _extract_pdf_ocr(content)
                ocr.quality = compute_extraction_quality(ocr.text, ocr.page_count)
                if ocr.quality >= (best.quality if best else 0.0):
                    ocr.warnings.extend(warnings)
                    return ocr
                if best is not None:
                    best.warnings.append("OCR output scored lower than text layer; kept text layer")
                    return best
                return ocr
            except Exception as exc:  # noqa: BLE001 — OCR must never crash the pipeline
                warnings.append(f"OCR failed: {type(exc).__name__}")
        else:
            warnings.append(f"OCR unavailable ({reason})")

    if best is not None:
        best.warnings.extend(warnings)
        return best
    raise DocumentExtractionError("All PDF extraction engines failed")


# ---------------------------------------------------------------------------
# DOCX / TXT extraction
# ---------------------------------------------------------------------------


def _extract_docx(content: bytes) -> ExtractionResult:
    from docx import Document  # python-docx

    doc = Document(io.BytesIO(content))
    lines: list[str] = []
    # Walk the body in document order so paragraphs and tables interleave
    # exactly as a human reads them.
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    body = doc.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            text = para.text.strip()
            if text:
                lines.append(text)
        elif tag == "tbl":
            table = Table(child, doc)
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    lines.append(" | ".join(cells))
    text = "\n".join(lines)
    return ExtractionResult(
        text=text,
        file_type="docx",
        method="docx",
        page_count=max(1, round(len(text) / 3000)) if text else 0,
        quality=compute_extraction_quality(text, max(1, round(len(text) / 3000)) if text else 1),
        layout={"tables_preserved": True},
    )


def _extract_txt(content: bytes) -> ExtractionResult:
    text = content.decode("utf-8", errors="replace")
    return ExtractionResult(
        text=text,
        file_type="txt",
        method="txt",
        page_count=1,
        quality=compute_extraction_quality(text, 1),
        layout={"encoding_lossy": "\ufffd" in text},
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

SUPPORTED_EXTENSIONS = ("pdf", "docx", "txt", "doc")


def extract_document(content: bytes, file_ext: str) -> ExtractionResult:
    """Extract text + metadata from a resume document.

    Raises UnsupportedFileTypeError for unknown extensions and
    DocumentExtractionError when extraction wholly fails.
    """
    ext = (file_ext or "").lower().lstrip(".")
    if ext == "pdf":
        return _extract_pdf(content)
    if ext == "docx":
        return _extract_docx(content)
    if ext == "txt":
        return _extract_txt(content)
    if ext == "doc":
        # Legacy binary .doc: python-docx cannot read it. Tell the caller
        # precisely instead of silently emitting garbage.
        raise UnsupportedFileTypeError(
            "Legacy .doc files are not supported; please save as .docx or PDF"
        )
    raise UnsupportedFileTypeError(f"Unsupported file extension: {ext}")


def extract_text(content: bytes, file_ext: str) -> str:
    """Back-compat helper: just the text (used by RAG indexing)."""
    try:
        return extract_document(content, file_ext).text
    except (UnsupportedFileTypeError, DocumentExtractionError):
        raise
