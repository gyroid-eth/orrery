"""Tests for image area comments: coordinates, EXIF, alpha, tall, GIF, stale SHA, and HTTP API."""
import asyncio
import base64
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path

from aiohttp import ClientSession, web
from PIL import Image, ImageDraw
import pytest

BRIDGE = Path(__file__).resolve().parents[1]
if str(BRIDGE) not in sys.path:
    sys.path.insert(0, str(BRIDGE))

from conversation_preview import (  # noqa: E402
    MOBILE_IMAGE_BYTES, MOBILE_IMAGE_PIXELS, PhonePathOrigin, PreviewUnavailable,
    ReferenceStore, crop_image_region,
)
from conversation_history import conversation_binding  # noqa: E402
import orrery_backend as backend  # noqa: E402
from test_conversation_history import start  # noqa: E402
from test_conversation_preview import call, setup  # noqa: E402


def _png_bytes(img):
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def test_scaled_image_reports_orig_dimensions_and_crops_full_res(tmp_path):
    # 4096x2304 JPEG with noisy background so preview downscales it
    import random
    size = (4096, 2304)
    photo = Image.frombytes('RGB', size, random.Random(7).randbytes(3 * size[0] * size[1]))
    draw = ImageDraw.Draw(photo)
    # Paint a bright pure-green marker inside normalized box [2500, 2500, 5000, 5000] = (1024,576,2048,1152)
    draw.rectangle([1200, 700, 1800, 1000], fill=(0, 255, 0))
    path = tmp_path / 'big.jpg'
    photo.save(path, quality=25)
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()

    store = ReferenceStore()
    preview = store.read_file(path)
    assert preview['orig_width'] == 4096 and preview['orig_height'] == 2304
    assert preview['width'] < 4096 and preview['height'] < 2304
    assert preview['image_version'] == sha

    cropped = crop_image_region(raw, expected_version=sha, box=[2500, 2500, 5000, 5000])
    assert cropped['kind'] == 'image-crop' and cropped['mime'] == 'image/png'
    assert cropped['pixels'] == [1024, 576, 2048, 1152]
    assert cropped['orig_width'] == 4096 and cropped['orig_height'] == 2304
    with Image.open(io.BytesIO(base64.b64decode(cropped['data']))) as cimg:
        assert cimg.size == (1024, 576)
        r, g, b = cimg.getpixel((500, 280))[:3]
        assert g > 200 and r < 60 and b < 60


def test_exif_orientation_png_and_jpeg_preview_and_crop_match():
    for fmt in ('JPEG', 'PNG'):
        raw_img = Image.new('RGB', (80, 120), (30, 30, 200))
        ImageDraw.Draw(raw_img).rectangle([0, 80, 39, 119], fill=(255, 0, 0))
        exif = Image.Exif()
        exif[274] = 6
        buf = io.BytesIO()
        save_kw = {'format': fmt, 'exif': exif}
        if fmt == 'JPEG':
            save_kw['quality'] = 95
        raw_img.save(buf, **save_kw)
        raw = buf.getvalue()
        sha = hashlib.sha256(raw).hexdigest()

        store = ReferenceStore()
        preview = store.raster(raw)
        assert (preview['orig_width'], preview['orig_height']) == (120, 80), fmt
        assert (preview['width'], preview['height']) == (120, 80), fmt
        assert preview['image_version'] == sha, fmt
        with Image.open(io.BytesIO(base64.b64decode(preview['data']))) as pimg:
            assert pimg.size == (120, 80), fmt
            r, g, b = pimg.getpixel((20, 20))[:3]
            assert r > 200 and b < 60, fmt

        thumb = store.raster(raw, thumbnail=True)
        assert (thumb['orig_width'], thumb['orig_height']) == (120, 80), fmt

        cropped = crop_image_region(raw, expected_version=sha, box=[0, 0, 5000, 5000])
        assert cropped['pixels'] == [0, 0, 60, 40], fmt
        assert (cropped['orig_width'], cropped['orig_height']) == (120, 80), fmt
        with Image.open(io.BytesIO(base64.b64decode(cropped['data']))) as cimg:
            assert cimg.size == (60, 40), fmt
            r, g, b = cimg.getpixel((20, 20))[:3]
            assert r > 200 and b < 60, fmt


def test_transparent_png_preserves_alpha():
    img = Image.new('RGBA', (200, 100), (0, 0, 0, 0))
    ImageDraw.Draw(img).rectangle([100, 40, 150, 80], fill=(255, 60, 60, 255))
    raw = _png_bytes(img)
    sha = hashlib.sha256(raw).hexdigest()

    cropped = crop_image_region(raw, expected_version=sha, box=[4000, 2000, 8500, 9000])
    assert cropped['pixels'] == [80, 20, 170, 90]
    with Image.open(io.BytesIO(base64.b64decode(cropped['data']))) as cimg:
        assert cimg.mode == 'RGBA'
        assert cimg.getpixel((2, 2))[3] == 0
        assert cimg.getpixel((45, 40)) == (255, 60, 60, 255)


def test_tall_screenshot_bottom_region():
    img = Image.new('RGB', (400, 6000), (245, 245, 245))
    ImageDraw.Draw(img).rectangle([100, 5400, 300, 5600], fill=(220, 20, 20))
    raw = _png_bytes(img)
    sha = hashlib.sha256(raw).hexdigest()

    preview = ReferenceStore().raster(raw)
    assert (preview['orig_width'], preview['orig_height']) == (400, 6000)

    cropped = crop_image_region(raw, expected_version=sha, box=[2500, 9000, 7500, 9333])
    assert cropped['pixels'] == [100, 5400, 300, 5600]
    with Image.open(io.BytesIO(base64.b64decode(cropped['data']))) as cimg:
        assert cimg.size == (200, 200)
        r, g, b = cimg.getpixel((100, 100))[:3]
        assert r > 200 and g < 50


def test_animated_gif_flagged_and_refused_while_static_gif_works():
    frames = [Image.new('RGB', (80, 60), c) for c in ('red', 'blue')]
    buf = io.BytesIO()
    frames[0].save(buf, format='GIF', save_all=True, append_images=frames[1:], duration=100, loop=0)
    anim_raw = buf.getvalue()
    anim_sha = hashlib.sha256(anim_raw).hexdigest()

    preview = ReferenceStore().raster(anim_raw)
    assert preview['animated'] is True and preview['frames'] == 2
    assert (preview['orig_width'], preview['orig_height']) == (80, 60)
    assert preview['image_version'] == anim_sha
    with pytest.raises(PreviewUnavailable, match='image_animated'):
        crop_image_region(anim_raw, expected_version=anim_sha, box=[0, 0, 5000, 5000])

    # Static 1-frame GIF works normally
    still_buf = io.BytesIO()
    Image.new('P', (80, 60), 0).save(still_buf, format='GIF')
    still_raw = still_buf.getvalue()
    still_sha = hashlib.sha256(still_raw).hexdigest()
    still_preview = ReferenceStore().raster(still_raw)
    assert 'animated' not in still_preview
    assert crop_image_region(still_raw, expected_version=still_sha, box=[0, 0, 5000, 5000])['pixels'] == [0, 0, 40, 30]


def test_stale_version_rejected():
    raw1 = _png_bytes(Image.new('RGB', (100, 100), 'white'))
    raw2 = _png_bytes(Image.new('RGB', (100, 100), 'black'))
    sha1 = hashlib.sha256(raw1).hexdigest()
    assert crop_image_region(raw1, expected_version=sha1) == {}
    # Even a one-byte change outside the pixels invalidates the original coordinates.
    with pytest.raises(PreviewUnavailable, match='preview_changed'):
        crop_image_region(raw1 + b'x', expected_version=sha1, box=[0, 0, 5000, 5000])
    with pytest.raises(PreviewUnavailable, match='preview_changed'):
        crop_image_region(raw2, expected_version=sha1)
    with pytest.raises(PreviewUnavailable, match='preview_changed'):
        crop_image_region(raw2, expected_version=sha1, box=[0, 0, 5000, 5000])


def test_http_image_region_ref_path_media_and_stale(tmp_path, monkeypatch):
    workspace = tmp_path / 'work'
    workspace.mkdir()
    img_path = workspace / 'shot.png'
    img = Image.new('RGB', (200, 100), (240, 240, 240))
    ImageDraw.Draw(img).rectangle([50, 20, 150, 80], fill=(20, 120, 220))
    img.save(img_path)
    sha = hashlib.sha256(img_path.read_bytes()).hexdigest()

    note_path = workspace / 'doc.md'
    note_path.write_text('![shot](shot.png)\n')

    store, row, event = setup(workspace, call('mcp__orrery_mail__show_files', {'paths': ['shot.png']}))
    ref = event['references'][0]['id']
    doc_preview = store.document_preview(note_path, store.read_file(note_path))
    doc_token = doc_preview['document']

    async def main():
        async def agents(request):
            return web.json_response({'agents': [row]})
        upstream = web.Application()
        upstream.router.add_get('/api/agents', agents)
        runner, origin = await start(upstream)
        monkeypatch.setattr(backend, 'DASHBOARD_URL', origin)
        app = web.Application(middlewares=[backend.own_page_only, backend.json_writes_only])
        app[backend.HTTP_SESSION_KEY] = ClientSession()
        app[backend.TMUX_BIN_KEY] = object()
        app[backend.CONVERSATION_REFERENCES_KEY] = store
        app.router.add_post('/telemetry/conversation/image-region', backend.preview_image_region)
        server, url = await start(app)
        own = {'Origin': url, 'Sec-Fetch-Site': 'same-origin'}
        try:
            async with ClientSession() as client:
                # 1. Ref verify + crop
                for body in [
                    {'ref': ref, 'image_version': sha},
                    {'ref': ref, 'image_version': sha, 'box': [2500, 2000, 7500, 8000]},
                    {'path': str(img_path), 'image_version': sha, 'box': [2500, 2000, 7500, 8000]},
                    {'document': doc_token, 'target': 'shot.png', 'wiki': False,
                     'image_version': sha, 'box': [2500, 2000, 7500, 8000]},
                ]:
                    async with client.post(url + '/telemetry/conversation/image-region',
                                           json=body, headers=own) as resp:
                        data = await resp.json()
                        assert resp.status == 200 and data['ok'] is True, data
                        if 'box' in body:
                            assert data['pixels'] == [50, 20, 150, 80]

                async with client.post(url + '/telemetry/conversation/image-region',
                                       json={'ref': 'x' * 32, 'image_version': sha}, headers=own) as resp:
                    assert resp.status == 400
                    assert (await resp.json())['code'] == 'reference_expired'

                # 2. Missing same-origin rejected
                async with client.post(url + '/telemetry/conversation/image-region',
                                       json={'ref': ref, 'image_version': sha}) as resp:
                    assert resp.status == 403

                # 3. Invalid box rejected
                async with client.post(url + '/telemetry/conversation/image-region',
                                       json={'ref': ref, 'image_version': sha, 'box': [5000, 0, 5000, 1000]},
                                       headers=own) as resp:
                    assert resp.status == 400

                # 4. File replaced -> preview_changed
                Image.new('RGB', (200, 100), (10, 10, 10)).save(img_path)
                async with client.post(url + '/telemetry/conversation/image-region',
                                       json={'ref': ref, 'image_version': sha}, headers=own) as resp:
                    data = await resp.json()
                    assert resp.status == 400 and data['error'] == 'preview_changed'
        finally:
            await server.cleanup()
            await app[backend.HTTP_SESSION_KEY].close()
            await runner.cleanup()

    asyncio.run(main())


def test_js_wording_matches_shared_format():
    script = f"""
globalThis.window = globalThis;
require({json.dumps(str(BRIDGE / 'conversation_document_quote.js'))});
require({json.dumps(str(BRIDGE / 'conversation_image_region.js'))});
const sha = 'a'.repeat(64);
const w1 = OrreryImageRegionNote.wording([2500, 2000, 7500, 8000], 1200, 800, sha);
const w2 = OrreryImageRegionNote.wording([2500, 2000, 7500, 8000], 1200, 800, sha, '@./.orrery-input-images/' + 'b'.repeat(32) + '.png');
const bundle = OrreryDocumentQuote.formatDesktopNoteBundle({{
  agent: 'helper',
  quotes: [{{ agent: 'helper', path: 'shot.png', heading: w2.heading, text: w2.text, comment: 'fix contrast' }}],
}}, '');
console.log(JSON.stringify({{ w1, w2, inline: bundle.inline }}));
"""
    out = subprocess.check_output(['node', '-e', script], text=True)
    data = json.loads(out)
    assert data['w1']['heading'] == 'Image area · 300,160–900,640 px'
    assert data['w1']['text'].startswith('Image area: pixels x0,y0,x1,y1=300,160,900,640 of 1200x800; oriented top-left; SHA-256 ')
    assert 'scale 10000' not in data['w1']['text']
    assert '; crop: @./.orrery-input-images/' in data['w2']['text']
    assert data['inline'].startswith('Document notes: "helper" | File: "shot.png" | Note 1: Heading: "Image area · 300,160–900,640 px"')


def test_wording_uses_server_pixels_not_js_rounding():
    # 10x10 with [2500,2500,7500,7500]: Python round() gives [2,2,8,8] (banker's rounding),
    # whereas JS Math.round(2.5) gives 3. Server pixels must win.
    raw = _png_bytes(Image.new('RGB', (10, 10), 'white'))
    sha = hashlib.sha256(raw).hexdigest()
    cropped = crop_image_region(raw, expected_version=sha, box=[2500, 2500, 7500, 7500])
    assert cropped['pixels'] == [2, 2, 8, 8]
    script = f"""
globalThis.window = globalThis;
require({json.dumps(str(BRIDGE / 'conversation_image_region.js'))});
const w = OrreryImageRegionNote.wording([2500, 2500, 7500, 7500], 10, 10, {json.dumps(sha)}, './.orrery-input-images/a.png', {json.dumps(cropped['pixels'])});
console.log(JSON.stringify(w));
"""
    out = json.loads(subprocess.check_output(['node', '-e', script], text=True))
    assert out['pixels'] == [2, 2, 8, 8]
    assert out['heading'] == 'Image area · 2,2–8,8 px'
    assert 'x0,y0,x1,y1=2,2,8,8 of 10x10;' in out['text']


def test_video_ref_does_not_leak_media_grant(tmp_path):
    workspace = tmp_path / 'work'
    workspace.mkdir()
    video = workspace / 'clip.mp4'
    video.write_bytes(b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 128)
    store, row, event = setup(workspace, call('mcp__orrery_mail__show_files', {'paths': ['clip.mp4']}))
    ref = event['references'][0]['id']
    assert len(store.document_media) == 0
    with pytest.raises(PreviewUnavailable, match='preview_type_denied'):
        store.read_image_bytes(ref, row)
    assert len(store.document_media) == 0


def test_mobile_crop_limits_enforced():
    import random
    size = (4000, 3000)  # 12 Mpx > MOBILE_IMAGE_PIXELS (8 Mpx)
    photo = Image.frombytes('RGB', size, random.Random(11).randbytes(3 * size[0] * size[1]))
    buf = io.BytesIO()
    photo.save(buf, format='JPEG', quality=85)
    raw = buf.getvalue()
    sha = hashlib.sha256(raw).hexdigest()

    cropped = crop_image_region(raw, expected_version=sha, box=[0, 0, 10000, 10000], mobile=True)
    png = base64.b64decode(cropped['data'])
    assert len(png) <= MOBILE_IMAGE_BYTES
    assert cropped['crop_width'] * cropped['crop_height'] <= MOBILE_IMAGE_PIXELS
    assert cropped['orig_width'] == 4000 and cropped['orig_height'] == 3000


def test_http_mobile_image_region_auth_and_limits(tmp_path, monkeypatch):
    workspace = tmp_path / 'work'
    workspace.mkdir()
    (workspace / '.obsidian').mkdir()
    img_path = workspace / 'mobile_shot.png'
    img = Image.new('RGB', (400, 200), (240, 240, 240))
    ImageDraw.Draw(img).rectangle([100, 50, 300, 150], fill=(20, 180, 90))
    img.save(img_path)
    sha = hashlib.sha256(img_path.read_bytes()).hexdigest()

    doc_path = workspace / 'note.md'
    doc_path.write_text('![m](mobile_shot.png)\n')

    store, row, event = setup(workspace, call('mcp__orrery_mail__show_files', {'paths': ['mobile_shot.png']}))
    ref = event['references'][0]['id']
    phone_doc = store.document_preview(
        doc_path, store.read_file(doc_path),
        origin=PhonePathOrigin(conversation_binding(row), doc_path, workspace),
        boundary=workspace,
    )['document']
    desktop_doc = store.document_preview(doc_path, store.read_file(doc_path))['document']

    async def main():
        async def agents(request):
            return web.json_response({'agents': [row]})
        upstream = web.Application()
        upstream.router.add_get('/api/agents', agents)
        runner, origin = await start(upstream)
        monkeypatch.setattr(backend, 'DASHBOARD_URL', origin)
        app = web.Application(middlewares=[backend.own_page_only, backend.json_writes_only])
        app[backend.HTTP_SESSION_KEY] = ClientSession()
        app[backend.TMUX_BIN_KEY] = object()
        app[backend.CONVERSATION_REFERENCES_KEY] = store
        app.router.add_post('/telemetry/conversation/image-region', backend.preview_image_region)
        server, url = await start(app)
        try:
            async with ClientSession() as client:
                mobile_url = url + '/telemetry/conversation/image-region?mobile=1'
                # 1. Originless loopback works for ref, bound name+path, and phone document
                for body in [
                    {'ref': ref, 'image_version': sha},
                    {'ref': ref, 'image_version': sha, 'box': [2500, 2500, 7500, 7500]},
                    {'name': row['name'], 'path': str(img_path), 'image_version': sha, 'box': [2500, 2500, 7500, 7500]},
                    {'document': phone_doc, 'target': 'mobile_shot.png', 'wiki': False,
                     'image_version': sha, 'box': [2500, 2500, 7500, 7500]},
                ]:
                    async with client.post(mobile_url, json=body) as resp:
                        data = await resp.json()
                        assert resp.status == 200 and data['ok'] is True, (body, data)
                        if 'box' in body:
                            assert data['pixels'] == [100, 50, 300, 150]
                            assert len(base64.b64decode(data['data'])) <= MOBILE_IMAGE_BYTES

                # 2. Browser Origin / Sec-Fetch-Site rejected on ?mobile=1
                async with client.post(mobile_url, json={'ref': ref, 'image_version': sha},
                                       headers={'Origin': url, 'Sec-Fetch-Site': 'same-origin'}) as resp:
                    assert resp.status == 403

                # 3. Bare path without owner name rejected on ?mobile=1
                async with client.post(mobile_url, json={'path': str(img_path), 'image_version': sha}) as resp:
                    data = await resp.json()
                    assert resp.status == 400 and data['error'] == 'invalid_query'

                # 4. Unknown owner name rejected on ?mobile=1
                async with client.post(mobile_url, json={'name': 'OtherAgent', 'path': str(img_path),
                                                         'image_version': sha}) as resp:
                    data = await resp.json()
                    assert resp.status == 400 and data['error'] == 'reference_expired'

                # 5. Desktop-only document grant rejected on ?mobile=1
                async with client.post(mobile_url, json={'document': desktop_doc, 'target': 'mobile_shot.png',
                                                         'wiki': False, 'image_version': sha}) as resp:
                    data = await resp.json()
                    assert resp.status == 400 and data['error'] == 'reference_expired'

                # 6. Extra/bad query rejected
                for bad in ('?mobile=2', '?mobile=1&extra=1'):
                    async with client.post(url + '/telemetry/conversation/image-region' + bad,
                                           json={'ref': ref, 'image_version': sha}) as resp:
                        assert resp.status == 400

                # 7. Desktop still rejects originless requests
                async with client.post(url + '/telemetry/conversation/image-region',
                                       json={'ref': ref, 'image_version': sha}) as resp:
                    assert resp.status == 403
        finally:
            await server.cleanup()
            await app[backend.HTTP_SESSION_KEY].close()
            await runner.cleanup()

    asyncio.run(main())
