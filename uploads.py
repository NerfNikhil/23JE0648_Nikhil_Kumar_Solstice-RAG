"""Small admin-managed, public knowledge-base uploads."""
import hashlib
import io
import json
import re
from pathlib import PurePath
from zipfile import ZipFile
from scan_ocr import OCRFailure, read_page

MAX_BYTES = 1024 * 1024
MAX_CHARS = 8000
MAX_TOTAL_CHARS = 16000
MAX_DOCS = 3
STORE_KEY = "solstice:uploaded-docs:v1"
ALLOWED = {".pdf", ".docx", ".txt", ".json"}


def extract_document(filename, data, *, ocr_pages=None):
    name = PurePath(filename.replace("\\", "/")).name
    suffix = PurePath(name).suffix.lower()
    if suffix not in ALLOWED:
        raise ValueError("Choose a PDF, DOCX, TXT or JSON file.")
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Choose a nonempty file under 1 MB.")
    try:
        if suffix == ".pdf":
            from pypdf import PdfReader
            pdf = PdfReader(io.BytesIO(data))
            if pdf.is_encrypted or len(pdf.pages) > 25:
                raise ValueError("Use an unlocked PDF of at most 25 pages.")
            parts = []
            scans = []
            for number, page in enumerate(pdf.pages, 1):
                # Compressed content can be much bigger than the input file.
                stream = page.get_contents()
                if stream is not None and len(stream.get_data()) > 4 * MAX_BYTES:
                    raise ValueError("PDF page is too complex for this free service.")
                native = page.extract_text() or ""
                # Include a scan with only a short digital header or page number.
                count = sum(ch.isalnum() for ch in native)
                resources = (page.get("/Resources") or {})
                if hasattr(resources, "get_object"):
                    resources = resources.get_object()
                if stream is not None and (not count or (count < 40 and resources.get("/XObject"))):
                    scans.append(number)
                parts.append(native)
                if sum(map(len, parts)) > MAX_CHARS:
                    raise ValueError("Extracted text exceeds 8,000 characters. Split the file.")
            if len(scans) > 5:
                raise ValueError("Split the PDF into files with at most 5 scanned pages each.")
            for number in scans:
                transcribed, method = read_page(data, number)
                if any(c.isalnum() for c in transcribed):
                    parts[number - 1] = transcribed
                    if ocr_pages is not None:
                        ocr_pages.append({"page": number, "engine": method})
                elif not parts[number - 1].strip():
                    raise ValueError(f"No readable text on page {number}. Remove blank pages or use a clearer scan.")
                if sum(map(len, parts)) > MAX_CHARS:
                    raise ValueError("Extracted text exceeds 8,000 characters. Split the file.")
            text = "\n\n".join(parts)
        elif suffix == ".docx":
            from docx import Document
            with ZipFile(io.BytesIO(data)) as archive:
                if sum(x.file_size for x in archive.infolist()) > 8 * MAX_BYTES:
                    raise ValueError("Word file is too large when unpacked.")
            doc = Document(io.BytesIO(data))
            parts = [p.text for p in doc.paragraphs]
            for table in doc.tables:
                parts.extend(" | ".join(c.text for c in row.cells) for row in table.rows)
            text = "\n".join(parts)
        elif suffix == ".json":
            value = json.loads(data.decode("utf-8-sig"))
            if isinstance(value, dict) and isinstance(value.get("docs"), list):
                value = value["docs"]
            if isinstance(value, list) and all(isinstance(d, dict) and isinstance(d.get("content"), str) for d in value):
                text = "\n\n".join(str(d.get("title", "")) + "\n" + d["content"] for d in value)
            elif isinstance(value, dict) and isinstance(value.get("content"), str):
                text = str(value.get("title", "")) + "\n" + value["content"]
            else:
                text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
        else:
            text = data.decode("utf-8-sig")
    except (ValueError, OCRFailure):
        raise
    except Exception:
        raise ValueError("Could not read this file. Check its format.") from None
    text = re.sub(r"[^\S\n]+", " ", text.replace("\r\n", "\n")).strip()
    if not text or not any(c.isalnum() for c in text):
        raise ValueError("No readable text found. Try a clearer scan.")
    if len(text) > MAX_CHARS:
        raise ValueError("Extracted text exceeds 8,000 characters. Split the file.")
    title = name[:160]
    digest = hashlib.sha256((title + "\0" + text).encode()).hexdigest()[:16]
    return {"doc_id": "U-" + digest, "title": title, "content": text}


def validate_collection(docs):
    if not isinstance(docs, list) or any(
        not isinstance(d, dict) or not all(isinstance(d.get(k), str) for k in ("doc_id", "title", "content"))
        or not d["doc_id"].startswith("U-") or len(d["content"]) > MAX_CHARS for d in docs
    ):
        raise ValueError("Invalid stored document collection.")
    if len(docs) > MAX_DOCS or sum(len(d["content"]) for d in docs) > MAX_TOTAL_CHARS:
        raise ValueError("Upload limit: 3 documents and 16,000 characters total. Remove an upload first.")
