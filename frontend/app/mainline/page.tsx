"use client";
import { Fragment, useState } from "react";
import { fmt, fmtMoney, useApi } from "../lib/api";
import { Card, DataStatus, ErrorBox, Loading, Notes, PageHead, Pct, Unavailable } from "../components/ui";

export default function Mainline() {
  const { data, error } = useApi("/mainline");
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <PageHead title="主线识别" desc="行业板块强度评分（可配置权重，附因子明细）" />
      {error && <ErrorBox msg={error} />}
      {!data && !error && <Loading />}
      {data && <DataStatus market={data.market} sources={data.sources} />}
      {data && !data.available && <Unavailable reason={data.reason} />}
      {data?.available && (
        <>
          <Notes items={data.notes} />
          <div className="grid g2">
            <Card title="新晋强势 / 退潮">
              {data.trend.available ? (
                <>
                  <div><b>新晋强势：</b>{data.trend.emerging.length ? data.trend.emerging.map((n: string) => <span key={n} className="tag hot">{n}</span>) : <span className="muted">无</span>}</div>
                  <div style={{ marginTop: 6 }}><b>退潮：</b>{data.trend.fading.length ? data.trend.fading.map((n: string) => <span key={n} className="tag ok">{n}</span>) : <span className="muted">无</span>}</div>
                </>
              ) : <Unavailable reason={data.trend.reason} />}
            </Card>
            <Card title="评分权重与公式">
              {data.weights.map((w: any) => <div key={w.key} className="small"><b>{w.name} {w.weight * 100}%</b>：<span className="muted">{w.formula}</span></div>)}
            </Card>
          </div>
          <Card title={`行业板块排名（共 ${data.rows.length}，历史 ${data.history_days} 个交易日）`}>
            <div className="tablewrap" style={{ maxHeight: 680, overflowY: "auto" }}>
              <table className="t"><thead><tr><th>#</th><th className="l">板块</th><th>评分</th><th>覆盖率</th><th>涨跌幅</th><th>3日</th><th>5日</th><th>成交额</th><th>净流入(供应商)</th><th>上涨/下跌</th><th>成交占比变化</th></tr></thead>
                <tbody>{data.rows.map((r: any) => (
                  <Fragment key={r.name}>
                    <tr onClick={() => setOpen(open === r.name ? null : r.name)} style={{ cursor: "pointer" }}>
                      <td>{r.rank}</td><td className="l"><b>{r.name}</b></td><td><b>{r.score ?? "—"}</b></td><td>{fmt(r.coverage * 100, 0)}%</td><td><Pct v={r.pct_chg} /></td><td><Pct v={r.ret3} /></td><td><Pct v={r.ret5} /></td>
                      <td>{fmtMoney(r.amount)}</td><td className={r.net_inflow >= 0 ? "up" : "down"}>{fmtMoney(r.net_inflow)}</td><td>{r.up ?? "—"}/{r.down ?? "—"}</td><td><Pct v={r.share_change == null ? null : r.share_change * 100} d={1} /></td>
                    </tr>
                    {open === r.name && (
                      <tr><td colSpan={11} className="l" style={{ textAlign: "left", background: "#fafbfc" }}>
                        {Object.values(r.detail).map((d: any) => <span key={d.name} style={{ marginRight: 16 }}>{d.name}（权重{d.weight * 100}%）：{d.available ? <b>{d.value}</b> : <span className="tag warn">缺失</span>}</span>)}
                      </td></tr>
                    )}
                  </Fragment>
                ))}</tbody></table>
            </div>
          </Card>
        </>
      )}
    </>
  );
}
