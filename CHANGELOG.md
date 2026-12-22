# 版本歷史

每個已合併的 PR 對應一個版本號，新的在上面。

## 版本號規則

格式是 `v主.次.修`，修訂號固定兩位數。

| 部分 | 意思 |
|---|---|
| 主版本 | 產品里程碑：**V1.0** 課程紀錄與初版 UI、**V2.0** 會議紀錄與會議工作台 UI、**V3.0** 打包成應用程式 |
| 次版本 | 一批同主題的 PR |
| 修訂號 | 每合併一個 PR 加 1，從 `00` 開始，跨次版本時歸零 |

- 修訂號照 **PR 合併時間** 排，不照 PR 編號。有些 PR 是後開先合的，照合併時間排，版本號才會跟 git 歷史一樣往前走。
- 只列已合併的 PR；關閉但沒合併的不算。
- 日期是台北時間（UTC+8）的合併日期。
- 這份檔案由 maintainer 累積一批 PR 後交給 Antigravity 更新，再由 Claude 復核。流程和提示詞見 [docs/changelog-update.md](docs/changelog-update.md)。

## v2.2：會議逐字稿品質與自動檢查

修正 whisper 提示詞造成的辨識雜訊、在略過無人聲段落時留下標記，會議分享頁改單欄並支援錄音中逐句播放，同時加入 PR 自動 Linux 檢查。

| 版本 | 合併日期 | PR | 內容 |
|---|---|---|---|
| v2.2.06 | 2026-12-22 | [#142](https://github.com/RichardstGG/lecture-notes/pull/142) | 會議分享頁改單欄逐字稿，錄音中即可逐句播放 |
| v2.2.05 | 2026-12-22 | [#141](https://github.com/RichardstGG/lecture-notes/pull/141) | 會議改用專用提示詞，並濾掉混入逐字稿的提示句 |
| v2.2.04 | 2026-12-22 | [#139](https://github.com/RichardstGG/lecture-notes/pull/139) | CI 在每個 PR 自動執行 Linux 檢查 |
| v2.2.03 | 2026-12-22 | [#140](https://github.com/RichardstGG/lecture-notes/pull/140) | 略過幾乎無人聲段落時在逐字稿留下標記 |
| v2.2.02 | 2026-12-22 | [#138](https://github.com/RichardstGG/lecture-notes/pull/138) | macOS 平台文件對齊正式支援狀態 |
| v2.2.01 | 2026-12-22 | [#134](https://github.com/RichardstGG/lecture-notes/pull/134) | whisper 提示詞改半形，逗號不再變成「４」「Ｂ」 |
| v2.2.00 | 2026-12-22 | [#135](https://github.com/RichardstGG/lecture-notes/pull/135) | ai-run 開發工作流移至 rw-ai-workflow 外掛 |

## v2.1：錄音分享、介面分頁與一鍵升級

內網分享套用工作台風格並支援選擇性開放音訊逐句播放，工作台子選單改為獨立分頁並加入可篩選設定檔選單，升級改為三平台統一的 `./upgrade` 與 uv 環境管理。

| 版本 | 合併日期 | PR | 內容 |
|---|---|---|---|
| v2.1.10 | 2026-11-09 | [#129](https://github.com/RichardstGG/lecture-notes/pull/129) | 升級文件補充 uv 與 .venv 重建說明 |
| v2.1.09 | 2026-11-09 | [#128](https://github.com/RichardstGG/lecture-notes/pull/128) | 升級自動修復 .venv，以 uv 與 lockfile 鎖定依賴 |
| v2.1.08 | 2026-11-09 | [#127](https://github.com/RichardstGG/lecture-notes/pull/127) | 三平台提供 `./upgrade` 一鍵升級入口 |
| v2.1.07 | 2026-11-09 | [#126](https://github.com/RichardstGG/lecture-notes/pull/126) | 課程與會議設定檔改為可篩選選單，依最近使用排序 |
| v2.1.06 | 2026-11-09 | [#124](https://github.com/RichardstGG/lecture-notes/pull/124) | 課堂與會議工作台子選單改為獨立分頁 |
| v2.1.05 | 2026-10-29 | [#121](https://github.com/RichardstGG/lecture-notes/pull/121) | 內網分享可選擇開放音訊並逐句播放 |
| v2.1.04 | 2026-10-29 | [#120](https://github.com/RichardstGG/lecture-notes/pull/120) | ai-run 改派發子會話處理 issue 並恢復自動審查 |
| v2.1.03 | 2026-10-29 | [#118](https://github.com/RichardstGG/lecture-notes/pull/118) | 內網分享閱讀頁套用工作台介面風格 |
| v2.1.02 | 2026-10-29 | [#117](https://github.com/RichardstGG/lecture-notes/pull/117) | 升級 AI 開發工作流，加入 Antigravity 自動審查 |
| v2.1.01 | 2026-10-29 | [#116](https://github.com/RichardstGG/lecture-notes/pull/116) | macOS 文件補充裝置測試與雙音源錄音限制 |
| v2.1.00 | 2026-10-29 | [#115](https://github.com/RichardstGG/lecture-notes/pull/115) | 開發流程改為依 issue 執行的 ai-run 工作流 |

## v2.0：會議紀錄與會議工作台

**V2.0 里程碑**（maintainer 2026-10-20 指定 #113）：會議的錄音、匯入、會後發言者辨識與 Web UI 控制在 Linux、macOS、Windows 完成真機驗收，macOS 與 Windows 改為正式支援。

| 版本 | 合併日期 | PR | 內容 |
|---|---|---|---|
| v2.0.01 | 2026-10-20 | [#114](https://github.com/RichardstGG/lecture-notes/pull/114) | 補上 v2.0.00 紀錄，macOS／Windows 改標正式支援 |
| v2.0.00 | 2026-10-20 | [#113](https://github.com/RichardstGG/lecture-notes/pull/113) | 會議 v1 三平台真機驗收紀錄與安裝說明同步 |

## v1.9：會議 Web UI 控制

會議的錄音、匯入、停止、會後辨識與重跑都能從 Web UI 操作（Linux、單一來源），並完成 Linux 真機 CLI 與 UI 驗收。

| 版本 | 合併日期 | PR | 內容 |
|---|---|---|---|
| v1.9.09 | 2026-10-20 | [#112](https://github.com/RichardstGG/lecture-notes/pull/112) | 引擎已是最新版時不再要求 cmake；doctor 說明 llama 只有課堂總結需要 |
| v1.9.08 | 2026-10-16 | [#111](https://github.com/RichardstGG/lecture-notes/pull/111) | Windows 測試站不再被 PowerShell 執行原則擋下 |
| v1.9.07 | 2026-10-16 | [#110](https://github.com/RichardstGG/lecture-notes/pull/110) | Windows 上 UI 開始會議不再誤報啟動逾時 |
| v1.9.06 | 2026-10-15 | [#109](https://github.com/RichardstGG/lecture-notes/pull/109) | CHANGELOG、README 與 macOS 安裝說明依進度更新 |
| v1.9.05 | 2026-10-15 | [#108](https://github.com/RichardstGG/lecture-notes/pull/108) | 強停的錄音不再是空檔；upgrade 說明 detached HEAD 的處理 |
| v1.9.04 | 2026-10-15 | [#107](https://github.com/RichardstGG/lecture-notes/pull/107) | UI 測試相容 macOS，補上測試依賴與前端安全更新 |
| v1.9.03 | 2026-10-15 | [#106](https://github.com/RichardstGG/lecture-notes/pull/106) | 會議頁版面不再被撐寬，匯入保留原始檔名 |
| v1.9.02 | 2026-10-15 | [#105](https://github.com/RichardstGG/lecture-notes/pull/105) | Linux UI 整合驗收紀錄 |
| v1.9.01 | 2026-10-15 | [#103](https://github.com/RichardstGG/lecture-notes/pull/103) | Linux 真機會議 CLI 驗收紀錄 |
| v1.9.00 | 2026-10-15 | [#104](https://github.com/RichardstGG/lecture-notes/pull/104) | Web UI 可操作會議錄音、匯入、停止與辨識 |

## v1.8：會議 CLI 與 macOS 錄音修正

`lec meeting run`／`lec meeting diarize` 接上後，會議第一次能從頭跑到尾（實驗中，只有 CLI）。

| 版本 | 合併日期 | PR | 內容 |
|---|---|---|---|
| v1.8.11 | 2026-10-15 | [#77](https://github.com/RichardstGG/lecture-notes/pull/77) | Windows 會議路徑與 UTF-8 輸出修正 |
| v1.8.10 | 2026-10-15 | [#102](https://github.com/RichardstGG/lecture-notes/pull/102) | macOS helper 快取目錄權限不受 umask 影響 |
| v1.8.09 | 2026-10-15 | [#101](https://github.com/RichardstGG/lecture-notes/pull/101) | 會議範本註解改成目前的 CLI 用法 |
| v1.8.08 | 2026-10-15 | [#100](https://github.com/RichardstGG/lecture-notes/pull/100) | Windows 測試站確實驗證撤銷同意 |
| v1.8.07 | 2026-10-15 | [#99](https://github.com/RichardstGG/lecture-notes/pull/99) | 平台測試斷言加嚴，失敗時也清理暫存 |
| v1.8.06 | 2026-10-15 | [#94](https://github.com/RichardstGG/lecture-notes/pull/94) | macOS 錄音 helper 快取，不必每次重新編譯 |
| v1.8.05 | 2026-10-15 | [#98](https://github.com/RichardstGG/lecture-notes/pull/98) | 會後辨識的重新轉錄不再出現亂碼 |
| v1.8.04 | 2026-10-15 | [#97](https://github.com/RichardstGG/lecture-notes/pull/97) | 修正四個在 Windows 失敗的測試 |
| v1.8.03 | 2026-10-15 | [#96](https://github.com/RichardstGG/lecture-notes/pull/96) | CHANGELOG 與 README 依進度更新 |
| v1.8.02 | 2026-10-15 | [#95](https://github.com/RichardstGG/lecture-notes/pull/95) | 會議 CLI：錄音、匯入、會後發言者辨識 |
| v1.8.01 | 2026-10-14 | [#93](https://github.com/RichardstGG/lecture-notes/pull/93) | macOS 缺 swiftc 時 doctor 回報失敗 |
| v1.8.00 | 2026-10-14 | [#86](https://github.com/RichardstGG/lecture-notes/pull/86) | macOS 錄音不再掉音訊（原生擷取） |

## v1.7：工作鎖、狀態 schema 2 與跨平台相容性

| 版本 | 合併日期 | PR | 內容 |
|---|---|---|---|
| v1.7.11 | 2026-10-12 | [#85](https://github.com/RichardstGG/lecture-notes/pull/85) | 會議文件對齊已出貨狀態 |
| v1.7.10 | 2026-10-12 | [#81](https://github.com/RichardstGG/lecture-notes/pull/81) | 子行程輸出不再依賴系統預設編碼 |
| v1.7.09 | 2026-10-12 | [#80](https://github.com/RichardstGG/lecture-notes/pull/80) | Windows 檔案被占用時寫檔會重試 |
| v1.7.08 | 2026-10-12 | [#82](https://github.com/RichardstGG/lecture-notes/pull/82) | macOS 掉音訊的調查紀錄 |
| v1.7.07 | 2026-10-12 | [#83](https://github.com/RichardstGG/lecture-notes/pull/83) | Windows 測試可攜性守則與診斷紀錄 |
| v1.7.06 | 2026-10-12 | [#84](https://github.com/RichardstGG/lecture-notes/pull/84) | doctor 檢查發言者辨識環境 |
| v1.7.05 | 2026-10-09 | [#79](https://github.com/RichardstGG/lecture-notes/pull/79) | capture.json 路徑一律以 / 分隔 |
| v1.7.04 | 2026-10-09 | [#78](https://github.com/RichardstGG/lecture-notes/pull/78) | 測試不再假設 POSIX／UTF-8／短路徑 |
| v1.7.03 | 2026-10-09 | [#75](https://github.com/RichardstGG/lecture-notes/pull/75) | 原子工作鎖與 status／run schema 2 |
| v1.7.02 | 2026-10-09 | [#74](https://github.com/RichardstGG/lecture-notes/pull/74) | UI session 契約測試在 Windows 穩定 |
| v1.7.01 | 2026-10-09 | [#73](https://github.com/RichardstGG/lecture-notes/pull/73) | 模型與上游契約測試可在 Windows 執行 |
| v1.7.00 | 2026-10-09 | [#72](https://github.com/RichardstGG/lecture-notes/pull/72) | Windows 測試站：中斷的摘要與主控台隔離 |

## v1.6：會議雙音源與 Windows 安裝

| 版本 | 合併日期 | PR | 內容 |
|---|---|---|---|
| v1.6.09 | 2026-10-08 | [#71](https://github.com/RichardstGG/lecture-notes/pull/71) | README 拆成三部分，安裝步驟依平台獨立 |
| v1.6.08 | 2026-10-08 | [#70](https://github.com/RichardstGG/lecture-notes/pull/70) | reviewer 所有權清單補進 main |
| v1.6.07 | 2026-10-08 | [#69](https://github.com/RichardstGG/lecture-notes/pull/69) | reviewer 所有權清單對齊（合進 #68 的分支，由 #70 帶進 main） |
| v1.6.06 | 2026-10-08 | [#68](https://github.com/RichardstGG/lecture-notes/pull/68) | 版本歷史與 CHANGELOG 更新流程 |
| v1.6.05 | 2026-10-08 | [#67](https://github.com/RichardstGG/lecture-notes/pull/67) | 會議設定與資料層契約 |
| v1.6.04 | 2026-10-08 | [#66](https://github.com/RichardstGG/lecture-notes/pull/66) | 發言者辨識評分器（DER／JER） |
| v1.6.03 | 2026-10-08 | [#65](https://github.com/RichardstGG/lecture-notes/pull/65) | Windows 一鍵安裝 |
| v1.6.02 | 2026-10-08 | [#64](https://github.com/RichardstGG/lecture-notes/pull/64) | Windows 測試站 |
| v1.6.01 | 2026-10-08 | [#63](https://github.com/RichardstGG/lecture-notes/pull/63) | 雙音源錄音引擎（Linux） |
| v1.6.00 | 2026-10-08 | [#62](https://github.com/RichardstGG/lecture-notes/pull/62) | 雙音源契約 |

## v1.5：總結 API 上游與發言者辨識引擎

| 版本 | 合併日期 | PR | 內容 |
|---|---|---|---|
| v1.5.08 | 2026-10-06 | [#61](https://github.com/RichardstGG/lecture-notes/pull/61) | UI 管理 API 上游 |
| v1.5.07 | 2026-10-06 | [#60](https://github.com/RichardstGG/lecture-notes/pull/60) | 課程表單對齊 |
| v1.5.06 | 2026-10-06 | [#59](https://github.com/RichardstGG/lecture-notes/pull/59) | doctor 認得 Metal 裝置名稱 |
| v1.5.05 | 2026-10-06 | [#58](https://github.com/RichardstGG/lecture-notes/pull/58) | 會議 UI 唯讀顯示 |
| v1.5.04 | 2026-10-06 | [#57](https://github.com/RichardstGG/lecture-notes/pull/57) | gitignore |
| v1.5.03 | 2026-10-06 | [#56](https://github.com/RichardstGG/lecture-notes/pull/56) | 發言者辨識安裝（含 SHA-256 驗證） |
| v1.5.02 | 2026-10-06 | [#55](https://github.com/RichardstGG/lecture-notes/pull/55) | 發言者辨識引擎 |
| v1.5.01 | 2026-10-06 | [#54](https://github.com/RichardstGG/lecture-notes/pull/54) | 工作台導覽 |
| v1.5.00 | 2026-10-06 | [#53](https://github.com/RichardstGG/lecture-notes/pull/53) | 課程總結可用 API 上游 |

## v1.4：會議工作台規劃與穩定性加固

#44 是 V2.0（會議紀錄）的起點。

| 版本 | 合併日期 | PR | 內容 |
|---|---|---|---|
| v1.4.08 | 2026-10-05 | [#52](https://github.com/RichardstGG/lecture-notes/pull/52) | 錄音不再因下游停頓而掉音訊 |
| v1.4.07 | 2026-10-05 | [#51](https://github.com/RichardstGG/lecture-notes/pull/51) | util 加固 |
| v1.4.06 | 2026-10-05 | [#49](https://github.com/RichardstGG/lecture-notes/pull/49) | 回報空解碼失敗 |
| v1.4.05 | 2026-10-05 | [#50](https://github.com/RichardstGG/lecture-notes/pull/50) | Unicode 比對一致 |
| v1.4.04 | 2026-10-05 | [#47](https://github.com/RichardstGG/lecture-notes/pull/47) | servers 擁有權紀錄寫回狀態資料夾 |
| v1.4.03 | 2026-10-05 | [#48](https://github.com/RichardstGG/lecture-notes/pull/48) | transcribe 純邏輯測試 |
| v1.4.02 | 2026-10-05 | [#46](https://github.com/RichardstGG/lecture-notes/pull/46) | Codex 所有權同步 |
| v1.4.01 | 2026-10-05 | [#45](https://github.com/RichardstGG/lecture-notes/pull/45) | CLAUDE.md 所有權 |
| v1.4.00 | 2026-10-04 | [#44](https://github.com/RichardstGG/lecture-notes/pull/44) | 會議工作台契約 |

## v1.3：內網唯讀分享

| 版本 | 合併日期 | PR | 內容 |
|---|---|---|---|
| v1.3.02 | 2026-10-04 | [#43](https://github.com/RichardstGG/lecture-notes/pull/43) | 關閉分享按鈕 |
| v1.3.01 | 2026-10-04 | [#42](https://github.com/RichardstGG/lecture-notes/pull/42) | 分享到所有介面、預設路由網址、QR code |
| v1.3.00 | 2026-10-04 | [#41](https://github.com/RichardstGG/lecture-notes/pull/41) | 內網唯讀分享 |

## v1.2：轉錄可靠性與術語

| 版本 | 合併日期 | PR | 內容 |
|---|---|---|---|
| v1.2.02 | 2026-10-02 | [#40](https://github.com/RichardstGG/lecture-notes/pull/40) | 術語候選 |
| v1.2.01 | 2026-10-01 | [#39](https://github.com/RichardstGG/lecture-notes/pull/39) | 轉錄失敗的段落不再被吞掉 |
| v1.2.00 | 2026-10-01 | [#38](https://github.com/RichardstGG/lecture-notes/pull/38) | A/B 比較記錄模型來源 |

## v1.1：品質評估與安裝體驗

| 版本 | 合併日期 | PR | 內容 |
|---|---|---|---|
| v1.1.09 | 2026-09-24 | [#37](https://github.com/RichardstGG/lecture-notes/pull/37) | Windows 驗證手冊 |
| v1.1.08 | 2026-09-24 | [#36](https://github.com/RichardstGG/lecture-notes/pull/36) | 所有權邊界 |
| v1.1.07 | 2026-09-24 | [#35](https://github.com/RichardstGG/lecture-notes/pull/35) | 互動式 setup.py |
| v1.1.06 | 2026-09-24 | [#34](https://github.com/RichardstGG/lecture-notes/pull/34) | 樣本直接比對 |
| v1.1.05 | 2026-09-24 | [#32](https://github.com/RichardstGG/lecture-notes/pull/32) | macOS 驗證手冊 |
| v1.1.04 | 2026-09-24 | [#33](https://github.com/RichardstGG/lecture-notes/pull/33) | devices 測試 |
| v1.1.03 | 2026-09-24 | [#31](https://github.com/RichardstGG/lecture-notes/pull/31) | 輸出檔變動時 SSE 不斷線 |
| v1.1.02 | 2026-09-24 | [#30](https://github.com/RichardstGG/lecture-notes/pull/30) | doctor 工具鏈檢查 |
| v1.1.01 | 2026-09-24 | [#29](https://github.com/RichardstGG/lecture-notes/pull/29) | 樣本品質評估 |
| v1.1.00 | 2026-09-24 | [#28](https://github.com/RichardstGG/lecture-notes/pull/28) | Agent 分工文件 |

## v1.0：課程紀錄與初版 UI

**V1.0 里程碑：v1.0.26。** 到這一版，課程錄音、從檔案轉錄、總結、UI 的設定、裝置與模型選擇，以及 `lec --start-ui` 都已完成。

| 版本 | 合併日期 | PR | 內容 |
|---|---|---|---|
| v1.0.26 | 2026-09-23 | [#27](https://github.com/RichardstGG/lecture-notes/pull/27) | UI 音檔選擇器（**V1.0 里程碑**） |
| v1.0.25 | 2026-09-23 | [#26](https://github.com/RichardstGG/lecture-notes/pull/26) | CLAUDE.md |
| v1.0.24 | 2026-09-21 | [#24](https://github.com/RichardstGG/lecture-notes/pull/24) | UI 裝置設定與診斷 |
| v1.0.23 | 2026-09-21 | [#25](https://github.com/RichardstGG/lecture-notes/pull/25) | dshow 裝置清單解析修正 |
| v1.0.22 | 2026-09-21 | [#23](https://github.com/RichardstGG/lecture-notes/pull/23) | Windows README |
| v1.0.21 | 2026-09-21 | [#22](https://github.com/RichardstGG/lecture-notes/pull/22) | UI 安裝與升級文件統一 |
| v1.0.20 | 2026-09-21 | [#20](https://github.com/RichardstGG/lecture-notes/pull/20) | `lec --start-ui` |
| v1.0.19 | 2026-09-21 | [#21](https://github.com/RichardstGG/lecture-notes/pull/21) | Windows subprocess 改用 UTF-8 |
| v1.0.18 | 2026-09-21 | [#19](https://github.com/RichardstGG/lecture-notes/pull/19) | macOS 安裝文件 |
| v1.0.17 | 2026-09-21 | [#18](https://github.com/RichardstGG/lecture-notes/pull/18) | 一鍵升級 |
| v1.0.16 | 2026-09-21 | [#17](https://github.com/RichardstGG/lecture-notes/pull/17) | README：只裝 whisper 的說明 |
| v1.0.15 | 2026-09-21 | [#14](https://github.com/RichardstGG/lecture-notes/pull/14) | UI 模型探索 |
| v1.0.14 | 2026-09-21 | [#16](https://github.com/RichardstGG/lecture-notes/pull/16) | 只轉錄模式 |
| v1.0.13 | 2026-09-21 | [#15](https://github.com/RichardstGG/lecture-notes/pull/15) | 只轉錄模式的 doctor 檢查 |
| v1.0.12 | 2026-09-21 | [#13](https://github.com/RichardstGG/lecture-notes/pull/13) | 巢狀輸出路徑 |
| v1.0.11 | 2026-09-21 | [#12](https://github.com/RichardstGG/lecture-notes/pull/12) | 結構化詞彙編輯 |
| v1.0.10 | 2026-09-21 | [#11](https://github.com/RichardstGG/lecture-notes/pull/11) | Windows MSVC 偵測 |
| v1.0.09 | 2026-09-21 | [#10](https://github.com/RichardstGG/lecture-notes/pull/10) | 課程設定編輯器 |
| v1.0.08 | 2026-09-20 | [#9](https://github.com/RichardstGG/lecture-notes/pull/9) | UI 關閉時串流正常收尾 |
| v1.0.07 | 2026-09-20 | [#8](https://github.com/RichardstGG/lecture-notes/pull/8) | 課程總結詞彙表 |
| v1.0.06 | 2026-09-20 | [#7](https://github.com/RichardstGG/lecture-notes/pull/7) | 自動 PR 流程文件 |
| v1.0.05 | 2026-09-20 | [#6](https://github.com/RichardstGG/lecture-notes/pull/6) | UI frontend 基礎 |
| v1.0.04 | 2026-09-18 | [#5](https://github.com/RichardstGG/lecture-notes/pull/5) | UI 行程控制 |
| v1.0.03 | 2026-09-18 | [#4](https://github.com/RichardstGG/lecture-notes/pull/4) | Session API |
| v1.0.02 | 2026-09-18 | [#3](https://github.com/RichardstGG/lecture-notes/pull/3) | UI backend 基礎 |
| v1.0.01 | 2026-09-18 | [#2](https://github.com/RichardstGG/lecture-notes/pull/2) | UI 狀態契約 |
| v1.0.00 | 2026-09-18 | [#1](https://github.com/RichardstGG/lecture-notes/pull/1) | 三平台適配 |
