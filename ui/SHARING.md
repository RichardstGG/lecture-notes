# 內網唯讀分享

主控 UI 仍只監聽 `127.0.0.1`。在「內網唯讀分享」選定場次與埠（預設 `8766`）後，才會另啟一個分享 HTTP 應用。介面預設勾選「監聽所有 IPv4 介面」，使分享服務綁定 `0.0.0.0`；也可取消勾選，限定在指定的內網 IPv4（`10/8`、`172.16/12` 或 `192.168/16`）。主控與分享服務由同一個後端程序管理；分享應用不掛載主控 API，也不提供編輯、留言、錄音控制或其他場次的路由。若防火牆封鎖該埠，需在本機允許同一內網的連線。

連結含隨機邀請碼，放在 URL fragment，瀏覽器不會把它送到伺服器的 GET 日誌。參與者填寫 1–40 字暱稱後才取得 `HttpOnly`、`SameSite=Strict` 訪客 cookie。主控端每約 2 秒更新參與者名單；連續 30 秒未請求則顯示離線並釋放席位。同時最多 20 個在線訪客，訪客紀錄最多保留 200 筆，超過時淘汰最久的離線紀錄。重新連線以原訪客憑證認領席位；如果當時已有 20 人在線，會收到 `share_full`。同一瀏覽器重新加入不增加席位。

分享固定在開啟時選定的場次，不受主控頁後續切換影響。課堂維持逐字稿與筆記雙欄；會議使用單欄全寬，只顯示一份逐字稿，不分享筆記。會後辨識完成前顯示「即時逐字稿」及「會後辨識完成後，這裡會自動換成帶發言者逐字稿。」說明；snapshot 的 `speaker_transcript.content` 有內容後，自動改顯示「帶發言者逐字稿」。同一份文件工具列保留原逐字稿下載，帶發言者逐字稿有內容時再顯示其下載連結。訪客每約 2 秒輪詢，未變更時回傳 `304`；內容從本機輸出檔讀取與快取最多 2 秒。下載只提供該類型的兩份 Markdown，檔名及內容標示「目前版本」、擷取時間與版本雜湊。即使錄音停止，分享仍持續，直到手動關閉或主控服務結束。補做總結或重跑辨識未必更新原場次的 phase，因此**所有下載**一律標示目前版本，避免誤稱最終版。關閉會立即撤銷邀請碼與訪客憑證；重新開啟產生新連結。記憶體中的分享狀態不跨主控程序重啟保留。

開啟分享時可勾選「同時分享錄音（訪客可播放原始音訊）」，**會議預設勾選、課堂預設不勾選**，使用者可手動取消或開啟；切換選取場次的類型時重新套用預設值。同類型場次間切換保留手動選擇。分享中依實際分享狀態顯示且無法修改；要變更需先關閉再重新開啟。原始錄音可能包含旁人聲音與未轉錄區段，勾選前請確認有權分享。開啟後訪客能取得整份原始音訊，逐句播放只是閱讀頁的操作方式，不能限制訪客另行保存錄音；已取得的音訊無法遠端收回。未勾選時只分享文字，音訊端點固定回 `404`。

有可用錄音時，閱讀頁顯示共用的原始錄音播放器，行首為 `` `HH:MM:SS` `` 的逐字稿行提供播放鈕，從該時間開始並在下一句時間暫停，最後一句播到結尾。帶發言者逐字稿的 `[HH:MM:SS.mmm–HH:MM:SS.mmm] Sxx: …` 行則從該行開始時間播放，在該行自己的結束時間暫停（包含最後一行），不使用下一行時間，因為發言區段可能重疊。其他格式、分段標題與未轉錄標記保留純文字；逐字稿內容只透過 DOM API 建立文字節點。錄音持續變長且選取時間超過已載入的長度時，播放器以新的版本 query 重新載入再跳轉；文字更新及原逐字稿切換成帶發言者逐字稿時，不會重建播放器、變更音訊 src 或打斷播放。瀏覽器不支援的匯入格式會提示播放失敗，不提供轉碼。

錄音進行中，若已勾選分享錄音且有唯一可用的 `recording_*.ogg`，閱讀頁另顯示「收聽現場」切換鈕與「現場音訊約延遲數秒」說明。按下後用獨立音訊元素連線，每次以隨機 query 避免快取；再按一次會停止播放、移除音訊來源並斷線。開始收聽現場會暫停原始錄音並取消待播放的句子；逐句回放或以原始錄音播放器開始播放會停止現場收聽。錄音結束、`live_audio` 變成 `false` 或失去分享連線時，閱讀頁會停止收聽並隱藏按鈕。串流播放失敗或結束時顯示「現場音訊中斷」與「重新連線」，只由訪客手動重連，不自動重試音訊。

現場收聽直接追蹤既有 Ogg Opus 錄音檔，不另行擷取或轉碼。先傳送 OpusHead、OpusTags 兩個完整 Ogg page，再從檔尾往前約 12,000 bytes（32 kbps 約 3 秒）處搜尋下一個 page 邊界，之後每約 0.5 秒檢查新增資料。page 長度依 [Ogg framing 的 segment table](https://www.xiph.org/ogg/doc/framing.html) 計算，只傳送完整 page，尚未寫完的尾端保留到後續輪詢。實際延遲還包含錄音寫檔、網路與瀏覽器緩衝，並非低於 1 秒的即時通話。分享關閉、訪客憑證撤銷／離線／逾時、停止允許分享錄音、phase 離開 `recording`、檔案消失／替換（device/inode 改變）／縮短或連續 30 秒沒有新增資料，皆會結束串流；用戶端斷線也會釋放檔案與串流席位。一般 snapshot 輪詢仍負責更新訪客的 30 秒在線租約。

瀏覽器相容性：Linux 麥克風錄音搭配 Chrome、Firefox 的現場播放與延遲量測**尚未實測**；停止錄音後串流結束、按鈕消失的實機行為也待人工驗證。Safari／iOS（含 iPhone Safari）播放 Ogg Opus 串流**尚未實測**，待 maintainer 以實機確認並在此補上結果；自動化測試使用合成 Ogg page 與模擬媒體 API，不能作為瀏覽器解碼相容性的證據。不支援時會顯示中斷提示，沒有替代格式或轉碼。Windows：**Not tested**，未派 Windows 測試站。

課堂只接受場次資料夾內唯一一個 `recording_*.ogg` 一般檔案；沒有保留錄音、以 `--file` 匯入而無此檔案、檔案數量不唯一或 symlink 都不提供音訊。會議有 `source.json` 時使用主控端既有的驗證規則，確認 `source_audio.<ext>` 是該場次內的一般檔案，拒絕 symlink；此可用性檢查不重新計算音檔雜湊。會議沒有 `source.json`（錄音進行中）時，沿用課堂規則，只接受該場次資料夾內唯一一個 `recording_*.ogg` 一般檔案；0 個、多個、symlink 或解析後位於該資料夾外都不提供音訊。既存但無效或為 symlink 的 `source.json` 不會退回使用錄音檔。錄音結束改名為 `source_audio.ogg` 並發布 metadata 的短暫空窗可回 `404`；閱讀頁會顯示錯誤，可再次點播放鈕重新載入，若快照暫時標示無音檔則於音檔恢復後重新顯示播放器。

資料在本機與分享服務的監聽介面傳輸；`0.0.0.0` 包含所有 IPv4 介面（含 VPN／公網介面，如有），實際可達範圍取決於本機路由與防火牆。沒有外部 CDN、雲端服務或執行時網路資源。分享使用一般 HTTP，適合受信任的內網；持有有效連結的人可填暱稱閱讀和下載，暱稱不是身分驗證。瀏覽器已取得的資料無法遠端收回。

主控頁會以本機 `ip -j -4 route show default` 與 `ip -j -4 addr show dev <interface>` 取得預設路由介面的 IPv4。多條路由優先採 metric 最小者，並優先使用該介面的 `prefsrc`。不使用 shell，也不向外部伺服器探測。沒有預設路由、沒有 `ip` 工具（例如部分 macOS／Windows 環境）或偵測失敗時，改由操作者手動填寫連結 IP。已開啟的分享不自動換連結；切換網路後請重新載入主控頁，確認 IP 並重新開啟分享。

監聽位址與連結位址分開：連結及 QR code 永遠使用可連線的 IPv4，不能使用 `0.0.0.0`。QR code 在主控前端本機產生 SVG，包含完整邀請碼，不呼叫任何外部 QR 服務。其他介面的實際本機 IP 也能搭配同一埠與邀請碼存取；仍驗證實際 socket 的目的 IP、Host 與同來源 Origin。`0.0.0.0` 僅代表 IPv4，不包含 IPv6。

## API 契約（v1）

主控服務：`GET /api/v1/sharing` 回傳 `{api_version, active, participants, session_id?, work_type?, share_audio?, url?, max_online?, bind_host?, advertise_host?, error?}`；active 時 `share_audio` 為布林值，表示操作者是否允許分享錄音，不代表已有可用音檔。`POST /api/v1/sharing/open` 的 JSON 為 `{session_id, host, port, advertise_host?, share_audio?}`；`share_audio` 是 strict boolean，省略時為 `false`，字串、數字與 `null` 都回 `422`。成功回傳同一狀態；已分享時為 `409 share_already_open`，不允許的 host 為 `400`（欄位型別／port 範圍驗證為 `422`），綁定失敗為 `409 share_bind_failed`。`POST /api/v1/sharing/close` 使用 JSON `{}` 並回傳關閉後狀態。這三個路由只供 loopback 主控 UI 使用。既有 `lec` CLI、`stop`／`stop_force` 檔案、phase 名稱與 `status.json` 等檔案契約沒有更動。

分享服務：`POST /share/v1/join` 接受 `{invitation, nickname}` 並設定訪客 cookie；`GET /share/v1/snapshot` 對課堂回傳 `{api_version, work_type:"lecture", course, phase, audio, live_audio, transcript, notes, version, version_label, captured_at, poll_seconds}`，對會議回傳同形狀但 `work_type:"meeting"` 且以 `speaker_transcript` 取代 `notes`。`audio` 僅在允許分享錄音且有可用音檔時為 `true`；`live_audio` 是布林值，僅在允許分享錄音、phase 為 `recording` 且有唯一可用錄音檔時為 `true`。兩者皆納入 ETag，因此錄音檔可用性或現場收聽狀態變更後會在快取更新時通知訪客。`version` 仍是文字內容的版本雜湊。可帶 `If-None-Match` 得到 `304`。`GET /share/v1/download/transcript` 供兩類使用；`/notes` 僅課堂、`/speaker-transcript` 僅會議，另一類回 `404`。`POST /share/v1/leave` 使用 JSON `{}` 並標記離線。除了加入外，內容端點都需要訪客 cookie。`401 join_required`、`403 invalid_invitation`、`409 share_full`、`410 share_closed` 皆以 `{error:{code,message}}` 回傳（已停止監聽時，舊連結直接連線失敗）。下載／快照不包含輸出資料夾路徑或其他場次 ID。

`GET /share/v1/audio` 同樣需要訪客 cookie（缺少時回 `401 join_required`）；未允許分享錄音或找不到可用錄音時回 `404`。成功回傳原始音檔（`200`），支援 HTTP Range（`206`），`Content-Type` 依副檔名推定，不加帶檔名的 `Content-Disposition`，標頭及錯誤內容不揭露本機檔名、路徑或場次 ID。query 可攜帶版本以重新載入成長中的錄音，不改變認證要求。

`GET /share/v1/audio/live` 需要相同訪客 cookie（缺少時回 `401 join_required`），權限沿用 `share_audio`，沒有新增設定。未允許分享錄音、phase 不是 `recording`、找不到唯一一般錄音檔（含 0 個、多個、目錄、symlink、解析後不在該場次資料夾內），或尚無完整的兩個 Opus 檔頭 page 時回 `404`。課堂與會議都只使用該場次的 `recording_*.ogg`，不將已發布的 `source_audio.*` 當成現場來源。成功回 `200 audio/ogg`，HTTP/1.1 使用 chunked、無 `Content-Length`，不支援 Range（忽略 Range 標頭，仍回完整即時串流 `200`），且不揭露檔名、路徑或場次 ID。同一訪客憑證同時最多一條串流，第二條回 `409 live_audio_busy`，不取代第一條；原連線停止或斷線、席位釋放後才能重連。不同分頁共用 cookie，因此也共用此限制。

分享服務的 CSP 為 `default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; media-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'`，沿用 `media-src 'self'` 允許同來源音訊。v1 API 新增上述 `live_audio` 欄位與現場音訊端點，保留 `share_audio`／`audio` 與既有欄位及行為；舊的 open 請求仍成功且不分享錄音。

新增 `GET /api/v1/sharing/network`（只限主控）：回傳 `{api_version, interface, advertise_host, error}`；偵測失敗仍回 `200`，IP 與介面為 `null` 並提示手動輸入。`host="0.0.0.0"` 開啟時可提供 `advertise_host`，未提供則重新偵測；沒有可用 IP 時回 `400 invalid_advertise_host`，不啟動監聽。具體 `host` 的既有請求仍有效，連結使用同一 IP；提供不同 `advertise_host` 會被拒絕。主控狀態新增 `bind_host` 與 `advertise_host`，既有欄位不變。
