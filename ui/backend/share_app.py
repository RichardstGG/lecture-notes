"""Independent LAN HTTP application; deliberately imports no control application."""
import asyncio
import hashlib
import json
import mimetypes
import os
import stat
import time
from pathlib import Path

import anyio
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from .sharing import ShareError

COOKIE = 'lecture_share_guest'
STATIC = Path(__file__).with_name('share_static')
LIVE_TAIL_BYTES = 3 * 32000 // 8  # About three seconds of the existing 32 kbps recording.


def _ogg_page(stream):
    """Read one complete page using its lacing table, retaining a partial tail."""
    offset = stream.tell()
    header = stream.read(27)
    if len(header) == 27 and header[:5] != b'OggS\0':
        raise ValueError('invalid Ogg page')
    if len(header) == 27:
        segments = stream.read(header[26])
        if len(segments) == header[26]:
            body = stream.read(sum(segments))
            if len(body) == sum(segments):
                return header + segments + body
    stream.seek(offset)
    return None


def _open_live_audio(path):
    # Do not follow a replacement symlink or block on a replacement FIFO.
    flags = (os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_NOFOLLOW', 0)
             | getattr(os, 'O_BINARY', 0))
    fd = os.open(path, flags)
    stream = os.fdopen(fd, 'rb')
    try:
        info = os.fstat(stream.fileno())
        current = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or not stat.S_ISREG(current.st_mode)
                or (info.st_dev, info.st_ino) != (current.st_dev, current.st_ino)):
            raise ValueError('recording changed')
        headers = []
        for signature in (b'OpusHead', b'OpusTags'):
            page = _ogg_page(stream)
            if page is None or not page[27 + page[26]:].startswith(signature):
                raise ValueError('Opus headers unavailable')
            headers.append(page)
        stream.seek(max(stream.tell(), info.st_size - LIVE_TAIL_BYTES))
        return stream, headers, info
    except BaseException:
        stream.close()
        raise


def _live_page(stream, serial, resync):
    if resync:
        offset = stream.tell()
        data = stream.read(65536)  # Bounded search; never read the whole recording.
        candidate = data.find(b'OggS')
        while candidate >= 0:
            header = data[candidate:candidate + 27]
            if len(header) < 27 or (header[:5] == b'OggS\0' and header[14:18] == serial):
                stream.seek(offset + candidate)
                break
            candidate = data.find(b'OggS', candidate + 1)
        else:
            stream.seek(offset + max(0, len(data) - 3))
            return None
    page = _ogg_page(stream)
    if page is not None and page[14:18] != serial:
        raise ValueError('recording changed')
    return page


class LiveAudioResponse(StreamingResponse):
    """Release both the file and visitor slot even on ASGI cancellation."""

    def __init__(self, content, stream, room, credential):
        super().__init__(content, media_type='audio/ogg')
        self.stream, self.room, self.credential = stream, room, credential

    async def __call__(self, scope, receive, send):
        try:
            # Monitor disconnects even with ASGI 2.4, whose default response only
            # notices a broken connection on the next send (possibly 30s later).
            async with anyio.create_task_group() as tasks:
                async def send_stream():
                    try:
                        await self.stream_response(send)
                    finally:
                        tasks.cancel_scope.cancel()

                tasks.start_soon(send_stream)
                await self.listen_for_disconnect(receive)
                tasks.cancel_scope.cancel()
        finally:
            self.stream.close()
            self.room.live_streams.discard(self.credential)


class AudioFileResponse(FileResponse):
    """Keep a growing recording's full response within its advertised length.

    FileResponse already bounds Range reads, but its ordinary response reads
    until EOF, which can move after Content-Length has been captured.
    """

    async def _handle_simple(self, send, send_header_only, send_pathsend=False):
        # send_pathsend is ignored on purpose: pathsend also reads until EOF.
        await send({'type': 'http.response.start', 'status': self.status_code, 'headers': self.raw_headers})
        if send_header_only:
            await send({'type': 'http.response.body', 'body': b'', 'more_body': False})
            return
        remaining = self.stat_result.st_size
        async with await anyio.open_file(self.path, mode='rb') as stream:
            while remaining:
                chunk = await stream.read(min(self.chunk_size, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                await send({'type': 'http.response.body', 'body': chunk, 'more_body': True})
        await send({'type': 'http.response.body', 'body': b'', 'more_body': False})


class JoinRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    invitation: str = Field(min_length=1, max_length=128)
    nickname: str = Field(min_length=1, max_length=40)


def create_share_app(room, authority, *, all_interfaces=False,
                     live_poll_seconds=0.5, live_idle_seconds=30, live_clock=time.monotonic):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(ShareError)
    async def share_error(_request, exc):
        return JSONResponse({'error': {'code': exc.code, 'message': exc.message}},
                            status_code=exc.status_code)

    @app.middleware('http')
    async def boundary(request, call_next):
        origin = request.headers.get('origin')
        host = request.headers.get('host')
        authorities = {authority}
        if all_interfaces and request.scope.get('server'):
            # Uvicorn supplies the accepted socket's local address, not a client header.
            local_host, local_port = request.scope['server']
            authorities.add(f'{local_host}:{local_port}')
        if host not in authorities or (origin and origin != f'http://{host}'):
            return JSONResponse({'error': {'code': 'invalid_origin', 'message': '不允許此來源。'}}, status_code=403)
        if not room.active:
            return JSONResponse({'error': {'code': 'share_closed', 'message': '分享已關閉。'}}, status_code=410)
        if request.method == 'POST' and request.headers.get('content-type', '').split(';')[0] != 'application/json':
            return Response(status_code=415)
        response = await call_next(request)
        response.headers.update({
            'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
            'X-Content-Type-Options': 'nosniff',
            'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; media-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        })
        return response

    @app.get('/')
    async def index():
        return FileResponse(STATIC / 'index.html')

    @app.get('/reader.js')
    async def script():
        return FileResponse(STATIC / 'reader.js', media_type='text/javascript')

    @app.get('/reader.css')
    async def style():
        return FileResponse(STATIC / 'reader.css', media_type='text/css')

    @app.post('/share/v1/join')
    async def join(payload: JoinRequest, request: Request):
        token = room.join(payload.invitation, payload.nickname, request.cookies.get(COOKIE))
        response = JSONResponse({'joined': True})
        response.set_cookie(COOKIE, token, httponly=True, samesite='strict', path='/')
        return response

    @app.get('/share/v1/snapshot')
    async def snapshot(request: Request):
        room.authorize(request.cookies.get(COOKIE))
        data = room.snapshot()
        marker = json.dumps([data['version'], data['work_type'], data['course'], data['phase'],
                             data['audio'], data['live_audio']], ensure_ascii=False)
        etag = '"' + hashlib.sha256(marker.encode()).hexdigest() + '"'
        if request.headers.get('if-none-match') == etag:
            return Response(status_code=304, headers={'ETag': etag})
        return JSONResponse(data, headers={'ETag': etag})

    @app.post('/share/v1/leave')
    async def leave(request: Request):
        room.leave(request.cookies.get(COOKIE))
        response = JSONResponse({'left': True})
        response.delete_cookie(COOKIE, path='/')
        return response

    @app.get('/share/v1/audio')
    async def audio(request: Request):
        room.authorize(request.cookies.get(COOKIE))
        path = room.audio_path()
        if path is None:
            return Response(status_code=404)
        try:
            stat = path.stat()
        except OSError:
            return Response(status_code=404)
        # No filename: FileResponse supports Range without Content-Disposition.
        return AudioFileResponse(path, stat_result=stat,
                                 media_type=mimetypes.guess_type(path.name)[0] or 'application/octet-stream')

    @app.get('/share/v1/audio/live')
    async def live_audio(request: Request):
        credential = request.cookies.get(COOKIE)
        visitor = room.authorize(credential)
        if not room.share_audio:
            return Response(status_code=404)
        sessions, session_id = room.sessions, room.session_id
        path = await anyio.to_thread.run_sync(sessions.live_audio_for, session_id)
        if path is None:
            return Response(status_code=404)
        if credential in room.live_streams:
            raise ShareError('live_audio_busy', '此訪客已在收聽現場，請先停止原連線。', 409)
        room.live_streams.add(credential)
        stream = None
        try:
            stream, headers, original = await anyio.to_thread.run_sync(_open_live_audio, path)
        except (OSError, ValueError):
            room.live_streams.discard(credential)
            return Response(status_code=404)
        except BaseException:
            if stream is not None:
                stream.close()
            room.live_streams.discard(credential)
            raise

        def current_file():
            if sessions.live_audio_for(session_id) != path:
                return None
            info = path.lstat()
            return info if (info.st_dev, info.st_ino) == (original.st_dev, original.st_ino) else None

        async def chunks():
            last_size, last_data = original.st_size, live_clock()
            pending_headers = headers
            resync = True
            try:
                while (room.active and room.share_audio and room.visitors.get(credential) is visitor
                       and room.online(visitor)):
                    info = await anyio.to_thread.run_sync(current_file)
                    if info is None or info.st_size < last_size:
                        return
                    if info.st_size != last_size:
                        last_size, last_data = info.st_size, live_clock()
                    if live_clock() - last_data >= live_idle_seconds:
                        return
                    if pending_headers:
                        for page in pending_headers:
                            yield page
                        pending_headers = None
                    page = await anyio.to_thread.run_sync(_live_page, stream, headers[0][14:18], resync)
                    if page is not None:
                        resync = False
                        yield page
                    else:
                        await asyncio.sleep(live_poll_seconds)
            except (OSError, ValueError, ShareError):
                return  # A recording/publication race ends the stream without exposing paths.

        # Range is deliberately ignored: this is a new, unbounded live resource.
        return LiveAudioResponse(chunks(), stream, room, credential)

    @app.get('/share/v1/download/{target}')
    async def download(target: str, request: Request):
        room.authorize(request.cookies.get(COOKIE))
        data = room.snapshot()
        allowed = {'transcript', 'speaker-transcript'} if data['work_type'] == 'meeting' else {'transcript', 'notes'}
        if target not in allowed:
            return Response(status_code=404)
        key = 'speaker_transcript' if target == 'speaker-transcript' else target
        label = {'transcript': '原逐字稿', 'notes': '筆記', 'speaker-transcript': '帶發言者逐字稿'}[target]
        content = (f'# {label} — 目前版本\n\n'
                   f'擷取時間：{data["captured_at"]}\n\n'
                   f'版本：{data["version"]}（內容仍可能更新）\n\n---\n\n'
                   + data[key]['content'])
        return Response(content, media_type='text/markdown; charset=utf-8', headers={
            'Content-Disposition': f'attachment; filename="{target}-current-version-{data["version"]}.md"',
        })

    return app
