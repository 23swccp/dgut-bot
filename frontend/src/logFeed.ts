import type { CourseEvent } from "./courseObservability";

type Batch = { ok: boolean; events?: CourseEvent[]; latestSeq?: number; error?: string };
export type LogFeed = ReturnType<typeof createLogFeed>;

// 与签到共用一个游标。日志页卸载时保留原文，不保留事件中的页面和业务数据。
export function createLogFeed(read: (afterSeq: number) => Promise<Batch>, onGeneral: (events: CourseEvent[]) => void) {
  let cursor = 0;
  let current = { lines: [] as string[], error: "" };
  let pending: Promise<void> | undefined;
  const listeners = new Set<() => void>();

  async function update() {
    let result: Batch;
    try {
      result = await read(cursor);
    } catch (error) {
      result = { ok: false, error: String(error) };
    }
    const error = result.ok ? "" : result.error || "日志读取失败";
    const latest = result.ok ? result.latestSeq ?? cursor : cursor;
    const restarted = latest < cursor;
    const events = result.ok && !restarted ? result.events ?? [] : [];
    cursor = restarted ? 0 : latest;
    if (!events.length && !restarted && current.error === error) return;
    const general = events.filter(event => event.category === "general");
    if (general.length) onGeneral(general);
    const lines = restarted ? [] : current.lines;
    current = { lines: events.length ? lines.concat(events.map(event => event.message)).slice(-4000) : lines, error };
    listeners.forEach(notify => notify());
  }

  return {
    snapshot: () => current,
    subscribe(notify: () => void) {
      listeners.add(notify);
      return () => { listeners.delete(notify); };
    },
    pull() {
      pending ??= update().finally(() => { pending = undefined; });
      return pending;
    },
  };
}
