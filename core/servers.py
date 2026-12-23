"""whisper-server / llama-server 的啟動、沿用、關閉。

擁有權紀錄存在 `cfg.state_dir()/servers/<name>.json`，也就是 `lec doctor` 的
「狀態資料夾」（Linux 預設 `~/.local/state/lecture-notes`），與 `run.json` 同一處：
- lec 啟動的 server：模型相同就沿用，不同就重啟；本次執行結束時關閉。
- 手動開啟的 server（沒有擁有權紀錄）：模型相同（或無法判斷）就沿用並提醒，不同就停止並報錯，不動它。

舊版把紀錄寫在 `cfg.path(cfg["paths"]["state_dir"])`，而預設值是字面字串 "auto"，
所以會解析成 repo 內的 `<app_root>/auto/servers/`。`_adopt_legacy_record()` 會把
還有效的舊紀錄接過來，免得升級時把正在執行的 server 變成沒人管的孤兒。
"""
import json
import os
import re
import signal
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import platform as P
from .util import log, pid_alive, read_json, write_json


class ServerError(Exception):
    pass


# llama-server --list-devices 的裝置行長得像「  MTL0: Apple M3 Pro (...)」「Vulkan0: ...」「CUDA0: ...」，
# 各後端的前綴不同（Metal 是 MTL，不是 Metal），所以用「名稱+數字:」判斷，不列舉前綴。
_DEVICE_LINE = re.compile(r"^[A-Za-z][A-Za-z_]*\d+:\s")


def parse_gpu_devices(text):
    return [x.strip() for x in text.splitlines()
            if _DEVICE_LINE.match(x.strip()) and not x.strip().lower().startswith("cpu")]


def http_get(url, timeout=3):
    """回傳 (status, body)；連不上回傳 (None, None)。"""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, TimeoutError):
        return None, None


def _same_file(a, b):
    try:
        return os.path.realpath(a) == os.path.realpath(b)
    except (TypeError, OSError):
        return False


def _legacy_state_dir(cfg):
    """舊版錯用的紀錄位置：沒有把 "auto" 交給 cfg.state_dir() 解析，直接當路徑用。"""
    try:
        return cfg.path(cfg["paths"]["state_dir"])
    except (KeyError, TypeError, OSError):
        return None


class ManagedServer:
    name = "server"
    health_path = "/"

    def __init__(self, host, port, model_path, state_dir, startup_timeout=120,
                 legacy_state_dir=None):
        self.host, self.port = host, int(port)
        self.url = f"http://{host}:{port}"
        self.model_path = str(model_path)
        self.own_file = Path(state_dir) / "servers" / f"{self.name}.json"
        self.legacy_own_file = (Path(legacy_state_dir) / "servers" / f"{self.name}.json"
                                if legacy_state_dir else None)
        self.startup_timeout = startup_timeout
        self.pid = None
        self.owned = False        # 本次執行結束時是否由我們關閉
        self.log_path = None

    # -- 子類別實作
    def binary(self):
        raise NotImplementedError

    def build_cmd(self):
        raise NotImplementedError

    def running_model(self, own):
        """回傳目前 server 載入的模型路徑；無法判斷回傳 None。"""
        return own.get("model") if own else None

    def is_ready(self):
        st, _ = http_get(self.url + self.health_path)
        return st == 200

    # -- 共用流程
    def responding(self):
        st, _ = http_get(self.url + self.health_path)
        return st is not None

    def _adopt_legacy_record(self):
        """把舊位置（repo 內的 auto/servers/）的紀錄接到現在的位置。

        只在新位置還沒有紀錄時接管，接完就刪掉舊檔；兩個路徑相同（使用者把
        paths.state_dir 設成絕對路徑）時什麼都不做。失敗不致命——最壞的情況
        是那台 server 被當成「手動開啟」，沿用但不關閉，跟升級前一樣。
        """
        legacy = self.legacy_own_file
        if legacy is None or legacy == self.own_file:
            return
        try:
            if self.own_file.exists() or not legacy.is_file():
                return
            record = read_json(legacy)
            if record is not None:
                self.own_file.parent.mkdir(parents=True, exist_ok=True)
                write_json(self.own_file, record)
                log(f"▶ 已把 {self.name} 的舊擁有權紀錄移到 {self.own_file.parent}")
            legacy.unlink(missing_ok=True)
        except OSError as e:
            log(f"⚠ 無法移動 {self.name} 的舊擁有權紀錄（{legacy}）：{e}")

    def ensure(self, log_path):
        self.log_path = Path(log_path)
        self._adopt_legacy_record()
        own = read_json(self.own_file)
        if own and not (pid_alive(own.get("pid")) and own.get("port") == self.port):
            own = None
            self.own_file.unlink(missing_ok=True)

        if self.responding():
            model = self.running_model(own)
            if own:
                if _same_file(model, self.model_path):
                    self.pid, self.owned = own["pid"], True
                    log(f"▶ {self.name} 已在執行（lec 先前啟動、模型相同），沿用")
                    self._wait_ready()
                    return "reused"
                log(f"▶ {self.name} 模型不同（{Path(model or '?').name} → {Path(self.model_path).name}），重新啟動")
                self._kill(own["pid"])
            else:
                if model is not None and not _same_file(model, self.model_path):
                    raise ServerError(
                        f"port {self.port} 上有手動開啟的 {self.name}，載入的是 {model}，"
                        f"跟設定的 {self.model_path} 不同。請先關掉它或改設定。")
                note = "" if model else "（無法確認模型）"
                log(f"⚠ {self.name} 已由其他程式開啟{note}，沿用但結束時不會關閉它")
                self._wait_ready()
                return "external"
        self._start()
        return "started"

    def _start(self):
        binary = Path(self.binary())
        if not os.access(binary, os.X_OK):
            raise ServerError(f"找不到可執行檔 {binary}，請確認已編譯")
        if not Path(self.model_path).is_file():
            raise ServerError(f"找不到模型 {self.model_path}")
        log(f"▶ 啟動 {self.name}（{Path(self.model_path).name}，載入中…）")
        fh = open(self.log_path, "a", encoding="utf-8")
        # start_new_session：Ctrl+C 不會直接打斷 server，等收尾時再關
        proc = subprocess.Popen(self.build_cmd(), stdout=fh, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, env=self._env(binary),
                                **P.spawn_kwargs())
        fh.close()
        self.pid, self.owned = proc.pid, True
        self.own_file.parent.mkdir(parents=True, exist_ok=True)
        write_json(self.own_file, {"pid": proc.pid, "port": self.port, "model": self.model_path,
                                   "started": time.time()})
        self._wait_ready(proc)
        log(f"▶ {self.name} 就緒（{self.backend_note(binary)}）")

    def backend_note(self, binary):
        """確認用了哪個 GPU 後端：先看 log，新版靜態編譯不一定印出，改問 --list-devices。"""
        for _ in range(3):
            try:
                text = self.log_path.read_text(encoding="utf-8", errors="replace").lower()
                for kind in ("vulkan", "cuda", "metal", "rocm"):
                    if kind in text:
                        return f"{kind.capitalize()} 已啟用"
            except OSError:
                pass
            time.sleep(1)
        try:
            out = subprocess.run([str(binary), "--list-devices"], capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=30, env=self._env(binary))
            devs = parse_gpu_devices(out.stdout + out.stderr)
            if devs:
                return f"GPU：{devs[0]}"
        except (OSError, subprocess.TimeoutExpired):
            pass
        return "⚠ 沒偵測到 GPU 後端，可能在跑純 CPU"

    @staticmethod
    def _env(binary):
        """動態連結時把 build 內的函式庫資料夾加進搜尋路徑（搬家或預編譯檔都能跑）。"""
        return P.env_with_libs(binary)

    def _wait_ready(self, proc=None):
        deadline = time.time() + self.startup_timeout
        while time.time() < deadline:
            if self.is_ready():
                return
            if proc is not None and proc.poll() is not None:
                self.own_file.unlink(missing_ok=True)
                raise ServerError(f"{self.name} 啟動失敗，見 {self.log_path}\n" + self._log_tail())
            time.sleep(1)
        raise ServerError(f"{self.name} {self.startup_timeout} 秒內沒有就緒，見 {self.log_path}")

    def _log_tail(self, n=8):
        try:
            lines = self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            return "\n".join("    " + l for l in lines[-n:])
        except OSError:
            return ""

    @staticmethod
    def _kill(pid, timeout=15):
        P.kill_tree(pid, timeout)

    def stop(self):
        if self.owned and self.pid:
            log(f"▶ 關閉 {self.name}")
            self._kill(self.pid)
            self.own_file.unlink(missing_ok=True)
        self.pid, self.owned = None, False

    def kill_now(self):
        """強制結束時用：不等待。"""
        if self.owned and self.pid:
            P.kill_now(self.pid)
            self.own_file.unlink(missing_ok=True)


class WhisperServer(ManagedServer):
    name = "whisper-server"
    health_path = "/"

    def __init__(self, cfg):
        w = cfg["whisper"]
        super().__init__(w["host"], w["port"], cfg.whisper_model_path(),
                         cfg.state_dir(), startup_timeout=120,
                         legacy_state_dir=_legacy_state_dir(cfg))
        self.whisper_dir = cfg.path(cfg["paths"]["whisper_dir"])
        self.lang, self.threads = w["language"], w["threads"]

    def binary(self):
        return P.find_engine_bin(self.whisper_dir, "whisper-server")

    def build_cmd(self):
        return [str(self.binary()), "-m", self.model_path, "-l", self.lang,
                "-t", str(self.threads), "--host", self.host, "--port", str(self.port)]


class LlamaServer(ManagedServer):
    name = "llama-server"
    health_path = "/health"

    def __init__(self, cfg, model=None):
        l = cfg["llm"]
        self.model = cfg.llm_model(model)
        super().__init__(l["host"], l["port"], self.model["path"],
                         cfg.state_dir(), startup_timeout=l["startup_timeout"],
                         legacy_state_dir=_legacy_state_dir(cfg))
        self.llama_dir = cfg.path(cfg["paths"]["llama_dir"])
        self.l = l

    def binary(self):
        return P.find_engine_bin(self.llama_dir, "llama-server")

    def build_cmd(self):
        return [str(self.binary()), "-m", self.model_path, "-ngl", str(self.l["ngl"]),
                "-c", str(self.l["ctx"]), "-np", str(self.l["parallel"]),
                "--host", self.host, "--port", str(self.port), *map(str, self.l["extra_args"])]

    def running_model(self, own):
        st, body = http_get(self.url + "/props")
        if st == 200:
            try:
                path = json.loads(body).get("model_path")
                if path:
                    return path
            except ValueError:
                pass
        return super().running_model(own)
