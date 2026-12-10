"use client";
import { useEffect, useState } from "react";
import { del, fmt, fmtMoney, post, useApi } from "../lib/api";
import { Card, DataStatus, ErrorBox, Loading, Notes, PageHead, Pct } from "../components/ui";

export default function Watchlist() {
  const { data, error, reload } = useApi("/watchlist", { withDate: false });
  const [code, setCode] = useState("");
  const [group, setGroup] = useState("");
  const [gf, setGf] = useState("");
  const [hits, setHits] = useState<any[]>([]);
  const [msg, setMsg] = useState("");
  useEffect(() => {
    if (!code || /^\d{6}$/.test(code)) { setHits([]); return; }
    const t = setTimeout(() => fetch(`/api/stocks/search?q=${encodeURIComponent(code)}`).then((r) => r.json()).then((d) => setHits(d.rows || [])), 250);
    return () => clearTimeout(t);
  }, [code]);
  const add = async (c: string) => { try { await post("/watchlist", { code: c, group_name: group || null }); setCode(""); setMsg("已添加"); reload(); } catch (e: any) { setMsg(`添加失败：${e.message}`); } };
  const rows = (data?.rows || []).filter((r: any) => !gf || r.group === gf);
  return (
    <>
      <PageHead title="自选股" desc="自选分组、行情、资金流与异动提示" actions={<button className="btn" onClick={() => (globalThis as any).__startRefresh?.("global")}>刷新行情</button>} />
      <Card>
        <div className="formrow">
          <input placeholder="代码或名称，例如 600519 / 茅台" value={code} onChange={(e) => setCode(e.target.value)} style={{ width: 240 }} />
          {hits.length > 0 && <select value="" onChange={(e) => e.target.value && add(e.target.value)}><option value="">选择匹配项并添加…</option>{hits.map((h) => <option key={h.code} value={h.code}>{h.code} {h.name}</option>)}</select>}
          <input placeholder="分组" value={group} onChange={(e) => setGroup(e.target.value)} style={{ width: 120 }} />
          <button className="btn primary" disabled={!/^\d{6}$/.test(code)} onClick={() => add(code)}>添加</button>
          <span className="muted small">{msg}</span>
        </div>
      </Card>
      {error && <ErrorBox msg={error} />}
      {!data && !error && <Loading />}
      {data && <DataStatus market={data.market} />}
      {data && (
        <Card title={`自选股（${rows.length}）`} extra={<div className="seg"><button className={!gf ? "on" : ""} onClick={() => setGf("")}>全部</button>{data.groups.map((g: string) => <button key={g} className={gf === g ? "on" : ""} onClick={() => setGf(g)}>{g}</button>)}</div>}>
          <div className="tablewrap"><table className="t"><thead><tr><th className="l">代码</th><th className="l">名称</th><th className="l">分组</th><th>现价</th><th>涨跌幅</th><th>成交额</th><th>换手率</th><th>量比</th><th>主力净流入(腾讯)</th><th>涨跌停幅度</th><th className="l">异动提示</th><th></th></tr></thead>
            <tbody>
              {rows.map((r: any) => (
                <tr key={r.id}>
                  <td className="l">{r.code}</td><td className="l">{r.name}{r.board && <span className="tag">{r.board}</span>}</td><td className="l">{r.group}</td>
                  {r.stale ? <td colSpan={6} className="l muted">无当日行情（未刷新或代码不存在），不显示旧价</td> : (
                    <><td>{r.quote.is_suspended ? "停牌" : fmt(r.quote.price, 2)}</td><td><Pct v={r.quote.pct_chg} /></td><td>{fmtMoney(r.quote.amount)}</td><td>{r.quote.turnover_rate == null ? "—" : `${fmt(r.quote.turnover_rate, 2)}%`}</td>
                      <td>{r.quote.volume_ratio == null ? "—" : fmt(r.quote.volume_ratio, 2)}</td><td className={r.quote.main_net_inflow >= 0 ? "up" : "down"}>{fmtMoney(r.quote.main_net_inflow)}</td></>
                  )}
                  <td>{r.limit_pct ? `${r.limit_pct}%` : "—"}</td>
                  <td className="l" style={{ whiteSpace: "normal" }}>{r.anomalies.map((a: any) => <span key={a.code} className={`tag ${a.level === "hot" ? "hot" : a.level === "bad" ? "ok" : a.level === "warn" ? "warn" : ""}`}>{a.text}</span>)}</td>
                  <td><button className="btn sm danger" onClick={async () => { await del(`/watchlist/${r.id}`); reload(); }}>移除</button></td>
                </tr>
              ))}
              {rows.length === 0 && <tr><td colSpan={12} className="muted">暂无自选股。</td></tr>}
            </tbody></table></div>
        </Card>
      )}
      <Notes items={data?.notes} />
    </>
  );
}
