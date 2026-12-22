"""Sharing contracts using synthetic session files, ASGI and loopback HTTP clients."""
import asyncio
import hashlib
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import anyio

from tests import _pathfix  # noqa: F401
from ui.backend.app import create_app
from ui.backend.session_store import SessionStore
from ui.backend.settings import BackendSettings
from ui.backend.share_app import COOKIE, create_share_app
from ui.backend.share_runtime import ShareRuntime, validate_address
from ui.backend.sharing import MAX_VISITORS, ShareError, ShareRoom
from ui.backend.share_network import sharing_network, _ip_json


def ogg_page(body, sequence, flags=0):
    segments = bytes([255] * (len(body) // 255) + [len(body) % 255])
    return (b'OggS' + bytes([0, flags]) + (sequence * 48000).to_bytes(8, 'little')
            + b'live' + sequence.to_bytes(4, 'little') + bytes(4)
            + bytes([len(segments)]) + segments + body)


class ASGILiveStream:
    """Observe incremental ASGI bodies/disconnects without a real socket or buffering client."""

    def __init__(self, app, credential, headers=()):
        self.app = app
        self.incoming, self.outgoing = asyncio.Queue(), asyncio.Queue()
        self.incoming.put_nowait({'type': 'http.request', 'body': b'', 'more_body': False})
        self.scope = {
            'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.3'},
            'http_version': '1.1', 'scheme': 'http', 'method': 'GET',
            'path': '/share/v1/audio/live', 'raw_path': b'/share/v1/audio/live',
            'query_string': b'r=uncached', 'root_path': '',
            'headers': [(b'host', b'192.168.1.2:8766'),
                        (b'cookie', f'{COOKIE}={credential}'.encode()), *headers],
            'client': ('192.168.1.3', 1234), 'server': ('192.168.1.2', 8766),
        }

    async def send(self, message):
        self.outgoing.put_nowait(message)

    async def message(self):
        return await asyncio.wait_for(self.outgoing.get(), 2)

    async def __aenter__(self):
        self.task = asyncio.create_task(self.app(self.scope, self.incoming.get, self.send))
        self.start = await self.message()
        return self

    async def __aexit__(self, *_exc):
        self.incoming.put_nowait({'type': 'http.disconnect'})
        await asyncio.wait_for(self.task, 2)

    async def body(self):
        message = await self.message()
        assert message['type'] == 'http.response.body'
        return message['body']


class SharingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = self.root / 'course' / 'first'
        self.path.mkdir(parents=True)
        (self.path / 'transcript.md').write_text('第一場逐字稿 <script>evil()</script>', encoding='utf-8')
        (self.path / 'notes.md').write_text('初步筆記', encoding='utf-8')
        self.set_phase('recording')
        other = self.root / 'second'
        other.mkdir()
        (other / 'notes.md').write_text('PRIVATE OTHER SESSION')
        self.now = 100.0
        self.store = SessionStore(self.root)
        self.room = ShareRoom(self.store, 'course/first', clock=lambda: self.now)
        self.app = create_share_app(self.room, '192.168.1.2:8766')
        self.clients = []

    def set_phase(self, phase):
        (self.path / 'status.json').write_text(json.dumps({
            'course': '測試課', 'phase': phase, 'session': '/private/path',
        }), encoding='utf-8')

    async def asyncTearDown(self):
        for client in self.clients:
            await client.aclose()
        self.tmp.cleanup()

    def client(self):
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),
                                   base_url='http://192.168.1.2:8766')
        self.clients.append(client)
        return client

    async def join(self, client, nickname='小明', invitation=None):
        return await client.post('/share/v1/join', json={
            'invitation': invitation if invitation is not None else self.room.invitation,
            'nickname': nickname,
        })

    async def test_guest_routes_expose_only_fixed_text_and_downloads(self):
        client = self.client()
        self.assertEqual((await client.get('/share/v1/snapshot')).status_code, 401)
        response = await self.join(client)
        self.assertEqual(response.status_code, 200)
        self.assertIn('HttpOnly', response.headers['set-cookie'])
        self.assertIn('SameSite=strict', response.headers['set-cookie'])
        response = await client.get('/share/v1/snapshot')
        self.assertEqual(response.json()['course'], '測試課')
        self.assertNotIn('/private', response.text)
        self.assertNotIn('course/first', response.text)
        self.assertNotIn('PRIVATE OTHER SESSION', response.text)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertIn("media-src 'self'", response.headers['content-security-policy'])
        self.assertFalse(response.json()['audio'])
        self.assertFalse(response.json()['live_audio'])
        for target in ('transcript', 'notes'):
            response = await client.get(f'/share/v1/download/{target}')
            self.assertEqual(response.status_code, 200)
            self.assertIn('目前版本', response.text)
            self.assertIn('擷取時間', response.text)
            self.assertIn('current-version', response.headers['content-disposition'])
        for path in ('/api/v1/status', '/api/v1/sessions', '/api/v1/sharing',
                     '/api/docs', '/openapi.json', '/assets/index.js',
                     '/share/v1/download/status.json', '/share/v1/download/recording',
                     '/share/v1/sessions/second', '/config/local.toml'):
            self.assertEqual((await client.get(path)).status_code, 404, path)
        for path in ('/api/v1/runs', '/api/v1/runs/stop', '/api/v1/sharing/close',
                     '/share/v1/comments', '/share/v1/edit'):
            self.assertEqual((await client.post(path, json={})).status_code, 404, path)

    def enable_audio(self):
        self.room = ShareRoom(self.store, 'course/first', clock=lambda: self.now, share_audio=True)
        self.app = create_share_app(self.room, '192.168.1.2:8766')

    def live_recording(self, count=6):
        headers = [ogg_page(b'OpusHead' + bytes(11), 0, 2),
                   ogg_page(b'OpusTags' + b'tags' * 100, 1)]
        pages = [ogg_page(bytes([index]) * 4000, index + 2) for index in range(count)]
        recording = self.path / 'recording_private.ogg'
        recording.write_bytes(b''.join(headers + pages))
        self.enable_audio()
        self.app = create_share_app(self.room, '192.168.1.2:8766', live_poll_seconds=0.01)
        credential = self.room.join(self.room.invitation, '小明')
        return recording, headers, pages, credential

    async def test_live_audio_authorization_and_unavailable_recordings(self):
        client = self.client()
        response = await client.get('/share/v1/audio/live')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['error']['code'], 'join_required')
        await self.join(client)
        self.assertEqual((await client.get('/share/v1/audio/live')).status_code, 404)
        self.enable_audio()
        client = self.client()
        await self.join(client)
        self.assertEqual((await client.get('/share/v1/audio/live')).status_code, 404)
        recording = self.path / 'recording_private.ogg'
        recording.write_bytes(ogg_page(b'OpusHead', 0) + ogg_page(b'OpusTags', 1))
        for phase in ('finishing', 'done', 'failed'):
            self.set_phase(phase)
            self.assertEqual((await client.get('/share/v1/audio/live')).status_code, 404)
        self.set_phase('recording')
        other = self.path / 'recording_other.ogg'
        other.write_bytes(b'other')
        self.assertEqual((await client.get('/share/v1/audio/live')).status_code, 404)
        other.unlink()
        recording.unlink()
        recording.symlink_to(self.path / 'transcript.md')
        response = await client.get('/share/v1/audio/live')
        self.assertEqual(response.status_code, 404)
        for private in (str(self.path), recording.name, 'course/first'):
            self.assertNotIn(private, response.text + str(response.headers))
        recording.unlink()
        for content in (b'not ogg', ogg_page(b'OpusHead', 0),
                        ogg_page(b'OpusHead', 0) + ogg_page(b'wrong', 1)):
            recording.write_bytes(content)
            self.assertEqual((await client.get('/share/v1/audio/live')).status_code, 404)
            self.assertEqual(self.room.live_streams, set())

    async def test_live_headers_tail_boundary_and_complete_appended_pages(self):
        recording, headers, pages, credential = self.live_recording()
        async with ASGILiveStream(self.app, credential, [(b'range', b'bytes=0-9')]) as stream:
            self.assertEqual(stream.start['status'], 200)
            response_headers = dict(stream.start['headers'])
            self.assertEqual(response_headers[b'content-type'], b'audio/ogg')
            self.assertEqual(response_headers[b'cache-control'], b'no-store')
            for name in (b'content-length', b'content-range', b'accept-ranges', b'content-disposition'):
                self.assertNotIn(name, response_headers)
            for private in (str(self.path), recording.name, 'course/first'):
                self.assertNotIn(private, str(response_headers))
            self.assertEqual(await stream.body(), headers[0])
            self.assertEqual(await stream.body(), headers[1])
            # Three seconds by byte rate lands within page 3; start at the next boundary.
            self.assertEqual(await stream.body(), pages[4])
            self.assertEqual(await stream.body(), pages[5])
            appended = ogg_page(b'new audio' * 500, 8)
            previous = 0
            for cut in (10, 29, len(appended) - 1):
                with recording.open('ab') as output:
                    output.write(appended[previous:cut])
                previous = cut
                await asyncio.sleep(0.04)
                self.assertTrue(stream.outgoing.empty(), 'partial page must stay on disk')
            with recording.open('ab') as output:
                output.write(appended[-1:])
            self.assertEqual(await stream.body(), appended)
        self.assertEqual(self.room.live_streams, set())

    async def test_live_short_recording_does_not_repeat_headers(self):
        _recording, headers, pages, credential = self.live_recording(count=1)
        async with ASGILiveStream(self.app, credential) as stream:
            self.assertEqual([await stream.body() for _ in range(3)], headers + pages)
            await asyncio.sleep(0.04)
            self.assertTrue(stream.outgoing.empty())

    async def test_live_meeting_waits_for_its_first_page_and_split_capture_pattern(self):
        (self.path / 'status.json').write_text('{"work_type":"meeting","phase":"recording"}')
        recording, headers, _pages, credential = self.live_recording(count=0)
        async with ASGILiveStream(self.app, credential) as stream:
            self.assertEqual([await stream.body() for _ in range(2)], headers)
            page = ogg_page(b'meeting audio', 2)
            previous = 0
            for end in (2, 10, len(page)):
                with recording.open('ab') as output:
                    output.write(page[previous:end])
                previous = end
                if end < len(page):
                    await asyncio.sleep(0.04)
                    self.assertTrue(stream.outgoing.empty())
            self.assertEqual(await stream.body(), page)

    async def test_live_stops_on_lifecycle_revocation_and_file_changes(self):
        for reason in ('phase', 'close', 'leave', 'expire', 'revoke', 'remove', 'replace', 'symlink', 'truncate', 'opt_out'):
            with self.subTest(reason=reason):
                recording, headers, pages, credential = self.live_recording(count=1)
                async with ASGILiveStream(self.app, credential) as stream:
                    self.assertEqual([await stream.body() for _ in range(3)], headers + pages)
                    if reason == 'phase':
                        self.set_phase('finishing')
                        client = self.client()
                        client.cookies.set(COOKIE, credential)
                        self.assertEqual((await client.get('/share/v1/audio/live')).status_code, 404)
                    elif reason == 'close':
                        self.room.close()
                    elif reason == 'leave':
                        self.room.leave(credential)
                    elif reason == 'expire':
                        self.now += 31
                    elif reason == 'revoke':
                        del self.room.visitors[credential]
                    elif reason == 'remove':
                        recording.unlink()
                    elif reason == 'replace':
                        replacement = self.path / 'replacement.ogg'
                        replacement.write_bytes(recording.read_bytes())
                        replacement.replace(recording)
                    elif reason == 'symlink':
                        recording.unlink()
                        recording.symlink_to(self.path / 'transcript.md')
                    elif reason == 'truncate':
                        recording.write_bytes(b'')
                    else:
                        self.room.share_audio = False
                    await asyncio.wait_for(stream.task, 1)
                    self.assertEqual(self.room.live_streams, set())
                recording.unlink(missing_ok=True)
                self.set_phase('recording')

    async def test_live_idle_timeout_uses_injected_clock_and_new_bytes_reset_it(self):
        recording, headers, pages, credential = self.live_recording(count=1)
        clock = [0.0]
        app = create_share_app(self.room, '192.168.1.2:8766', live_poll_seconds=0.01,
                               live_idle_seconds=30, live_clock=lambda: clock[0])
        async with ASGILiveStream(app, credential) as stream:
            self.assertEqual([await stream.body() for _ in range(3)], headers + pages)
            clock[0] = 29
            new = ogg_page(b'next', 3)
            with recording.open('ab') as output:
                output.write(new)
            self.assertEqual(await stream.body(), new)
            clock[0] = 58
            await asyncio.sleep(0.04)
            self.assertFalse(stream.task.done())
            clock[0] = 59
            await asyncio.wait_for(stream.task, 1)
        self.assertEqual(self.room.live_streams, set())

    async def test_live_one_stream_per_visitor_and_disconnect_releases_file_and_slot(self):
        _recording, headers, pages, credential = self.live_recording(count=1)
        from ui.backend.share_app import _open_live_audio
        opened = []

        def open_audio(path):
            result = _open_live_audio(path)
            opened.append(result[0])
            return result

        with patch('ui.backend.share_app._open_live_audio', side_effect=open_audio):
            async with ASGILiveStream(self.app, credential) as stream:
                self.assertEqual([await stream.body() for _ in range(3)], headers + pages)
                client = self.client()
                client.cookies.set(COOKIE, credential)
                response = await client.get('/share/v1/audio/live')
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.json()['error']['code'], 'live_audio_busy')
                # Another visitor has an independent slot.
                other = self.room.join(self.room.invitation, '另一位')
                second = ASGILiveStream(self.app, other)
                second.scope['asgi']['spec_version'] = '2.4'
                async with second:
                    self.assertEqual(second.start['status'], 200)
                self.assertFalse(opened[0].closed)
            self.assertTrue(all(file.closed for file in opened))
            self.assertEqual(self.room.live_streams, set())
            async with ASGILiveStream(self.app, credential) as retry:
                self.assertEqual(retry.start['status'], 200)

    async def test_snapshot_live_audio_and_etag_follow_recording_availability(self):
        self.enable_audio()
        client = self.client()
        await self.join(client)
        before = await client.get('/share/v1/snapshot')
        self.assertFalse(before.json()['live_audio'])
        recording = self.path / 'recording_one.ogg'
        recording.write_bytes(b'audio')
        self.now += 2
        available = await client.get('/share/v1/snapshot', headers={'If-None-Match': before.headers['etag']})
        self.assertEqual(available.status_code, 200)
        self.assertTrue(available.json()['live_audio'])
        self.assertEqual(before.json()['version'], available.json()['version'])
        self.set_phase('finishing')
        self.now += 2
        finishing = await client.get('/share/v1/snapshot', headers={'If-None-Match': available.headers['etag']})
        self.assertEqual(finishing.status_code, 200)
        self.assertFalse(finishing.json()['live_audio'])
        self.assertTrue(finishing.json()['audio'])
        # Keep phase/audio/version fixed: live availability alone must change the ETag.
        cached = self.room.cached
        self.room.cached = {**cached, 'live_audio': True}
        changed = await client.get('/share/v1/snapshot', headers={'If-None-Match': finishing.headers['etag']})
        self.assertEqual(changed.status_code, 200)
        self.assertNotEqual(finishing.headers['etag'], changed.headers['etag'])

    async def test_audio_requires_cookie_and_explicit_opt_in(self):
        recording = self.path / 'recording_private.ogg'
        recording.write_bytes(b'audio' * 100)
        client = self.client()
        response = await client.get('/share/v1/audio')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()['error']['code'], 'join_required')
        await self.join(client)
        self.assertEqual((await client.get('/share/v1/audio')).status_code, 404)
        self.assertFalse((await client.get('/share/v1/snapshot')).json()['audio'])
        self.enable_audio()
        client = self.client()
        await self.join(client)
        response = await client.get('/share/v1/audio?v=version')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, recording.read_bytes())
        self.assertEqual(response.headers['content-type'], 'audio/ogg')
        self.assertNotIn('content-disposition', response.headers)
        for private in (recording.name, str(self.path), 'course/first'):
            self.assertNotIn(private, str(response.headers))
        response = await client.get('/share/v1/audio', headers={'Range': 'bytes=0-99'})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.content, recording.read_bytes()[:100])
        self.assertEqual(response.headers['content-range'], 'bytes 0-99/500')
        self.assertNotIn('content-disposition', response.headers)
        for range_value, status in (('bytes=999-1000', 416), ('invalid', 400)):
            response = await client.get('/share/v1/audio', headers={'Range': range_value})
            self.assertEqual(response.status_code, status)
            for private in (recording.name, str(self.path), 'course/first'):
                self.assertNotIn(private, str(response.headers) + response.text)
        self.room.close()
        self.assertEqual((await client.get('/share/v1/audio')).status_code, 410)

    async def test_audio_unavailable_files_and_availability_etag_updates(self):
        self.enable_audio()
        client = self.client()
        await self.join(client)
        before = await client.get('/share/v1/snapshot')
        self.assertFalse(before.json()['audio'])
        self.assertEqual((await client.get('/share/v1/audio')).status_code, 404)
        recording = self.path / 'recording_one.ogg'
        recording.write_bytes(b'available audio')
        self.now += 2
        after = await client.get('/share/v1/snapshot', headers={'If-None-Match': before.headers['etag']})
        self.assertEqual(after.status_code, 200)
        self.assertTrue(after.json()['audio'])
        self.assertNotEqual(before.headers['etag'], after.headers['etag'])
        other = self.path / 'recording_two.ogg'
        other.write_bytes(b'ambiguous audio')
        self.assertEqual((await client.get('/share/v1/audio')).status_code, 404)
        self.now += 2
        self.assertFalse((await client.get('/share/v1/snapshot')).json()['audio'])
        other.unlink()
        recording.unlink()
        recording.symlink_to(self.root / 'second' / 'notes.md')
        response = await client.get('/share/v1/audio')
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(str(self.root), response.text + str(response.headers))
        self.now += 2
        self.assertFalse((await client.get('/share/v1/snapshot')).json()['audio'])

    async def test_growing_audio_does_not_exceed_response_content_length(self):
        recording = self.path / 'recording_one.ogg'
        original = b'original audio' * 100
        recording.write_bytes(original)
        self.enable_audio()
        client = self.client()
        await self.join(client)
        open_file = anyio.open_file

        async def append_before_open(path, *args, **kwargs):
            with recording.open('ab') as stream:
                stream.write(b'new audio bytes')
            return await open_file(path, *args, **kwargs)

        with patch('ui.backend.share_app.anyio.open_file', side_effect=append_before_open):
            response = await client.get('/share/v1/audio')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(int(response.headers['content-length']), len(original))
        self.assertEqual(response.content, original)

    async def test_meeting_audio_uses_validated_source_and_extension_type(self):
        (self.path / 'status.json').write_text('{"work_type":"meeting"}', encoding='utf-8')
        recording = self.path / 'source_audio.wav'
        content = b'meeting audio' * 100
        recording.write_bytes(content)
        metadata = dict(schema_version=1, kind='import', original_name='private.wav',
                        path=recording.name, size_bytes=len(content), sha256=hashlib.sha256(content).hexdigest(),
                        duration_seconds=10, requested_speakers=2, created_at='2026-10-29T00:00:00Z')
        (self.path / 'source.json').write_text(json.dumps(metadata), encoding='utf-8')
        (self.path / 'recording_live.ogg').write_bytes(b'not the saved source')
        self.enable_audio()
        client = self.client()
        await self.join(client)
        self.assertTrue((await client.get('/share/v1/snapshot')).json()['audio'])
        response = await client.get('/share/v1/audio', headers={'Range': 'bytes=0-99'})
        self.assertEqual(response.status_code, 206)
        self.assertIn(response.headers['content-type'], ('audio/wav', 'audio/x-wav'))
        self.assertEqual(response.content, content[:100])
        self.assertNotIn('content-disposition', response.headers)
        for private in (recording.name, str(self.path), 'course/first', 'private.wav'):
            self.assertNotIn(private, str(response.headers))
        (self.path / 'source.json').write_text(json.dumps({**metadata, 'path': '../second/notes.md'}))
        self.assertEqual((await client.get('/share/v1/audio')).status_code, 404)
        (self.path / 'source.json').write_text(json.dumps(metadata))
        recording.unlink()
        recording.symlink_to(self.root / 'second' / 'notes.md')
        self.assertEqual((await client.get('/share/v1/audio')).status_code, 404)

    async def test_live_meeting_audio_requires_opt_in_and_one_regular_recording(self):
        (self.path / 'status.json').write_text('{"work_type":"meeting"}', encoding='utf-8')
        recording = self.path / 'recording_live.ogg'
        content = b'live meeting audio' * 100
        recording.write_bytes(content)
        client = self.client()
        await self.join(client)
        self.assertEqual((await client.get('/share/v1/audio')).status_code, 404)
        self.assertFalse((await client.get('/share/v1/snapshot')).json()['audio'])
        self.enable_audio()
        client = self.client()
        await self.join(client)
        self.assertTrue((await client.get('/share/v1/snapshot')).json()['audio'])
        response = await client.get('/share/v1/audio')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, content)
        self.assertEqual(response.headers['content-type'], 'audio/ogg')
        response = await client.get('/share/v1/audio', headers={'Range': 'bytes=0-99'})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.content, content[:100])
        other = self.path / 'recording_other.ogg'
        other.write_bytes(b'ambiguous audio')
        self.assertEqual((await client.get('/share/v1/audio')).status_code, 404)
        other.unlink()
        recording.unlink()
        self.assertEqual((await client.get('/share/v1/audio')).status_code, 404)
        recording.mkdir()
        self.assertEqual((await client.get('/share/v1/audio')).status_code, 404)
        recording.rmdir()
        for target in (self.root / 'second' / 'notes.md', self.path / 'transcript.md'):
            with self.subTest(target=target.name):
                recording.symlink_to(target)
                self.assertEqual((await client.get('/share/v1/audio')).status_code, 404)
                recording.unlink()
        recording.write_bytes(content)
        # Publication briefly has no valid source, then recovers without rejoining.
        source = self.path / 'source_audio.ogg'
        recording.rename(source)
        self.assertEqual((await client.get('/share/v1/audio')).status_code, 404)
        self.now += 2
        self.assertFalse((await client.get('/share/v1/snapshot')).json()['audio'])
        metadata = dict(schema_version=1, kind='recording', original_name=source.name,
                        path=source.name, size_bytes=len(content), sha256=hashlib.sha256(content).hexdigest(),
                        duration_seconds=10, requested_speakers=2, created_at='2026-10-29T00:00:00Z')
        (self.path / 'source.json').write_text(json.dumps(metadata), encoding='utf-8')
        self.now += 2
        self.assertTrue((await client.get('/share/v1/snapshot')).json()['audio'])
        response = await client.get('/share/v1/audio')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, content)

    async def test_open_audio_option_is_strict_and_defaults_to_false(self):
        runtime = ShareRuntime(self.store)
        app = create_app(settings=BackendSettings(self.root, output_root=self.root), sharing=runtime)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url='http://127.0.0.1:8765') as client:
            payload = dict(session_id='course/first', host='192.168.1.2', port=8766)
            for invalid in ('true', 'false', 0, 1, None, [], {}):
                response = await client.post('/api/v1/sharing/open', json={**payload, 'share_audio': invalid})
                self.assertEqual(response.status_code, 422, invalid)
            # Exercise the real runtime/status wiring; only listener I/O is mocked.
            with patch('ui.backend.share_runtime.socket.socket'), \
                    patch('ui.backend.share_runtime.ShareServer') as server_type:
                server = server_type.return_value

                async def serve(sockets):
                    server.started = True
                    while not server.should_exit:
                        await asyncio.sleep(0.001)

                server.serve = serve
                try:
                    for option in ({}, {'share_audio': True}, {'share_audio': False}):
                        server.started = server.should_exit = False
                        response = await client.post('/api/v1/sharing/open', json={**payload, **option})
                        self.assertEqual(response.status_code, 200)
                        expected = option.get('share_audio', False)
                        self.assertIs(response.json()['share_audio'], expected)
                        self.assertIs((await client.get('/api/v1/sharing')).json()['share_audio'], expected)
                        self.assertIs(runtime.room.share_audio, expected)
                        await client.post('/api/v1/sharing/close', json={})
                        self.assertNotIn('share_audio', (await client.get('/api/v1/sharing')).json())
                finally:
                    await runtime.close()

    async def test_meeting_shares_two_transcripts_without_notes(self):
        meeting = self.root / 'meetings' / 'design'
        generation = meeting / 'diarization' / 'v1'
        generation.mkdir(parents=True)
        (meeting / 'transcript.md').write_text('原稿第一版', encoding='utf-8')
        (meeting / 'notes.md').write_text('PRIVATE NOTES', encoding='utf-8')
        (generation / 'transcript.speakers.md').write_text('[00:00:01.000] S01: 大家好', encoding='utf-8')
        (meeting / 'diarization.current.json').write_text(json.dumps({
            'schema_version': 1, 'generation': 'v1',
            'speaker_transcript': 'diarization/v1/transcript.speakers.md',
            'speakers': 'diarization/v1/speakers.json',
        }), encoding='utf-8')
        (meeting / 'status.json').write_text(json.dumps({
            'work_type': 'meeting', 'meeting': '設計會議', 'phase': 'done',
        }), encoding='utf-8')
        room = ShareRoom(self.store, 'meetings/design', clock=lambda: self.now)
        app = create_share_app(room, '192.168.1.2:8766')
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                   base_url='http://192.168.1.2:8766')
        self.clients.append(client)
        await client.post('/share/v1/join', json={'invitation': room.invitation, 'nickname': '小明'})
        response = await client.get('/share/v1/snapshot')
        data = response.json()
        self.assertEqual(data['work_type'], 'meeting')
        self.assertEqual(data['course'], '設計會議')
        self.assertEqual(data['transcript']['content'], '原稿第一版')
        self.assertIn('S01', data['speaker_transcript']['content'])
        self.assertNotIn('notes', data)
        self.assertNotIn('PRIVATE NOTES', response.text)
        self.assertEqual((await client.get('/share/v1/download/notes')).status_code, 404)
        self.assertIn('S01', (await client.get('/share/v1/download/speaker-transcript')).text)
        marker = response.headers['etag']
        (generation / 'transcript.speakers.md').write_text('S02: 更新', encoding='utf-8')
        self.now += 2
        response = await client.get('/share/v1/snapshot', headers={'If-None-Match': marker})
        self.assertEqual(response.status_code, 200)
        self.assertIn('S02', response.text)

    async def test_meeting_manifest_cannot_escape_session(self):
        meeting = self.root / 'meetings' / 'unsafe'
        meeting.mkdir(parents=True)
        (meeting / 'transcript.md').write_text('原稿', encoding='utf-8')
        (meeting / 'status.json').write_text('{"work_type":"meeting"}', encoding='utf-8')
        (meeting / 'diarization.current.json').write_text(json.dumps({
            'generation': 'v1', 'speaker_transcript': '../second/notes.md',
        }), encoding='utf-8')
        with self.assertRaises(ShareError) as error:
            ShareRoom(self.store, 'meetings/unsafe')
        self.assertEqual(error.exception.code, 'content_unavailable')

    async def test_twenty_distinct_visitors_and_expiring_seats(self):
        clients = [self.client() for _ in range(21)]
        responses = await asyncio.gather(*(self.join(c, f'同學{i}') for i, c in enumerate(clients)))
        self.assertEqual(sum(r.status_code == 200 for r in responses), 20)
        self.assertEqual(responses[-1].status_code, 409)
        self.assertEqual(sum(v['online'] for v in self.room.roster()), 20)
        # Same browser refresh/join must not consume another seat.
        self.assertEqual((await self.join(clients[0])).status_code, 200)
        self.assertEqual(len(self.room.roster()), 20)
        self.now += 31
        self.assertFalse(any(v['online'] for v in self.room.roster()))
        self.assertEqual((await self.join(clients[-1])).status_code, 200)
        # Existing credentials reconnect under the same capacity constraint.
        for client in clients[1:20]:
            self.assertEqual((await client.get('/share/v1/snapshot')).status_code, 200)
        self.assertEqual((await clients[0].get('/share/v1/snapshot')).status_code, 409)
        self.assertEqual((await clients[1].post('/share/v1/leave', json={})).status_code, 200)
        self.assertEqual((await clients[0].get('/share/v1/snapshot')).status_code, 200)
        self.assertEqual(sum(v['online'] for v in self.room.roster()), 20)

    async def test_revocation_and_new_generation(self):
        client = self.client()
        old_invitation = self.room.invitation
        await self.join(client)
        token = client.cookies.get(COOKIE)
        self.room.close()
        for path in ('/', '/share/v1/snapshot', '/share/v1/download/notes'):
            self.assertEqual((await client.get(path)).status_code, 410)
        room = ShareRoom(self.store, 'course/first')
        self.assertNotEqual(old_invitation, room.invitation)
        with self.assertRaises(ShareError) as invalid:
            room.authorize(token)
        self.assertEqual(invalid.exception.status_code, 401)
        with self.assertRaises(ShareError):
            room.join(old_invitation, '小明')

    async def test_updates_continue_after_stop_and_do_not_follow_another_session(self):
        client = self.client()
        await self.join(client)
        before = (await client.get('/share/v1/snapshot')).json()
        (self.path / 'transcript.md').write_text('追加逐字稿', encoding='utf-8')
        self.set_phase('summarizing')
        self.now += 2
        after = (await client.get('/share/v1/snapshot')).json()
        self.assertEqual(after['phase'], 'summarizing')
        self.assertNotEqual(before['version'], after['version'])
        self.assertEqual(after['transcript']['content'], '追加逐字稿')
        self.set_phase('done')
        (self.path / 'notes.md').write_text('收尾筆記', encoding='utf-8')
        self.now += 2
        self.assertIn('收尾筆記', (await client.get('/share/v1/download/notes')).text)
        self.assertTrue(self.room.active)
        self.assertEqual(self.room.session_id, 'course/first')

    async def test_nickname_invitation_and_browser_origin_validation(self):
        client = self.client()
        for name in ('', '   ', 'a' * 41, 'bad\nname'):
            self.assertIn((await self.join(client, name)).status_code, (400, 422))
        for invitation in ('wrong', '壞連結'):
            self.assertEqual((await self.join(client, invitation=invitation)).status_code, 403)
        self.assertEqual(len(self.room.roster()), 0)
        response = await client.post('/share/v1/join', json={
            'invitation': self.room.invitation, 'nickname': '同學',
        }, headers={'Origin': 'https://attacker.example'})
        self.assertEqual(response.status_code, 403)
        self.assertEqual((await client.get('/', headers={'Host': 'evil.example'})).status_code, 403)
        self.assertEqual((await client.post('/share/v1/leave', content='{}')).status_code, 415)
        self.assertNotIn('access-control-allow-origin', (await client.get('/')).headers)

    async def test_errors_are_redacted_and_symlinks_not_shared(self):
        client = self.client()
        await self.join(client)
        (self.path / 'notes.md').unlink()
        (self.path / 'notes.md').symlink_to(self.root / 'second' / 'notes.md')
        self.now += 2
        self.assertEqual((await client.get('/share/v1/snapshot')).json()['notes']['content'], '')
        with patch.object(self.store, 'get', side_effect=OSError('/private/secret')):
            self.now += 2
            response = await client.get('/share/v1/snapshot')
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('/private', response.text)

    async def test_conditional_polling_renews_lease_without_resending_content(self):
        client = self.client()
        await self.join(client)
        response = await client.get('/share/v1/snapshot')
        etag = response.headers['etag']
        self.now += 29
        response = await client.get('/share/v1/snapshot', headers={'If-None-Match': etag})
        self.assertEqual(response.status_code, 304)
        self.assertFalse(response.content)
        self.now += 2
        self.assertTrue(self.room.roster()[0]['online'])
        self.set_phase('done')
        response = await client.get('/share/v1/snapshot', headers={'If-None-Match': etag})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['phase'], 'done')

    async def test_shared_cache_and_bounded_offline_history(self):
        with patch.object(self.store, 'get', wraps=self.store.get) as read:
            self.now += 2
            for _ in range(20):
                self.room.snapshot()
            self.assertEqual(read.call_count, 1)
        oldest = None
        for i in range(MAX_VISITORS + 1):
            token = self.room.join(self.room.invitation, f'Guest {i}')
            oldest = oldest or token
            self.room.leave(token)
            self.now += 1
        self.assertEqual(len(self.room.visitors), MAX_VISITORS)
        with self.assertRaises(ShareError):
            self.room.authorize(oldest)

    async def test_local_control_contract_and_lifespan_cleanup(self):
        runtime = ShareRuntime(self.store)
        app = create_app(settings=BackendSettings(self.root, output_root=self.root), sharing=runtime)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url='http://127.0.0.1:8765') as client:
            self.assertFalse((await client.get('/api/v1/sharing')).json()['active'])
            for host in ('127.0.0.1', '8.8.8.8', 'localhost'):
                response = await client.post('/api/v1/sharing/open', json={
                    'session_id': 'course/first', 'host': host, 'port': 8766,
                })
                self.assertEqual(response.status_code, 400, host)
            response = await client.post('/api/v1/sharing/close', json={},
                                          headers={'Origin': 'https://evil.example'})
            self.assertEqual(response.status_code, 403)
            response = await client.get('/api/v1/sharing', headers={'Host': 'evil.example'})
            self.assertEqual(response.status_code, 403)
            self.assertEqual((await client.post('/api/v1/sharing/close', json={})).status_code, 200)
        with patch.object(runtime, 'close', wraps=runtime.close) as close:
            async with app.router.lifespan_context(app):
                pass
            close.assert_awaited_once()

    async def test_real_loopback_listener_capacity_close_and_reopen(self):
        # Real HTTP sockets on one machine. Only the private-IP policy is bypassed.
        probe = socket.socket()
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
        probe.close()
        runtime = ShareRuntime(self.store)
        base = f'http://127.0.0.1:{port}'
        clients = [httpx.AsyncClient(base_url=base, trust_env=False) for _ in range(21)]
        self.clients.extend(clients)
        try:
            with patch('ui.backend.share_runtime.validate_address'):
                first = await runtime.open('course/first', '127.0.0.1', port)
                invitation = first['url'].split('#')[1]
                responses = await asyncio.gather(*(c.post('/share/v1/join', json={
                    'invitation': invitation, 'nickname': f'Guest {i}',
                }) for i, c in enumerate(clients)))
                self.assertEqual(sorted(r.status_code for r in responses), [200] * 20 + [409])
                admitted = [c for c, r in zip(clients, responses) if r.status_code == 200]
                snapshots = await asyncio.gather(*(c.get('/share/v1/snapshot') for c in admitted))
                self.assertTrue(all(r.status_code == 200 for r in snapshots))
                with self.assertRaises(ShareError):
                    await runtime.open('second', '127.0.0.1', port)
                self.assertEqual(runtime.status()['session_id'], 'course/first')
                await runtime.close()
                self.assertFalse(runtime.status()['active'])
                with self.assertRaises(httpx.ConnectError):
                    await clients[0].get('/')
                second = await runtime.open('course/first', '127.0.0.1', port)
                self.assertNotEqual(first['url'], second['url'])
                self.assertEqual((await clients[0].get('/share/v1/snapshot')).status_code, 401)
                self.assertEqual((await clients[0].post('/share/v1/join', json={
                    'invitation': invitation, 'nickname': 'Old',
                })).status_code, 403)
        finally:
            await runtime.close()

    async def test_busy_port_does_not_publish_link(self):
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            occupied.listen()
            runtime = ShareRuntime(self.store)
            with patch('ui.backend.share_runtime.validate_address'), self.assertRaises(ShareError) as error:
                await runtime.open('course/first', '127.0.0.1', occupied.getsockname()[1])
            self.assertEqual(error.exception.code, 'share_bind_failed')
            self.assertFalse(runtime.status()['active'])
            await runtime.close()

    async def test_default_route_hint_uses_lowest_metric_and_preferred_source(self):
        route_data = [
            {'dev': 'eth1', 'metric': 600},
            {'dev': 'eth0', 'metric': 100, 'prefsrc': '192.168.1.3'},
        ]
        addresses = [{'addr_info': [
            {'family': 'inet', 'scope': 'global', 'local': '192.168.1.2'},
            {'family': 'inet', 'scope': 'global', 'local': '192.168.1.3'},
        ]}]
        with patch('ui.backend.share_network._ip_json', side_effect=[route_data, addresses]) as ip:
            result = await sharing_network()
        self.assertEqual(result['advertise_host'], '192.168.1.3')
        self.assertEqual(result['interface'], 'eth0')
        self.assertEqual(ip.call_args_list[1].args, ('addr', 'show', 'dev', 'eth0'))

    async def test_missing_route_tool_and_no_route_offer_manual_fallback(self):
        for side_effect, return_value in ((FileNotFoundError(), None), (None, []),
                                          (ValueError('invalid JSON'), None)):
            with patch('ui.backend.share_network._ip_json', side_effect=side_effect,
                       return_value=return_value):
                result = await sharing_network()
            self.assertIsNone(result['advertise_host'])
            self.assertIn('手動', result['error'])
        runtime = ShareRuntime(self.store)
        with patch('ui.backend.share_runtime.sharing_network', return_value=result):
            with self.assertRaises(ShareError) as error:
                await runtime.open('course/first', '0.0.0.0', 8766)
        self.assertEqual(error.exception.code, 'invalid_advertise_host')
        self.assertFalse(runtime.status()['active'])

    def test_route_query_uses_fixed_argv_without_shell(self):
        import subprocess
        with patch('ui.backend.share_network.subprocess.run',
                   return_value=subprocess.CompletedProcess([], 0, '[]')) as run:
            self.assertEqual(_ip_json('route', 'show', 'default'), [])
        self.assertEqual(run.call_args.args[0], ['ip', '-j', '-4', 'route', 'show', 'default'])
        self.assertNotIn('shell', run.call_args.kwargs)
        self.assertEqual(run.call_args.kwargs['timeout'], 2)

    async def test_network_hint_is_local_control_only(self):
        app = create_app(settings=BackendSettings(self.root, output_root=self.root))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url='http://127.0.0.1:8765') as client:
            with patch('ui.backend.app.sharing_network', return_value={
                'api_version': 1, 'interface': 'eth0', 'advertise_host': '192.168.1.2',
            }):
                response = await client.get('/api/v1/sharing/network')
            self.assertEqual(response.json()['interface'], 'eth0')
            self.assertEqual(response.headers['cache-control'], 'no-store')
            response = await client.get('/api/v1/sharing/network', headers={'Host': 'evil.example'})
            self.assertEqual(response.status_code, 403)
        self.assertEqual((await self.client().get('/api/v1/sharing/network')).status_code, 404)

    async def test_wildcard_accepts_two_local_addresses_and_rejects_forged_host(self):
        probe = socket.socket()
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
        probe.close()
        runtime = ShareRuntime(self.store)
        try:
            with patch('ui.backend.share_runtime.sharing_network', return_value={
                'advertise_host': '192.168.1.2', 'interface': 'eth0',
            }):
                status = await runtime.open('course/first', '0.0.0.0', port)
            self.assertEqual(runtime.sock.getsockname()[0], '0.0.0.0')
            self.assertTrue(status['url'].startswith(f'http://192.168.1.2:{port}/#'))
            self.assertEqual(status['bind_host'], '0.0.0.0')
            invitation = status['url'].split('#')[1]
            for host in ('127.0.0.1', '127.0.0.2'):
                if host == '127.0.0.2':
                    # 127/8 aliases are not configured by default on macOS.
                    # Probe only after .1 has passed every security assertion.
                    try:
                        _reader, writer = await asyncio.wait_for(
                            asyncio.open_connection(host, port), timeout=1,
                        )
                    except (OSError, TimeoutError) as exc:
                        self.skipTest(f'127.0.0.2 loopback alias is not reachable: {type(exc).__name__}; '
                                      '127.0.0.1 Host/Origin rejection assertions passed')
                    writer.close()
                    await writer.wait_closed()
                async with httpx.AsyncClient(base_url=f'http://{host}:{port}', trust_env=False) as client:
                    response = await client.post('/share/v1/join', json={
                        'invitation': invitation, 'nickname': host,
                    }, headers={'Origin': f'http://{host}:{port}'})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual((await client.get('/share/v1/snapshot')).status_code, 200)
                    self.assertEqual((await client.get('/api/v1/sharing')).status_code, 404)
                    self.assertEqual((await client.get('/', headers={'Host': 'evil.example'})).status_code, 403)
                    self.assertEqual((await client.get('/', headers={'Origin': 'http://evil.example'})).status_code, 403)
            self.assertEqual(len(runtime.status()['participants']), 2)
        finally:
            await runtime.close()

    async def test_wildcard_skips_unavailable_loopback_alias(self):
        for error in (OSError('loopback alias unavailable'), TimeoutError()):
            with self.subTest(error=type(error).__name__), \
                    patch('asyncio.open_connection', side_effect=error) as connect:
                with self.assertRaisesRegex(unittest.SkipTest, '127.0.0.2 loopback alias is not reachable'):
                    await self.test_wildcard_accepts_two_local_addresses_and_rejects_forged_host()
                connect.assert_awaited_once()
                self.assertEqual(connect.call_args.args[0], '127.0.0.2')

    def test_private_ipv4_only(self):
        for host in ('0.0.0.0', '10.1.2.3', '172.16.1.2', '172.31.255.254', '192.168.1.2'):
            validate_address(host, 8766)
        for host in ('127.0.0.1', '::1', '169.254.1.2', '172.32.0.1', '8.8.8.8', 'example.com'):
            with self.assertRaises(ShareError):
                validate_address(host, 8766)
        for port in (0, 1023, 65536):
            with self.assertRaises(ShareError):
                validate_address('192.168.1.2', port)


if __name__ == '__main__':
    unittest.main()
