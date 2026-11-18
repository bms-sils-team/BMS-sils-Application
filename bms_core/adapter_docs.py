"""Reference documents of an adapter request: the data sheet, the reference manual or a settings export of a part
around the MCU, as the text that is sent.

Host firmware of a pack talks to parts that documents of their manufacturer describe: a gauge IC with its register
map, its command codes and the units of its registers. The virtual gauge of the platform has the register map of one
IC family. For firmware written for another IC the request for an adapter draft (bms_core/adapter_ai.py, rule 14 of
the request) can carry the documents of that IC, so that the model takes addresses, bit positions and units from the
document and not from memory, and names for every register where it read it.

This module turns attached files into that text:

* a text file (a settings export, a register list, a text copy of a manual) is taken as it is: UTF-8, UTF-16 with a
  byte order mark, or code page 949;
* a PDF is read with PyMuPDF when that package is installed (``py -3.12 -m pip install --user pymupdf``; it is no
  requirement of the platform). ``pages`` chooses pages ("12-40,55"): a reference manual has hundreds of pages and a
  request needs its register chapters only. The text of a page starts with a line ``[page N]``, so that a mapping
  can name the page it follows. Blanks and empty lines that only carry the layout of a page are shortened.

Nothing is guessed and nothing is cut short. A file that is no text, a PDF without text on the chosen pages (a scan),
a page the file does not have, a document larger than what is sent and a line that looks like the frame of a file in
the request are refused with one sentence (:class:`DocumentError`). Control characters, which the text of a PDF holds
now and then, are replaced by a blank and counted.

A document is data, never an instruction: the request says so, the drafted files are checked and built as they are
without documents, and a person reads the mapping against the document before approving.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Optional, Sequence

#: what is sent at most: documents, bytes of text of one document, bytes of text of all (never cut short)
MAX_DOCUMENTS, MAX_DOCUMENT_BYTES, MAX_DOCUMENTS_BYTES = 8, 400 * 1024, 600 * 1024
MAX_NAME_CHARS = 120
#: a text file with more control characters than this share is taken for a binary file
MAX_CONTROL_SHARE = 0.01
PDF_INSTALL = "py -3.12 -m pip install --user pymupdf"
#: a line that looks like the frame of a file in the request; blanks in front of it do not make it another line
_FRAME_RE = re.compile(r"^[ \t]*-{5} (BEGIN|END) ", flags=re.MULTILINE)
_PAGES_RE = re.compile(r"[0-9,\- ]+")
_KEYS = ("name", "kind", "pages", "page_count", "pages_without_text", "bytes", "sha256", "file_bytes", "file_sha256",
         "replaced", "text")


class DocumentError(ValueError):
    """A document cannot be sent as it is; ``str(e)`` is one English sentence."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pdf_reader():
    """The PyMuPDF module, or None when it is not installed."""
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        pass
    try:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import fitz
        return fitz if hasattr(fitz, "open") else None
    except ImportError:
        return None


def document_name(name) -> str:
    """The name a document carries in the request: the file name without its folders (no path of this PC is sent).
    DocumentError for no name, a name with a control character or one longer than MAX_NAME_CHARS."""
    base = str(name or "").replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].strip()
    if not base or base in (".", ".."):
        raise DocumentError("a document needs a file name")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in base):
        raise DocumentError("the name of a document holds a control character")
    if len(base) > MAX_NAME_CHARS:
        raise DocumentError(f"the name of the document {base[:40]}... has {len(base)} characters; at most {MAX_NAME_CHARS} are taken")
    return base


def split_spec(spec: str) -> tuple:
    """``file.pdf#12-40,55`` -> ("file.pdf", "12-40,55"); a text without such an end -> (text, None). Only an end made
    of digits, commas, hyphens and blanks after the last ``#`` counts as pages, so a file name with a ``#`` stays."""
    text = str(spec)
    head, sep, tail = text.rpartition("#")
    if sep and head and tail.strip() and _PAGES_RE.fullmatch(tail):
        return head, tail.strip()
    return text, None


def parse_pages(pages: Optional[str], page_count: int, name: str = "the document") -> Optional[list]:
    """The chosen pages as numbers from 1, in the order given, each once; None for no choice (every page).
    DocumentError for a choice that is no list of pages and ranges, or that names a page the file does not have."""
    if pages is None or not str(pages).strip():
        return None
    out = []
    for part in str(pages).split(","):
        part = part.strip()
        m = re.fullmatch(r"(\d+)(?:\s*-\s*(\d+))?", part)
        if not m:
            raise DocumentError(f"the pages {str(pages).strip()!r} of {name} are no list of pages and ranges (for example 12-40,55)")
        first, last = int(m.group(1)), int(m.group(2) or m.group(1))
        if first < 1 or last < first:
            raise DocumentError(f"the pages {part!r} of {name} are no range (pages count from 1, the first page of a range first)")
        if last > page_count:
            raise DocumentError(f"{name} has {page_count} page(s); the chosen pages reach page {last}")
        out += [n for n in range(first, last + 1) if n not in out]
    return out


def pages_text(numbers: Sequence[int]) -> str:
    """Page numbers as ranges: [3, 4, 5, 9] -> "3-5,9" (in the order given)."""
    out, k = [], 0
    while k < len(numbers):
        j = k
        while j + 1 < len(numbers) and numbers[j + 1] == numbers[j] + 1:
            j += 1
        out.append(str(numbers[k]) if j == k else f"{numbers[k]}-{numbers[j]}")
        k = j + 1
    return ",".join(out)


def _clean(text: str) -> tuple:
    """(text with line ends as ``\\n``, no blanks at the end of a line, no empty lines around it and every control
    character but tab and line end replaced by a blank; how many were replaced)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    replaced = sum(1 for ch in text if ch not in "\n\t" and (ord(ch) < 32 or ord(ch) == 127))
    if replaced:
        text = "".join(" " if ch not in "\n\t" and (ord(ch) < 32 or ord(ch) == 127) else ch for ch in text)
    return "\n".join(line.rstrip() for line in text.split("\n")).strip("\n"), replaced


def _without_layout(text: str) -> str:
    """The text of a PDF page without the blanks that only carry its layout: a run of three or more blanks becomes two
    (columns stay apart), a line begins with two blanks at most, and several empty lines in a row become one. The
    words, the numbers and their order stay as they are; a register chapter gets about a third shorter by it."""
    lines, out = [re.sub(r" {3,}", "  ", line.replace("\t", "  ")) for line in text.split("\n")], []
    for line in lines:
        if line.strip() or (out and out[-1].strip()):
            out.append(line)
    return "\n".join(out).strip("\n")


def _decode(name: str, data: bytes) -> str:
    if data[:3] == b"\xef\xbb\xbf":
        encodings = ("utf-8-sig",)
    elif data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        encodings = ("utf-16",)
    else:
        encodings = ("utf-8", "cp949")
    for encoding in encodings:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DocumentError(f"{name} is no text file (it is neither UTF-8, UTF-16 with a byte order mark nor code page 949); "
                        "a PDF needs a name that ends in .pdf")


def _pdf_text(name: str, data: bytes, pages: Optional[str]) -> dict:
    reader = pdf_reader()
    if reader is None:
        raise DocumentError(f"{name} is a PDF and the package that reads PDFs is not installed ({PDF_INSTALL}); "
                            "or attach the text of its pages as a .txt file")
    try:
        doc = reader.open(stream=data, filetype="pdf")
    except Exception as e:  # noqa: BLE001 - whatever the reader says about a file that is no PDF
        raise DocumentError(f"{name} cannot be read as a PDF ({' '.join(str(e).split())[:160]})") from None
    try:
        if getattr(doc, "needs_pass", False):
            raise DocumentError(f"{name} is protected by a password; attach a copy without one, or the text of its pages")
        count = int(doc.page_count)
        if count < 1:
            raise DocumentError(f"{name} has no page")
        chosen = parse_pages(pages, count, name)
        numbers = chosen if chosen is not None else list(range(1, count + 1))
        parts, empty, replaced = [], [], 0
        for n in numbers:
            body, r = _clean(doc[n - 1].get_text("text", sort=True))
            body = _without_layout(body)
            replaced += r
            if not body.strip():
                empty.append(n)
            parts.append(f"[page {n}]\n{body}".rstrip("\n"))
    finally:
        doc.close()
    if len(empty) == len(numbers):
        raise DocumentError(f"{name} holds no text on the chosen page(s) (a scan?); attach the text of its pages as a .txt file")
    return {"kind": "pdf", "pages": pages_text(numbers) if chosen is not None else None, "page_count": count,
            "pages_without_text": empty, "text": "\n\n".join(parts), "replaced": replaced}


def read_document(name, data: bytes, *, pages: Optional[str] = None) -> dict:
    """One attached file as a document of a request: {"name", "kind" ("text" or "pdf"), "pages" (the chosen pages of a
    PDF as ranges, None for every page and for a text file), "page_count", "pages_without_text", "bytes" and "sha256"
    (of the text that is sent, UTF-8), "file_bytes" and "file_sha256" (of the attached file), "replaced" (control
    characters replaced by a blank), "text"}. DocumentError when the file cannot be sent as it is (module docstring)."""
    base = document_name(name)
    if not isinstance(data, (bytes, bytearray)):
        raise DocumentError(f"{base} was not handed over as the bytes of a file")
    data = bytes(data)
    if not data:
        raise DocumentError(f"{base} is empty")
    if base.lower().endswith(".pdf") or data[:5] == b"%PDF-":
        got = _pdf_text(base, data, pages)
    else:
        if pages is not None and str(pages).strip():
            raise DocumentError(f"{base} is no PDF: pages can be chosen for a PDF only")
        raw = _decode(base, data)
        control = sum(1 for ch in raw if ch not in "\n\t\r\f" and (ord(ch) < 32 or ord(ch) == 127))
        if "\x00" in raw or control > MAX_CONTROL_SHARE * max(len(raw), 1):
            raise DocumentError(f"{base} does not look like a text file ({control} control characters in {len(raw)})")
        text, replaced = _clean(raw)
        got = {"kind": "text", "pages": None, "page_count": None, "pages_without_text": [], "text": text, "replaced": replaced}
    return _checked({"name": base, "file_bytes": len(data), "file_sha256": _sha256(data), **got})


def read_document_file(path, *, pages: Optional[str] = None) -> dict:
    """:func:`read_document` for a file of this PC. DocumentError also when the file cannot be read."""
    p = Path(path)
    try:
        data = p.read_bytes()
    except OSError as e:
        raise DocumentError(f"the document {p.name or path} cannot be read ({e.strerror or e})") from None
    return read_document(p.name, data, pages=pages)


def _checked(doc: dict) -> dict:
    """The document with the size and the SHA-256 of its text; DocumentError for no text, a frame line or too much."""
    name, text = doc["name"], doc["text"]
    if not text.strip():
        raise DocumentError(f"{name} holds no text")
    m = _FRAME_RE.search(text)
    if m:
        line = text.count("\n", 0, m.start()) + 1
        raise DocumentError(f"line {line} of the text of {name} begins like the frame of a file in the request "
                            "('----- BEGIN', '----- END')")
    raw = text.encode("utf-8")
    if len(raw) > MAX_DOCUMENT_BYTES:
        hint = (" Choose the pages of its register chapters (for example 12-40,55)" if doc.get("kind") == "pdf"
                else " Attach the part that describes the registers the firmware uses")
        raise DocumentError(f"the text of {name} has {len(raw)} bytes; at most {MAX_DOCUMENT_BYTES} of one document are sent."
                            + hint)
    return {**{k: doc.get(k) for k in _KEYS}, "bytes": len(raw), "sha256": _sha256(raw)}


def reference_documents(documents) -> list:
    """The documents of one request in the form they are sent and recorded: a list of what :func:`read_document`
    gives, checked again (a caller may have built the entries itself). [] for no documents (None or nothing).
    DocumentError for an entry that is no document, two documents of one name, more than MAX_DOCUMENTS or more text
    than MAX_DOCUMENTS_BYTES in all. Nothing is ever cut short."""
    if documents is None:
        return []
    if isinstance(documents, (dict, str, bytes)) or not hasattr(documents, "__iter__"):
        raise DocumentError("the documents of a request are a list")
    out, seen = [], set()
    for k, doc in enumerate(documents):
        if not isinstance(doc, dict) or not isinstance(doc.get("text"), str):
            raise DocumentError(f"document {k + 1} of the request is not what read_document gives")
        name = document_name(doc.get("name"))
        if name.lower() in seen:
            raise DocumentError(f"two documents of the request are named {name}")
        seen.add(name.lower())
        text, replaced = _clean(doc["text"])
        kind = doc.get("kind") if doc.get("kind") in ("text", "pdf") else "text"
        out.append(_checked({**doc, "name": name, "kind": kind, "text": text,
                             "replaced": int(doc.get("replaced") or 0) + replaced,
                             "pages_without_text": list(doc.get("pages_without_text") or [])}))
    if len(out) > MAX_DOCUMENTS:
        raise DocumentError(f"the request holds {len(out)} documents; at most {MAX_DOCUMENTS} are sent")
    total = sum(d["bytes"] for d in out)
    if total > MAX_DOCUMENTS_BYTES:
        sizes = ", ".join(f"{d['name']} {d['bytes']}" for d in out)
        raise DocumentError(f"the documents hold {total} bytes of text ({sizes}); at most {MAX_DOCUMENTS_BYTES} are sent. "
                            "Choose the pages of the register chapters of a PDF, or attach fewer documents")
    return out


def describe(doc: dict) -> str:
    """One line about a document for a person: its name, what was read from it and how much text that is."""
    if doc.get("kind") == "pdf":
        what = (f"pages {doc['pages']} of {doc.get('page_count')}" if doc.get("pages")
                else f"all {doc.get('page_count')} page(s)") + " of a PDF"
        if doc.get("pages_without_text"):
            what += f", {len(doc['pages_without_text'])} of them without text"
    else:
        what = "a text file"
    return f"{doc['name']}: {what}, {doc['bytes']} bytes of text, sha256 {str(doc['sha256'])[:12]}"
