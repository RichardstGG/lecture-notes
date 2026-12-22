"""Meeting configuration namespace, validation, merge and snapshot contracts."""
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import _pathfix  # noqa: F401
from core import config as C


class MeetingConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.meetings = self.root / 'meetings'
        self.courses = self.root / 'courses'
        self.meetings.mkdir()
        self.courses.mkdir()
        self.local = self.root / 'local.toml'
        self.patch = patch.multiple(C, MEETINGS_DIR=self.meetings, COURSES_DIR=self.courses,
                                   LOCAL_FILE=self.local, APP_ROOT=self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def write(self, name='same', text='[meeting]\nname = "會議"\n'):
        path = self.meetings / (name + '.toml')
        path.write_text(text, encoding='utf-8')
        return path

    def test_separate_namespace_and_merge_order(self):
        (self.courses / 'same.toml').write_text('[course]\nname="課堂"\n[whisper]\nlanguage="fr"\n', encoding='utf-8')
        self.local.write_text('[whisper]\nlanguage="en"\n[audio]\nsource="local"\n', encoding='utf-8')
        self.write(text='[meeting]\nname="會議"\n[whisper]\nlanguage="ja"\n[audio]\nsource="meeting"\n')
        cfg = C.load_meeting('same', sets=['whisper.language=zh', 'audio.source=overridden'], source='flag')
        self.assertEqual(cfg.get('whisper.language'), 'zh')
        self.assertEqual(cfg.get('audio.source'), 'flag')
        self.assertEqual(cfg.meeting_name, '會議')
        self.assertEqual(cfg.work_type, 'meeting')
        self.assertEqual(cfg.course_file, self.meetings / 'same.toml')
        self.assertFalse(cfg.get('summary.enabled'))
        lecture, _ = C.load('same')
        self.assertEqual(lecture.course_name, '課堂')
        self.assertEqual(lecture.get('whisper.language'), 'fr')
        self.assertTrue(lecture.get('summary.enabled'))
        self.assertEqual(lecture.work_type, 'lecture')

    def test_no_course_fallback_no_implicit_creation(self):
        (self.courses / 'only-course.toml').write_text('[course]\nname="course"\n', encoding='utf-8')
        with self.assertRaises(C.ConfigError):
            C.load_meeting('only-course')
        self.assertEqual(list(self.meetings.iterdir()), [])

    def test_default_prompt_contract_and_local_lecture_prompt_is_isolated(self):
        default = C.load_toml(C.DEFAULT_FILE)['whisper']
        self.assertEqual(default['prompt'], '以下是繁體中文的大學課堂內容，老師會中英夾雜地講解。')
        self.assertEqual(default['meeting_prompt'], '以下是繁體中文的工作會議內容，多人討論，中英夾雜。')
        self.local.write_text('[whisper]\nprompt="本機課堂提示"\nterms=["API"]\n', encoding='utf-8')
        self.write()
        for cfg in (C.load_meeting(), C.load_meeting('same')):
            self.assertEqual(cfg.get('whisper.prompt'), default['meeting_prompt'])
            self.assertEqual(cfg.whisper_prompt(), default['meeting_prompt'] + '本課術語：API。')
            self.assertEqual(cfg.warnings, [])
        lecture, _ = C.load()
        self.assertEqual(lecture.whisper_prompt(), '本機課堂提示本課術語：API。')

    def test_meeting_prompt_merge_and_explicit_prompt_precedence(self):
        self.local.write_text('[whisper]\nprompt="本機課堂提示"\nmeeting_prompt="本機會議提示"\n', encoding='utf-8')
        self.write(text='[whisper]\nmeeting_prompt="本場會議提示"\nterms=["API"]\n')
        self.assertEqual(C.load_meeting().whisper_prompt(), '本機會議提示')
        self.assertEqual(C.load_meeting('same').whisper_prompt(), '本場會議提示本課術語：API。')
        self.assertEqual(C.load_meeting('same', sets=['whisper.meeting_prompt=CLI會議提示']).whisper_prompt(),
                         'CLI會議提示本課術語：API。')
        lecture_prompt = C.load_toml(C.DEFAULT_FILE)['whisper']['prompt']
        # An explicit override remains explicit even when it equals the lecture default.
        for prompt in ('專用提示', lecture_prompt, ''):
            with self.subTest(prompt=prompt):
                self.write(text=C.dump_toml({'whisper': {'prompt': prompt}}))
                self.assertEqual(C.load_meeting('same').whisper_prompt(), prompt)
                cfg = C.load_meeting('same', sets=['whisper.meeting_prompt=CLI會議提示',
                                                 'whisper.prompt=命令列提示'])
                self.assertEqual(cfg.whisper_prompt(), '命令列提示')
                cfg = C.load_meeting('same', sets=['whisper.prompt=' + C._val(prompt)])
                self.assertEqual(cfg.whisper_prompt(), prompt)

    def test_old_snapshot_lecture_default_migrates_without_rewriting_snapshot(self):
        from core.cli import _meeting_diarize_config
        default = C.load_toml(C.DEFAULT_FILE)
        self.local.write_text('[whisper]\nprompt="本機課堂提示"\n', encoding='utf-8')
        data = C.deep_merge(default, {'work': {'type': 'meeting'}, 'meeting': {'name': 'Old'},
                                      'whisper': {'terms': ['API']}})
        del data['whisper']['meeting_prompt']
        used = self.root / 'config.used.toml'
        used.write_text(C.dump_toml(data), encoding='utf-8')
        before = used.read_bytes()
        cfg = _meeting_diarize_config(self.root, [], 3)
        self.assertEqual(cfg.whisper_prompt(), default['whisper']['meeting_prompt'] + '本課術語：API。')
        self.assertEqual(used.read_bytes(), before)
        cfg, _ = C.load(course_file=used)
        self.assertEqual(cfg.whisper_prompt(), default['whisper']['meeting_prompt'] + '本課術語：API。')

    def test_snapshot_keeps_custom_prompt_and_recorded_meeting_prompt(self):
        from core.cli import _meeting_diarize_config
        self.local.write_text('[whisper]\nmeeting_prompt="後來改的全域提示"\n', encoding='utf-8')
        default = C.load_toml(C.DEFAULT_FILE)
        for prompt, expected in (('錄音時指定的提示', '錄音時指定的提示'), ('', ''),
                                 (default['whisper']['prompt'], '錄音時會議提示')):
            with self.subTest(prompt=prompt):
                data = C.deep_merge(default, {'work': {'type': 'meeting'}, 'meeting': {'name': 'Old'},
                                              'whisper': {'prompt': prompt, 'meeting_prompt': '錄音時會議提示'}})
                (self.root / 'config.used.toml').write_text(C.dump_toml(data), encoding='utf-8')
                self.assertEqual(_meeting_diarize_config(self.root, [], 3).whisper_prompt(), expected)

    def test_lecture_prompt_and_terms_precedence_is_unchanged(self):
        default = C.load_toml(C.DEFAULT_FILE)['whisper']['prompt']
        self.assertEqual(C.load()[0].whisper_prompt(), default)
        self.local.write_text('[whisper]\nprompt="本機課堂提示"\nmeeting_prompt="會議提示"\n', encoding='utf-8')
        (self.courses / 'same.toml').write_text('[whisper]\nprompt="課程提示"\nterms=["CPU", "API"]\n', encoding='utf-8')
        self.assertEqual(C.load('same')[0].whisper_prompt(), '課程提示本課術語：CPU、API。')
        cfg, _ = C.load('same', sets=['whisper.prompt=命令列提示'])
        self.assertEqual(cfg.whisper_prompt(), '命令列提示本課術語：CPU、API。')

    def test_meeting_prompt_must_be_a_string_even_with_explicit_prompt(self):
        for value in (True, 3, []):
            with self.subTest(value=value):
                self.write(text=C.dump_toml({'whisper': {'meeting_prompt': value, 'prompt': '明確提示'}}))
                with self.assertRaises(C.ConfigError):
                    C.load_meeting('same')
        self.write()
        with self.assertRaises(C.ConfigError):
            C.load_meeting('same', sets=['whisper.meeting_prompt=3'])

    def test_empty_name_uses_id_and_defaults_query_needs_no_file(self):
        self.write(text='[meeting]\nname=""\n')
        self.assertEqual(C.load_meeting('same').meeting_name, 'same')
        self.assertEqual(C.load_meeting().meeting_name, '未命名會議')

    def test_summary_is_off_even_with_missing_model_or_cli_override(self):
        self.local.write_text('[summary]\nenabled=true\nmodel="missing"\nupstream="missing-api"\n', encoding='utf-8')
        self.write()
        with patch.object(C, 'load_upstreams', side_effect=AssertionError('must not load credentials')):
            cfg = C.load_meeting('same', sets=['summary.enabled=true'])
        self.assertFalse(cfg.get('summary.enabled'))
        self.assertEqual(cfg.get('summary.model'), 'missing')

    def test_snapshots_are_additive_nonmutating_and_unknown_types_stay_unknown(self):
        for raw, expected in [(None, 'lecture'), ('', 'lecture'), ('meeting', 'meeting'), ('future', 'future'), (3, 'unknown')]:
            data = {} if raw is None else {'work': {'type': raw}}
            cfg = C.Config(data)
            self.assertEqual(cfg.work_type, expected)
            self.assertEqual(tomllib.loads(cfg.dump())['work']['type'], expected)
            self.assertEqual(data, {} if raw is None else {'work': {'type': raw}})
        cfg = C.Config({'work': {'type': 'future', 'extension': 'preserved'}})
        self.assertEqual(tomllib.loads(cfg.dump())['work']['extension'], 'preserved')
        self.write()
        cfg = C.load_meeting('same')
        self.assertEqual(tomllib.loads(cfg.dump())['work']['type'], 'meeting')

    def test_speaker_count_zero_is_unset_but_not_an_execution_value(self):
        self.write()
        cfg = C.load_meeting('same')
        self.assertEqual(cfg.diarization_options()['requested_speakers'], 0)
        with self.assertRaises(C.ConfigError):
            cfg.diarization_options(require_speakers=True)
        for value in (1, 30):
            cfg = C.load_meeting('same', sets=[f'diarization.num_speakers={value}'])
            self.assertEqual(cfg.diarization_options(require_speakers=True)['requested_speakers'], value)
        for value in ('-1', '31', 'true', '1.0', '"2"', 'nan'):
            with self.subTest(value=value), self.assertRaises(C.ConfigError):
                C.load_meeting('same', sets=['diarization.num_speakers=' + value])

    def test_threshold_and_shift_reject_nonfinite_bool_and_bounds(self):
        self.write()
        for key, values in [('cluster_threshold', ('0', '-1', '1.1', 'true', 'nan', 'inf', '"0.5"')),
                            ('segmentation_window_shift', ('0', '-0.1', 'true', 'nan', 'inf', '"0.1"'))]:
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(C.ConfigError):
                    C.load_meeting('same', sets=[f'diarization.{key}={value}'])
        self.assertEqual(C.load_meeting('same', sets=['diarization.cluster_threshold=1']).diarization_options()['cluster_threshold'], 1)

    def test_model_paths_resolve_without_model_files(self):
        self.write()
        cfg = C.load_meeting('same')
        opts = cfg.diarization_options()
        self.assertEqual(opts['segmentation_model'].parent, self.root / 'models')
        for value in ('""', 'true', '[]'):
            with self.subTest(value=value), self.assertRaises(C.ConfigError):
                C.load_meeting('same', sets=['diarization.embedding_model=' + value])

    def test_settings_allowlist_and_malformed_shapes(self):
        for text in ('[course]\nname="bad"', '[summary]\nenabled=true', '[paths]\noutput_root="outside"',
                     '[work]\ntype="lecture"', '[meeting]\nunknown=1', 'audio=3', '[meeting]\nname=true',
                     '[whisper]\nterms=3', '[whisper]\nmodel=[]', '[diarization]\nnum_speakers={}'):
            with self.subTest(text=text):
                self.write(text=text)
                with self.assertRaises(C.ConfigError):
                    C.load_meeting('same')
        self.write()
        for expr in ('work.type=lecture', 'course.name=wrong', 'diarization.typo=3', 'meeting.name=3'):
            with self.subTest(expr=expr), self.assertRaises(C.ConfigError):
                C.load_meeting('same', sets=[expr])

    def test_portable_ids_reject_external_paths_and_reserved_names(self):
        for value in ('../course', '/tmp/meeting', 'C:\\meeting', 'a/b', 'a\\b', 'CON', 'com1.txt',
                      '.hidden', '-switch', 'tail.', ' leading', 'trailing ', 'a\x00b', 'a:b', '', '會' * 80):
            with self.subTest(value=value), self.assertRaises(C.ConfigError):
                C.meeting_path(value)
        self.assertEqual(C.meeting_path('設計會議 01').name, '設計會議 01.toml')

    def test_symlink_configuration_is_not_read(self):
        target = self.root / 'private.toml'
        target.write_text('[meeting]\nname="private"', encoding='utf-8')
        link = self.meetings / 'linked.toml'
        try:
            link.symlink_to(target)
        except OSError as exc:
            self.skipTest(f'symlinks unavailable: {exc}')
        with self.assertRaises(C.ConfigError):
            C.load_meeting('linked')
