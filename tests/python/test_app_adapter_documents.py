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
* a PDF gets a field for the pages to send;
* the settings a draft read from the export of the gauge IC are shown with the draft; page ③ offers them as the DUT
  configuration only after the approval, and using them changes the configuration and says where it comes from.

Builds need MSVC x64; without it these tests are skipped."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")

from bms_core import adapter_ai as aa  # noqa: E402
from bms_core import adapter_docs as ad  # noqa: E402
from test_adapter_documents import (DATA_SHEET, DATA_SHEET_NAME, DRAFTED_DELAYS, DRAFTED_THRESHOLDS, REGISTERS,  # noqa: E402
                                    SETTINGS_EXPORT, SETTINGS_NAME, Canned, PagesBackend, _fake_pdf, _FakePdfLib, firmware,
                                    front_draft, settings_draft)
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


def test_a_pdf_goes_as_its_pages_where_the_backend_reads_pdfs_and_no_reader_is_installed(tmp_path, ui, msvc, monkeypatch):  # noqa: F811
    """The way of the standalone build (2026-11-23): no package of the PC reads PDFs, and the chosen backend reads
    them itself, as both backends of the platform do. The page says how the PDF goes, the consent names the pages
    and what they cost, and the draft keeps the PDF as it went."""
    monkeypatch.setattr(ad, "pdf_reader", lambda: None)
    monkeypatch.setattr(ad, "pdf_splitter", lambda: _FakePdfLib)
    backend = PagesBackend([front_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path, firmware(tmp_path))
    assert "A PDF is sent as its pages: the model reads every page as an image with its text" in _texts(at.caption)
    assert not [c for c in at.checkbox if c.key == f"adapter_pdf_pages_{_sha12(at)}"]         # there is one way only
    _uploader(at).set_value([("xg4_manual.pdf", _fake_pdf(["one", "two", "three"]), "application/pdf")]).run()
    assert not at.exception, at.exception
    at.text_input(key=f"adapter_doc_pages_{_sha12(at)}_0").set_value("2-3").run()
    listed = next(d.value for d in at.dataframe if "document" in d.value.columns)
    assert listed.iloc[0]["read"] == "pages 2-3 of 3, sent as PDF pages" and "PDF sent [kB]" in listed.columns
    box = _consent(at)
    assert "and the 1 document(s) above (" in box.label and "2 page(s) of PDF as they are) are sent to Anthropic" in box.label
    assert "The 2 page(s) of PDF cost about 6,136 to 9,136 input tokens in every request of the draft" in _texts(at.caption)
    box.check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built", record["reason"]
    (sent,) = record["documents"]
    assert sent["kind"] == "pdf_pages" and sent["pages"] == "2-3" and sent["sent_pages"] == 2
    (given,) = backend.attachments
    work = Path(at.session_state["team_fw"]["folder"]) / "adapter_ai"
    assert (work / sent["file"]).read_bytes() == given[0]["data"] == _fake_pdf(["two", "three"])
    assert "%PDF-fake" not in backend.prompts[0] and "documents/xg4_manual.pdf: a PDF of 2 page(s)" in backend.prompts[0]
    shown = next(d.value for d in at.dataframe if "as it was sent" in d.value.columns)
    assert shown.iloc[0]["read"] == "pages 2-3 of 3, sent as PDF pages"
    assert "The pages of a PDF went as they are: the model read them itself" in _texts(at.caption)


def test_the_page_says_when_the_pdfs_are_more_than_the_chosen_backend_takes(tmp_path, ui, msvc, monkeypatch):  # noqa: F811
    """A backend can take fewer bytes of PDFs than the platform sends at most (the command line tool gets them
    through its standard input). The page says so before the button, which stays off, and nothing is asked."""
    monkeypatch.setattr(ad, "pdf_reader", lambda: None)
    monkeypatch.setattr(ad, "pdf_splitter", lambda: _FakePdfLib)
    backend = PagesBackend([front_draft()])
    backend.max_pdf_bytes = 12
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path, firmware(tmp_path))
    _uploader(at).set_value([("xg4_manual.pdf", _fake_pdf(["one", "two", "three"]), "application/pdf")]).run()
    assert not at.exception, at.exception
    warned = _texts(at.warning)
    assert "the PDFs that would be sent as their pages hold" in warned and "this choice takes at most" in warned
    assert _button(at, "Draft an adapter").disabled and backend.prompts == [] and backend.attachments == []
    backend.max_pdf_bytes = 10_000_000
    at.run()
    assert not at.exception, at.exception
    assert "would be sent as their pages hold" not in _texts(at.warning)


def test_where_a_pdf_can_go_both_ways_a_tick_box_sends_its_pages(tmp_path, ui, msvc, monkeypatch):  # noqa: F811
    """A PC with the reader of PDFs and the package that cuts pages, and a backend that reads PDFs: the text is read
    on the PC, as before, unless the person ticks the box. A backend that takes text only gets no such box."""
    monkeypatch.setattr(ad, "pdf_reader", lambda: object())            # installed; this test reads no PDF with it
    monkeypatch.setattr(ad, "pdf_splitter", lambda: _FakePdfLib)
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: PagesBackend([front_draft()]))
    at = _attached(tmp_path, firmware(tmp_path))
    box = at.checkbox(key=f"adapter_pdf_pages_{_sha12(at)}")
    assert box.label.startswith("Send the pages of a PDF as they are (the model reads them") and not box.value
    assert "A PDF is sent as its pages" not in _texts(at.caption)
    box.check().run()
    assert not at.exception, at.exception
    assert "A PDF is sent as its pages: the model reads every page as an image with its text" in _texts(at.caption)
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: Canned([front_draft()]))
    at = _attached(tmp_path / "text_only", firmware(tmp_path / "text_only"))
    assert not [c for c in at.checkbox if c.key == f"adapter_pdf_pages_{_sha12(at)}"]
    assert "A PDF is sent as its pages" not in _texts(at.caption)


def test_the_settings_a_draft_read_are_the_dut_configuration_only_after_the_approval(tmp_path, ui, msvc, monkeypatch):  # noqa: F811
    backend = Canned([settings_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path, firmware(tmp_path))
    _uploader(at).set_value([(DATA_SHEET_NAME, DATA_SHEET.encode("utf-8"), "text/plain"),
                             (SETTINGS_NAME, SETTINGS_EXPORT.encode("utf-8"), "text/plain")]).run()
    _consent(at).check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built", record["reason"]
    assert f"----- BEGIN documents/{SETTINGS_NAME} -----" in backend.prompts[0]
    # page ②: the entries with the draft, and where they go
    assert "**Settings read from the export of the gauge IC: 18 of 24 slots**" in _texts(at.markdown)
    table = next(d.value for d in at.dataframe if "in the export" in d.value.columns and "how" in d.value.columns)
    assert list(table["slot"])[:2] == ["COV trip", "COV recovery"] and table.iloc[0]["in the export"] == "OV_THRESHOLD = 4250"
    assert "once the adapter is approved, page ③ offers them as the DUT configuration" in _texts(at.caption)
    before = list(at.session_state["dut_params"]["thresholds"])
    assert before[0] == 4.2

    # page ③ before the approval: the settings are there, nothing can be used. Since 2026-12-02 they are a part of the
    # page behind a fold, between the gauge settings and the responses (a heading before)
    at.sidebar.radio[0].set_value("③ Requirements & thresholds").run()
    assert not at.exception, at.exception
    parts = [e for e in at.expander if (e.key or "").startswith("fold_part_req_")]
    assert [e.key for e in parts] == ["fold_part_req_set", "fold_part_req_dut", "fold_part_req_gauge", "fold_part_req_drafted",
                                      "fold_part_req_responses"]
    assert parts[3].label == "**Settings of another gauge IC** :gray[18 slot(s) read by the adapter draft]"
    assert parts[3].proto.expanded and "Read by the draft of the adapter of page ②" in _texts(at.caption)
    assert "They can be used here once a person has compared them with the export and approved the adapter." in _texts(at.caption)
    assert not [b for b in at.button if b.key == "gauge_draft_use"]

    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    at.text_input(key=f"adapter_by_{_sha12(at)}").set_value("Kim Lead").run()
    _button(at, "Approve and build with the adapter").click().run()
    assert not at.exception, at.exception
    assert at.session_state["team_fw"]["adapter"]["record"]["status"] == "approved"
    assert list(at.session_state["dut_params"]["thresholds"]) == before, "an approval alone changes no configuration"

    # page ③ after the approval: the entries in the slots, what differs from the requirement set, and the button
    at.sidebar.radio[0].set_value("③ Requirements & thresholds").run()
    assert not at.exception, at.exception
    assert "and Kim Lead approved the adapter with them" in _texts(at.caption)
    assert ("1 slot(s) differ from the configuration derived from REQSET-M50T-3S4P-V0: COV trip 4.25 V (requirement set 4.2). "
            "Runs judge the firmware with these settings against the requirement set.") in _texts(at.warning)
    shown = next(d.value for d in at.dataframe if "from" in d.value.columns and "in the export" in d.value.columns)
    assert len(shown) == 24 and list(shown["from"]).count("adapter draft") == 18 and list(shown["from"]).count("base") == 6
    at.button(key="gauge_draft_use").click().run()
    assert not at.exception, at.exception
    params = at.session_state["dut_params"]
    assert params["thresholds"] == DRAFTED_THRESHOLDS and params["delays"] == DRAFTED_DELAYS
    used = params["gauge_draft"]
    assert used["approved_by"] == "Kim Lead" and used["slots_from_draft"] == 18 and used["documents"] == [DATA_SHEET_NAME, SETTINGS_NAME]
    assert "gauge_file" not in params and "edited_in_ui" in params
    assert "These settings are the DUT configuration in use." in _texts(at.info)
    assert at.button(key="gauge_draft_use").disabled
    assert next(e for e in at.expander if e.key == "fold_part_req_dut").label == \
        "**DUT configuration** :gray[from the settings an adapter draft read]"       # the head of the part says where they come from
    saved = json.loads((ui / "dut_params_ui.json").read_text(encoding="utf-8"))
    assert saved["thresholds"] == DRAFTED_THRESHOLDS and saved["gauge_draft"]["approved_by"] == "Kim Lead"
