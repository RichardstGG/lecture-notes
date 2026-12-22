# 課堂筆記系統

## 專案簡介

### 目標

大學課堂的資訊密度高，一堂課常常長達兩三個小時。課後要回顧，通常只能依賴零散的手寫筆記，或從頭重聽錄音。
本專案的目標，是讓使用者在課堂上專心聽講，課後在短時間內取得一份完整、可查找、值得信任的課堂紀錄。

本專案依循三項原則：

- **隱私優先**：錄音、逐字稿與筆記預設全程在使用者自己的電腦上處理，不上傳到任何外部服務。
- **忠於原文**：筆記只整理課堂上實際說過的內容，並自動核對引用的原句與專有名詞，避免憑空補充。
- **適合長時間使用**：單堂課最長可連續處理三小時，一天最多可處理八小時。

### 功能

**課堂紀錄（已完成）**

- 上課時邊錄音邊產生逐字稿，也可以匯入事後取得的錄音或影片。
- 每隔一段時間，自動整理出該段的主題、重點、專有名詞與老師強調的內容。
- 每門課可設定常用的專有名詞與常見的聽錯寫法，提高辨識與整理的正確性；系統也會從筆記中找出尚未收錄的新名詞，交由使用者審核。
- 筆記可直接用 Obsidian 等筆記軟體開啟。
- 圖形化操作介面：選擇課程、開始與停止、查看進度、回顧歷史紀錄、補做或重做筆記。
- 教室內分享：在同一個網路內產生連結或 QR code，讓同學以唯讀方式即時閱讀逐字稿與筆記。
- 若使用者有運算能力更強的伺服器，也可以改由該伺服器整理筆記（此時逐字稿會傳送到使用者指定的伺服器）。

**會議紀錄**

- 錄製會議或匯入會議錄音並產生逐字稿；會後自動區分不同的發言者，產生標示發言者的逐字稿。
- 錄音、匯入、停止、發言者區分與重新辨識都可以在圖形介面中操作，也可以用指令操作，Linux、macOS、Windows 都能使用。發言者區分的準確度仍在持續改進。
- 規劃中：同時收錄電腦播放的聲音（例如線上會議中其他人的發言）與自己的麥克風。

**桌面應用程式（規劃中）**

- 包裝成可以直接安裝的應用程式，不需要另外準備開發環境。

### 發展藍圖

| 版本 | 內容 | 狀態 |
|---|---|---|
| V1.0 | 課堂紀錄與基本操作介面 | 已完成 |
| V2.0 | 會議紀錄與會議工作介面 | 已完成 |
| V3.0 | 打包成桌面應用程式 | 規劃中 |

### 使用須知

錄音前請先取得授課教師或與會者的同意。錄音、逐字稿與筆記只會保存在使用者自己的電腦上。

## 開始使用

| 平台 | 支援程度 | 安裝說明 |
|---|---|---|
| Windows | 正式支援 | [docs/windows_setup.md](docs/windows_setup.md) |
| macOS | 正式支援 | [docs/mac_setup.md](docs/mac_setup.md) |
| Linux | 正式支援 | [docs/linux_setup.md](docs/linux_setup.md) |

- **版本歷史**：[CHANGELOG.md](CHANGELOG.md)，列出每次更新對應的版本號。
- 遇到問題時，請先看各安裝文件最後的「遇到問題」一節。

## 技術說明

以下是實作細節，供開發者與想自行調整的使用者參考。

### 技術路線

```
麥克風／音檔 ─ ffmpeg（16 kHz 單聲道）─ VAD 切段 ─ whisper.cpp（large-v3-turbo）─ OpenCC 轉繁體 ─ transcript.md
                                                                                         │ 每 5 分鐘一節
                                       notes.md ─ 驗證原句與術語 ─ llama.cpp ＋ Qwen3-8B（JSON schema）
                                                                    或 OpenAI 相容 API 上游
```

- **CLI `lec`**：只用 Python 標準函式庫，主要邏輯在 `core/`。錄音、轉錄、總結、狀態都由它負責；UI 只是外殼。
- **引擎**：whisper.cpp 與 llama.cpp 由 `setup_engines.py` 依 `engines.lock` 的版本取得並以靜態連結編譯，GPU 後端為 Vulkan（Linux／Windows）、Metal（macOS）或 CUDA。兩者都以本機 HTTP server 的形式由 `core/servers.py` 啟停。
- **轉錄**：`core/platform.py` 依平台選錄音後端（PulseAudio／AVFoundation／DirectShow；macOS 用 Swift 寫的原生 helper 接 AVFoundation callback，帶時間戳轉給 ffmpeg，避免 ffmpeg 直接擷取時的掉音訊），`core/transcribe.py` 以 VAD 切段後送 whisper-server；課程的術語表會當作提示詞，提高專有名詞的辨識率。
- **總結**：`core/summarize.py` 每 5 分鐘把一節逐字稿送給 Qwen3-8B（或已儲存的 API 上游），要求以 JSON schema 回覆，再由程式驗證引用與術語（見「防止加入逐字稿以外的內容」）。
- **Web UI**：FastAPI（只綁 `127.0.0.1`）＋ React／TypeScript／Vite。UI 不 import `core`，只透過 `lec` 子指令與狀態檔溝通（見「給 UI 的介面」）。內網唯讀分享是另一個獨立的服務，不掛載主控 API。
- **停止機制**：UI 與 `lec stop` 在輸出資料夾寫 `stop`／`stop_force` 檔，由程式輪詢，三個平台一致，不送 OS signal。
- **單一工作鎖**：課堂、補做總結、會議錄音與會後辨識共用 `<狀態資料夾>/run.lock` 的 OS 鎖，同時只會有一個工作在跑。
- **會議**：`lec meeting run` 錄音或匯入（不做總結，保存來源音訊），`lec meeting diarize` 以 sherpa-onnx 做會後發言者辨識（`core/diarize.py`）；雙音源錄音引擎（`core/capture.py`）已完成但尚未開放。見「會議功能」。
- **效能參考**（Debian 13、Intel Arc 140V）：whisper large-v3-turbo 約 6–7 倍即時；Qwen3-8B 每節總結約 77–95 秒。

### 平台支援

| 平台 | 錄音 | GPU 後端 | 狀態 |
|---|---|---|---|
| Linux（PulseAudio / PipeWire） | pulse | Vulkan | 已實測（Debian 13、Intel Arc 140V） |
| macOS | AVFoundation 原生擷取（需 `swiftc`） | Metal | 已實測（Apple Silicon） |
| Windows | dshow | Vulkan（可改 CUDA） | 已實測（Windows 11、AMD Radeon） |

共同需求：Python 3.11+、ffmpeg、git、cmake，以及 C++ 編譯環境（Windows 沒有編譯環境時可用預編譯檔）。
Web UI 另需 Node.js 22.22+。

Linux、macOS、Windows 皆為正式支援。
各平台的安裝步驟見「開始使用」；細節與已知限制：[Linux](docs/platform-linux.md)、[macOS](docs/platform-macos.md)、[Windows](docs/platform-windows.md)。

### 手動編譯

各平台的安裝文件走的是 `setup.py`（互動式：檢查環境、問問題，再呼叫 `setup_engines.py`）。
想自己控制版本、後端或 generator 時，直接用 `setup_engines.py`。系統套件與編譯工具請先依各平台安裝文件裝好。

```bash
python3 setup_engines.py            # Linux/macOS；Windows 用 python setup_engines.py
python3 setup_engines.py whisper    # 只要逐字稿：不取得、不編譯 llama.cpp
python3 setup_engines.py --backend cuda   # NVIDIA CUDA（需 CUDA Toolkit）
python3 setup_engines.py diarize    # 只取得會議發言者辨識的模型
```

後端預設 Linux/Windows 為 Vulkan、macOS 為 Metal。總結模型（Qwen3-8B GGUF）要自己下載到 `models/`，指令見各平台安裝文件。
Windows 不想裝編譯環境時可用 `--prebuilt` 下載官方預編譯檔，見 [Windows 安裝](docs/windows_setup.md#預編譯檔不想裝編譯環境時)。

| 指令 | 說明 |
|---|---|
| `setup_engines.py` | checkout `engines.lock` 的版本並編譯；同版本已編好就略過 |
| `setup_engines.py whisper` | 只取得／編譯 whisper.cpp 並下載 Whisper 模型，不處理 llama.cpp |
| `setup_engines.py --update` | 升級到最新版，編譯成功後寫回 `engines.lock`（測試沒問題再 commit） |
| `setup_engines.py --rebuild` | 版本或後端不變，強制重新編譯 |
| `setup_engines.py --lock` | 不編譯，把目前的版本記進 `engines.lock` |
| `setup_engines.py --backend vulkan\|cuda\|metal\|cpu` | 指定後端（預設依平台） |
| `setup_engines.py diarize` | 只取得會議發言者辨識的兩個模型（驗證 SHA-256） |
| `setup_engines.py --import-models <資料夾>` | 從其他位置搬入已下載的模型 |
| `setup_engines.py --generator Ninja` | 指定 cmake generator（Windows 想用 Ninja 而非預設判斷的 Visual Studio 時；不指定就維持原本行為） |

以 `BUILD_SHARED_LIBS=OFF` 靜態連結，整個專案資料夾搬到哪裡都能執行。
基準測試：`./bench_llm.sh [逐字稿.md] [第幾段]`（bash 腳本，Linux / macOS 可用），結果在 `outputs/_llm-bench/`。

### 指令

| 指令 | 說明 |
|---|---|
| `lec run 課名` | 上課：即時轉錄＋總結，Ctrl+C 結束（自動阻止休眠） |
| `lec run 課名 --file 錄音.mp3` | 處理音檔：轉錄完再總結 |
| `lec run 課名 --transcribe-only` | 只轉錄，不啟動總結模型（等同 `--set summary.enabled=false`） |
| `lec run 課名 --model qwen3-4b --source mic2` | 臨時換模型、錄音來源 |
| `lec run 課名 --set vad.sensitivity=3` | 臨時覆寫任一設定（可重複） |
| `lec run 課名 --upstream lab` | 本次總結改用已儲存的 API 上游（見「摘要上游」） |
| `lec summarize <資料夾>` | 補做尚未完成的總結 |
| `lec summarize <資料夾> --redo 00:05:02` | 重做某一段（`--redo all` 全部重做，舊檔備份為 .bak） |
| `lec terms <資料夾> [--json]` | 列出筆記中尚未定義的術語候選（UI 的「術語候選」分頁用同一份資料，見 [docs/term-candidates.md](docs/term-candidates.md)） |
| `lec config 課名` | 印出合併後的設定（`--work-type meeting` 看會議設定） |
| `lec courses` / `lec new 課名 [--from 範例]` | 列出 / 建立課程設定檔 |
| `lec models [課名] [--json]` | 列出 summary／Whisper 模型設定與本機檔案狀態 |
| `lec devices [--test N] [--save N]` | 列出 / 測試 / 設定麥克風 |
| `lec doctor [課名] [--mic]` | 檢查環境（回報問題請附上輸出，`--json` 給 UI） |
| `lec status` / `lec stop` | 查看 / 停止目前的執行（`--json`、`--force`） |
| `lec --start-ui [--port N]` | 啟動本機 Web UI（見「Web UI」） |
| `lec meetings [--json]` | 列出 `meetings/*.toml` 的會議設定（不錄音） |
| `lec meeting run 會議 --speakers N` | 會議錄音：只轉錄、不總結，保存來源音訊；`--file 錄音` 改為匯入，`--source` 換錄音來源 |
| `lec meeting diarize <資料夾> --speakers N` | 會後發言者辨識，產生帶代號的逐字稿；沿用錄音時的設定快照，可用 `--set diarization.鍵=值` 覆寫 |
| `lec capture-capabilities [--json]` | 查詢雙音源錄音的整合狀態（實驗中，不開啟任何裝置） |

`--file` 可用任何 ffmpeg 能解碼的檔案：mp3、m4a/aac、wav、flac、ogg/opus、wma、webm，以及 mp4/mkv/mov 等影片（自動取音軌）。

停止方式（Ctrl+C 與 `lec stop` 等效，三個平台相同）：
- 錄音中一次：停止錄音，轉完剩餘段落，再補做最後一段總結（最多等 `summary.final_wait` 秒）。
- 補做總結時再一次：放棄總結，正常收尾（之後可用 `lec summarize` 補）。
- 轉錄剩餘段落時再一次：強制結束。

`lec stop` 是在輸出資料夾寫 `stop` 檔（`--force` 寫 `stop_force`），程式每秒檢查一次。
Windows 無法對別的行程送 Ctrl+C，所以 UI 與腳本一律用這個方式停止。

### 設定

合併順序：`config/default.toml` → `config/local.toml` → `courses/<課名>.toml` → 指令列。
課程設定檔只要寫跟預設不同的項目，最常用的是：

```toml
[whisper]
terms = ["光纖", "冗餘", "TCP/IP"]     # 同時用在 whisper prompt 與總結的錯字參考

[summary]
model = "qwen3-4b"
extra_instructions = "本課程著重網路概念，重點請保留協定名稱與層級。"
# prompt_file = "prompts/計概.md"      # 整份替換預設 prompt（可用 {course} {terms} {extra_instructions}）
```

若要依課程分層儲存，可在 `config/local.toml` 設定
`paths.session_name = "{course}/{date:%Y%m%d}"`，輸出會放在
`outputs/<課程名稱>/<YYYYMMDD>/`。預設值仍是單層的
`{course}_{date:%Y%m%d}`。

`lec summarize` 預設使用**目前**的課程設定檔（改完 prompt 可直接重做）；找不到才用資料夾內的 `config.used.toml`。

### 摘要上游：本地 GPU 或已儲存 API

預設 `[summary] upstream = "local"` 保留既有 llama-server／本機模型流程。
UI「本機設定 → 摘要 API 上游」可新增、完整覆寫或刪除私有上游；課堂與歷史紀錄的「摘要上游」選單可選本地 GPU 或已儲存的 API。錄音、音檔轉錄後摘要、補做／重做皆使用所選上游。
API 模式不檢查本機 GGUF、不啟停本機或遠端 LLM 行程；語音轉錄仍使用本機 whisper。
目前只提供課程摘要，會議不做摘要；未來會議可共用此連線層。

建立 **`config/upstreams.toml`**（已加入 `.gitignore`；不要把此內容放進課程檔或 `local.toml`）：

```toml
[upstreams.lab]
name = "內網 30B GPU"
base_url = "http://192.0.2.10:8000/v1"  # 文件示例位址，請換成實際伺服器
model = "your-deployed-model-id"
api_key_env = "LEC_LAB_API_KEY"         # 無認證時省略

[upstreams.backup]
name = "備用 GPU"
base_url = "https://gpu.example.invalid/api/v1"
model = "another-model-id"
# api_key = "REPLACE_ME"               # 或在此私有檔儲存 Bearer key
```

- 表格名稱是穩定 ID，允許英數開頭、後接英數／底線／連字號，最多 64 字元；`local` 保留。
- `name` 是可公開的選單名稱。`base_url` 必須含 API 路徑（通常 `/v1`），程式只追加 `/chat/completions`；不允許 URL 帳密、query 或 fragment。
- `model` 是該服務部署的模型 ID；`api_key` 與 `api_key_env` 二擇一或皆省略。環境變數須存在於啟動 UI／CLI 的行程環境。
- 選單只顯示 ID、名稱、類型與認證模式。URL、模型 ID、認證值及環境變數名稱不會進入 UI 清單、session 設定快照或請求錯誤紀錄。名稱與 ID 請勿放密鑰。
- 設定頁的連線欄位為只寫：重新開啟或覆寫既有上游時，不會從後端讀回 URL、模型 ID、API key 或環境變數名稱，必須重新輸入完整連線設定。私有檔以原子替換寫入，支援的平台會限制為目前使用者可讀寫。
- UI 重新整理後會重讀設定；選單不代表已驗證連線可達。更換或刪除 ID 後，舊 session 補做時請選擇有效 ID。
- 請求使用標準 Chat Completions 的 `model/messages/temperature/top_p/max_tokens`，不傳本機引擎的 `cache_prompt`、`chat_template_kwargs`，也不做遠端暖機。上游明確以 HTTP 400 拒絕 JSON schema 時，改用一般輸出後解析 JSON。
- API 上游會收到逐字稿、課程 prompt、術語與前段主題。外部連線不跟隨重新導向，也不使用環境 proxy；HTTPS 使用系統信任的憑證。

可在 `config/local.toml` 或課程設定的 `[summary]` 儲存 `upstream = "lab"`，只保存 ID。
也可單次覆寫（`--upstream` 優先於 `--set summary.upstream=...`）：

```bash
./lec run 課名 --upstream lab
./lec run 課名 --file lecture.ogg --upstream lab
./lec summarize outputs/課程資料夾 --upstream lab
./lec summarize outputs/課程資料夾 --redo 00:05:00 --upstream backup
./lec summarize outputs/課程資料夾 --redo all --upstream local
```

`--model` 仍只選本機模型；API 的模型由私有上游設定決定。未指定上游時遵循既有設定合併順序。
補做預設優先讀目前課程設定，課程不存在才讀 `config.used.toml`；該快照僅保存上游 ID，連線資料一律讀目前私有檔。
「只轉錄」不讀取上游認證、不發摘要請求。

五分鐘是逐字稿分段；下一節出現、且達到最少字數才送摘要，並非每逢整五分鐘立刻請求。
`request_timeout=240`、`retries=2`、`final_wait=180` 的預設值維持不變：一次請求最多等 240 秒、最多重試兩次；即時錄音結束後整體收尾最多等 180 秒，可能先於請求逾時。
正常停止錄音先完成轉錄收尾；在摘要階段停止或超過 `final_wait`，API 模式會中止本地等待且不寫入遲到的回覆。
**這不會停止遠端伺服器的推論**；背景連線可能持續到讀取逾時或 CLI 結束。
音檔與離線摘要不套用 `final_wait`，每段遵循請求逾時及重試設定。`stop`／`stop_force` 檔案機制保持不變。

HTTP 401/403 不重試；連線、逾時或格式錯誤會記錄去敏感資訊的失敗原因。
已記錄的失敗段落沿用既有語意，需 `--redo <時間>` 或 UI 重做；沒有寫入的中止段落可直接補做。
轉錄成功但摘要失敗仍保留既有 `done`／退出碼 0 語意，請查看 `errors`、`last_error` 與筆記中的失敗標記。

API v1／schema 1 保留，新增可選欄位：

- `lec models --json`／`GET /api/v1/models`：`summary_upstreams = {selected, options: [{id, name, kind}]}`，`kind` 為 `local|api`。
- `lec courses --json` 增加 `upstream`；`POST /api/v1/runs` 及 `POST /api/v1/sessions/{id}/summarize` 可傳 `upstream` ID。既有 `redo=all|hh:mm:ss` 不變。
- `status.json` 增加 `summary_upstream`，遠端 `summary_connection` 為 `ready`（尚未請求）、`ok` 或 `failed`；本機 `servers.llama` 在 API 模式維持 `not_started`。`summary_model` 與筆記 `model` 在 API 模式記錄上游 ID。
- 補做／重做現在也更新 session 狀態和摘要進度，phase 名稱維持既有契約。

此連線層以 mock HTTP／mock 引擎測試驗證；部署上游的模型相容性、摘要品質與 GPU 效能需另做實測。

### 輸出

位置：`outputs/<課名>_<YYYYMMDD>/`，同一天同課名再錄會加 `_HHMM`；可用 `paths.session_name` 改成分層。

| 檔案 | 內容 |
|---|---|
| `transcript.md` / `transcript.srt` | 逐字稿（每 5 分鐘一個 `## hh:mm:ss`）、字幕 |
| `notes.md` | 筆記：每段 主題 / 重點 / 術語 / 老師強調 |
| `notes.jsonl` | 總結的原始結果（含驗證報告、耗時、token 數），notes.md 由此產生 |
| `recording_*.ogg` | 整堂錄音 |
| `config.used.toml` | 本次實際使用的設定 |
| `session.log`、`*-server.log` | 執行紀錄 |
| `status.json`、`events.jsonl` | 給 UI 讀的狀態 |

轉錄某一段連續失敗到重試用盡時，`transcript.md` 會留下
`> ⚠ 轉錄失敗，hh:mm:ss–hh:mm:ss…` 標出哪一段沒有逐字稿（原因同時寫進 `session.log`，
並計入 `status.json` 的 `errors`）。看到這個標記就表示那段音訊沒有進筆記，
可以用 `recording_*.ogg` 自行回聽。

### 防止加入逐字稿以外的內容

1. prompt 規定只能使用本段逐字稿；術語沒解釋就留空。
2. LLM 以 JSON schema 回覆，程式驗證：
   - 「老師強調」的原句要在逐字稿中找得到（相似度 ≥ `summary.quote_match`），否則刪除，並換成逐字稿原文、標上時間。
   - 術語要出現在逐字稿中，否則依 `summary.unverified_terms` 標 ⚠ / 刪除。

### Web UI

UI 是本機 React 頁面，透過 HTTP / SSE 連到同一台電腦上的 FastAPI service；
service 再以 subprocess 呼叫 `lec`，不會把錄音、逐字稿或課程設定上傳到外部。
主控服務只綁定 `127.0.0.1`。

第一次使用前要先建好 UI（Node.js 22.22+），步驟見各平台安裝文件的「Web UI」。

啟動 UI：

```bash
cd ~/lecture-notes
lec --start-ui                           # Windows：python lec --start-ui
```

這個指令會自動使用專案的 `.venv` 啟動 service，不需要先 activate。
然後開啟 <http://127.0.0.1:8765>。若要改 port：
`lec --start-ui --port 9876`。原本的
`python -m ui.backend [--port PORT]` 仍保留給開發與除錯使用。

#### 頁面

- **課堂工作台**：分為「課堂錄音」`#live`（處理控制與全寬逐字稿／課堂筆記／術語候選）、「歷史紀錄」`#history`（逐字稿與歷史雙欄、補做摘要）、「內網共享」`#lecture-sharing`（選擇分享場次）與「課程設定」`#courses`。
- **會議工作台**：分為「會議錄音」`#meeting-live`（現場錄音或匯入、進度、正常停止／強停、即時原逐字稿）、「歷史紀錄」`#meeting-history`（原稿、帶代號稿、會後辨識／重跑）、「內網共享」`#meeting-sharing` 與「會議設定」`#meeting-settings`（建立設定、選擇並編輯 TOML）。只開放單一來源，雙來源選項停用。見「會議功能」。
- **本機設定**：麥克風、裝置診斷、摘要 API 上游。

點工作台父層會開啟錄音分頁。各分頁保留掛載，切換後表單、停止狀態與即時更新仍保留；深連結與瀏覽器上一頁／下一頁可直接切換分頁。本機設定維持獨立頁面。

「課程」、「會議設定」與「要編輯的會議設定」欄位可直接輸入，以名稱或 id 做不分大小寫的部分篩選；聚焦時列出全部設定檔。清單依場次 `started_at` 的最近使用時間排序（不採用 `updated_at`），以設定名稱（未設名稱則用 id）對應場次；每項取最新有效時間，無有效時間或未使用的項目排最後並維持原順序，篩選結果沿用此順序，預設選取不變。只有查無符合項目且輸入非空白時，才提供 `建立「輸入文字」`，建立名稱會去除前後空白。建立成功後自動選中新設定，但仍須自行按開始按鈕；建立期間開始按鈕停用。設定有誤的項目會標示並停用。可用 ↑↓ 移動、Enter 選取或建立；輸入法組字中的 Enter 不會觸發動作，欄位內的 Enter 也不會開始錄音。離開欄位或按 Esc 會還原目前選中的名稱；建立失敗則顯示錯誤並保留輸入文字。

#### UI 操作

1. **建立／編輯課程**：到「課程設定」，輸入新課程名稱即可從
   `config/template.toml` 建立 `courses/<課名>.toml`。左側選擇課程後，可在
   「術語與錯字對照」分頁編輯 `whisper.terms` 與 `[summary.glossary]`，也可切到
   「原始 TOML」調整其他設定。儲存時會先解析 TOML，再用 `lec config` 驗證完整
   合併設定；驗證失敗不會覆寫舊檔。課程檔受 `.gitignore` 保護。
2. **開始處理**：在「課堂錄音」分頁選擇課程與模式。「現場錄音」使用本機預設
   麥克風；「處理音檔」可拖放檔案或開啟系統檔案選擇器。選到的檔案只會複製到
   這台電腦的系統暫存區，再交給 `lec`；也可切換成手動輸入路徑，直接使用原檔。
   模型選單會顯示本機設定的 summary 模型與檔案大小；尚未安裝的模型會標示並
   停用。保留「使用課程預設」就會套用該課程的模型設定。若電腦無法執行 LLM，
   可勾選「只轉錄」，只產生逐字稿而不啟動總結模型。
3. **麥克風與本機設定**：現場錄音可臨時選擇麥克風。「本機裝置與診斷」
   可錄音 3 秒測試音量，並將選擇儲存為 `config/local.toml` 的本機預設；
   也可執行 `lec doctor`，選擇課程設定，或加做麥克風錄音測試。
4. **查看進度**：「課堂錄音」的 NOW PROCESSING 區塊顯示目前階段、階段計時、轉錄佇列與筆記
   進度；逐字稿與筆記會透過 SSE 自動更新。回到錄音分頁時會重新選取執行中的課堂。
5. **歷史紀錄／補做筆記**：在「歷史紀錄」分頁右側選擇過去 session 即可查看逐字稿與筆記；只有
   逐字稿、尚無筆記的 session 可以按「補做課堂筆記」。
6. **停止工作**：「正常停止」會完成剩餘轉錄與最後一段總結；按下後會顯示轉圈與
   「正在停止」，直到工作實際結束，期間仍可在必要時改用「立即停止」。關閉或
   Ctrl+C 停止 UI service 本身不等於停止 `lec` 工作；背景工作
   會繼續，下次啟動 UI 時重新發現。即使瀏覽器 SSE 分頁仍開著，UI service 也能
   正常由 Ctrl+C 關閉，不必先關分頁。

#### 內網唯讀分享

在主控頁選擇場次後，到「內網唯讀分享」確認連結 IP 與分享埠。預設監聽
所有 IPv4 介面（`0.0.0.0`），並以預設路由介面的 IP 產生連結及本機 QR code；
偵測失敗可手動填寫，也可取消勾選以限定單一內網 IP。手動開啟後讓參與者掃碼
或複製連結。參與者必填暱稱；可閱讀、下載目前版本的逐字稿
和筆記。主控端可看到暱稱與在線狀態，最多 20 位同時在線。停止錄音後內容仍可用，
直到手動關閉分享。重新開啟會產生新連結，舊連結失效。分享服務監聽獨立內網埠，
主控服務仍只在本機。詳細限制與 API 契約見 [內網唯讀分享](ui/SHARING.md)。

#### 開發模式

更新 frontend 程式後要重新執行 `npm run build`。開發模式可分兩個 terminal：

```bash
# terminal 1（repo root，已啟用 .venv）
python -m ui.backend

# terminal 2
cd ui/frontend
npm run dev
```

開發頁面在 <http://127.0.0.1:5173>，Vite 會把 `/api` proxy 到 port `8765`。
完整 backend API 與環境變數見 `docs/ui-backend.md`。

### 會議功能（V2.0）

會議工作台的目標：同時錄「系統輸出＋麥克風」兩個來源，會後分辨發言者並產生帶代號的逐字稿。
**目前可以用 CLI 或 Web UI 從頭跑完一場會議**：單一來源錄音或匯入 → 原稿 → 會後發言者辨識。
Linux、macOS、Windows 都做過 CLI 與 UI 真機驗收；雙來源錄音還沒開放，辨識準確度尚未用標註樣本驗證（品質優化列在 v2.x）。

```bash
cp meetings/examples/template.toml meetings/週會.toml      # 改 name、num_speakers
lec meeting run 週會 --speakers 4                          # 現場錄音；Ctrl+C 或 lec stop 結束
lec meeting run 週會 --speakers 4 --file 錄音.m4a          # 或匯入既有錄音
lec meeting diarize outputs/meetings/週會_20261015_140000 --speakers 4
```

- 會議不做總結，不需要 llama.cpp 與 Qwen3-8B：只用會議的電腦可用 `upgrade.py --whisper-only`，`lec doctor` 對這兩項的錯誤可以忽略。輸出在 `outputs/meetings/<名稱>_<YYYYMMDD_HHMMSS>/`，除了 `transcript.md`／`.srt` 原稿，一定會保存來源音訊 `source_audio.*` 與 `source.json`（含 SHA-256），之後可以重跑辨識。
- 辨識結果寫在 `diarization/<generation>/`（`transcript.speakers.md`、`speakers.json`），成功後才以 `diarization.current.json` 原子切換；失敗或取消保留上一版。
- `--json` 結束時輸出一個結果物件；exit code：參數錯誤 2、已有工作在跑 3、作業錯誤 1、使用者取消 130。
- 辨識需要 sherpa-onnx 與兩個模型（`upgrade.py` 預設會裝，`lec doctor` 有「發言者辨識」一項可檢查）。

| 元件 | 現況 | 文件 |
|---|---|---|
| 會議設定與資料層 | `meetings/*.toml`、`lec meetings`、`lec config --work-type meeting` | [docs/meeting-workbench-config.md](docs/meeting-workbench-config.md) |
| 會議 CLI | `lec meeting run`／`lec meeting diarize` 已接上錄音、匯入、來源保存與辨識 | [docs/meeting-workbench-contract.md](docs/meeting-workbench-contract.md) |
| 單工作鎖與狀態 | `run.lock` 原子 OS 鎖；status／run 為 schema 2（新增 `work_type`、`stop_reason`、`diarization`），events 維持 schema 1，reader 相容舊檔 | [docs/meeting-workbench-lock-status.md](docs/meeting-workbench-lock-status.md) |
| 會後發言者辨識 `core/diarize.py` | 由 `lec meeting diarize` 呼叫；**準確度未驗證** | [docs/diarize-install.md](docs/diarize-install.md)、[評分器](docs/diarize-evaluation.md) |
| 雙音源錄音 `core/capture.py` | 引擎層完成，僅 Linux；**錄音入口仍拒絕 `capture_mode = "dual"`，硬體驗收未做** | [docs/platform-dual-capture.md](docs/platform-dual-capture.md)、[docs/meeting-workbench-dual-audio.md](docs/meeting-workbench-dual-audio.md) |
| UI 會議頁 | 會議設定、錄音／匯入、停止／強停、辨識／取消／重跑都已接上正式 API；三個平台都做過 UI 真機驗收 | [ui/WORKBENCH.md](ui/WORKBENCH.md) |

實作順序與剩餘工作：[docs/meeting-workbench-implementation.md](docs/meeting-workbench-implementation.md)。

兩個獨立的驗收工具（不經過 `lec`）：`tools/dual_capture_check.py`（雙音源硬體驗收，錄音時會真的收錄所選裝置）、
`tools/score_diarization.py`（拿人工標註替發言者辨識評分，不訂通過門檻）。

### 給 UI 的介面（UI 不 import core）

- **設定**：讀寫 `courses/*.toml`、`config/local.toml`；`lec courses --json` 列出課程；`lec config 課名` 看合併結果；`lec devices --json` 列出麥克風；`lec doctor --json` 環境檢查。
- **啟動 / 停止**：subprocess 執行 `lec run …`；停止在輸出資料夾寫 `stop`（或 `stop_force`）檔，也可執行 `lec stop`。不需要送訊號，三個平台一致。
- **狀態**：`run.json`（是否執行中、輸出資料夾；位置見 `lec doctor` 的「狀態資料夾」，Linux 為 `~/.local/state/lecture-notes`）、`<資料夾>/status.json`：

```json
{"phase": "recording", "mode": "live", "course": "…", "pid": 123,
 "elapsed": 1834.0, "transcribed": 1820.5, "transcribe_lag": 6.2, "queue": 0,
 "sections_total": 7, "sections_summarized": 6, "llm_busy": true, "llm_section": "00:30:02",
 "servers": {"whisper": "ok", "llama": "ok"}, "errors": 0, "last_error": null}
```

  `phase`：starting → loading → recording / transcribing → summarizing → finishing → done（或 failed / aborted）。會議錄音／匯入省略 summarizing；會後辨識為 starting → loading → diarizing → finishing → done／failed／aborted。
  status／run 的 writer 為 schema 2，比 schema 1 多 `work_type`、`stop_reason`、`diarization`（只有 run 多 `work_type`）；reader 相容 schema 1，舊檔不回寫。
- **事件**：`<資料夾>/events.jsonl`（schema 1；phase、summary、error、stop_requested）。

### 專案結構

```
~/lecture-notes/
├─ lec, core/, prompts/          程式
├─ ui/backend/, ui/frontend/     本機 FastAPI service 與 React UI
├─ setup.py                      互動式安裝（偵測環境、告知缺少的套件）
├─ linux_setup.sh / mac_setup.command    setup.py 的平台入口
├─ windows_setup.bat                     全新 Windows：準備 Python 並 setup.py --provision
├─ setup_engines.py              取得與編譯引擎（含發言者辨識模型）
├─ upgrade / upgrade.cmd         一個指令升級（upgrade.py 的平台入口）
├─ upgrade.py                    更新既有安裝並重新編譯
├─ requirements-diarize.txt      發言者辨識的 pip 依賴（裝進 .venv）
├─ samples/                      8 分鐘範例音檔、講稿與參考輸出
├─ tools/                        make_sample（重產範例）、dual_capture_check、score_diarization、windows_runner
├─ docs/                         各平台安裝（*_setup.md）、平台備忘、契約與各功能說明
├─ CHANGELOG.md                  各 PR 對應的版本歷史
├─ README.old.md                 拆分前的單頁 README（凍結，不再更新）
├─ config/default.toml           全域預設（進 git）
├─ config/local.toml             這台電腦專屬：麥克風、路徑…（不進 git，範例 local.example.toml）
├─ config/upstreams.toml         摘要 API 上游（不進 git，可在 UI 設定）
├─ courses/<課名>.toml            你的課程設定（不進 git）；courses/examples/ 為範例（進 git）
├─ meetings/<名稱>.toml          你的會議設定（不進 git）；meetings/examples/ 為範例（進 git）
├─ engines.lock                  已測試的 whisper.cpp / llama.cpp 版本（進 git）
├─ whisper.cpp/  llama.cpp/      由 setup_engines.py 取得與編譯（不進 git）
├─ models/                       LLM、Whisper、發言者辨識模型（不進 git）
├─ outputs/<課名>_<YYYYMMDD>/     每堂課的輸出（不進 git）
└─ outputs/meetings/<名稱>_<日期時間>/  每場會議的輸出（不進 git）
```

#### 模組

```
lec                    CLI 入口
core/cli.py            子指令
core/config.py         設定載入、合併、驗證、輸出（課堂與會議設定分開）
core/session.py        課堂 run／summarize 與會議 run／diarize 的流程、訊號處理、收尾
core/servers.py        whisper-server / llama-server 啟動、沿用、關閉
core/transcribe.py     VAD 切段＋即時轉錄
core/summarize.py      分段總結、驗證、notes.md（本機或 API 上游）
core/terms.py          術語候選
core/status.py         status.json / events.jsonl / run.lock 原子工作鎖
core/devices.py        錄音來源列表與音量測試
core/doctor.py         環境檢查
core/platform.py       平台差異（錄音後端、防休眠、狀態資料夾、行程管理）
core/capture.py        會議雙音源同步擷取（Linux，錄音入口尚未開放）
core/diarize.py        會後發言者辨識引擎（lec meeting diarize 呼叫）
core/diarize_worker.py 發言者辨識的分群子行程
```

### 文件索引

| 主題 | 文件 |
|---|---|
| 安裝與升級 | [Windows](docs/windows_setup.md)、[macOS](docs/mac_setup.md)、[Linux](docs/linux_setup.md) |
| 平台備忘與驗證手冊 | [Linux](docs/platform-linux.md)、[macOS](docs/platform-macos.md)、[Windows](docs/platform-windows.md) |
| Windows 測試站 | [docs/windows-test-station.md](docs/windows-test-station.md) |
| 只轉錄模式 | [docs/transcribe-only.md](docs/transcribe-only.md) |
| Web UI | [docs/ui-backend.md](docs/ui-backend.md)、[docs/ui-state-contract.md](docs/ui-state-contract.md)、[ui/WORKBENCH.md](ui/WORKBENCH.md)、[ui/SHARING.md](ui/SHARING.md) |
| 術語候選 | [docs/term-candidates.md](docs/term-candidates.md) |
| 總結品質評估 | [ui/QUALITY_EVALUATION.md](ui/QUALITY_EVALUATION.md) |
| 會議工作台 | 見「會議功能」 |
| 版本歷史 | [CHANGELOG.md](CHANGELOG.md)（更新流程：[docs/changelog-update.md](docs/changelog-update.md)） |
| 給開發者與 agent | [CLAUDE.md](CLAUDE.md)、[AGENTS.md](AGENTS.md) |

### 範例音檔

`samples/test8min.ogg` 是一段約 8 分鐘的模擬課堂錄音：
講稿（`samples/test8min.txt`）由本專案自行撰寫，再由作者本人朗讀錄製，
跟 lec 實際錄音一樣是單聲道 Opus 語音。
不是任何真實課程的錄音，著作權屬本專案，可自由散布。詳見 `samples/README.md`。

### 開發

- 測試：`python3 -m unittest`（純標準函式庫）。UI 的測試需要 `ui/backend/requirements-dev.txt`（fastapi 與 httpx），沒安裝時 `tests/test_ui_backend_*.py` 會失敗，不代表程式壞掉。
- 分支：`main`。程式、設定範例、prompts、`samples/` 範例素材與 `engines.lock` 進 git；本機設定、個人課程、原始錄音與 outputs 已由 `.gitignore` 排除。
- 本專案以 GitHub issue 驅動：Claude Code 規劃與驗證、Antigravity 或 Codex 在 issue 專屬 worktree 實作，Antigravity 另開工作階段獨立審查；條件全過的 PR 自動合併，改到架構或契約文件的由 maintainer 審查與合併；流程見 [AGENTS.md](AGENTS.md)、[CLAUDE.md](CLAUDE.md)。
- 升級引擎：`python3 setup_engines.py --update` → `lec run 課名 --file <錄音>` 與 `./bench_llm.sh` 確認沒問題 → `git commit engines.lock`。
- 回報問題時附上 `lec doctor --json` 與該堂課的 `session.log`。
- 授權：MIT（見 LICENSE）。whisper.cpp、llama.cpp 為 MIT，Qwen3 模型為 Apache-2.0，皆在執行時自行取得。
- 錄音前請先取得老師或學校同意；錄音與逐字稿只留在本機。
