"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useCallback, useEffect, useRef, useState } from "react";
import { NAV_ITEMS } from "../nav";
import { api, fmtTime, post } from "../lib/api";

export const AppCtx = createContext<{ version: number; date: string; state: any; bump: () => void }>({ version: 0, date: "", state: null, bump: () => {} });

export default function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const [version, setVersion] = useState(0);
  const [date, setDate] = useState("");
  const [state, setState] = useState<any>(null);
  const [dates, setDates] = useState<any[]>([]);
  const [job, setJob] = useState<any>(null);
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const wasRunning = useRef(false);
  const bump = useCallback(() => setVersion((v) => v + 1), []);

  const loadMeta = useCallback(() => {
    api("/state").then((d) => { setState(d.market); setErr(null); }).catch((e) => setErr(String(e.message || e)));
    api("/dates").then((d) => setDates(d.dates)).catch(() => {});
  }, []);
  useEffect(() => { loadMeta(); }, [loadMeta, version]);

  const poll = useCallback(async () => {
    try {
      const { job } = await api("/refresh/latest?module=global");
      const j2 = (await api("/refresh/latest")).job;
      const cur = j2 && (j2.status === "running" || j2.status === "pending") ? j2 : job;
      setJob(cur);
      const running = cur && (cur.status === "running" || cur.status === "pending");
      if (wasRunning.current && !running) bump();
      wasRunning.current = !!running;
    } catch {}
  }, [bump]);
  useEffect(() => { poll(); const t = setInterval(poll, 2500); return () => clearInterval(t); }, [poll]);

  const start = async (module = "global", stock_flow = false) => {
    try { const j = await post("/refresh", { module, stock_flow }); setJob(j); wasRunning.current = true; setOpen(true); } catch (e: any) { setErr(String(e.message)); }
  };
  useEffect(() => { (globalThis as any).__startRefresh = start; });

  const running = job && (job.status === "running" || job.status === "pending");
  return (
    <AppCtx.Provider value={{ version, date, state, bump }}>
      <header className="topbar">
        <div className="brand">A股市场监控</div>
        <nav className="nav">
          {NAV_ITEMS.map((n) => (
            <Link key={n.href} href={n.href} className={path === n.href ? "on" : ""}>{n.label}</Link>
          ))}
        </nav>
        <Link href="/status" className="statuslink">数据状态</Link>
      </header>
      <div className="statusbar">
        {state ? <span className={`pill ${state.state === "morning" || state.state === "afternoon" ? "live" : ""}`}>{state.label}</span> : <span className="pill">加载中</span>}
        <span className="muted">最近交易日 {state?.last_trade_date ?? "—"}</span>
        <span className="muted">上次刷新：{fmtTime(job?.finished_at || job?.started_at)}</span>
        <span className="grow" />
        <select value={date} onChange={(e) => setDate(e.target.value)} aria-label="日期选择">
          <option value="">最近交易日</option>
          {dates.map((d) => <option key={d.date} value={d.date}>{d.date}{d.has_data ? "" : "（无数据）"}</option>)}
        </select>
        <button className="btn primary" disabled={!!running} onClick={() => start("global")}>{running ? `刷新中 ${job.progress}%` : "刷新全部数据"}</button>
        {job && <button className="btn" onClick={() => setOpen((o) => !o)}>{open ? "收起" : "刷新详情"}</button>}
      </div>
      {err && <div className="alert bad">接口错误：{err}（后端不可用时页面不会展示旧数据冒充实时）</div>}
      {running && <div className="progress"><div style={{ width: `${job.progress}%` }} /></div>}
      {open && job && (
        <div className="jobpanel">
          <b>{job.label}：{{ pending: "排队中", running: "进行中", done: "完成", failed: "失败" }[job.status as string] ?? job.status}</b>
          {job.error && <div className="alert bad">{job.error}</div>}
          <ul>
            {(job.result?.modules || []).map((m: any) => (
              <li key={m.module}>
                <span className={`tag ${m.status === "ok" ? "ok" : m.status === "partial" ? "warn" : "bad"}`}>{m.status === "ok" ? "成功" : m.status === "partial" ? "部分" : "失败"}</span> {m.label}：{m.message}
                {m.notes?.map((n: string, i: number) => <div key={i} className="muted small">{n}</div>)}
              </li>
            ))}
          </ul>
          <div className="muted small">数据来源为公开接口，某模块不可用时页面会标注原因，不会用旧数据充当实时数据。</div>
        </div>
      )}
      <main className="page">{children}</main>
      <footer className="foot">个人决策辅助工具，不构成投资建议；数据来自免费公开接口，可能延迟或缺失，请以券商行情为准。</footer>
    </AppCtx.Provider>
  );
}
