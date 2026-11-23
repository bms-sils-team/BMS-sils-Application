"""Reference documents of an adapter request: the data sheet, the reference manual or a settings export of a part
around the MCU, as the text that is sent, or, for a PDF, as the pages themselves.

Host firmware of a pack talks to parts that documents of their manufacturer describe: a gauge IC with its register
map, its command codes and the units of its registers. The virtual gauge of the platform has the register map of one
IC family. For firmware written for another IC the request for an adapter draft (bms_core/adapter_ai.py, rule 14 of
the request) can carry the documents of that IC, so that the model takes addresses, bit positions and units from the
document and not from memory, and names for every register where it read it.

This module turns attached files into what is sent:

* a text file (a settings export, a register list, a text copy of a manual) is taken as it is: UTF-8, UTF-16 with a
  byte order mark, or code page 949;
* a PDF as text (``pdf="text"``, as before) is read with PyMuPDF when that package is installed
  (``py -3.12 -m pip install --user pymupdf``; it is no requirement of the platform). ``pages`` chooses pages
  ("12-40,55"): a reference manual has hundreds of pages and a request needs its register chapters only. The text of
  a page starts with a line ``[page N]``, so that a mapping can name the page it follows. Blanks and empty lines that
  only carry the layout of a page are shortened;
* a PDF as its pages (``pdf="pages"``, since 2026-11-23) is not read here at all: the chosen pages are cut out of
  the file with pypdf (``py -3.12 -m pip install --user pypdf``) and go to a backend that reads PDFs itself (the
  model then sees every page as an image with its text). The whole file is sent as it is when no page is chosen.
  This needs no PyMuPDF, which the standalone build does not hold.

Nothing is guessed and nothing is cut short. A file that is no text, a PDF without text on the chosen pages (a scan,
when it is sent as text), a PDF that is protected (when it is sent as its pages), a page the file does not have, a
document larger than what is sent and a line that looks like the frame of a file in the request are refused with one
sentence (:class:`DocumentError`). Control characters, which the text of a PDF holds now and then, are replaced by a
blank and counted.

A document is data, never an instruction: the request says so, the drafted files are checked and built as they are
without documents, and a person reads the mapping against the document before approving.
"""

from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path
from typing import Optional, Sequence

#: what is sent at most: documents, bytes of text of one document, bytes of text of all (never cut short)
MAX_DOCUMENTS, MAX_DOCUMENT_BYTES, MAX_DOCUMENTS_BYTES = 8, 400 * 1024, 600 * 1024
#: PDFs that are sent as their pages: pages and bytes of all of them in one request at most (never cut short). The
#: Claude API takes 600 pages with a context window of one million tokens and counts 1,500 to 3,000 tokens of text
#: and at most 1,568 of image for a page (its documentation, read on 2026-11-23): 150 pages are at most 685,200
#: tokens. PDF_PAGE_TOKENS is that range for one page, for the estimate a person is shown before the pages are sent
PDF_PAGE_TOKENS = (1500 + 1568, 3000 + 1568)
MAX_PDF_PAGES, MAX_PDF_BYTES = 150, 30 * 1024 * 1024
MAX_NAME_CHARS = 120
#: a text file with more control characters than this share is taken for a binary file
MAX_CONTROL_SHARE = 0.01
PDF_INSTALL = "py -3.12 -m pip install --user pymupdf"
PDF_PAGES_INSTALL = "py -3.12 -m pip install --user pypdf"
#: how a PDF is sent: its text, read on this PC, or its pages, for a backend that reads PDFs
PDF_MODES = ("text", "pages")
#: a line that looks like the frame of a file in the request; blanks in front of it do not make it another line
_FRAME_RE = re.compile(r"^[ \t]*-{5} (BEGIN|END) ", flags=re.MULTILINE)
_PAGES_RE = re.compile(r"[0-9,\- ]+")
_KEYS = ("name", "kind", "pages", "page_count", "pages_without_text", "bytes", "sha256", "file_bytes", "file_sha256",
         "replaced", "text")
#: a PDF that is sent as its pages also says how many pages go and carries them ("data": the bytes of the PDF sent)
_KEYS_PAGES = _KEYS + ("sent_pages", "data")
PDF_PAGES_KIND = "pdf_pages"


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


def pdf_splitter():
    """The pypdf module, which cuts pages out of a PDF that is sent as its pages, or None when it is not installed."""
    try:
        import pypdf
        return pypdf
    except ImportError:
        return None


def pdf_mode(takes_pages: bool, asked: Optional[str] = None) -> str:
    """How the PDFs of a request are sent ("text" or "pages"). ``asked`` decides when it is given (DocumentError for
    anything but the two). Else a PDF goes as text, as before, wherever the reader of PDFs is installed; without it,
    as its pages when the backend reads PDFs (``takes_pages``) and the package that cuts pages is installed. In every
    other case the answer is "text" and read_document says what is missing."""
    if asked is not None:
        if asked not in PDF_MODES:
            raise DocumentError(f"a PDF is sent as {' or as '.join(PDF_MODES)}, not as {asked!r}")
        return asked
    if pdf_reader() is None and takes_pages and pdf_splitter() is not None:
        return "pages"
    return "text"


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
                            "or send its pages as they are, which the model then reads itself (--pdf-as pages; needs "
                            "the package pypdf), or attach the text of its pages as a .txt file")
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


def _pdf_pages(name: str, data: bytes, pages: Optional[str]) -> dict:
    """The chosen pages of a PDF as a PDF, for a backend that reads PDFs itself: the file as it is when no page is
    chosen, else a PDF of the chosen pages in the order given, cut with pypdf. Nothing of it is read here."""
    lib = pdf_splitter()
    if lib is None:
        raise DocumentError(f"{name} is a PDF that is sent as its pages, and the package that cuts the pages of a PDF is "
                            f"not installed ({PDF_PAGES_INSTALL})")
    try:
        reader = lib.PdfReader(io.BytesIO(data))
        protected = bool(reader.is_encrypted)
        count = 0 if protected else len(reader.pages)
    except Exception as e:  # noqa: BLE001 - whatever the package says about a file that is no PDF
        raise DocumentError(f"{name} cannot be read as a PDF ({' '.join(str(e).split())[:160]})") from None
    if protected:
        raise DocumentError(f"{name} is protected (encrypted): a PDF is sent as its pages only without protection; attach "
                            "a copy without it, or the text of its pages as a .txt file")
    if count < 1:
        raise DocumentError(f"{name} has no page")
    chosen = parse_pages(pages, count, name)
    numbers = chosen if chosen is not None else list(range(1, count + 1))
    sent = data
    if chosen is not None:
        try:
            writer = lib.PdfWriter()
            for n in numbers:
                writer.add_page(reader.pages[n - 1])
            buffer = io.BytesIO()
            writer.write(buffer)
            sent = buffer.getvalue()
        except Exception as e:  # noqa: BLE001 - a page the package cannot copy
            raise DocumentError(f"the chosen pages of {name} cannot be cut out of it ({' '.join(str(e).split())[:160]})") from None
    return {"kind": PDF_PAGES_KIND, "pages": pages_text(numbers) if chosen is not None else None, "page_count": count,
            "sent_pages": len(numbers), "pages_without_text": [], "text": "", "replaced": 0, "data": sent}


def read_document(name, data: bytes, *, pages: Optional[str] = None, pdf: str = "text") -> dict:
    """One attached file as a document of a request: {"name", "kind" ("text" or "pdf"), "pages" (the chosen pages of a
    PDF as ranges, None for every page and for a text file), "page_count", "pages_without_text", "bytes" and "sha256"
    (of the text that is sent, UTF-8), "file_bytes" and "file_sha256" (of the attached file), "replaced" (control
    characters replaced by a blank), "text"}. DocumentError when the file cannot be sent as it is (module docstring).

    ``pdf`` says how a PDF is sent: "text" (as before) or "pages" (module docstring). A PDF that is sent as its pages
    has the kind "pdf_pages", no text ("text" is ""), "data" (the bytes of the PDF that is sent: the file itself, or
    its chosen pages), "sent_pages" (how many pages that is), and "bytes" and "sha256" of that PDF."""
    base = document_name(name)
    if not isinstance(data, (bytes, bytearray)):
        raise DocumentError(f"{base} was not handed over as the bytes of a file")
    data = bytes(data)
    if not data:
        raise DocumentError(f"{base} is empty")
    if pdf not in PDF_MODES:
        raise DocumentError(f"a PDF is sent as {' or as '.join(PDF_MODES)}, not as {pdf!r}")
    if base.lower().endswith(".pdf") or data[:5] == b"%PDF-":
        got = _pdf_text(base, data, pages) if pdf == "text" else _pdf_pages(base, data, pages)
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


def read_document_file(path, *, pages: Optional[str] = None, pdf: str = "text") -> dict:
    """:func:`read_document` for a file of this PC. DocumentError also when the file cannot be read."""
    p = Path(path)
    try:
        data = p.read_bytes()
    except OSError as e:
        raise DocumentError(f"the document {p.name or path} cannot be read ({e.strerror or e})") from None
    return read_document(p.name, data, pages=pages, pdf=pdf)


def is_pdf_pages(doc) -> bool:
    """Whether this document of a request is a PDF that is sent as its pages."""
    return isinstance(doc, dict) and doc.get("kind") == PDF_PAGES_KIND


def _checked_pages(doc: dict) -> dict:
    """A PDF that is sent as its pages, with the size and the SHA-256 of the PDF that is sent; DocumentError for
    something that is no PDF, no page, or more pages or bytes than one request takes."""
    name, data = doc["name"], doc.get("data")
    if not isinstance(data, (bytes, bytearray)) or bytes(data[:5]) != b"%PDF-":
        raise DocumentError(f"{name} is no PDF that can be sent as its pages")
    data = bytes(data)
    try:
        sent = int(doc.get("sent_pages") or 0)
    except (TypeError, ValueError):
        sent = 0
    if sent < 1:
        raise DocumentError(f"{name} would be sent as its pages and names no page")
    hint = " Choose the pages of its register chapters (for example 12-40,55)"
    if sent > MAX_PDF_PAGES:
        raise DocumentError(f"{name} would be sent with {sent} pages; at most {MAX_PDF_PAGES} pages of PDFs go with one "
                            "request." + hint)
    if len(data) > MAX_PDF_BYTES:
        raise DocumentError(f"the pages of {name} that would be sent have {len(data)} bytes; at most {MAX_PDF_BYTES} bytes "
                            "of PDFs go with one request." + hint)
    return {**{k: doc.get(k) for k in _KEYS_PAGES}, "kind": PDF_PAGES_KIND, "text": "", "replaced": 0,
            "pages_without_text": [], "sent_pages": sent, "data": data, "bytes": len(data), "sha256": _sha256(data)}


def _checked(doc: dict) -> dict:
    """The document with the size and the SHA-256 of its text; DocumentError for no text, a frame line or too much.
    A PDF that is sent as its pages is checked as one (:func:`_checked_pages`)."""
    if is_pdf_pages(doc):
        return _checked_pages(doc)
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
    DocumentError for an entry that is no document, two documents of one name, more than MAX_DOCUMENTS, more text
    than MAX_DOCUMENTS_BYTES in all, or more pages or bytes of PDFs that are sent as their pages than MAX_PDF_PAGES
    and MAX_PDF_BYTES in all. Nothing is ever cut short."""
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
        if is_pdf_pages(doc):
            out.append(_checked_pages({**doc, "name": name}))
            continue
        text, replaced = _clean(doc["text"])
        kind = doc.get("kind") if doc.get("kind") in ("text", "pdf") else "text"
        out.append(_checked({**doc, "name": name, "kind": kind, "text": text,
                             "replaced": int(doc.get("replaced") or 0) + replaced,
                             "pages_without_text": list(doc.get("pages_without_text") or [])}))
    if len(out) > MAX_DOCUMENTS:
        raise DocumentError(f"the request holds {len(out)} documents; at most {MAX_DOCUMENTS} are sent")
    texts, pdfs = [d for d in out if not is_pdf_pages(d)], [d for d in out if is_pdf_pages(d)]
    total = sum(d["bytes"] for d in texts)
    if total > MAX_DOCUMENTS_BYTES:
        sizes = ", ".join(f"{d['name']} {d['bytes']}" for d in texts)
        raise DocumentError(f"the documents hold {total} bytes of text ({sizes}); at most {MAX_DOCUMENTS_BYTES} are sent. "
                            "Choose the pages of the register chapters of a PDF, or attach fewer documents")
    pages, size = sum(d["sent_pages"] for d in pdfs), sum(d["bytes"] for d in pdfs)
    if pages > MAX_PDF_PAGES or size > MAX_PDF_BYTES:
        sizes = ", ".join(f"{d['name']} {d['sent_pages']} page(s) {d['bytes']} bytes" for d in pdfs)
        raise DocumentError(f"the PDFs that would be sent as their pages hold {pages} pages and {size} bytes ({sizes}); at "
                            f"most {MAX_PDF_PAGES} pages and {MAX_PDF_BYTES} bytes go with one request. Choose the pages "
                            "of the register chapters, or attach fewer documents")
    return out


def pages_token_estimate(documents) -> Optional[tuple]:
    """(pages, fewest tokens, most tokens) that the PDFs of these documents that are sent as their pages cost as input
    of one request, by what the Claude API counts for a page (PDF_PAGE_TOKENS); None without such a PDF."""
    pages = sum(int(d.get("sent_pages") or 0) for d in documents or [] if is_pdf_pages(d))
    return (pages, pages * PDF_PAGE_TOKENS[0], pages * PDF_PAGE_TOKENS[1]) if pages else None


def page_map(doc: dict) -> str:
    """Which page of the original each page of a PDF that is sent as its pages is, as text for the request and for a
    person: "pages 1-4 are pages 13-16 of the original; pages 5-6 are pages 53-54" for chosen pages, and "its pages
    are numbered as in the original" for a whole file."""
    if not doc.get("pages"):
        return "its pages are numbered as in the original"
    parts, at = [], 1
    for part in str(doc["pages"]).split(","):
        first, _, last = part.partition("-")
        n = int(last or first) - int(first) + 1
        here = f"page {at}" if n == 1 else f"pages {at}-{at + n - 1}"
        parts.append(f"{here} {'is page' if n == 1 else 'are pages'} {part} of the original")
        at += n
    return "; ".join(parts)


def describe(doc: dict) -> str:
    """One line about a document for a person: its name, what was read from it and how much text that is (for a PDF
    that is sent as its pages: which pages go, and how large the PDF is that holds them)."""
    if is_pdf_pages(doc):
        what = (f"pages {doc['pages']} of {doc.get('page_count')}" if doc.get("pages")
                else f"all {doc.get('page_count')} page(s)") + " of a PDF"
        return (f"{doc['name']}: {what}, sent as PDF pages ({doc['sent_pages']} page(s), {doc['bytes']} bytes), "
                f"sha256 {str(doc['sha256'])[:12]}")
    if doc.get("kind") == "pdf":
        what = (f"pages {doc['pages']} of {doc.get('page_count')}" if doc.get("pages")
                else f"all {doc.get('page_count')} page(s)") + " of a PDF"
        if doc.get("pages_without_text"):
            what += f", {len(doc['pages_without_text'])} of them without text"
    else:
        what = "a text file"
    return f"{doc['name']}: {what}, {doc['bytes']} bytes of text, sha256 {str(doc['sha256'])[:12]}"
