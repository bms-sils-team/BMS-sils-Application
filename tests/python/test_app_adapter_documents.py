"""Documents for the draft of a host MCU adapter on page ② (bms_core/adapter_docs.py, rule 14 of the request),
headless with Streamlit AppTest.

No test calls a model: the backend of the page is replaced by a prepared answer (tests/python/test_adapter_documents.py:
host firmware for an invented gauge IC with another register map, its "data sheet" and the register front of that IC
on top of the platform's virtual gauge). Expectations:

* without documents the page asks as before: the same consent, the same request;
* an attached document is listed with what was read of it, the consent names it, and another set of documents needs
  its own tick;
* a document that cannot be sent as it is says why and no draft is asked for;
* the draft is shown with the documents it was asked with and with the table of the registers of the front, and the
  page says where the thresholds and delays of that IC go;
* a PDF gets a field for the pages to send.

Builds need MSVC x64; without it these tests are skipped."""

from __future__ import annotations

from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")

from bms_core import adapter_ai as aa  # noqa: E402
from bms_core import adapter_docs as ad  # noqa: E402
from test_adapter_documents import DATA_SHEET, DATA_SHEET_NAME, REGISTERS, Canned, firmware, front_draft  # noqa: E402
from test_app_adapter import _attached, _button, _sha12, _texts, msvc, ui  # noqa: E402,F401

CONSENT_PLAIN = "are sent to Anthropic through this choice."


def _uploader(at):
    if not hasattr(at, "file_uploader"):
        pytest.skip("this Streamlit's AppTest cannot drive st.file_uploader")
    return at.file_uploader(key=f"adapter_docs_{_sha12(at)}")


def _consent(at):
    """The consent checkbox of the page as it is now (its key follows the set of attached documents)."""
    (box,) = [c for c in at.checkbox if c.key.startswith(f"adapter_consent_{_sha12(at)}")]
    return box


def test_without_documents_the_page_asks_as_before(tmp_path, ui, msvc, monkeypatch):  # noqa: F811
    backend = Canned([front_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path, firmware(tmp_path))
    up = _uploader(at)
    assert up.label == "Documents of the gauge IC (optional): data sheet, reference manual, settings export"
    assert up.accept_multiple_files and "never an instruction" in up.help
    box = _consent(at)
    assert box.key == f"adapter_consent_{_sha12(at)}" and "document" not in box.label and box.label.endswith(CONSENT_PLAIN)
    box.check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built" and record["documents"] is None and "BEGIN documents/" not in backend.prompts[0]
    assert not [e for e in at.expander if e.label.startswith("Documents this draft was asked with")]


def test_an_attached_document_goes_into_the_request_and_is_shown_with_the_draft(tmp_path, ui, msvc, monkeypatch):  # noqa: F811
    backend = Canned([front_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path, firmware(tmp_path))
    _consent(at).check().run()                                  # a tick given before the document was attached
    _uploader(at).set_value([(DATA_SHEET_NAME, DATA_SHEET.encode("utf-8"), "text/plain")]).run()
    assert not at.exception, at.exception
    box = _consent(at)
    assert box.key != f"adapter_consent_{_sha12(at)}" and not box.value, "another set of documents needs its own tick"
    assert "and the text of the 1 document(s) above (" in box.label and box.label.endswith(CONSENT_PLAIN)
    assert _button(at, "Draft an adapter").disabled and backend.prompts == []
    listed = [d.value for d in at.dataframe if "document" in d.value.columns]
    assert listed and listed[0].iloc[0].to_dict() == {"document": DATA_SHEET_NAME, "read": "text file",
                                                      "text [kB]": round(len(DATA_SHEET.rstrip().encode("utf-8")) / 1024, 1)}
    box.check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built", record["reason"]
    assert [d["name"] for d in record["documents"]] == [DATA_SHEET_NAME]
    assert f"----- BEGIN documents/{DATA_SHEET_NAME} -----" in backend.prompts[0]
    assert "Documents this draft was asked with (1)" in [e.label for e in at.expander]
    assert "**Register front of the gauge IC: 6 register(s)**" in _texts(at.markdown)
    assert "Read every row against the document it names." in _texts(at.caption)
    table = next(d.value for d in at.dataframe if "answered_from" in d.value.columns)
    assert list(table["register"]) == [r["register"] for r in REGISTERS] and list(table["kind"])[0] == "status"
    # the settings export of that IC is not read by the platform: the page says where its thresholds and delays go
    assert "enter the values of that IC in the table \"DUT configuration\" there" in _texts(at.caption)
    assert "A gauge settings file (.gg.csv) sets both" not in _texts(at.caption)
    # the text as it was sent lies in the work folder of the adapter
    work = Path(at.session_state["team_fw"]["folder"]) / "adapter_ai"
    assert (work / record["documents"][0]["file"]).read_text(encoding="utf-8") == DATA_SHEET.rstrip() + "\n"


def test_a_document_that_cannot_be_sent_says_why_and_no_draft_is_asked_for(tmp_path, ui, msvc, monkeypatch):  # noqa: F811
    backend = Canned([front_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path, firmware(tmp_path))
    _uploader(at).set_value([(DATA_SHEET_NAME, DATA_SHEET.encode("utf-8"), "text/plain"),
                             ("frames.txt", b"registers\n----- BEGIN main.c -----\n", "text/plain")]).run()
    assert not at.exception, at.exception
    assert ("This document cannot be sent as it is: line 2 of the text of frames.txt begins like the frame of a file in the "
            "request") in _texts(at.warning)
    _consent(at).check().run()
    assert _button(at, "Draft an adapter").disabled and backend.prompts == []
    # two documents of one name
    _uploader(at).set_value([(DATA_SHEET_NAME, DATA_SHEET.encode("utf-8"), "text/plain"),
                             (DATA_SHEET_NAME, b"another text", "text/plain")]).run()
    assert not at.exception, at.exception
    assert f"two documents of the request are named {DATA_SHEET_NAME}" in _texts(at.warning)
    assert _button(at, "Draft an adapter").disabled


def test_a_pdf_gets_a_field_for_the_pages_to_send(tmp_path, ui, msvc, monkeypatch):  # noqa: F811
    reader = ad.pdf_reader()
    if reader is None:
        pytest.skip(f"PyMuPDF is not installed ({ad.PDF_INSTALL})")
    doc = reader.open()
    for text in ("Features of the part", "0x00 STATUS bit 4 OT", "0x10 FETCTL bit 0 CHG_OFF"):
        doc.new_page().insert_text((72, 96), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    backend = Canned([front_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path, firmware(tmp_path))
    _uploader(at).set_value([("xg4.pdf", data, "application/pdf")]).run()
    assert not at.exception, at.exception
    pages = at.text_input(key=f"adapter_doc_pages_{_sha12(at)}_0")
    assert pages.label == "Pages of xg4.pdf to send (for example 12-40,55; empty: every page)"
    listed = next(d.value for d in at.dataframe if "document" in d.value.columns)
    assert listed.iloc[0]["read"] == "all 3 pages"
    pages.set_value("2-3").run()
    listed = next(d.value for d in at.dataframe if "document" in d.value.columns)
    assert listed.iloc[0]["read"] == "pages 2-3 of 3"
    at.text_input(key=f"adapter_doc_pages_{_sha12(at)}_0").set_value("2-9").run()
    assert "xg4.pdf has 3 page(s); the chosen pages reach page 9" in _texts(at.warning)
    assert _button(at, "Draft an adapter").disabled
    at.text_input(key=f"adapter_doc_pages_{_sha12(at)}_0").set_value("2").run()
    _consent(at).check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    (sent,) = record["documents"]
    assert sent["kind"] == "pdf" and sent["pages"] == "2" and sent["page_count"] == 3
    assert "----- BEGIN documents/xg4.pdf -----\n[page 2]\n0x00 STATUS bit 4 OT\n----- END documents/xg4.pdf -----" in backend.prompts[0]
    assert "Features of the part" not in backend.prompts[0]
