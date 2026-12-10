"use client";
import { useEffect, useRef } from "react";
import { fmtTime, fmtPct, upDown } from "../lib/api";

export function Card({ title, extra, children, style }: { title?: React.ReactNode; extra?: React.ReactNode; children: React.ReactNode; style?: React.CSSProperties }) {
  return (
    <section className="card" style={style}>
      {(title || extra) && <div className="cardhead"><h3>{title}</h3><div>{extra}</div></div>}
      {children}
    </section>
  );
}

export function PageHead({ title, desc, actions }: { title: string; desc?: string; actions?: React.ReactNode }) {
  return <div className="pagehead"><div><h1>{title}</h1>{desc && <p className="muted">{desc}</p>}</div><div className="row">{actions}</div></div>;
}

export function Loading() { return <div className="muted pad">加载中…</div>; }
export function ErrorBox({ msg }: { msg: string }) { return <div className="alert bad">加载失败：{msg}</div>; }
export function Unavailable({ reason }: { reason?: string | null }) { return <div className="alert warn">数据不可用：{reason || "原因未知"}</div>; }
export function Notes({ items }: { items?: (string | null | undefined)[] }) {
  const xs = (items || []).filter(Boolean) as string[];
  return xs.length ? <ul className="notes">{xs.map((n, i) => <li key={i}>{n}</li>)}</ul> : null;
}

export function DataStatus({ market, sources }: { market?: any; sources?: any[] }) {
  if (!market) return null;
  return (
    <div className="datastatus">
      <span className="tag">交易日 {market.trade_date}</span>
      <span className={`tag ${market.phase === "intraday" ? "warn" : "ok"}`}>{market.phase_label}</span>
      {(sources || []).map((s, i) => (
        <span key={i} className="muted small">{s.name}：{s.source ?? "—"} | 数据时间 {s.as_of ? fmtTime(s.as_of) : "供应商未提供"} | 抓取 {s.fetched_at ? fmtTime(s.fetched_at) : "—"}</span>
      ))}
      {market.explanation && <div className="muted small w100">ⓘ {market.explanation}</div>}
    </div>
  );
}

export function Pct({ v, d = 2 }: { v: any; d?: number }) { return <span className={upDown(v)}>{fmtPct(v, d)}</span>; }

export function Stat({ label, value, sub, cls }: { label: string; value: React.ReactNode; sub?: React.ReactNode; cls?: string }) {
  return <div className="stat"><div className="muted small">{label}</div><div className={`big ${cls || ""}`}>{value}</div>{sub && <div className="small">{sub}</div>}</div>;
}

export function Chart({ option, height = 280 }: { option: any; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const inst = useRef<any>(null);
  useEffect(() => {
    let disposed = false;
    import("echarts").then((ec) => {
      if (disposed || !ref.current) return;
      inst.current = inst.current || ec.init(ref.current);
      inst.current.setOption(option, true);
    });
    const onResize = () => inst.current?.resize();
    window.addEventListener("resize", onResize);
    return () => { disposed = true; window.removeEventListener("resize", onResize); };
  }, [option]);
  useEffect(() => () => inst.current?.dispose(), []);
  return <div ref={ref} style={{ width: "100%", height }} />;
}

export const baseGrid = { left: 56, right: 24, top: 40, bottom: 28 };
export const legendTop = { top: 0 };
export function dateQ(date: string) { return date ? `date=${date}` : ""; }
