"""Multi-format text extractor for school notice attachments (.xlsx, .xls, .docx, .doc, .pdf, .txt)."""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from pypdf import PdfReader

from backend.parsers.workbook import load_workbook_sheets

READABLE_EXTS = {".xlsx", ".xls", ".docx", ".doc", ".pdf", ".txt", ".csv", ".md"}
MAX_TEXT_CHARS = 150_000


def is_readable_attachment(filename: str) -> bool:
    ext = Path(filename.lower()).suffix
    return ext in READABLE_EXTS


def extract_attachment_text(raw_bytes: bytes, filename: str) -> str:
    """Extract readable plain text from an Excel, Word (.doc/.docx), PDF, or text attachment."""
    ext = Path(filename.lower()).suffix
    magic = raw_bytes[:4]

    try:
        if ext in (".xlsx", ".xls") or (magic == b"\xd0\xcf\x11\xe0" and ext != ".doc"):
            if ext == ".doc":
                return _extract_doc_bytes(raw_bytes)
            return _extract_excel_bytes(raw_bytes)
        if ext == ".docx":
            return _extract_docx_bytes(raw_bytes)
        if ext == ".doc":
            return _extract_doc_bytes(raw_bytes)
        if ext == ".pdf" or magic == b"%PDF":
            return _extract_pdf_bytes(raw_bytes)
        if ext in (".txt", ".csv", ".md"):
            for enc in ("utf-8", "gb18030", "gbk"):
                try:
                    return raw_bytes.decode(enc)[:MAX_TEXT_CHARS]
                except UnicodeDecodeError:
                    continue
            return raw_bytes.decode("utf-8", errors="ignore")[:MAX_TEXT_CHARS]
    except Exception:
        return ""
    return ""


def _extract_excel_bytes(raw_bytes: bytes) -> str:
    sheets = load_workbook_sheets(raw_bytes)
    lines: list[str] = []
    for s in sheets:
        if s.nrows == 0 or s.ncols == 0:
            continue
        lines.append(f"[工作表: {s.name}]")
        for r in range(min(s.nrows, 2000)):
            cells = [s.text(r, c) for c in range(min(s.ncols, 60))]
            non_empty = [re.sub(r"\s+", " ", x) for x in cells if x]
            if non_empty:
                lines.append(" | ".join(non_empty))
        if sum(len(x) for x in lines) >= MAX_TEXT_CHARS:
            break
    return "\n".join(lines)[:MAX_TEXT_CHARS]


def _extract_docx_bytes(raw_bytes: bytes) -> str:
    lines: list[str] = []
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        xml_names = [
            n
            for n in zf.namelist()
            if n == "word/document.xml" or re.match(r"^word/(header|footer)\d*\.xml$", n)
        ]
        for name in xml_names:
            root = ET.fromstring(zf.read(name))
            # Extract paragraphs and table rows cleanly
            for elem in root.iter():
                tag = elem.tag.split("}")[-1]
                if tag == "p":
                    texts = [t.text for t in elem.iter() if t.tag.split("}")[-1] == "t" and t.text]
                    line = "".join(texts).strip()
                    if line:
                        lines.append(line)
    # Deduplicate consecutive identical lines sometimes produced inside table cells
    deduped: list[str] = []
    for ln in lines:
        if not deduped or deduped[-1] != ln:
            deduped.append(ln)
    return "\n".join(deduped)[:MAX_TEXT_CHARS]


def _extract_doc_bytes(raw_bytes: bytes) -> str:
    # Handle misnamed .docx saved with .doc extension
    if raw_bytes[:2] == b"PK":
        return _extract_docx_bytes(raw_bytes)

    with tempfile.NamedTemporaryFile(suffix=".doc") as tf:
        tf.write(raw_bytes)
        tf.flush()

        # 1. macOS built-in textutil (fast & accurate for legacy binary .doc!)
        if shutil.which("textutil"):
            out = subprocess.check_output(
                ["textutil", "-convert", "txt", "-stdout", tf.name],
                stderr=subprocess.DEVNULL,
                timeout=15,
            )
            return out.decode("utf-8", errors="replace").strip()[:MAX_TEXT_CHARS]

        # 2. Linux antiword / catdoc / libreoffice fallback
        if shutil.which("antiword"):
            out = subprocess.check_output(
                ["antiword", "-w", "0", tf.name],
                stderr=subprocess.DEVNULL,
                timeout=15,
            )
            return out.decode("utf-8", errors="replace").strip()[:MAX_TEXT_CHARS]

        if shutil.which("soffice") or shutil.which("libreoffice"):
            bin_cmd = shutil.which("soffice") or shutil.which("libreoffice")
            with tempfile.TemporaryDirectory() as td:
                subprocess.run(
                    [bin_cmd, "--headless", "--convert-to", "txt:Text", "--outdir", td, tf.name],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=20,
                    check=False,
                )
                txt_path = Path(td) / (Path(tf.name).stem + ".txt")
                if txt_path.exists():
                    return txt_path.read_text(encoding="utf-8", errors="replace")[:MAX_TEXT_CHARS]

    # 3. Pure-Python fallback: scan UTF-16LE CJK runs inside OLE binary stream
    decoded = raw_bytes.decode("utf-16-le", errors="ignore")
    chunks = re.findall(r"[\u4e00-\u9fff0-9A-Za-z，。、：；（）()《》\-—·:\s]{6,}", decoded)
    cleaned = [re.sub(r"\s+", " ", c).strip() for c in chunks if re.search(r"[\u4e00-\u9fff]{2,}", c)]
    return "\n".join(cleaned)[:MAX_TEXT_CHARS]


def _extract_pdf_bytes(raw_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(raw_bytes))
    pages: list[str] = []
    for idx, page in enumerate(reader.pages[:40]):
        txt = (page.extract_text() or "").strip()
        if txt:
            pages.append(f"[第{idx + 1}页]\n{txt}")
        if sum(len(x) for x in pages) >= MAX_TEXT_CHARS:
            break
    return "\n\n".join(pages)[:MAX_TEXT_CHARS]
