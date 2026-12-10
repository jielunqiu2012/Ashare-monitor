"use client";
import Link from "next/link";
import { fmt, fmtMoney, fmtPct, useApi } from "./lib/api";
import { Card, DataStatus, ErrorBox, Loading, Notes, PageHead, Pct, Stat, Unavailable } from "./components/ui";

export default function Overview() {
  const { data, error, loading, reload } = useApi("/overview");
  const m = data?.market;
  return (
    <>
      <PageHead title="市场总览" desc="指数、沪深两市成交额（同刻对比）、涨跌家数、涨跌停与板块强弱" actions={<button className="btn" onClick={reload}>重新读取</button>} />
      {error && <ErrorBox msg={error} />}
      {!data && !error && <Loading />}
      {data && !data.available && <Unavailable reason={data.reason} />}
      {data?.available && (
        <>
          <DataStatus market={m} sources={data.sources} />
          <div className="grid g6">
            {data.indexes.map((x: any) => (
              <Card key={x.code}>
                <div className="muted small">{x.name}</div>
                <div className={`big ${x.pct_chg > 0 ? "up" : x.pct_chg < 0 ? "down" : ""}`} style={{ fontSize: 22, fontWeight: 700 }}>{fmt(x.close)}</div>
                <div className="small"><Pct v={x.pct_chg} /> <span className="muted">成交 {fmtMoney(x.amount)}</span></div>
              </Card>
            ))}
          </div>
          <div className="grid g3">
            <Card title="市场情绪" extra={<Link href="/emotion">详情 →</Link>}>
              {data.emotion?.score != null ? (
                <>
                  <div className="score">{data.emotion.score}<span style={{ fontSize: 18, marginLeft: 8 }}>{data.emotion.level}</span></div>
                  <div className="muted small">{data.emotion.note}</div>
                </>
              ) : <Unavailable reason={data.emotion?.note || "尚未计算，请刷新"} />}
            </Card>
            <Card title="沪深两市成交额">
              {data.turnover.available ? (
                <>
                  <div className="big" style={{ fontSize: 26, fontWeight: 700 }}>{fmtMoney(data.turnover.amount)}</div>
                  <div className="muted small">上证指数 + 深证综指{data.turnover.partial ? "（盘中累计）" : "（全天）"}</div>
                  <div style={{ marginTop: 6 }}>
                    <b>同刻对比：</b>
                    {data.turnover.same_time.label ? <><Pct v={data.turnover.same_time.change_pct} /> <span className="muted small">{data.turnover.same_time.label}（{fmtMoney(data.turnover.same_time.today)} vs {fmtMoney(data.turnover.same_time.prev)}）</span></> : <span className="muted">不可用：{data.turnover.same_time.reason}</span>}
                  </div>
                  <div><b>同比去年同日：</b>{data.turnover.yoy.available ? <><Pct v={data.turnover.yoy.change_pct} /> <span className="muted small">vs {data.turnover.yoy.date} {fmtMoney(data.turnover.yoy.amount)}</span></> : <span className="muted">不可用：{data.turnover.yoy.reason}</span>}</div>
                </>
              ) : <Unavailable reason={data.turnover.reason} />}
            </Card>
            <Card title="涨跌家数（含北交所）">
              {data.breadth.available ? (
                <>
                  <div className="row" style={{ justifyContent: "space-between" }}><b className="up">上涨 {data.breadth.up}</b><span className="muted">平 {data.breadth.flat} / 停牌 {data.breadth.suspended}</span><b className="down">下跌 {data.breadth.down}</b></div>
                  <div className="bar" style={{ margin: "8px 0" }}><i style={{ width: `${(data.breadth.up / (data.breadth.up + data.breadth.down)) * 100}%`, background: "var(--up)" }} /><i style={{ flex: 1, background: "var(--down)" }} /></div>
                  <div className="muted small">上涨占比（不含平盘）{fmt((data.breadth.up / (data.breadth.up + data.breadth.down)) * 100, 1)}%；停牌不计入。</div>
                </>
              ) : <Unavailable reason={data.breadth.reason} />}
            </Card>
          </div>
          <div className="grid g2">
            <Card title="涨停 / 跌停 / 炸板">
              <div className="row" style={{ gap: 28 }}>
                <Stat label="涨停" value={data.pools.limit_up ?? "—"} cls="up" />
                <Stat label="跌停" value={data.pools.limit_down ?? "—"} cls="down" />
                <Stat label="炸板" value={data.pools.broken ?? "—"} />
                <Stat label="最高连板" value={data.streak ? `${data.streak.max}板` : "—"} sub={data.streak?.names?.join("、")} />
              </div>
              {data.pools.reason && <div className="muted small">{data.pools.reason}</div>}
            </Card>
            <Card title="行业板块" extra={<Link href="/mainline">主线识别 →</Link>}>
              {data.sectors ? (
                <div className="grid g2">
                  <div>{data.sectors.top.map((s: any) => <div key={s.name} className="row" style={{ justifyContent: "space-between" }}><span>{s.name}</span><Pct v={s.pct_chg} /></div>)}</div>
                  <div>{data.sectors.bottom.map((s: any) => <div key={s.name} className="row" style={{ justifyContent: "space-between" }}><span>{s.name}</span><Pct v={s.pct_chg} /></div>)}</div>
                </div>
              ) : <Unavailable reason="无行业板块数据" />}
            </Card>
          </div>
          {data.market_flow && (
            <Card title="全市场主力净流入（腾讯口径）">
              <b className={data.market_flow.net_inflow >= 0 ? "up" : "down"}>{fmtMoney(data.market_flow.net_inflow)}</b>
              <div className="muted small">{data.market_flow.caliber}</div>
            </Card>
          )}
          <Notes items={[m.phase === "intraday" ? "盘中数据为刷新时刻的累计值，成交额只与前一交易日同一时刻比较。" : null, "个人决策辅助，不构成投资建议。"]} />
        </>
      )}
    </>
  );
}
