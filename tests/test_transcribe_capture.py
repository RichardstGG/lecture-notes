"""擷取路徑的迴歸測試：ffmpeg 丟音訊時結束代碼仍是 0，所以要自己量出來。

背景：一份 macOS 實機錄音宣告 87.7 分鐘，但只錄到 70.0 分鐘的音訊
（5,196 個空隙、平均每 1.01 秒固定掉約 0.2 秒），而當時完全沒有任何警告。
見 docs/platform-macos.md「擷取掉音訊」。
"""
import io
import json
import queue
import shutil
import subprocess
import tempfile
from pathlib import Path
import threading
import unittest
from unittest import mock

from . import _pathfix  # noqa: F401
from core import transcribe as T
from core import config as CFG
from core.status import Status, EVENT_SCHEMA_VERSION, STATUS_SCHEMA_VERSION, RUN_SCHEMA_VERSION


def packets(duration=0.02, count=10, start=0.0, gaps=()):
    """產生 (pts, duration)；gaps 是 {封包索引: 這個索引之前要插入多少秒空隙}。"""
    gaps = dict(gaps)
    pts = start
    out = []
    for i in range(count):
        pts += gaps.get(i, 0.0)
        out.append((round(pts, 6), duration))
        pts += duration
    return out


class CaptureGapReportTests(unittest.TestCase):
    def test_clean_stream_reports_no_loss(self):
        r = T.capture_gap_report(packets(count=100))
        self.assertEqual(r["gap_count"], 0)
        self.assertEqual(r["lost_seconds"], 0.0)
        self.assertEqual(r["lost_ratio"], 0.0)
        self.assertAlmostEqual(r["audio_seconds"], 2.0, places=3)
        self.assertAlmostEqual(r["span_seconds"], 2.0, places=3)
        self.assertIsNone(r["mean_gap_spacing_seconds"])

    def test_single_gap_is_measured(self):
        r = T.capture_gap_report(packets(count=10, gaps={5: 0.2}))
        self.assertEqual(r["gap_count"], 1)
        self.assertAlmostEqual(r["lost_seconds"], 0.2, places=3)
        self.assertAlmostEqual(r["max_gap_seconds"], 0.2, places=3)
        self.assertAlmostEqual(r["audio_seconds"], 0.2, places=3)
        self.assertAlmostEqual(r["span_seconds"], 0.4, places=3)
        self.assertAlmostEqual(r["lost_ratio"], 0.5, places=3)

    def test_the_macos_pattern_is_recognisable(self):
        # 每 50 個封包（1.0 秒）掉 0.2 秒，重現實機量到的樣態
        gaps = {i: 0.2 for i in range(50, 500, 50)}
        r = T.capture_gap_report(packets(count=500, gaps=gaps))
        self.assertEqual(r["gap_count"], 9)
        self.assertAlmostEqual(r["lost_seconds"], 1.8, places=3)
        self.assertAlmostEqual(r["audio_seconds"], 10.0, places=3)
        # 規律間隔是「系統性問題」的指紋，不是偶發負載
        self.assertAlmostEqual(r["mean_gap_spacing_seconds"], 1.2, places=2)
        self.assertGreater(r["lost_ratio"], T.CAPTURE_LOSS_ERROR)

    def test_sub_millisecond_jitter_is_not_counted_as_a_gap(self):
        r = T.capture_gap_report(packets(count=10, gaps={5: 0.0005}))
        self.assertEqual(r["gap_count"], 0)

    def test_overlapping_packets_do_not_produce_negative_loss(self):
        pk = [(0.0, 0.02), (0.01, 0.02), (0.05, 0.02)]
        r = T.capture_gap_report(pk)
        self.assertGreaterEqual(r["lost_seconds"], 0.0)
        self.assertEqual(r["gap_count"], 1)

    def test_empty_stream_is_safe(self):
        r = T.capture_gap_report([])
        self.assertEqual(r["span_seconds"], 0.0)
        self.assertEqual(r["lost_ratio"], 0.0)

    def test_accepts_a_generator_without_materialising_it(self):
        # 三小時的錄音有五十幾萬個封包，不可以整份讀進記憶體
        r = T.capture_gap_report(p for p in packets(count=100))
        self.assertAlmostEqual(r["audio_seconds"], 2.0, places=3)

    def test_nonzero_start_time_does_not_inflate_the_span(self):
        # 實機那份錄音的第一個封包 pts 是 0.1067，不是 0
        r = T.capture_gap_report(packets(count=100, start=0.1067))
        self.assertAlmostEqual(r["span_seconds"], 2.0, places=3)
        self.assertEqual(r["gap_count"], 0)


class ProbeCaptureTests(unittest.TestCase):
    def test_missing_file_returns_none(self):
        self.assertIsNone(T.probe_capture("/nonexistent/recording.ogg"))

    def test_unreadable_stream_returns_none(self):
        with mock.patch.object(T, "_ffprobe_packets", return_value=iter([])), \
             mock.patch.object(T.Path, "is_file", return_value=True):
            self.assertIsNone(T.probe_capture("whatever.ogg"))


class _FakeStatus:
    def __init__(self):
        self.errors = []
        self.events = []

    def error(self, msg):
        self.errors.append(msg)

    def event(self, kind, **kv):
        self.events.append((kind, kv))

    def update(self, **kv):
        pass


class _Target(T.Transcriber):
    """只為了呼叫 _check_capture，不跑 __init__。"""

    def __init__(self, status, recording_path=None):
        self.status = status
        if recording_path is not None:
            self.recording_path = recording_path


class CheckCaptureTests(unittest.TestCase):
    def test_no_recording_means_nothing_to_check(self):
        st = _FakeStatus()
        self.assertIsNone(_Target(st)._check_capture())
        self.assertEqual(st.events, [])

    def test_recording_path_defaults_to_none_on_subclasses(self):
        # 繞過 __init__ 的子類別也要能安全取用（測試 harness 就是這樣用的）
        self.assertIsNone(T.Transcriber.recording_path)

    def test_heavy_loss_is_reported_as_an_error(self):
        st = _FakeStatus()
        t = _Target(st, recording_path="rec.ogg")
        report = {"audio_seconds": 4200.0, "span_seconds": 5259.0,
                  "lost_seconds": 1059.0, "lost_ratio": 0.2014,
                  "gap_count": 5196, "max_gap_seconds": 0.288,
                  "mean_gap_spacing_seconds": 1.012}
        lines = []
        with mock.patch.object(T, "probe_capture", return_value=report), \
             mock.patch.object(T, "log", side_effect=lines.append):
            out = t._check_capture()
        self.assertEqual(out, report)
        self.assertEqual(len(st.errors), 1)
        self.assertIn("20.1%", st.errors[0])
        self.assertTrue(any("會後處理唯一的來源" in l for l in lines),
                        "要說清楚這份錄音不能用來做發言者辨識")
        self.assertTrue(any("規律間隔" in l for l in lines),
                        "規律間隔是系統性問題的指紋，要講出來")
        self.assertEqual(st.events[-1][0], "capture_integrity")

    def _run_check(self, report):
        st = _FakeStatus()
        t = _Target(st, recording_path="rec.ogg")
        lines = []
        with mock.patch.object(T, "probe_capture", return_value=report), \
             mock.patch.object(T, "log", side_effect=lines.append):
            t._check_capture()
        return st, lines

    def test_middling_loss_warns_but_is_not_an_error(self):
        st, lines = self._run_check(
            {"audio_seconds": 990.0, "span_seconds": 1000.0, "lost_seconds": 10.0,
             "lost_ratio": 0.01, "gap_count": 30, "max_gap_seconds": 0.5,
             "mean_gap_spacing_seconds": None})
        self.assertEqual(st.errors, [], "1% 還不到錯誤門檻")
        self.assertTrue(any("個空隙" in l for l in lines))

    def test_granule_rounding_noise_stays_silent(self):
        # 開發機上 10 份正常錄音量到 0.000–0.057%，最多 835 個空隙。
        # 這些是 ogg/opus granule 取整的產物，不能每次錄音都嚇使用者一次。
        st, lines = self._run_check(
            {"audio_seconds": 7805.7, "span_seconds": 7810.1, "lost_seconds": 4.4,
             "lost_ratio": 0.00057, "gap_count": 701, "max_gap_seconds": 0.03,
             "mean_gap_spacing_seconds": 11.1})
        self.assertEqual(st.errors, [])
        self.assertEqual(lines, [], "正常錄音要完全安靜")
        self.assertEqual(st.events[-1][0], "capture_integrity",
                         "乾淨也要留下紀錄，才能看出是哪一次開始壞的")

    def test_clean_capture_is_silent_but_still_recorded(self):
        st, lines = self._run_check(
            {"audio_seconds": 1000.0, "span_seconds": 1000.0, "lost_seconds": 0.0,
             "lost_ratio": 0.0, "gap_count": 0, "max_gap_seconds": 0.0,
             "mean_gap_spacing_seconds": None})
        self.assertEqual(st.errors, [])
        self.assertEqual(lines, [])
        self.assertEqual(st.events[-1][0], "capture_integrity")

    def test_native_success_report_reaches_existing_event_detail_and_session_log(self):
        from core.status import Status, EVENT_SCHEMA_VERSION
        from core.util import Logger
        native = {"audio_seconds": 99.0, "pts_span_seconds": 100.0, "callbacks": 100,
                  "gap_count": 1, "lost_seconds": 1.0, "wall_seconds": 101.0, "error": ""}
        ogg = T.capture_gap_report(packets(count=100))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            st = Status(root)
            logger = Logger()
            logger.attach(root / "session.log")
            try:
                with mock.patch.object(T, "probe_capture", return_value=ogg), \
                     mock.patch.object(T, "log", logger):
                    result = _Target(st, "rec.ogg")._check_capture(native)
            finally:
                logger.close()
            self.assertEqual(result, ogg, "run result 的 capture 形狀不增加欄位")
            event = json.loads((root / "events.jsonl").read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(event["type"], "capture_integrity")
            self.assertEqual(event["schema_version"], EVENT_SCHEMA_VERSION)
            self.assertEqual(event["detail"], {"native_capture": native})
            log = (root / "session.log").read_text(encoding="utf-8")
            self.assertIn('"callbacks": 100', log)
            self.assertIn("⚠ macOS 原生擷取", log)

    def test_native_gap_severity_matches_probe_ratio_thresholds(self):
        for loss, gaps, severity in ((0, 0, None), (0.1, 1, "⚠"),
                                     (0.5, 0, "⚠"), (2.0, 1, "✖")):
            with self.subTest(loss=loss):
                native = {"audio_seconds": 100 - loss, "pts_span_seconds": 100.0,
                          "callbacks": 100, "gap_count": gaps, "lost_seconds": loss,
                          "wall_seconds": 101.0, "error": ""}
                st, lines = _FakeStatus(), []
                with mock.patch.object(T, "log", side_effect=lines.append):
                    self.assertIsNone(_Target(st)._check_capture(native))
                warnings = [l for l in lines if l.startswith(("⚠", "✖"))]
                self.assertEqual(len(warnings), int(severity is not None))
                if severity:
                    self.assertTrue(warnings[0].startswith(severity))
                self.assertEqual(len(st.errors), int(severity == "✖"))
                self.assertEqual(st.events, [], "沒有存檔時不偽造 ffprobe 事件")

    def test_thresholds_are_ordered_with_headroom_over_observed_noise(self):
        self.assertLess(T.CAPTURE_LOSS_WARN, T.CAPTURE_LOSS_ERROR)
        self.assertGreater(T.CAPTURE_LOSS_WARN, 0.00057 * 5,
                           "warn 門檻要高於實測的無害雜訊，留足夠餘裕")


class FormatChangeTests(unittest.TestCase):
    CHANGE = {"from": "48000.0/1/32/true", "to": "16000.0/1/16/false",
              "at_seconds": 2.5, "recorded_until_seconds": 2.0, "drained": True, "outcome": "stopped"}

    def test_warning_never_claims_an_unfinalized_file_is_complete(self):
        for drained, returncode in ((False, 0), (True, 1), (True, -2)):
            with self.subTest(drained=drained, returncode=returncode):
                st, lines = _FakeStatus(), []
                change = {**self.CHANGE, "drained": drained}
                with mock.patch.object(T, "log", side_effect=lines.append):
                    _Target(st, "rec.ogg")._report_native_format_change(change, returncode)
                self.assertTrue(any("無法確認" in line for line in lines))
                self.assertFalse(any("已寫完並完成封裝" in line for line in lines))
                self.assertEqual(st.events[0][0], "capture_format_changed")
                self.assertFalse(st.events[0][1]["detail"]["finalized"])

    def test_no_recording_still_warns_and_records_an_event_without_a_status_requirement(self):
        for st in (None, _FakeStatus()):
            with self.subTest(status=st), mock.patch.object(T, "log") as log:
                _Target(st)._report_native_format_change(self.CHANGE, 0)
            self.assertTrue(any("沒有錄音存檔" in c.args[0] for c in log.call_args_list))
            if st:
                self.assertIsNone(st.events[0][1]["detail"]["recording_path"])

    def test_unconfirmed_device_change_does_not_claim_success_or_a_format_stop(self):
        st, lines = _FakeStatus(), []
        with mock.patch.object(T, "log", side_effect=lines.append):
            _Target(st)._report_native_format_change({**self.CHANGE, "outcome": "unconfirmed"}, 0)
        self.assertEqual(st.events[0][1]["detail"]["outcome"], "unconfirmed")
        self.assertTrue(any("無法確認已轉換並繼續" in line for line in lines))
        self.assertFalse(any("錄音已停止" in line for line in lines))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 ffmpeg 與 ffprobe")
    def test_recoverable_stop_finishes_transcription_and_saves_a_decodable_recording(self):
        self._run_format_change("stopped")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 ffmpeg 與 ffprobe")
    def test_converted_capture_continues_and_reports_warning_on_helper_success(self):
        self._run_format_change("converted")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 ffmpeg 與 ffprobe")
    def test_final_unconfirmed_capture_is_incomplete_and_preserves_recording(self):
        self._run_format_change("unconfirmed")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 ffmpeg 與 ffprobe")
    def test_final_unconfirmed_capture_cannot_hide_behind_successful_helper_or_stop(self):
        self._run_format_change("unconfirmed", helper_code=0, stopping=True)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 ffmpeg 與 ffprobe")
    def test_superseded_unconfirmed_change_does_not_fail_continued_capture(self):
        self._run_format_change("converted", superseded=True)

    def _run_format_change(self, outcome, helper_code=None, stopping=False, superseded=False):
        """Mock helper 格式切換＋真 ffmpeg 收尾；不代表 Swift／硬體已驗證。"""
        continued = outcome == "converted"
        duration = 4 if continued else 2
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg, _ = CFG.load(None)
            cfg["system"]["opencc"] = False
            cfg["audio"]["keep_recording"] = True
            st = Status(root)
            t = T.Transcriber(cfg, root, "http://mock", status=st)
            t.stopping = stopping
            change = {**self.CHANGE, "outcome": outcome}
            if continued:
                change["output_format"] = self.CHANGE["from"]
            changes = [change]
            if superseded:
                changes.insert(0, {**self.CHANGE, "from": "earlier", "to": change["from"],
                                   "outcome": "unconfirmed"})
            native = {"audio_seconds": duration, "pts_span_seconds": duration, "callbacks": duration * 100,
                      "gap_count": 0, "lost_seconds": 0, "wall_seconds": 2.5,
                      "error": ("" if continued or helper_code == 0 else
                                "no usable PCM received after final device format change" if outcome == "unconfirmed"
                                else "PCM output format changed during recording")}
            spawned = []
            def start(cmd, *_args):
                proc = subprocess.Popen(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                                         "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={duration}",
                                         *cmd[cmd.index("-i") + 2:]], stdout=subprocess.PIPE)
                helper = mock.Mock()
                helper.poll.return_value = helper.wait.return_value = (
                    helper_code if helper_code is not None else (0 if continued else 1))
                diagnostics = io.BytesIO(("".join("native capture format change: " + json.dumps(c) + "\n"
                                                  for c in changes)
                                         + "native capture: " + json.dumps(native) + "\n").encode())
                wrapper = T.P.MacOSCaptureProcess(proc, helper, diagnostics=diagnostics)
                spawned.append(wrapper)
                return wrapper
            lines = []
            try:
                with mock.patch.object(T.P, "start_live_capture", side_effect=start), \
                     mock.patch.object(T.P, "resolve_source", return_value="mock"), \
                     mock.patch.object(T, "transcribe_request", return_value="1\n00:00:00,000 --> 00:00:02,000\n測試\n\n"), \
                     mock.patch.object(T, "log", side_effect=lines.append):
                    result = t.run()
            finally:
                st.close()
                for wrapper in spawned:
                    if wrapper.proc.poll() is None:
                        wrapper.kill()
                    wrapper.wait()
                    wrapper.stdout.close()
                if not t.writer.md.closed:
                    t.writer.close()
            self.assertEqual(result["ffmpeg_failed"], not continued,
                             "轉換後繼續不得報錯；退路停止仍保留 helper 失敗契約")
            self.assertEqual(result["ffmpeg_returncode"], 0)
            self.assertAlmostEqual(result["duration"], duration, delta=0.03)
            self.assertFalse(result["aborted"])
            self.assertEqual(result["gaps"], [])
            self.assertIn("測試", (root / "transcript.md").read_text(encoding="utf-8"))
            decoded = subprocess.run(["ffmpeg", "-v", "error", "-i", str(t.recording_path),
                                      "-ar", "16000", "-f", "s16le", "pipe:1"],
                                     capture_output=True, check=True, timeout=10)
            self.assertEqual(len(decoded.stdout), T.SR * duration * 2)
            events = [json.loads(line) for line in (root / "events.jsonl").read_text(encoding="utf-8").splitlines()]
            warnings = [e for e in events if e["type"] == "capture_format_changed"]
            self.assertEqual(len(warnings), len(changes))
            self.assertEqual(warnings[-1]["detail"], {**change, "finalized": True,
                                                     "recording_path": str(t.recording_path)})
            self.assertTrue(all(e["schema_version"] == EVENT_SCHEMA_VERSION == 1 for e in events))
            status = json.loads((root / "status.json").read_text(encoding="utf-8"))
            self.assertEqual(status["schema_version"], 2)
            self.assertEqual(STATUS_SCHEMA_VERSION, 2)
            self.assertEqual(RUN_SCHEMA_VERSION, 2)
            self.assertNotIn("capture_format_changed", status)
            self.assertEqual(set(result), {"duration", "speed", "aborted", "gaps", "lost_seconds",
                                           "ffmpeg_returncode", "ffmpeg_failed", "capture"})
            self.assertTrue(any("capture_integrity" == e["type"] for e in events))
            self.assertTrue(any("已寫完並完成封裝" in line and str(t.recording_path) in line for line in lines))
            if continued:
                self.assertTrue(any("已轉換並繼續錄音" in line for line in lines))
                self.assertFalse(any("錄音已停止" in line or "重新執行 lec run" in line for line in lines))
            elif outcome == "unconfirmed":
                self.assertTrue(any("最後一次裝置格式切換後未再收到可用 PCM" in line for line in lines))
                self.assertTrue(any("但macOS 原生擷取已停止" in line and "可能不完整" in line for line in lines))
                self.assertTrue(status["errors"])
            else:
                self.assertTrue(any("重新執行 lec run" in line for line in lines))
                self.assertTrue(any("但macOS 原生擷取已停止" in line for line in lines))
            if continued:
                self.assertFalse(any("✖ macOS 原生擷取失敗" in line for line in lines))
            else:
                self.assertFalse(any("✔ 轉錄完成" in line for line in lines))
            self.assertFalse(any("但ffmpeg 結束代碼 0" in line for line in lines))


class _BlockingStdout:
    """read() 會一直供應資料，直到 stop 被設定。用來證明讀取不被下游卡住。"""

    def __init__(self, block, total_blocks):
        self.block = block
        self.left = total_blocks
        self.reads = 0
        self.closed = False

    def read(self, _n):
        if self.left <= 0:
            return b""
        self.left -= 1
        self.reads += 1
        return self.block

    def close(self):
        self.closed = True


class DrainTests(unittest.TestCase):
    """_drain 只負責把 pipe 讀乾；VAD 與 status 不在讀取路徑上。

    這可隔離 Python 下游停頓，並非 macOS 掉音訊的根因修復：直接用 ffmpeg
    錄 WAV 也會遺失；原生 callback 與 demux 輪詢的對照見平台文件。
    """

    def _drain_all(self, stdout):
        t = T.Transcriber.__new__(T.Transcriber)
        t.proc = mock.Mock(stdout=stdout)
        sink = queue.Queue()
        th = threading.Thread(target=T.Transcriber._drain, args=(t, sink))
        th.start()
        th.join(timeout=5)
        self.assertFalse(th.is_alive(), "_drain 應該在 pipe 結束後自己收尾")
        out = []
        while True:
            item = sink.get_nowait()
            if item is None:
                break
            out.append(item)
        return out

    def test_drain_reads_everything_and_terminates_with_none(self):
        out = self._drain_all(_BlockingStdout(b"x" * T.READ_BLOCK, 5))
        self.assertEqual(len(out), 5)
        self.assertEqual(b"".join(out), b"x" * (5 * T.READ_BLOCK))

    def test_drain_keeps_reading_while_consumer_does_nothing(self):
        # 消費端完全不動，_drain 還是要把全部讀完 —— 這正是以前做不到的事
        stdout = _BlockingStdout(b"y" * T.READ_BLOCK, 40)
        out = self._drain_all(stdout)
        self.assertEqual(stdout.reads, 40)
        self.assertEqual(len(out), 40)

    def test_drain_survives_a_closed_pipe(self):
        class Boom:
            def read(self, _n):
                raise ValueError("I/O operation on closed file")
        t = T.Transcriber.__new__(T.Transcriber)
        t.proc = mock.Mock(stdout=Boom())
        sink = queue.Queue()
        T.Transcriber._drain(t, sink)
        self.assertIsNone(sink.get_nowait(), "即使讀取爆掉也要放哨兵，不然主迴圈會卡死")

    def test_backlog_threshold_is_about_thirty_seconds(self):
        secs = T.BACKLOG_WARN_BLOCKS * T.READ_BLOCK / 2 / T.SR
        self.assertAlmostEqual(secs, 30.0, delta=1.0)


if __name__ == "__main__":
    unittest.main()
