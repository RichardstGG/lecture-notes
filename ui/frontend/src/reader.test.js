import { readFileSync } from "node:fs";
import { resolve } from "node:path";
const html = readFileSync(resolve(process.cwd(), "../backend/share_static/index.html"), "utf8");
const script = readFileSync(resolve(process.cwd(), "../backend/share_static/reader.js"), "utf8");
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
const snapshot = {
  course: "測試課", captured_at: "2026-10-02T12:00:00Z",
  transcript: { content: '<img src="https://external.invalid/tracker">' }, notes: { content: "初步筆記" },
};
const response = (data, status = 200) => new Response(JSON.stringify(data), { status });
async function flush() { for (let i = 0; i < 15; i++) await Promise.resolve(); }

describe("independent reader", () => {
  beforeEach(() => {
    vi.useFakeTimers(); document.body.innerHTML = html;
    vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
    vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {});
    vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue();
  });
  afterEach(() => { vi.clearAllTimers(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); document.body.innerHTML = ""; });
  it("requires joining, renders safe text, updates and clears revoked content", async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response({ error: { message: "請加入" } }, 401));
    vi.stubGlobal("fetch", fetch);
    vi.stubGlobal("location", { hash: "#invite" });
    new Function(script)();
    await flush();
    expect(document.getElementById("reader").hidden).toBe(true);
    document.getElementById("nickname").value = "小明";
    fetch.mockResolvedValueOnce(response({ joined: true })).mockResolvedValueOnce(response(snapshot));
    document.getElementById("join-form").dispatchEvent(new Event("submit", { cancelable: true }));
    await flush();
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ invitation: "invite", nickname: "小明" });
    expect(document.getElementById("transcript").textContent).toBe(snapshot.transcript.content);
    expect(document.querySelector("img")).toBeNull();
    expect(document.getElementById("reader").hidden).toBe(false);
    expect(document.body.classList.contains("meeting")).toBe(false);
    expect(document.querySelectorAll(".documents > section:not([hidden])")).toHaveLength(2);
    expect(document.getElementById("secondary-heading").textContent).toBe("課堂筆記");
    expect(document.getElementById("secondary-download").getAttribute("href")).toBe("/share/v1/download/notes");
    expect(document.getElementById("speaker-download").hidden).toBe(true);
    fetch.mockResolvedValueOnce(response({ ...snapshot, notes: { content: "更新筆記" } }));
    await vi.advanceTimersByTimeAsync(2000);
    expect(document.getElementById("secondary").textContent).toBe("更新筆記");
    fetch.mockResolvedValueOnce(response({ error: { message: "已關閉" } }, 410));
    await vi.advanceTimersByTimeAsync(2000);
    expect(document.getElementById("reader").hidden).toBe(true);
    expect(document.getElementById("secondary").textContent).toBe("");
    expect(vi.getTimerCount()).toBe(0);
  });
  it("resumes cookies, retries network errors and leaves", async () => {
    const fetch = vi.fn().mockResolvedValueOnce(response(snapshot));
    vi.stubGlobal("fetch", fetch);
    new Function(script)();
    await flush();
    fetch.mockRejectedValueOnce(new TypeError("network"));
    await vi.advanceTimersByTimeAsync(2000);
    expect(vi.getTimerCount()).toBe(1);
    fetch.mockResolvedValueOnce(response(snapshot));
    await vi.advanceTimersByTimeAsync(2000);
    fetch.mockResolvedValueOnce(response({ left: true }));
    document.getElementById("leave").click();
    await flush();
    expect(document.getElementById("status").textContent).toBe("已離開分享。");
    expect(vi.getTimerCount()).toBe(0);
  });
  it("switches a meeting's single document to speakers without interrupting playback", async () => {
    const meeting = {
      ...snapshot, work_type: "meeting", course: "設計會議", notes: undefined,
      audio: true, version: "raw", transcript: { content: "`00:00:01` 大家好" },
      speaker_transcript: { content: "" },
    };
    const fetch = vi.fn().mockImplementation(() => Promise.resolve(response(meeting)));
    vi.stubGlobal("fetch", fetch);
    const audio = document.getElementById("audio");
    Object.defineProperty(audio, "readyState", { configurable: true, value: 1 });
    new Function(script)();
    await flush();
    const documentNode = document.getElementById("transcript");
    expect(document.body.classList.contains("meeting")).toBe(true);
    expect(document.querySelectorAll(".documents > section:not([hidden])")).toHaveLength(1);
    expect(document.getElementById("transcript-heading").textContent).toBe("即時逐字稿");
    expect(document.getElementById("transcript-hint").hidden).toBe(false);
    expect(document.getElementById("transcript-hint").textContent).toBe("會後辨識完成後，這裡會自動換成帶發言者逐字稿。");
    expect(document.getElementById("speaker-download").hidden).toBe(true);
    const firstButton = documentNode.querySelector("button");
    firstButton.click();
    await vi.advanceTimersByTimeAsync(2000);
    expect(documentNode.querySelector("button")).toBe(firstButton);
    const src = audio.src;
    vi.mocked(audio.pause).mockClear();
    vi.mocked(audio.load).mockClear();
    fetch.mockImplementation(() => Promise.resolve(response({ ...meeting, version: "speakers",
      speaker_transcript: { content: '[00:00:02.412–00:00:03.185] S02: <img src="evil">' },
    })));
    await vi.advanceTimersByTimeAsync(2000);
    expect(document.getElementById("transcript")).toBe(documentNode);
    expect(documentNode.textContent).toContain("S02");
    expect(document.querySelector("img")).toBeNull();
    expect(document.getElementById("transcript-heading").textContent).toBe("帶發言者逐字稿");
    expect(document.getElementById("transcript-hint").hidden).toBe(true);
    expect(document.querySelectorAll(".documents > section:not([hidden])")).toHaveLength(1);
    const downloads = documentNode.parentElement.querySelectorAll(".toolbar a:not([hidden])");
    expect(Array.from(downloads, (link) => link.getAttribute("href"))).toEqual([
      "/share/v1/download/transcript", "/share/v1/download/speaker-transcript",
    ]);
    expect(document.getElementById("audio")).toBe(audio);
    expect(audio.src).toBe(src);
    expect(audio.currentTime).toBe(1);
    expect(audio.pause).not.toHaveBeenCalled();
    expect(audio.load).not.toHaveBeenCalled();
  });

  it("plays each speaker interval to its own end even when the next interval overlaps", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response({
      ...snapshot, work_type: "meeting", audio: true,
      speaker_transcript: { content: [
        '[00:00:02.412–00:00:03.185] S02: <img src="evil">',
        "[00:00:02.800–00:00:04.250] S01: 重疊",
        "[01:02:03.004–01:02:05.006] S03: 最後一句",
        "[00:00:05.000] S02: 缺少結束時間",
        "[00:00:06.000–00:00:05.000] S02: 反向區間",
        "[00:60:00.000–00:60:01.000] S02: 無效時間",
        "[00:00:05.000–00:00:06.000] 沒有發言者",
      ].join("\n") },
    })));
    const audio = document.getElementById("audio");
    Object.defineProperty(audio, "readyState", { configurable: true, value: 1 });
    new Function(script)();
    await flush();
    const buttons = document.querySelectorAll("#transcript button");
    expect(buttons).toHaveLength(3);
    expect(buttons[0].getAttribute("aria-label")).toBe("播放 00:00:02.412 這一句");
    expect(document.querySelector("img")).toBeNull();
    for (const [index, start, end] of [[0, 2.412, 3.185], [1, 2.8, 4.25], [2, 3723.004, 3725.006]]) {
      buttons[index].click();
      expect(audio.currentTime).toBeCloseTo(start, 6);
      vi.mocked(audio.pause).mockClear();
      audio.currentTime = end - 0.001;
      audio.dispatchEvent(new Event("timeupdate"));
      expect(audio.pause).not.toHaveBeenCalled();
      audio.currentTime = end;
      audio.dispatchEvent(new Event("timeupdate"));
      expect(audio.pause).toHaveBeenCalledOnce();
    }
    expect(audio.play).toHaveBeenCalledTimes(3);
  });

  it("recovers from an audio error during recording publication on the next sentence attempt", async () => {
    const meeting = { ...snapshot, work_type: "meeting", audio: true, version: "v1",
      transcript: { content: "`00:00:01` 一句" } };
    const fetch = vi.fn().mockResolvedValue(response(meeting));
    vi.stubGlobal("fetch", fetch);
    const audio = document.getElementById("audio");
    Object.defineProperty(audio, "readyState", { configurable: true, value: 0 });
    new Function(script)();
    await flush();
    document.querySelector("#transcript button").click();
    const failedSrc = audio.src;
    Object.defineProperty(audio, "error", { configurable: true, value: { code: 4 } });
    audio.dispatchEvent(new Event("error"));
    expect(document.getElementById("audio-status").textContent).toContain("無法播放");
    fetch.mockResolvedValue(response({ ...meeting, version: "v2" }));
    await vi.advanceTimersByTimeAsync(2000);
    document.querySelector("#transcript button").click();
    expect(audio.src).not.toBe(failedSrc);
    expect(audio.src).toContain("?v=v2-");
    Object.defineProperty(audio, "error", { configurable: true, value: null });
    audio.dispatchEvent(new Event("loadedmetadata"));
    expect(audio.currentTime).toBe(1);
    expect(audio.play).toHaveBeenCalledOnce();
    fetch.mockResolvedValue(response({ ...meeting, audio: false }));
    await vi.advanceTimersByTimeAsync(2000);
    expect(document.getElementById("audio-player").hidden).toBe(true);
    fetch.mockResolvedValue(response(meeting));
    await vi.advanceTimersByTimeAsync(2000);
    expect(document.getElementById("audio")).toBe(audio);
    expect(document.getElementById("audio-player").hidden).toBe(false);
    expect(audio.getAttribute("src")).toBe("/share/v1/audio");
    document.querySelector("#transcript button").click();
    audio.dispatchEvent(new Event("loadedmetadata"));
    expect(audio.play).toHaveBeenCalledTimes(2);
  });

  it("toggles live audio with fresh URLs and makes sentence/native playback mutually exclusive", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response({ ...snapshot, audio: true, live_audio: true,
      transcript: { content: "`00:00:01` 一句" } })));
    const audio = document.getElementById("audio");
    const live = document.getElementById("live-audio");
    Object.defineProperty(audio, "readyState", { configurable: true, value: 1 });
    new Function(script)();
    await flush();
    const toggle = document.getElementById("live-toggle");
    expect(document.getElementById("live-player").hidden).toBe(false);
    expect(document.getElementById("live-player").textContent).toContain("現場音訊約延遲數秒");
    toggle.click();
    expect(toggle.getAttribute("aria-pressed")).toBe("true");
    expect(toggle.textContent).toBe("停止收聽");
    expect(live.src).toContain("/share/v1/audio/live?r=");
    expect(vi.mocked(audio.pause).mock.contexts).toContain(audio);
    const first = live.src;
    toggle.click();
    expect(live.hasAttribute("src")).toBe(false);
    expect(toggle.getAttribute("aria-pressed")).toBe("false");
    expect(vi.mocked(live.load).mock.contexts).toContain(live);
    toggle.click();
    expect(live.src).not.toBe(first);
    document.querySelector("#transcript button").click();
    expect(live.hasAttribute("src")).toBe(false);
    expect(toggle.getAttribute("aria-pressed")).toBe("false");
    expect(audio.currentTime).toBe(1);
    toggle.click();
    audio.dispatchEvent(new Event("play"));
    expect(live.hasAttribute("src")).toBe(false);
    expect(document.getElementById("live-status").textContent).toBe("");
  });

  it("shows interrupted live audio and reconnects only on a manual click", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(() => Promise.resolve(response({ ...snapshot, live_audio: true }))));
    new Function(script)();
    await flush();
    const live = document.getElementById("live-audio");
    const toggle = document.getElementById("live-toggle");
    for (const event of ["error", "ended"]) {
      toggle.click();
      const src = live.src;
      live.dispatchEvent(new Event(event));
      expect(document.getElementById("live-status").textContent).toBe("現場音訊中斷");
      expect(toggle.textContent).toBe("重新連線");
      expect(toggle.getAttribute("aria-pressed")).toBe("false");
      expect(live.hasAttribute("src")).toBe(false);
      vi.mocked(live.play).mockClear();
      await vi.advanceTimersByTimeAsync(10000);
      expect(live.play).not.toHaveBeenCalled();
      toggle.click();
      expect(live.src).not.toBe(src);
      expect(document.getElementById("live-status").textContent).toBe("");
      toggle.click();
    }
    vi.mocked(live.play).mockRejectedValueOnce(new Error("unsupported format"));
    toggle.click();
    await flush();
    expect(document.getElementById("live-status").textContent).toBe("現場音訊中斷");
  });

  it("stops and hides live audio when recording finishes, access is revoked, or the visitor leaves", async () => {
    const data = { ...snapshot, audio: true, live_audio: true };
    const fetch = vi.fn().mockResolvedValue(response(data));
    vi.stubGlobal("fetch", fetch);
    new Function(script)();
    await flush();
    const live = document.getElementById("live-audio");
    const toggle = document.getElementById("live-toggle");
    toggle.click();
    fetch.mockImplementation(() => Promise.resolve(response({ ...data, live_audio: false, phase: "finishing" })));
    await vi.advanceTimersByTimeAsync(2000);
    expect(document.getElementById("live-player").hidden).toBe(true);
    expect(live.hasAttribute("src")).toBe(false);
    expect(document.getElementById("audio-player").hidden).toBe(false);
    fetch.mockImplementation(() => Promise.resolve(response(data)));
    await vi.advanceTimersByTimeAsync(2000);
    toggle.click();
    fetch.mockResolvedValueOnce(response({ error: { message: "已關閉" } }, 410));
    await vi.advanceTimersByTimeAsync(2000);
    expect(live.hasAttribute("src")).toBe(false);
    expect(document.getElementById("live-player").hidden).toBe(true);
  });

  it("ignores a stale play rejection after live audio is stopped and restarted", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(() => Promise.resolve(response({ ...snapshot, live_audio: true }))));
    new Function(script)();
    await flush();
    const live = document.getElementById("live-audio");
    const toggle = document.getElementById("live-toggle");
    let reject;
    vi.mocked(live.play).mockImplementationOnce(() => new Promise((_resolve, fail) => { reject = fail; }));
    toggle.click();
    toggle.click();
    toggle.click();
    reject(new Error("old attempt"));
    await flush();
    expect(toggle.getAttribute("aria-pressed")).toBe("true");
    document.getElementById("leave").click();
    await flush();
    expect(live.hasAttribute("src")).toBe(false);
    expect(document.getElementById("live-player").hidden).toBe(true);
  });
});
