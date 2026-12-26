"""One page of a saved PDF as a picture, with the places of its text."""
import asyncio
import base64
import contextlib
import hashlib
import json
from io import BytesIO
import sys

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
import pytest

import conversation_pdf_page as renderer
import orrery_backend as backend
from conversation_history import HistoryUnavailable
from conversation_preview import (RECORDED_PDF_TTL, PreviewUnavailable, RecordedDesktopPdfOrigin,
                                  ReferenceStore, clicked_path, location_of)
from test_conversation_claude_pdf import fixture, issued
from test_markdown_document_media import vault

LINE = {"text": "AB", "start": 0, "box": [1000, 1000, 2000, 1200], "x": [1000, 1500]}


def png(width=60, height=80):
    output = BytesIO()
    Image.new("RGB", (width, height), "white").save(output, format="PNG")
    return output.getvalue()


def small_pdf(*, rotate=0, width=200, height=100):
    """A one-page PDF with a red rectangle in its lower left corner."""
    drawing = b"1 0 0 rg 0 0 50 25 re f"
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Rotate %d /Contents 4 0 R >>" % (width, height, rotate),
               b"<< /Length %d >>\nstream\n%s\nendstream" % (len(drawing), drawing)]
    data, places = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        places.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table = len(data)
    data += b"xref\n0 5\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % at for at in places)
    return data + b"trailer << /Size 5 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % table


@pytest.fixture
def note_pdf(vault):
    root, note = vault
    pdf = root / "attachments" / "report.pdf"
    pdf.write_bytes(b"%PDF-1.4\nA")
    store = ReferenceStore(workspace_roots=[root])
    return store, clicked_path(str(note), store)["document"], pdf, note


@pytest.fixture
def drawn(monkeypatch):
    """Stand in for the macOS renderer; the text reader is not named."""
    calls = []
    monkeypatch.delenv("ORRERY_PDF_PAGE_READER", raising=False)

    def run(raw, page, command=None):
        calls.append((bytes(raw), page, command))
        return png()
    monkeypatch.setattr(backend, "_run_pdf_note_renderer", run)
    return calls


@contextlib.asynccontextmanager
async def served(store):
    app = web.Application(middlewares=[backend.own_page_only, backend.json_writes_only])
    app[backend.CONVERSATION_REFERENCES_KEY] = store
    app.router.add_post("/note", backend.preview_markdown_note)
    async with TestClient(TestServer(app)) as client:
        origin = f"http://127.0.0.1:{client.port}"

        async def ask(body, *, query="", **headers):
            async with client.post("/note" + query, json=body, headers={"Origin": origin, **headers}) as response:
                return response.status, await response.json()
        yield ask


def test_a_page_is_returned_with_the_version_that_a_later_check_compares(note_pdf, drawn):
    store, document, pdf, _ = note_pdf
    link = {"document": document, "target": "report.pdf"}

    async def check():
        async with served(store) as ask:
            status, page = await ask({**link, "pdf_page": 2})
            assert status == 200
            assert base64.b64decode(page.pop("data")) == png()
            version = hashlib.sha256(pdf.read_bytes()).hexdigest()
            assert page == {"ok": True, "kind": "pdf-page", "mime": "image/png", "page": 2, "width": 60, "height": 80,
                            "pdf_version": version, "pages": None, "lines": [], "links": [], **location_of(pdf)}
            assert await ask({**link, "pdf_version": version}) == (200, {"ok": True})
            pdf.write_bytes(b"%PDF-1.4\nB")
            assert await ask({**link, "pdf_version": version}) == (400, {"ok": False, "error": "preview_changed"})
    asyncio.run(check())
    assert drawn == [(b"%PDF-1.4\nA", 2, None)]


@pytest.mark.parametrize("change", [
    {"pdf_page": 0}, {"pdf_page": 10000}, {"pdf_page": True}, {"pdf_page": "1"}, {"pdf_version": "0" * 64},
    {"extra": 1}, {"wiki": "yes"}, {"target": ""}, {"target": "x" * 2001}, {"media": "a" * 32},
], ids=str)
def test_malformed_page_requests_are_refused(note_pdf, drawn, change):
    store, document, _, _ = note_pdf

    async def check():
        async with served(store) as ask:
            status, reply = await ask({"document": document, "target": "report.pdf", "pdf_page": 1, **change})
            assert (status, reply) == (400, {"ok": False, "error": "invalid_query"})
    asyncio.run(check())
    assert not drawn


@pytest.mark.parametrize("request_options", [
    {"query": "?mobile=1"}, {"Origin": "http://localhost.example"}, {"X-Forwarded-For": "192.0.2.1"},
    {"Host": "orrery.example"},
], ids=["phone", "other-origin", "proxied", "other-host"])
def test_only_the_local_page_gets_pdf_pages(note_pdf, drawn, request_options):
    store, document, _, _ = note_pdf

    async def check():
        async with served(store) as ask:
            status, _ = await ask({"document": document, "target": "report.pdf", "pdf_page": 1}, **request_options)
            assert status == 403
    asyncio.run(check())
    assert not drawn


def test_a_page_reply_names_the_file_the_link_leads_to(note_pdf, drawn):
    store, document, first, note = note_pdf
    reply = lambda: backend._pdf_note_result(store, document, "report.pdf", True, page=1)
    assert reply()["location"] == location_of(first)["location"]
    second = note.with_name("report.pdf")
    second.write_bytes(b"%PDF-1.4\nB")
    assert reply()["location"] == location_of(second)["location"] != location_of(first)["location"]
    assert location_of(note) == {}


def test_a_file_replaced_while_its_page_is_drawn_is_refused(note_pdf, monkeypatch):
    store, document, pdf, _ = note_pdf

    def run(raw, page, command=None):
        pdf.write_bytes(b"%PDF-1.4\nreplaced")
        return png()
    monkeypatch.setattr(backend, "_run_pdf_note_renderer", run)
    with pytest.raises(PreviewUnavailable, match="preview_changed"):
        backend._pdf_note_result(store, document, "report.pdf", True, page=1)
    # The failed page does not keep the renderer.
    assert backend._PDF_NOTE_WORK.acquire(blocking=False)
    backend._PDF_NOTE_WORK.release()


def test_one_page_is_drawn_at_a_time(note_pdf, drawn):
    store, document, _, _ = note_pdf
    with backend._PDF_NOTE_WORK, pytest.raises(PreviewUnavailable, match="pdf_preview_busy"):
        backend._pdf_note_result(store, document, "report.pdf", True, page=1)
    assert not drawn


@pytest.mark.parametrize("output", [b"", b"not a picture" * 9, png(1601, 10), png()[:20]],
                         ids=["empty", "not-png", "too-wide", "cut"])
def test_a_wrong_picture_is_refused(note_pdf, monkeypatch, output):
    store, document, _, _ = note_pdf
    monkeypatch.setattr(backend, "_run_pdf_note_renderer", lambda *_: output)
    with pytest.raises(PreviewUnavailable, match="pdf_render_failed"):
        backend._pdf_note_result(store, document, "report.pdf", True, page=1)


@pytest.mark.parametrize(("change", "pages"), [
    ({}, 3), ({"page": 2}, None), ({"page_count": 0}, None), ({"page_count": "3"}, None), ({"lines": None}, None),
    ({"lines": [{**LINE, "x": [1000]}]}, None), ({"lines": [{**LINE, "box": [0, 0, 1, 10001]}]}, None),
    ({"lines": [{**LINE, "path": "/x"}]}, None),
], ids=["valid", "other-page", "no-pages", "count-type", "no-lines", "edges", "outside", "extra-field"])
def test_text_places_are_used_only_when_well_formed(monkeypatch, change, pages):
    monkeypatch.setenv("ORRERY_PDF_PAGE_READER", "/fixture/reader")
    commands = []

    def run(raw, page, command=None):
        commands.append(command)
        return json.dumps({"page": 1, "page_count": 3, "lines": [LINE], **change}).encode()
    monkeypatch.setattr(backend, "_run_pdf_note_renderer", run)
    assert backend._pdf_note_lines(b"%PDF-1.4", 1) == (pages, [LINE] if pages else [], [])
    assert commands == [["/fixture/reader", "1", "lines"]]


def test_without_a_text_reader_or_when_it_fails_the_page_still_opens(note_pdf, monkeypatch):
    store, document, _, _ = note_pdf

    def run(raw, page, command=None):
        if command:
            raise PreviewUnavailable("pdf_render_failed")
        return png()
    monkeypatch.setattr(backend, "_run_pdf_note_renderer", run)
    for reader in ("", "relative/reader", "/fixture/reader"):
        monkeypatch.setenv("ORRERY_PDF_PAGE_READER", reader)
        reply = backend._pdf_note_result(store, document, "report.pdf", True, page=1)
        assert (reply["pages"], reply["lines"], reply["width"]) == (None, [], 60)


def test_a_recorded_pdf_needs_its_conversation_for_every_page(fixture, drawn, monkeypatch):
    transcript, bound, pdf = fixture
    store, ref = issued(transcript, bound, pdf)
    media = store.read(ref, bound, local_recorded_pdf=True)["media"]
    # Notes on a paper take longer than the usual lifetime of a grant.
    assert store.document_media[media][0] > store.clock() + RECORDED_PDF_TTL - 60 > store.clock() + store.ttl
    assert type(store.media_context(media).origin) is RecordedDesktopPdfOrigin
    monkeypatch.setattr(backend, "local_recorded_pdf_request", lambda request: True)
    row = [bound]

    async def bound_row(request, name, *, not_before):
        if row[0] is None:
            raise HistoryUnavailable("binding_changed")
        return row[0]
    monkeypatch.setattr(backend, "conversation_bound_row", bound_row)

    async def check():
        async with served(store) as ask:
            status, page = await ask({"media": media, "pdf_page": 1})
            assert status == 200 and page["pdf_version"] == hashlib.sha256(pdf.read_bytes()).hexdigest()
            # The page is for one fixed file, so the reply does not name a place.
            assert "location" not in page
            row[0] = None
            assert await ask({"media": media, "pdf_page": 1}) == (400, {"ok": False, "error": "reference_expired"})
            row[0] = bound
            assert await ask({"media": "b" * 32, "pdf_page": 1}) == (400, {"ok": False, "error": "reference_expired"})
    asyncio.run(check())
    assert len(drawn) == 1


@pytest.mark.parametrize("arguments", [[], ["0"], ["01"], ["10000"], ["1", "2"], ["-1"]], ids=str)
def test_the_renderer_takes_one_page_number(arguments):
    output = BytesIO()
    assert renderer.main(arguments, BytesIO(small_pdf()), output) == renderer.BAD_ARGS
    assert not output.getvalue()


def test_the_renderer_refuses_other_files():
    assert renderer.main(["1"], BytesIO(b"<html>"), BytesIO()) == renderer.BAD_PDF


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS has the renderer")
def test_other_systems_say_that_pages_are_unavailable():
    assert renderer.main(["1"], BytesIO(small_pdf()), BytesIO()) == renderer.UNAVAILABLE
    with pytest.raises(PreviewUnavailable, match="pdf_renderer_unavailable"):
        backend._run_pdf_note_renderer(small_pdf(), 1)


@pytest.mark.skipif(sys.platform != "darwin", reason="Quartz draws the page")
@pytest.mark.parametrize(("rotate", "size", "corner"), [
    (0, (400, 200), (10, 190)), (90, (200, 400), (10, 10)), (180, (400, 200), (390, 10)),
])
def test_macos_draws_the_page_the_right_way_up(rotate, size, corner):
    with Image.open(BytesIO(backend._run_pdf_note_renderer(small_pdf(rotate=rotate), 1))) as image:
        assert image.size == size
        assert image.getpixel(corner) == (255, 0, 0)
        assert image.getpixel((size[0] // 2, size[1] // 2)) == (255, 255, 255)
    with pytest.raises(PreviewUnavailable, match="pdf_page_out_of_range"):
        backend._run_pdf_note_renderer(small_pdf(), 2)


@pytest.mark.parametrize("question", ["version", "page"])
def test_a_pdf_saved_again_during_the_last_conversation_check_is_refused(fixture, drawn, monkeypatch, question):
    """The answer decides whether notes made on the earlier version are sent."""
    transcript, bound, pdf = fixture
    store, ref = issued(transcript, bound, pdf)
    media = store.read(ref, bound, local_recorded_pdf=True)["media"]
    version = hashlib.sha256(pdf.read_bytes()).hexdigest()
    monkeypatch.setattr(backend, "local_recorded_pdf_request", lambda request: True)
    checks = []

    async def bound_row(request, name, *, not_before):
        checks.append(name)
        if len(checks) == 2:
            pdf.write_bytes(b"%PDF-1.4\nsaved again")
        return bound
    monkeypatch.setattr(backend, "conversation_bound_row", bound_row)

    async def check():
        async with served(store) as ask:
            body = {"pdf_version": version} if question == "version" else {"pdf_page": 1}
            assert await ask({"media": media, **body}) == (400, {"ok": False, "error": "preview_changed"})
    asyncio.run(check())
    assert len(checks) == 2
