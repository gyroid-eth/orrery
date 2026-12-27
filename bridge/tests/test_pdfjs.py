"""Exercise the installed telemetry PDF.js with the PC note editor."""
import asyncio
import base64
import hashlib
import json
import os
from http.server import SimpleHTTPRequestHandler

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import orrery_backend as backend
from test_conversation_pdf_page import note_pdf, served, vault
from test_conversation_pdf_edit import pdf_edit, add_note, send, notes_in, EDITOR
from test_conversation_review_regressions import cockpit


def sample(rotation=0, text=True, *, operators=None, links=False, repeat=False, next_page=None):
    drawing = b"0.1 0.4 0.6 rg 40 350 320 4 re f 40 230 120 80 re f 180 230 180 80 re f"
    font = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    if text == "type3":
        drawing += operators or b""
        drawing += b" BT /F1 16 Tf 40 420 Td (ABBA) Tj ET"
        font = (b"<< /Type /Font /Subtype /Type3 /FontBBox [0 0 1000 800] /FontMatrix [.001 0 0 .001 0 0]"
                b" /FirstChar 65 /LastChar 66 /Widths [250 1000] /CharProcs << /A 6 0 R /B 7 0 R >>"
                b" /Encoding << /Type /Encoding /Differences [65 /A /B] >> >>")
    elif operators:
        drawing += b" BT /F1 16 Tf 40 420 Td " + operators + b" ET"
    elif text in ("vertical", "mixed", "japanese"):
        drawing += {
            "mixed": b" BT /F1 16 Tf 40 420 Td <65E5672C8A9E> Tj /F2 16 Tf (PDF) Tj /F1 16 Tf <658766F8> Tj ET",
            "vertical": b" BT /F1 18 Tf 300 460 Td <65E5672C8A9E> Tj ET",
            "japanese": b" BT /F1 16 Tf 40 420 Td <65E5672C8A9E306E> Tj 0 -22 Td <672C65873002> Tj ET",
        }[text]
        font = (b"<< /Type /Font /Subtype /Type0 /BaseFont /HeiseiMin-W3 /Encoding /UniJIS-UCS2-V "
                b"/DescendantFonts [<< /Type /Font /Subtype /CIDFontType0 /BaseFont /HeiseiMin-W3 "
                b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Japan1) /Supplement 5 >> >>] >>")
        if text != "vertical":
            font = font.replace(b"UCS2-V", b"UCS2-H")
    elif text == "tex":
        # TeX OT1 slots 12 and 13 stand for fi and fl in this tiny Type 1 PDF.
        font = (b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                b"/Encoding << /Type /Encoding /BaseEncoding /WinAnsiEncoding /Differences [12 /fi /fl] >> >>")
        drawing += b" BT /F1 16 Tf 40 420 Td <0C7368200D6F61742E> Tj ET"
    elif text == "ligature":
        font = (b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                b"/Encoding << /Type /Encoding /BaseEncoding /WinAnsiEncoding /Differences [65 /fi] >> >>")
        drawing += (b" BT /F2 16 Tf 40 420 Td (See ) Tj /F1 16 Tf (A) Tj /F2 16 Tf (gure 1) Tj"
                    b" 0 -30 Td (Unaffected text) Tj ET")
    elif text:
        drawing += (b" 0 0 0 rg BT /F1 22 Tf 40 420 Td (Project review) Tj ET"
                    b" BT /F1 14 Tf 40 382 Td (Select this sentence.) Tj ET")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 500] /Rotate %d /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R /F2 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >> "
               b"/F3 << /Type /Font /Subtype /Type1 /BaseFont /ABCDEF+CustomFont /FirstChar 87 /LastChar 105 "
               b"/Widths [%s] >> >> >> %s >>" % (rotation, b"600 " * 19,
               b"/Annots [<< /Type /Annot /Subtype /Link /Rect [40 400 140 420] /A << /S /URI /URI (https://example.org/) >> >>"
               b" << /Type /Annot /Subtype /Link /Rect [40 360 100 380] /Dest [3 0 R /XYZ null 300 null] >>]" if links else b""),
               b"<< /Length %d >>\nstream\n%s\nendstream" % (len(drawing), drawing),
               font]
    if text == "type3":
        for width in (250, 1000):
            glyph = b"%d 0 d0 0 0 %d 800 re f" % (width, width-50)
            objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(glyph), glyph))
    if repeat or next_page:
        objects[1] = b"<< /Type /Pages /Kids [3 0 R 6 0 R] /Count 2 >>"
        objects.append(objects[2])
        if next_page:
            objects[-1] = objects[-1].replace(b"/Contents 4", b"/Contents 7")
            stream = b"BT /F1 16 Tf 40 420 Td " + next_page + b" ET"
            objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
    size = len(objects)+1
    data, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (i, obj)
    table = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % size + b"".join(b"%010d 00000 n \n" % i for i in offsets)
    return data + b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (size, table)


def test_source_uses_existing_local_grant_and_version(note_pdf, monkeypatch):
    store, document, pdf, _ = note_pdf
    pdf.write_bytes(sample())
    body = dict(document=document, target="report.pdf", pdf_source=True)

    async def check():
        async with served(store) as ask:
            monkeypatch.setattr(backend, "PDFJS_FILES", {})
            assert (await ask(body))[0] == 400
            monkeypatch.setattr(backend, "PDFJS_FILES", {"/pdfjs/pdf.min.mjs": True})
            assert (await ask(body, query="?mobile=1"))[0] == 403
            assert (await ask(dict(body, pdf_page=1)))[0] == 400
            status, result = await ask(body)
            assert status == 200 and base64.b64decode(result["data"]) == sample()
            assert result["pdf_version"] == hashlib.sha256(sample()).hexdigest()
            pdf.write_bytes(sample(90))
            assert (await ask(dict(document=document, target="report.pdf", pdf_version=result["pdf_version"])))[0] == 400
    asyncio.run(check())


def test_pdfjs_assets_come_only_from_telemetry(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTSTACK_HOME", str(tmp_path))
    monkeypatch.setattr(backend.sys, "platform", "linux")
    root = tmp_path / "dashboard/mobile/vendor/pdfjs"
    root.mkdir(parents=True)
    (root / "pdf.min.mjs").write_text("main")
    assert not backend._pdfjs_files()
    (root / "pdf.worker.min.mjs").write_text("worker")
    (root / "other.js").write_text("other")
    (root / "cmaps").mkdir()
    (root / "cmaps/fake.bcmap").symlink_to(root / "other.js")
    files = backend._pdfjs_files()
    assert set(files) == {"/pdfjs/pdf.min.mjs", "/pdfjs/pdf.worker.min.mjs"}
    monkeypatch.setattr(backend, "PDFJS_FILES", files)

    async def check():
        app = web.Application(middlewares=[backend.own_page_only])
        app.router.add_get("/pdfjs/{asset:.+}", backend.serve_pdfjs)
        async with TestClient(TestServer(app)) as client:
            async with client.get("/pdfjs/pdf.worker.min.mjs") as response:
                assert response.content_type == "text/javascript" and await response.text() == "worker"
                assert response.headers["X-Content-Type-Options"] == "nosniff"
            async with client.get("/pdfjs/other.js") as response:
                assert response.status == 404
            async with client.get("/pdfjs/pdf.min.mjs", headers={"Sec-Fetch-Site": "cross-site"}) as response:
                assert response.status == 403
    asyncio.run(check())
    monkeypatch.setattr(backend.sys, "platform", "darwin")
    assert not backend._pdfjs_files()


@pytest.fixture
def viewer(monkeypatch):
    if os.environ.get("ORRERY_TEST_TELEMETRY_ROOT"):
        monkeypatch.setenv("AGENTSTACK_HOME", os.environ["ORRERY_TEST_TELEMETRY_ROOT"])
    files = backend._pdfjs_files()
    if not files:
        pytest.skip("requires telemetry with the mobile PDF.js viewer under AGENTSTACK_HOME")
    original = SimpleHTTPRequestHandler.translate_path
    monkeypatch.setattr(SimpleHTTPRequestHandler, "translate_path",
                        lambda handler, path: str(files[path]) if path in files else original(handler, path))
    return files


def open_pdf(js, wait, data, host="wsl", installed=True):
    js("document.querySelector('.conversation-preview-close').click()")
    source = dict(ok=True, kind="pdf-source", data=base64.b64encode(data).decode(),
                  pdf_version=hashlib.sha256(data).hexdigest())
    js("window.samplePdf=" + json.dumps(source))
    js("hostPlatform=normalizeHostPlatform(" + json.dumps(dict(host=host, pdfjs=installed)) + ")")
    js("""
      OrreryConversationSource.Source.prototype.pathRequest=async(path,body)=>{
        if(body.media!=='m'.repeat(32))throw Error('missing grant');
        return body.pdf_source?samplePdf:{ok:body.pdf_version===samplePdf.pdf_version};
      };
      document.querySelector('.conversation-files .conversation-file').click()""")
    wait("!!document.querySelector('.conversation-preview iframe')")
    if not installed:
        return
    wait("!!document.querySelector('.conversation-preview-add-pdf-note')")
    js("document.querySelector('.conversation-preview-add-pdf-note').click()")


def listen(pdf_edit, monkeypatch, data, host="wsl", second=False):
    from test_pdf_player import FAKE_VOICE, PLAY, press
    from pdf_reading import clips

    def split(handler):
        assert handler.path == "/voice/pdf/split"
        body = json.loads(handler.rfile.read(int(handler.headers["Content-Length"])))
        handler.send_response(200)
        handler.end_headers()
        handler.wfile.write(json.dumps({"clips": clips(**body)}).encode())

    monkeypatch.setattr(SimpleHTTPRequestHandler, "do_POST", split, raising=False)
    js, wait, client, _, _ = pdf_edit
    press(js, client, "document.querySelector('.conversation-preview-close')")
    js("window.samplePdf=" + json.dumps(dict(ok=True, kind="pdf-source", data=base64.b64encode(data).decode(),
                                             pdf_version=hashlib.sha256(data).hexdigest())))
    js("hostPlatform=normalizeHostPlatform(" + json.dumps(dict(host=host, pdfjs=True)) + ")")
    js("""OrreryConversationSource.Source.prototype.pathRequest=async(path,body)=>{
        if(body.media!=='m'.repeat(32))throw Error('missing grant');
        return body.pdf_source?samplePdf:{ok:body.pdf_version===samplePdf.pdf_version};
      }""")
    js("window.splitFetch=window.fetch")
    js(FAKE_VOICE)
    js("""{ const fake=window.fetch;
      window.fetch=(input,options)=>(input==='/voice/pdf/split'?splitFetch:fake)(input,options);
    }""")
    if second:
        js("""(()=>{const speech=OrreryPdfSpeech;
          window.OrreryPdfSpeech={...speech,read:options=>{
            if(!voice.said.length)options.start={page:2};
            return speech.read(options);
          }};
        })()""")
    press(js, client, "document.querySelector('.conversation-files .conversation-file')")
    wait(f"{PLAY}!==null")
    press(js, client, PLAY)


@pytest.mark.parametrize("host", ["linux", "wsl"])
def test_pdfjs_reading(viewer, pdf_edit, monkeypatch, host):
    from test_pdf_player import MARKS
    js, wait, client, _, at = pdf_edit
    listen(pdf_edit, monkeypatch, sample(), host)
    wait(f"{MARKS}.length>0 && voice.said.length===2")
    assert js("voice.said") == ["Project review", "Select this sentence."]
    assert js("voice.opens") == []
    x, y = at(1, 2000, 2260)
    for kind in ("mousePressed", "mouseReleased"):
        client.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)
    wait(f"{MARKS}[0]?.getBoundingClientRect().top < {y} && {MARKS}[0]?.getBoundingClientRect().bottom > {y}")


@pytest.mark.parametrize("rotation,text", [(0, True), (90, True), (180, True), (270, True), (0, False)])
def test_pdfjs_note(viewer, pdf_edit, rotation, text):
    js, wait, client, drag, at = pdf_edit
    open_pdf(js, wait, sample(rotation, text), "wsl" if text else "linux")
    wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth===" + str(1000 if rotation % 180 else 800))

    def turn(x, y):
        for _ in range(rotation // 90):
            x, y = 10000 - y, x
        return x, y

    if text:
        _, y = at(1, *turn(2600, 2260))
        js(f"""(()=>{{const s=document.querySelector('.conversation-pdf-region-scroll');
          s.scrollTop+={y}-s.getBoundingClientRect().top-s.clientHeight/2;}})()""")
        drag(1, turn(970, 2260), turn(4350, 2260))
    else:
        drag(1, (900, 3720), (4100, 5500))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, "Please revise", 1)
    [(heading, quote, comment)] = notes_in(send(js, wait, 1))
    assert comment == "Please revise"
    if text:
        assert heading.startswith("PDF text · page 1") and quote == "Select this sentence."
    else:
        assert heading.startswith("PDF area · page 1")
        assert " left " in quote and "%, top " in quote and quote.endswith("%.")


def test_area_includes_only_whole_runs(viewer, pdf_edit):
    js, wait, _, drag, _ = pdf_edit
    open_pdf(js, wait, sample())
    wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth===800")
    drag(1, (500, 1950), (5400, 2800))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, "Check", 1)
    quote = notes_in(send(js, wait, 1))[0][1]
    coords = quote.split("x0,y0,x1,y1=")[1].split(";")[0]
    l, t, r, b = [int(n)/100 for n in coords.split(",")]
    assert quote.endswith(f". left {l:g}–{r:g}%, top {t:g}–{b:g}%. PDF text wholly inside: Select this sentence.")


@pytest.mark.parametrize("length", [300, 301])
def test_area_excerpt_limit(viewer, pdf_edit, length):
    js, wait, _, drag, _ = pdf_edit
    open_pdf(js, wait, sample(operators=b"/F1 1 Tf (" + b"a"*length + b") Tj"))
    wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth===800")
    drag(1, (500, 1000), (8000, 2300))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, "Check", 1)
    quote = notes_in(send(js, wait, 1))[0][1]
    assert quote.endswith(" PDF text wholly inside: " + "a"*300 + ("…" if length > 300 else ""))


@pytest.mark.parametrize("angle", [90, 270])
def test_rotated_close_rows(viewer, pdf_edit, angle):
    js, wait, _, drag, at = pdf_edit
    open_pdf(js, wait, sample(angle, operators=b"(First row) Tj 0 -20 Td (Next row) Tj"))
    wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth===1000")
    def point(x, y):
        return (10000-y, x) if angle == 90 else (y, 10000-x)
    _, y = at(1, *point(1800, 1780))
    js(f"""(()=>{{const s=document.querySelector('.conversation-pdf-region-scroll');
        s.scrollTop+={y}-s.getBoundingClientRect().top-s.clientHeight/2;}})()""")
    drag(1, point(990, 1780), point(2720, 1780))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, "Check", 1)
    assert notes_in(send(js, wait, 1))[0][1] == "Next row"


def test_old_telemetry_keeps_normal_view(pdf_edit):
    js, wait, *_ = pdf_edit
    open_pdf(js, wait, sample(), installed=False)
    assert js("!document.querySelector('.conversation-preview-add-pdf-note')")
    assert js("document.querySelector('.conversation-preview-title').title.includes('PDF.js')")


def test_vertical_text_only_offers_an_area(viewer, pdf_edit):
    js, wait, _, drag, _ = pdf_edit
    open_pdf(js, wait, sample(text="vertical"))
    wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth===800")
    wait("document.querySelector('.conversation-preview').textContent.includes('no selectable text')")
    drag(1, (970, 1500), (8500, 2400))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, "Check layout", 1)
    assert notes_in(send(js, wait, 1))[0][0].startswith("PDF area · page 1")


@pytest.mark.parametrize("operators,left,right,expected", [
    (None, 39, 156, "日本語PDF文書"),
    (b"(Hello ) Tj /F2 16 Tf (world) Tj /F1 16 Tf (.) Tj", 39, 132, "Hello world."),
    (b"(of) Tj /F2 16 Tf (fi) Tj /F1 16 Tf (ce) Tj", 39, 84, "office"),
    (b"(E = mc) Tj /F2 10 Tf 6 Ts (2) Tj 0 Ts /F1 16 Tf ( holds.) Tj", 39, 145, "E = mc2 holds."),
    (b"/F3 16 Tf (iiiiiiiiiiWWWWWWWWWW) Tj", 136, 233, "WWWWWWWWWW"),
    (b"(First) Tj 0 -24 Td (Second) Tj 180 24 Td (Third) Tj 0 -24 Td (Fourth) Tj", 219, 259, "Third"),
    (b"(Body) Tj 0 -24 Td (A) Tj 100 0 Td (B) Tj 100 0 Td (C) Tj", 39, 80, "Body"),
    (b"(Body) Tj /F1 9 Tf 0 -260 Td (Footnote) Tj 180 0 Td (Source) Tj", 39, 80, "Body"),
    # Preserve PDF.js spacing for both letter spacing and explicit advances.
    (b"10 Tc (iiiiiiMMMMMM) Tj", 39, 264, "i i i i i i M M M M M M"),
    (b"[(1) -250 (2) -250 (3) -250 (4) -250 (5)] TJ", 39, 105, "1 2 3 4 5"),
    (b"[(1) -625 (2) -625 (3) -625 (4) -625 (5)] TJ", 39, 128, "1 2 3 4 5"),
])
def test_visible_words_are_sent(viewer, pdf_edit, operators, left, right, expected):
    js, wait, _, drag, _ = pdf_edit
    open_pdf(js, wait, sample(operators=operators) if operators else sample(text="mixed"))
    wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth===800")
    drag(1, (left*25, 1500), (right*25, 1500))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, "Check", 1)
    assert notes_in(send(js, wait, 1))[0][1] == expected


def test_type3_selection_uses_glyph_advances(viewer, pdf_edit):
    js, wait, _, drag, _ = pdf_edit
    open_pdf(js, wait, sample(text="type3"))
    wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth===800")
    drag(1, (44*25, 1500), (76*25, 1500))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, "Check", 1)
    assert notes_in(send(js, wait, 1))[0][1] == "BB"


@pytest.mark.parametrize("extra", [b"40", b"40 46"])
def test_type3_rejects_duplicate_or_reversed_positions(viewer, pdf_edit, extra):
    shapes = b"".join(b" q 1 0 0 1 " + x + b" 420 cm .001 0 0 .001 0 0 cm 0 0 100 100 re f Q"
                      for x in extra.split())
    assert render(pdf_edit[0], sample(text="type3", operators=shapes))["lines"] == []


def render(js, data):
    js("window.inputPdf=" + json.dumps(base64.b64encode(data).decode()))
    return js("""(async()=>{
      const r=(await import('/conversation_pdfjs.mjs')).createRenderer();
      try{const {lines,links}=await r.page(1,{},new AbortController().signal,async()=>({
        ok:true,kind:'pdf-source',data:inputPdf}));
        return {lines:lines.map(line=>line.text),links};}finally{r.close();}
    })()""")


@pytest.mark.parametrize("second", [False, True])
def test_read_columns_before_crossing_the_gutter(viewer, pdf_edit, monkeypatch, second):
    from test_pdf_player import KEY, press
    js, wait, client, *_ = pdf_edit
    # The PDF stream alternates columns, starting on the right.
    operators = b"(A wide heading across both columns) Tj "
    for n in range(1, 4):
        for x, label in [(220, "Right"), (30, "Left")]:
            operators += f"1 0 0 1 {x} {390-n*20} Tm ({label} column {n}.) Tj ".encode()
    listen(pdf_edit, monkeypatch, sample(operators=operators, repeat=second), second=second)
    wait("voice.players[0]?.state().complete")
    assert js("voice.said") == ["A wide heading across both columns",
                               "Left column 1. Left column 2. Left column 3.",
                               "Right column 1. Right column 2. Right column 3."]
    # The range uses these positions for both playback and buffered intervals.
    spans = js("voice.players[0].state().buffered.flatMap(item=>item.spans)")
    assert spans == sorted(spans)
    if second:
        press(js, client, KEY.format("Previous sentence"))
        wait("voice.said.length>3")
        assert js("voice.said[3]") == "Right column 3."


MARGINS = (b"(Field notes) Tj 1 0 0 1 270 420 Tm (Issue five) Tj "
           b"1 0 0 1 40 398 Tm (The two measurements were remark-) Tj "
           b"1 0 0 1 40 376 Tm (ably close.) Tj "
           b"1 0 0 1 40 40 Tm (Methods) Tj 1 0 0 1 280 40 Tm (Volume six) Tj")
CELLS = (b"(A paragraph before the table.) Tj "
         b"1 0 0 1 40 370 Tm (Low pressure) Tj 1 0 0 1 230 370 Tm (High pressure) Tj "
         b"1 0 0 1 40 350 Tm (Cold sample) Tj 1 0 0 1 230 350 Tm (Warm sample) Tj "
         b"1 0 0 1 40 280 Tm (The measurements agree.) Tj")
COLUMNS = b" ".join(f"1 0 0 1 {x} {420-i*22} Tm ({side} column {i}.) Tj".encode()
                    for i in range(1, 5) for x, side in [(220, "Right"), (30, "Left")])
INSET = COLUMNS + b" 1 0 0 1 30 310 Tm (Red) Tj 1 0 0 1 120 310 Tm (Blue) Tj 1 0 0 1 30 260 Tm (Left conclusion.) Tj"
CONTENTS = b"(Introduction) Tj 1 0 0 1 330 420 Tm (123) Tj 1 0 0 1 40 370 Tm (Analysis) Tj 1 0 0 1 330 370 Tm (150) Tj"


@pytest.mark.parametrize("layout,expected", [
    (MARGINS, ["Field notes", "Issue five", "The two measurements were remarkably close.", "Methods", "Volume six"]),
    (CELLS, ["A paragraph before the table.", "Low pressure", "High pressure",
             "Cold sample", "Warm sample", "The measurements agree."]),
    (INSET, ["Left column 1. Left column 2. Left column 3. Left column 4.", "Red", "Blue", "Left conclusion.",
             "Right column 1. Right column 2. Right column 3. Right column 4."]),
    (CONTENTS, ["Introduction 123", "Analysis 150"]),
    (None, ["日本語の本文。"]),
], ids=["margins", "table", "inset", "contents", "japanese"])
def test_read_page_layout(viewer, pdf_edit, monkeypatch, layout, expected):
    from test_pdf_player import STATUS
    js, wait, *_ = pdf_edit
    listen(pdf_edit, monkeypatch, sample(operators=layout) if layout else sample(text="japanese"))
    wait(f"voice.players[0]?.state().complete || {STATUS}==='No readable text in this PDF.'")
    assert js("voice.said") == expected
    js("voice.players[0].seekBy(1000)")
    assert js(STATUS) == "Reading complete."


@pytest.mark.parametrize("first,skipped", [(MARGINS, False), (b"(An incomplete) Tj 0 1 -1 0 160 420 Tm (sentence.) Tj", True)])
def test_next_page_and_skip_notice(viewer, pdf_edit, monkeypatch, first, skipped):
    from test_pdf_player import STATUS
    js, wait, *_ = pdf_edit
    listen(pdf_edit, monkeypatch, sample(operators=first, next_page=b"(Next page.) Tj"))
    wait("voice.players[0]?.state().complete")
    assert js("voice.said.at(-1)") == "Next page."
    js("voice.players[0].seekBy(1000)")
    assert ("Some text was left out." in js(STATUS)) == skipped


def test_short_staggered_columns_off_center(viewer, pdf_edit, monkeypatch):
    js, wait, *_ = pdf_edit
    operators = (b"(Left column 1.) Tj 1 0 0 1 196 410 Tm (Right column 1.) Tj "
                 b"1 0 0 1 40 400 Tm (Left column 2.) Tj 1 0 0 1 196 390 Tm (Right column 2.) Tj")
    listen(pdf_edit, monkeypatch, sample(operators=operators))
    wait("voice.players[0]?.state().complete")
    assert js("voice.said") == ["Left column 1. Left column 2.", "Right column 1. Right column 2."]


def test_uncertain_columns_are_not_read_across(viewer, pdf_edit, monkeypatch):
    js, wait, *_ = pdf_edit
    listen(pdf_edit, monkeypatch, sample(operators=b"(First column) Tj 180 0 Td (Other column) Tj"))
    wait("voice.players[0]?.state().complete")
    assert js("voice.said") == ["First column", "Other column"]


@pytest.mark.parametrize("title,label_y", [("Figure 1", 380), ("Table 1", 320)])
def test_small_labels_are_only_spoken_when_chosen(viewer, pdf_edit, monkeypatch, title, label_y):
    js, wait, client, _, at = pdf_edit
    operators = (f"(Body of this paper.) Tj 1 0 0 1 40 350 Tm ({title}. Data.) Tj "
                 f"/F1 9 Tf 1 0 0 1 40 {label_y} Tm (Blue) Tj").encode()
    listen(pdf_edit, monkeypatch, sample(operators=operators))
    wait("voice.players[0]?.state().complete")
    assert js("voice.said") == ["Body of this paper.", title+". Data."]
    x, y = at(1, 1200, (500-label_y-3)*20)
    for kind in ("mousePressed", "mouseReleased"):
        client.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)
    wait("voice.said.includes('Blue')")


@pytest.mark.parametrize("angle", [1, -1])
def test_rotated_axis_does_not_hide_the_body(viewer, pdf_edit, monkeypatch, angle):
    js, wait, *_ = pdf_edit
    operators = (f"(The results follow.) Tj /F1 9 Tf 0 {angle} {-angle} 0 40 270 Tm (Depth) Tj "
                 "/F1 14 Tf 1 0 0 1 40 120 Tm (Figure 1. Water level.) Tj").encode()
    listen(pdf_edit, monkeypatch, sample(operators=operators))
    wait("voice.players[0]?.state().complete")
    assert js("voice.said") == ["The results follow.", "Figure 1. Water level."]


def test_unknown_rotation_does_not_hide_a_sentence(viewer, pdf_edit, monkeypatch):
    from test_pdf_player import STATUS
    js, wait, *_ = pdf_edit
    listen(pdf_edit, monkeypatch, sample(operators=b"(Complete sentence.) Tj 0 1 -1 0 260 420 Tm (Label) Tj"))
    wait("voice.players[0]?.state().complete")
    assert js("voice.said") == ["Complete sentence."]
    js("voice.players[0].seekBy(1000)")
    assert "Some text was left out." in js(STATUS)


def test_unknown_rotation_still_blocks_a_fragment(viewer, pdf_edit, monkeypatch):
    from test_pdf_player import STATUS
    js, wait, *_ = pdf_edit
    listen(pdf_edit, monkeypatch, sample(operators=b"(An incomplete) Tj 0 1 -1 0 160 420 Tm (sentence.) Tj"))
    wait(f"{STATUS}==='No readable text in this PDF.'")
    assert not js("voice.said")


def test_running_head_and_equation_number(viewer, pdf_edit, monkeypatch):
    js, wait, *_ = pdf_edit
    operators = (b"1 0 0 1 40 470 Tm (Chapter four) Tj 1 0 0 1 330 470 Tm (123) Tj "
                 b"1 0 0 1 40 410 Tm (Read this sentence.) Tj "
                 b"1 0 0 1 140 350 Tm (x = 42) Tj 1 0 0 1 330 350 Tm (\\(12\\)) Tj")
    listen(pdf_edit, monkeypatch, sample(operators=operators))
    wait("voice.players[0]?.state().complete")
    assert js("voice.said") == ["Chapter four 123", "Read this sentence.", "x = 42 (12)"]


def test_table_cells_do_not_split_wrapped_body_text(viewer, pdf_edit, monkeypatch):
    js, wait, *_ = pdf_edit
    operators = (b"(The boats) Tj 0 -28 Td (were remark-) Tj 0 -28 Td (ably stable) Tj "
                 b"0 -28 Td (in water.) Tj 0 -50 Td (Table 1. Results.) Tj /F1 8 Tf "
                 + b"0 -14 Td (7) Tj " * 10)
    listen(pdf_edit, monkeypatch, sample(operators=operators))
    wait("voice.players[0]?.state().complete")
    assert js("voice.said") == ["The boats were remarkably stable in water.", "Table 1. Results."]


def test_long_abstract_above_short_columns(viewer, pdf_edit, monkeypatch):
    js, wait, *_ = pdf_edit
    abstract = b" ".join(f"1 0 0 1 30 {490-i*18} Tm (An abstract line across both columns.) Tj".encode()
                         for i in range(5))
    listen(pdf_edit, monkeypatch, sample(operators=abstract + b" " + COLUMNS))
    wait("voice.players[0]?.state().complete")
    assert js("voice.said.slice(-2)") == ["Left column 1. Left column 2. Left column 3. Left column 4.",
                                          "Right column 1. Right column 2. Right column 3. Right column 4."]


def test_unmatched_glyphs_only_used_for_speech(viewer, pdf_edit, monkeypatch):
    from test_pdf_player import STATUS
    js, wait, *_ = pdf_edit
    # An OCR layer has text but no painted glyph positions to select.
    data = sample(operators=b"(Introduction.) Tj 0 -60 Td 3 Tr (Scanned body.) Tj 0 Tr 0 -60 Td (Conclusion.) Tj "
                  b"1 0 0.2 1 40 200 Tm (Slanted text.) Tj")
    assert render(js, data)["lines"] == ["Introduction.", "Conclusion."]
    listen(pdf_edit, monkeypatch, data)
    wait(f"voice.players[0]?.state().complete || {STATUS}==='No readable text in this PDF.'")
    assert js("voice.said") == ["Introduction.", "Scanned body.", "Conclusion.", "Slanted text."]


def test_fractional_baselines(viewer, pdf_edit):
    pdf = sample(operators=b"1 0 0 1 40 379.95 Tm (One) Tj 1 0 0 1 40 360.05 Tm (Two) Tj "
                           b"1 0 0 1 40 340.15 Tm (Three) Tj")
    assert render(pdf_edit[0], pdf)["lines"] == ["One", "Two", "Three"]


def test_ligature_in_a_word_keeps_the_whole_line(viewer, pdf_edit):
    assert render(pdf_edit[0], sample(text="ligature"))["lines"] == ["See figure 1", "Unaffected text"]


def test_tex_ligatures_are_selectable(viewer, pdf_edit):
    js, wait, _, drag, _ = pdf_edit
    open_pdf(js, wait, sample(text="tex"))
    wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth===800")
    drag(1, (980, 1500), (4100, 1500))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, "Check", 1)
    assert notes_in(send(js, wait, 1))[0][1] == "fish float."


def test_tex_ligatures_are_spoken(viewer, pdf_edit, monkeypatch):
    js, wait, *_ = pdf_edit
    listen(pdf_edit, monkeypatch, sample(text="tex"))
    wait("voice.said.length===1")
    assert js("voice.said") == ["fish float."]


def test_batched_words_leave_no_isolated_letters(viewer, pdf_edit, tmp_path):
    # Simulate a renderer that draws each word with a single canvas call.
    stub = tmp_path / "words.mjs"
    viewer["/pdfjs/pdf.min.mjs"] = stub
    stub.write_text("""
      export const GlobalWorkerOptions={},PermissionFlag={},AnnotationMode={};
      const words=['I','am','a','cat'];
      const page={
        getViewport:()=>({rotation:0,transform:[1,0,0,1,0,0],width:400,height:500,convertToViewportPoint:(x,y)=>[x,y]}),
        render:({canvasContext:c})=>{words.forEach((w,i)=>c.fillText(w,40,40+i*20));return {promise:Promise.resolve()};},
        getTextContent:async()=>({styles:{f:{}},items:words.map((str,i)=>({str,fontName:'f',dir:'ltr',
          transform:[12,0,0,12,40,40+i*20],width:36}))}),
        cleanup(){}, getAnnotations:async()=>[]};
      export function getDocument(){return {destroy:async()=>{},promise:Promise.resolve({
        getPermissions:async()=>null,getMetadata:async()=>({info:{}}),numPages:1,getPage:async()=>page})}}
    """)
    assert render(pdf_edit[0], sample())["lines"] == []


def test_web_and_page_links(viewer, pdf_edit):
    links = render(pdf_edit[0], sample(links=True))["links"]
    assert links == [dict(box=[1000,1600,3500,2000], url="https://example.org/"),
                     dict(box=[1000,2400,2500,2800], page=1, y=4000)]


@pytest.mark.parametrize("reason", ["encrypted", "does not allow copying", "PDF.js installation"])
def test_refusal_restores_frame(viewer, pdf_edit, tmp_path, reason):
    js, wait, *_ = pdf_edit
    # Stand in for the worker's password rejection or permissions response.
    stub = tmp_path / "permissions.mjs"
    viewer["/pdfjs/pdf.min.mjs"] = stub
    if reason != "PDF.js installation":
        result = ("Promise.reject({name:'PasswordException'})" if reason == "encrypted"
                  else "Promise.resolve({getPermissions:async()=>[]})")
        stub.write_text("export const GlobalWorkerOptions={},Util={},PermissionFlag={COPY:16},AnnotationMode={};"
                        "export function getDocument(){return {destroy:async()=>{},promise:" + result + "}}")
    open_pdf(js, wait, sample())
    wait("toastEl.textContent.includes(" + json.dumps(reason) + ")")
    assert js("document.querySelector('.conversation-preview iframe').getBoundingClientRect().width>0")
    assert js("document.querySelector('.conversation-preview-add-pdf-note').getAttribute('aria-pressed')==='false'")
