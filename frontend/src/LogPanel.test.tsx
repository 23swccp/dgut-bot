import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { LogPanel } from "./LogPanel";
import { createLogFeed } from "./logFeed";
import type { CourseEvent } from "./courseObservability";

const noop = async () => ({ ok: true });
const empty = createLogFeed(noop, () => {});
function event(seq: number, message = String(seq)): CourseEvent {
  return { seq, message, time: "2026-12-31", category: "debug", level: "warning",
    sessionId: "session", code: "DEBUG_LOG", page: {}, data: {} };
}

describe("log page", () => {
  it("shows the complete log with only follow, refresh and export controls", () => {
    const html = renderToStaticMarkup(<LogPanel call={noop} feed={empty} />);
    expect(html).toContain("运行日志");
    expect(html).toContain("跟随中");
    expect(html).toContain("刷新");
    expect(html).toContain("导出日志");
    expect(html).toContain("仅保留本次运行记录，关闭程序后清空");
  });

  it("has no filter controls and no subtitle", () => {
    const html = renderToStaticMarkup(<LogPanel call={noop} feed={empty} />);
    for (const gone of ["全部级别", "搜索内容或事件码", "log-chip", "签到、刷课"]) {
      expect(html).not.toContain(gone);
    }
  });

  it("shows an empty state when there are no cached messages", () => {
    const html = renderToStaticMarkup(<LogPanel call={noop} feed={empty} />);
    expect(html).toContain("暂无日志");
  });

  it("renders cached raw text on every mount without fetching or adding labels", async () => {
    let reads = 0;
    const feed = createLogFeed(async () => {
      reads++;
      return { ok: true, latestSeq: 2, events: [event(1, "[刷课] 原文"), event(2, "  <test>\n  detail")] };
    }, () => {});
    await feed.pull();
    for (let i = 0; i < 2; i++) {
      const html = renderToStaticMarkup(<LogPanel call={noop} feed={feed} />);
      expect(html).toContain("<pre>[刷课] 原文\n  &lt;test&gt;\n  detail</pre>");
      expect(html).not.toMatch(/DEBUG_LOG|警告|log-row|正在读取/);
    }
    expect(reads).toBe(1);
  });

  it("shares pending requests, keeps the latest 4000 messages and forwards only general events", async () => {
    const cursors: number[] = [];
    const forwarded: number[] = [];
    const feed = createLogFeed(async after => {
      cursors.push(after);
      const events = after ? [{ ...event(4001), category: "general" }] : Array.from({ length: 4000 }, (_, i) => event(i + 1));
      return { ok: true, latestSeq: after ? 4001 : 4000, events };
    }, events => forwarded.push(...events.map(e => e.seq)));
    await Promise.all([feed.pull(), feed.pull()]);
    const paused = feed.snapshot().lines;
    await feed.pull();
    expect(cursors).toEqual([0, 4000]);
    expect(forwarded).toEqual([4001]);
    expect(paused[0]).toBe("1");
    expect(feed.snapshot().lines).toHaveLength(4000);
    expect(feed.snapshot().lines[0]).toBe("2");
    expect(feed.snapshot().lines[3999]).toBe("4001");
  });

  it("can refresh after a rejected read", async () => {
    let attempts = 0;
    const feed = createLogFeed(async () => {
      if (!attempts++) throw new Error("offline");
      return { ok: true, latestSeq: 1, events: [event(1)] };
    }, () => {});
    await feed.pull();
    expect(feed.snapshot().error).toContain("offline");
    await feed.pull();
    expect(feed.snapshot()).toEqual({ lines: ["1"], error: "" });
  });

  it("keeps text through errors and resets the cursor after a backend restart", async () => {
    const batches = [
      { ok: true, events: [event(10)], latestSeq: 10 },
      { ok: false, error: "offline", latestSeq: 200 },
      { ok: true, events: [event(1)], latestSeq: 1 },
      { ok: true, events: [event(1)], latestSeq: 1 },
    ];
    const cursors: number[] = [];
    const feed = createLogFeed(async cursor => {
      cursors.push(cursor);
      return batches.shift()!;
    }, () => {});
    await feed.pull();
    await feed.pull();
    expect(feed.snapshot()).toEqual({ lines: ["10"], error: "offline" });
    await feed.pull();
    expect(feed.snapshot().lines).toEqual([]);
    await feed.pull();
    expect(cursors).toEqual([0, 10, 10, 0]);
    expect(feed.snapshot()).toEqual({ lines: ["1"], error: "" });
  });
});
