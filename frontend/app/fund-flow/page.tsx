"use client";
import { useState } from "react";
import { fmtMoney, useApi } from "../lib/api";
import { Card, DataStatus, ErrorBox, Loading, PageHead, Pct, Unavailable } from "../components/ui";

export default function FundFlow() {
  const [type, setType] = useState("industry");
  const [win, setWin] = useState(1);
  const [q, setQ] = useState("");
  const { data, error } = useApi(`/fund-flow?type=${type}&window=${win}`);
  const rows = (data?.rows || []).filter((r: any) => !q || r.name?.includes(q) || r.code?.includes(q));
  const names: any = { industry: "行业", concept: "概念", stock: "个股" };
  return (
    <>
      <PageHead title="资金流向" desc="同花顺/腾讯供应商口径估算，不是真实机构资金流入"
        actions={type === "stock" ? <button className="btn" onClick={() => (globalThis as any).__startRefresh?.("stock_flow")}>刷新个股资金流（约 2~3 分钟）</button> : null} />
      <div className="alert info">口径说明：{data?.caliber ?? "同花顺供应商口径：按其自有算法对大/中/小单估算的净额，不是真实机构资金流入"}</div>
      <div className="row" style={{ marginBottom: 8 }}>
        <div className="seg">{Object.keys(names).map((k) => <button key={k} className={type === k ? "on" : ""} onClick={() => setType(k)}>{names[k]}</button>)}</div>
        <div className="seg">{[1, 3, 5].map((w) => <button key={w} className={win === w ? "on" : ""} onClick={() => setWin(w)}>{w === 1 ? "当日" : `${w}日`}</button>)}</div>
        <input placeholder="搜索名称/代码" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {error && <ErrorBox msg={error} />}
      {!data && !error && <Loading />}
      {data && <DataStatus market={data.market} sources={data.sources} />}
      {data?.market_flow && <div className="muted small">全市场主力净流入（腾讯口径）：{fmtMoney(data.market_flow.net_inflow)}</div>}
      {data && !data.available && <Unavailable reason={data.reason} />}
      {data?.warning && <div className="alert warn">{data.warning}</div>}
      {data?.available && (
        <Card title={`${names[type]}资金流（共 ${data.total} 项${data.coverage_ratio != null && data.coverage_ratio < 1 ? `，覆盖率 ${(data.coverage_ratio * 100).toFixed(0)}%` : ""}）`}>
          <div className="tablewrap" style={{ maxHeight: 640, overflowY: "auto" }}>
            <table className="t">
              <thead><tr><th className="l">#</th><th className="l">名称</th><th>涨跌幅</th><th>流入</th><th>流出</th><th>净额</th></tr></thead>
              <tbody>
                {rows.map((r: any, i: number) => (
                  <tr key={r.code}>
                    <td className="l">{i + 1}</td><td className="l">{r.name}{type === "stock" && <span className="muted small"> {r.code}</span>}</td>
                    <td><Pct v={r.pct_chg} /></td><td>{fmtMoney(r.inflow)}</td><td>{fmtMoney(r.outflow)}</td>
                    <td className={r.net_inflow >= 0 ? "up" : "down"}><b>{fmtMoney(r.net_inflow)}</b></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </>
  );
}
