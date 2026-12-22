"""Filesystem contract tests for UI session history and content."""
import json
import hashlib
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tests import _pathfix  # noqa: F401
from core.util import atomic_write
from ui.backend.session_store import (SessionStore, SessionStoreError,
                                      _configured_output_root, _iso)


class OutputRootTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "config").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_local_output_root_overrides_default(self):
        (self.root / "config" / "default.toml").write_text(
            '[paths]\noutput_root = "default-output"\n', encoding="utf-8")
        (self.root / "config" / "local.toml").write_text(
            '[paths]\noutput_root = "local-output"\n', encoding="utf-8")
        self.assertEqual(
            _configured_output_root(self.root), (self.root / "local-output").resolve(),
        )

    def test_explicit_output_root_has_highest_priority(self):
        (self.root / "config" / "default.toml").write_text(
            '[paths]\noutput_root = "ignored"\n', encoding="utf-8")
        settings = SimpleNamespace(
            repo_root=self.root, output_root=Path("chosen"), max_content_bytes=123,
        )
        store = SessionStore.from_settings(settings)
        self.assertEqual(store.output_root, (self.root / "chosen").resolve())
        self.assertEqual(store.max_content_bytes, 123)

    def test_existing_positional_settings_arguments_remain_compatible(self):
        from ui.backend.settings import BackendSettings

        settings = BackendSettings(self.root, 12.5, 0.5)
        self.assertEqual(settings.cli_timeout, 12.5)
        self.assertEqual(settings.status_poll_interval, 0.5)
        self.assertIsNone(settings.output_root)


class SessionStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.output = Path(self.tmp.name).resolve() / "outputs"
        self.output.mkdir()
        self.store = SessionStore(self.output, max_content_bytes=1024)

    def tearDown(self):
        self.tmp.cleanup()

    def make_session(self, name="測試課_20260918", updated="2026-09-18T12:00:00+08:00"):
        session = self.output / name
        session.mkdir(parents=True)
        (session / "status.json").write_text(json.dumps({
            "schema_version": 1, "course": "測試課", "phase": "done",
            "mode": "live", "elapsed": 123.4, "sections_total": 3,
            "sections_summarized": 2, "started_at": "2026-09-18T10:00:00+08:00",
            "updated_at": updated,
        }), encoding="utf-8")
        (session / "transcript.md").write_text("# Transcript\n", encoding="utf-8", newline="\n")
        (session / "notes.md").write_text("# Notes\n", encoding="utf-8", newline="\n")
        (session / "recording_100000.ogg").write_bytes(b"audio")
        return session

    def test_list_returns_newest_first_and_ignores_unrelated_directories(self):
        older = self.make_session("older", "2026-09-17T12:00:00+08:00")
        newer = self.make_session("newer", "2026-09-18T12:00:00+08:00")
        (self.output / ".obsidian").mkdir()
        (self.output / ".obsidian" / "app.json").write_text("{}", encoding="utf-8")

        sessions = self.store.list()

        self.assertEqual([item["id"] for item in sessions], [newer.name, older.name])
        self.assertEqual(sessions[0]["course"], "測試課")
        self.assertEqual(sessions[0]["phase"], "done")
        self.assertTrue(sessions[0]["has_transcript"])
        self.assertTrue(sessions[0]["has_notes"])
        self.assertTrue(sessions[0]["has_recording"])

    def make_meeting(self, kind='recording'):
        session = self.make_session('meetings/one')
        status = json.loads((session / 'status.json').read_text(encoding="utf-8"))
        status.update(work_type='meeting', schema_version=2, mode='live' if kind == 'recording' else 'file')
        (session / 'status.json').write_text(json.dumps(status), encoding="utf-8")
        (session / 'recording_100000.ogg').unlink()
        source = session / 'source_audio.ogg'
        source.write_bytes(b'saved meeting audio')
        metadata = dict(schema_version=1, kind=kind, original_name='original.ogg', path=source.name,
                        size_bytes=source.stat().st_size, sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                        duration_seconds=123.4, requested_speakers=3, created_at=status['started_at'])
        (session / 'source.json').write_text(json.dumps(metadata), encoding="utf-8")
        return session, metadata

    def test_meeting_source_availability_does_not_claim_content_integrity(self):
        for kind in ('recording', 'import'):
            with self.subTest(kind=kind):
                if (self.output / 'meetings' / 'one').exists():
                    import shutil
                    shutil.rmtree(self.output / 'meetings' / 'one')
                session, metadata = self.make_meeting(kind)
                self.assertTrue(self.store.get('meetings/one')['session']['has_recording'])
                # Display availability intentionally accepts same-size mutations.
                # verify_meeting_source and inference enforce content integrity.
                (session / 'source_audio.ogg').write_bytes(b'x' * metadata['size_bytes'])
                self.assertTrue(self.store.get('meetings/one')['session']['has_recording'])
                (session / 'source_audio.ogg').write_bytes(b'wrong size')
                self.assertFalse(self.store.get('meetings/one')['session']['has_recording'])

    def test_meeting_get_and_list_never_open_or_hash_source_audio(self):
        session, _ = self.make_meeting()
        source = session / 'source_audio.ogg'
        real_open = Path.open
        def open_file(path, *args, **kwargs):
            if path == source:
                self.fail('UI must not open source audio')
            return real_open(path, *args, **kwargs)
        with patch('hashlib.file_digest') as digest, patch('hashlib.sha256') as sha, patch.object(Path, 'open', open_file):
            self.assertTrue(self.store.get('meetings/one')['session']['has_recording'])
            self.assertTrue(self.store.list()[0]['has_recording'])
        digest.assert_not_called()
        sha.assert_not_called()

    def test_meeting_recording_rejects_symlinks_missing_and_invalid_source(self):
        session, metadata = self.make_meeting()
        source = session / 'source_audio.ogg'
        original = source.read_bytes()
        external = self.output / 'external.ogg'
        external.write_bytes(original)
        source.unlink()
        source.symlink_to(external)
        self.assertFalse(self.store.get('meetings/one')['session']['has_recording'])
        source.unlink()
        self.assertFalse(self.store.get('meetings/one')['session']['has_recording'])
        source.write_bytes(original)
        for change in ({'path': '../external.ogg'}, {'sha256': 'invalid hash format'}, {'size_bytes': True},
                       {'schema_version': True}, {'requested_speakers': True}):
            with self.subTest(change=change):
                (session / 'source.json').write_text(json.dumps({**metadata, **change}), encoding="utf-8")
                self.assertFalse(self.store.get('meetings/one')['session']['has_recording'])
        (session / 'source.json').unlink()
        (session / 'source.json').symlink_to(external)
        self.assertFalse(self.store.get('meetings/one')['session']['has_recording'])

    def test_history_keeps_original_abort_without_confusing_valid_source_with_done(self):
        session, _ = self.make_meeting('import')
        status = json.loads((session / 'status.json').read_text(encoding="utf-8"))
        status.update(mode='diarize', phase='failed', last_error='model_missing')
        (session / 'status.json').write_text(json.dumps(status), encoding="utf-8")
        (session / 'events.jsonl').write_text('\n'.join(json.dumps(dict(schema_version=1, type='phase', phase=phase))
                                                for phase in ('starting', 'loading', 'transcribing', 'finishing', 'aborted', 'starting', 'failed')), encoding="utf-8")
        summary = self.store.get('meetings/one')['session']
        self.assertEqual((summary['phase'], summary['mode']), ('aborted', 'file'))
        self.assertTrue(summary['has_transcript'])
        self.assertTrue(summary['has_recording'])
        self.assertEqual(summary['diarization_status']['phase'], 'failed')
        self.assertEqual(summary['diarization_status']['last_error'], 'model_missing')
        (session / 'events.jsonl').unlink()
        self.assertIsNone(self.store.get('meetings/one')['session']['phase'])

    def test_get_returns_transcript_and_notes(self):
        session = self.make_session()
        detail = self.store.get(session.name)
        self.assertEqual(detail["api_version"], 1)
        self.assertEqual(detail["transcript"]["content"], "# Transcript\n")
        self.assertEqual(detail["notes"]["content"], "# Notes\n")
        self.assertEqual(detail["session"]["elapsed"], 123.4)

    def test_audio_for_requires_one_regular_lecture_recording(self):
        session = self.make_session('lecture')
        recording = session / 'recording_100000.ogg'
        self.assertEqual(self.store.audio_for('lecture'), recording)
        other = session / 'recording_200000.ogg'
        other.write_bytes(b'other audio')
        self.assertIsNone(self.store.audio_for('lecture'))
        other.unlink()
        recording.unlink()
        self.assertIsNone(self.store.audio_for('lecture'))
        recording.mkdir()
        self.assertIsNone(self.store.audio_for('lecture'))
        recording.rmdir()
        external = self.output / 'external.ogg'
        external.write_bytes(b'private audio')
        recording.symlink_to(external)
        self.assertIsNone(self.store.audio_for('lecture'))
        recording.unlink()
        local = session / 'local.ogg'
        local.write_bytes(b'local audio')
        recording.symlink_to(local)
        self.assertIsNone(self.store.audio_for('lecture'))
        for session_id in ('../lecture', 'missing'):
            self.assertIsNone(self.store.audio_for(session_id))

    def test_audio_for_meeting_reuses_source_validation(self):
        session, metadata = self.make_meeting()
        source = session / metadata['path']
        self.assertEqual(self.store.audio_for('meetings/one'), source)
        # A recording_*.ogg must never bypass invalid meeting source metadata.
        (session / 'recording_100000.ogg').write_bytes(b'not meeting source')
        self.assertEqual(self.store.audio_for('meetings/one'), source)
        with patch.object(self.store, '_meeting_source', return_value=None) as validate:
            self.assertIsNone(self.store.audio_for('meetings/one'))
            validate.assert_called()
        (session / 'source.json').write_text(json.dumps({**metadata, 'path': '../external.ogg'}))
        self.assertIsNone(self.store.audio_for('meetings/one'))
        (session / 'source.json').write_text(json.dumps(metadata))
        source.unlink()
        self.assertIsNone(self.store.audio_for('meetings/one'))
        external = self.output / 'external.ogg'
        external.write_bytes(b'x' * metadata['size_bytes'])
        source.symlink_to(external)
        self.assertIsNone(self.store.audio_for('meetings/one'))

    def test_audio_for_live_meeting_requires_one_regular_recording_without_metadata(self):
        session, metadata = self.make_meeting()
        source = session / metadata['path']
        (session / 'source.json').unlink()
        self.assertIsNone(self.store.audio_for('meetings/one'))
        recording = session / 'recording_100000.ogg'
        recording.write_bytes(b'live audio')
        self.assertEqual(self.store.audio_for('meetings/one'), recording)
        other = session / 'recording_200000.ogg'
        other.write_bytes(b'ambiguous audio')
        self.assertIsNone(self.store.audio_for('meetings/one'))
        other.unlink()
        recording.unlink()
        recording.mkdir()
        self.assertIsNone(self.store.audio_for('meetings/one'))
        recording.rmdir()
        external = self.output / 'external.ogg'
        external.write_bytes(b'private audio')
        for target in (external, source):
            with self.subTest(target=target.name):
                recording.symlink_to(target)
                self.assertIsNone(self.store.audio_for('meetings/one'))
                recording.unlink()
        recording.write_bytes(b'live audio')
        # Even a dangling metadata symlink blocks the live-recording fallback.
        (session / 'source.json').symlink_to(self.output / 'missing.json')
        self.assertIsNone(self.store.audio_for('meetings/one'))
        (session / 'source.json').unlink()
        (session / 'source.json').write_text('{}')
        self.assertIsNone(self.store.audio_for('meetings/one'))

    def test_audio_for_rejects_symlinked_session_and_filesystem_errors(self):
        session = self.make_session('lecture')
        (self.output / 'linked').symlink_to(session, target_is_directory=True)
        self.assertIsNone(self.store.audio_for('linked'))
        with patch.object(self.store, '_summary', side_effect=OSError('private path')):
            self.assertIsNone(self.store.audio_for('lecture'))

    def test_live_audio_requires_recording_phase_and_shared_recording_validation(self):
        for work_type in ('lecture', 'meeting'):
            session = self.make_session(work_type)
            recording = session / 'recording_100000.ogg'
            status = session / 'status.json'
            for phase in ('done', 'finishing', 'recording'):
                status.write_text(json.dumps({'work_type': work_type, 'phase': phase}))
                self.assertEqual(self.store.live_audio_for(work_type), recording if phase == 'recording' else None)
            with patch.object(self.store, '_recording_audio', return_value=None) as resolve:
                self.assertIsNone(self.store.audio_for(work_type))
                self.assertIsNone(self.store.live_audio_for(work_type))
                self.assertEqual(resolve.call_count, 2)
            other = session / 'recording_other.ogg'
            other.write_bytes(b'ambiguous')
            self.assertIsNone(self.store.live_audio_for(work_type))
            other.unlink()
            recording.unlink()
            self.assertIsNone(self.store.live_audio_for(work_type))
            recording.mkdir()
            self.assertIsNone(self.store.live_audio_for(work_type))
            recording.rmdir()
            recording.symlink_to(session / 'transcript.md')
            self.assertIsNone(self.store.live_audio_for(work_type))
            (self.output / f'linked-{work_type}').symlink_to(session, target_is_directory=True)
            self.assertIsNone(self.store.live_audio_for(f'linked-{work_type}'))
        for session_id in ('../outside', 'missing'):
            self.assertIsNone(self.store.live_audio_for(session_id))
        with patch.object(self.store, '_summary', side_effect=OSError('private path')):
            self.assertIsNone(self.store.live_audio_for('lecture'))

    def test_get_survives_atomic_write_churn(self):
        session = self.make_session()
        finished = threading.Event()
        failures = []

        def write_status():
            try:
                for index in range(300):
                    atomic_write(session / "status.json", json.dumps({
                        "phase": "recording", "elapsed": index,
                    }))
            except OSError as exc:
                failures.append(exc)
            finally:
                finished.set()

        writer = threading.Thread(target=write_status)
        writer.start()
        try:
            while not finished.is_set():
                self.assertEqual(self.store.get(session.name)["session"]["id"], session.name)
        finally:
            writer.join()
        self.assertEqual(failures, [])

    def test_content_preserves_crlf_bytes(self):
        session = self.make_session()
        (session / "transcript.md").write_bytes(b"first\r\nsecond\r\n")
        transcript = self.store.get(session.name)["transcript"]
        self.assertEqual(transcript["content"], "first\r\nsecond\r\n")
        self.assertEqual(transcript["size_bytes"], 15)

    def test_summary_skips_file_removed_between_listing_and_stat(self):
        session = self.make_session()
        disappearing = session / "stop"
        disappearing.write_text("stop", encoding="utf-8")
        real_stat = Path.stat
        real_is_file = Path.is_file
        calls = 0

        def is_file(path):
            nonlocal calls
            if path == disappearing:
                calls += 1
                return True
            return real_is_file(path)

        def stat(path, *args, **kwargs):
            nonlocal calls
            if path == disappearing:
                calls += 1
                if calls == 2:
                    raise FileNotFoundError(disappearing)
            return real_stat(path, *args, **kwargs)

        # Python 3.14 is_file no longer necessarily calls Path.stat.
        with patch.object(Path, "stat", stat), patch.object(Path, "is_file", is_file):
            summary = self.store._summary(session)
        self.assertEqual(summary["id"], session.name)
        self.assertGreaterEqual(calls, 2)

    def test_get_wraps_unexpected_filesystem_error(self):
        session = self.make_session()
        with patch.object(self.store, "_summary", side_effect=OSError("transient")):
            with self.assertRaises(SessionStoreError) as ctx:
                self.store.get(session.name)
        self.assertEqual(ctx.exception.code, "session_unavailable")

    def test_hidden_temporary_file_does_not_change_legacy_timestamps(self):
        session = self.output / "legacy"
        session.mkdir()
        marker = session / "config.used.toml"
        marker.write_text('[course]\nname = "legacy"\n', encoding="utf-8")
        temporary = session / ".status.json.tmp"
        temporary.write_text("{}", encoding="utf-8")
        os.utime(marker, (1_700_000_000, 1_700_000_000))
        os.utime(temporary, (1_800_000_000, 1_800_000_000))

        summary = self.store.get(session.name)["session"]
        self.assertEqual(summary["started_at"], _iso(1_700_000_000))
        self.assertEqual(summary["updated_at"], _iso(1_700_000_000))

    def test_nested_sessions_use_unique_relative_path_ids(self):
        first = self.make_session("UNIXops/20260921")
        second = self.make_session("Networks/20260921", "2026-09-19T12:00:00+08:00")

        sessions = self.store.list()

        self.assertEqual(
            [item["id"] for item in sessions],
            ["Networks/20260921", "UNIXops/20260921"],
        )
        detail = self.store.get("UNIXops/20260921")
        self.assertEqual(detail["session"]["id"], "UNIXops/20260921")
        self.assertEqual(self.store.path_for("UNIXops/20260921"), first.resolve())
        self.assertNotEqual(first, second)

    def test_course_falls_back_to_config_used(self):
        session = self.output / "course-fallback"
        session.mkdir()
        (session / "config.used.toml").write_text(
            '[course]\nname = "資料結構"\n', encoding="utf-8")
        self.assertEqual(self.store.list()[0]["course"], "資料結構")

    def test_rejects_path_traversal_and_missing_session(self):
        for session_id, code, status in (
            ("../outside", "invalid_session_id", 400),
            ("course/../outside", "invalid_session_id", 400),
            ("/absolute", "invalid_session_id", 400),
            ("course//date", "invalid_session_id", 400),
            ("..\\outside", "invalid_session_id", 400),
            ("missing", "session_not_found", 404),
        ):
            with self.subTest(session_id=session_id), self.assertRaises(SessionStoreError) as ctx:
                self.store.get(session_id)
            self.assertEqual(ctx.exception.code, code)
            self.assertEqual(ctx.exception.status_code, status)

    def test_rejects_symlink_that_escapes_output_root(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (outside / "transcript.md").write_text("private", encoding="utf-8")
        link = self.output / "linked"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")
        with self.assertRaises(SessionStoreError) as ctx:
            self.store.get("linked")
        self.assertEqual(ctx.exception.code, "session_not_found")
        self.assertEqual(self.store.list(), [])

    def test_does_not_follow_symlinked_content(self):
        session = self.output / "safe-session"
        session.mkdir()
        (session / "status.json").write_text('{"course":"safe"}', encoding="utf-8")
        outside = Path(self.tmp.name) / "outside-transcript.md"
        outside.write_text("private", encoding="utf-8")
        try:
            (session / "transcript.md").symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")

        detail = self.store.get(session.name)
        self.assertFalse(detail["session"]["has_transcript"])
        self.assertEqual(detail["transcript"]["content"], "")

    def test_content_limit_is_enforced(self):
        session = self.make_session()
        (session / "transcript.md").write_bytes(b"x" * 1025)
        with self.assertRaises(SessionStoreError) as ctx:
            self.store.get(session.name)
        self.assertEqual(ctx.exception.code, "content_too_large")
        self.assertEqual(ctx.exception.status_code, 413)

    def test_missing_output_root_is_an_empty_history(self):
        missing = SessionStore(self.output / "missing")
        self.assertEqual(missing.list(), [])


if __name__ == "__main__":
    unittest.main()
