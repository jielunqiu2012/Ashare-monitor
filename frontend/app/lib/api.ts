"use client";
import { useCallback, useContext, useEffect, useState } from "react";
import { AppCtx } from "../components/Shell";

async function req(method: string, path: string, body?: any) {
  const r = await fetch(`/api${path}`, { method, headers: body ? { "content-type": "application/json" } : undefined, body: body ? JSON.stringify(body) : undefined, cache: "no-store" });
  if (!r.ok) {
    let msg = `${r.status}`;
    try { const j = await r.json(); msg = j.detail ? (typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail)) : msg; } catch {}
    throw new Error(msg);
  }
  return r.json();
}
export const api = (p: string) => req("GET", p);
export const post = (p: string, b?: any) => req("POST", p, b ?? {});
export const put = (p: string, b?: any) => req("PUT", p, b ?? {});
export const del = (p: string) => req("DELETE", p);

export function useApi<T = any>(path: string | null, opts: { withDate?: boolean } = { withDate: true }) {
  const { version, date } = useContext(AppCtx);
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [tick, setTick] = useState(0);
  const full = path && (opts.withDate !== false && date ? `${path}${path.includes("?") ? "&" : "?"}date=${date}` : path);
  useEffect(() => {
    if (!full) return;
    let alive = true;
    setLoading(true);
    api(full).then((d) => { if (alive) { setData(d); setError(null); } }).catch((e) => { if (alive) setError(String(e.message || e)); }).finally(() => alive && setLoading(false));
    return () => { alive = false; };
  }, [full, version, tick]);
  const reload = useCallback(() => setTick((x) => x + 1), []);
  return { data, error, loading, reload };
}

export const fmt = (v: any, d = 2) => (v === null || v === undefined || Number.isNaN(v) ? "—" : Number(v).toLocaleString("zh-CN", { minimumFractionDigits: d, maximumFractionDigits: d }));
export const fmtPct = (v: any, d = 2) => (v === null || v === undefined ? "—" : `${Number(v) > 0 ? "+" : ""}${Number(v).toFixed(d)}%`);
export function fmtMoney(v: any) {
  if (v === null || v === undefined) return "—";
  const n = Number(v), a = Math.abs(n);
  if (a >= 1e12) return `${(n / 1e12).toFixed(2)}万亿`;
  if (a >= 1e8) return `${(n / 1e8).toFixed(2)}亿`;
  if (a >= 1e4) return `${(n / 1e4).toFixed(2)}万`;
  return n.toFixed(2);
}
export const fmtTime = (s?: string | null) => (s ? new Date(s).toLocaleString("zh-CN", { hour12: false, month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "—");
export const upDown = (v: any) => (v === null || v === undefined || Number(v) === 0 ? "" : Number(v) > 0 ? "up" : "down");
