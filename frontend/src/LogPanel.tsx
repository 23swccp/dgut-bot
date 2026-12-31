import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { LogFeed } from "./logFeed";
import "./logs.css";

type Caller = (command: string, payload?: Record<string, unknown>) => Promise<Record<string, unknown> & { ok: boolean; error?: string }>;

export function LogPanel({ call, feed }: { call: Caller; feed: LogFeed }) {
  const live = useSyncExternalStore(feed.subscribe, feed.snapshot, feed.snapshot);
  const [paused, setPaused] = useState<string[] | null>(null);
  const follow = paused === null;
  const lines = paused ?? live.lines;
  const text = useMemo(() => lines.join("\n"), [lines]);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [report, setReport] = useState<{ path: string; count: number } | null>(null);
  const [message, setMessage] = useState("");
  const listRef = useRef<HTMLDivElement | null>(null);
  const autoScrollRef = useRef(true);
  async function reload() {
    setLoading(true);
    setMessage("");
    try {
      await feed.pull();
    } finally {
      setLoading(false);
    }
    autoScrollRef.current = true;
    if (!follow) setPaused(feed.snapshot().lines);
    listRef.current?.scrollTo(0, listRef.current.scrollHeight);
  }

  useEffect(() => {
    const target = listRef.current;
    if (target && follow && autoScrollRef.current) target.scrollTop = target.scrollHeight;
  }, [lines, follow]);

  async function exportReport() {
    setExporting(true);
    const result = await call("export_log_report", {});
    setExporting(false);
    if (!result.ok) { setMessage(String(result.error || "导出失败")); return; }
    const info = result.report as { path: string; count: number } | undefined;
    if (info) { setReport(info); setMessage(""); }
  }

  async function openReport() {
    if (!report) return;
    const result = await call("open_log", { path: report.path });
    setMessage(result.ok ? "" : String(result.error || "无法打开导出文件"));
  }

  return <section className="settings-page log-page">
    <div className="page-intro"><div><h2>运行日志</h2></div></div>
    <div className="settings-surface">
      <article className="card log-card">
        <div className="log-actions">
          <button type="button" className={`secondary compact ${follow ? "on" : ""}`} aria-pressed={follow} disabled={loading} onClick={() => {
            autoScrollRef.current = true;
            setPaused(follow ? lines : null);
          }}>{follow ? "跟随中" : "已暂停"}</button>
          <button type="button" className="secondary compact" disabled={loading} onClick={() => void reload()}>{loading ? "刷新中…" : "刷新"}</button>
          <button type="button" className="primary compact" disabled={exporting} onClick={() => void exportReport()}>{exporting ? "导出中…" : "导出日志"}</button>
        </div>
        <p className="log-summary">
          最近 {lines.length} 条 · 仅保留本次运行记录，关闭程序后清空{report ? ` · 已导出 ${report.count} 条` : ""}
          {message && <span className="log-error"> · {message}</span>}
          {live.error && <span className="log-error"> · {live.error}</span>}
          {report && <button type="button" className="link-button" onClick={() => void openReport()}>打开导出文件</button>}
          {report && <code className="log-report-path">{report.path}</code>}
        </p>
        <div className="log-list" ref={listRef} onScroll={event => {
          const target = event.currentTarget;
          autoScrollRef.current = target.scrollHeight - target.scrollTop - target.clientHeight < 48;
        }} aria-label="运行日志">
          {lines.length ? <pre>{text}</pre> : <div className="log-empty">暂无日志。</div>}
        </div>
      </article>
    </div>
  </section>;
}
