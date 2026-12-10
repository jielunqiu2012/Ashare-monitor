"use client";
import { useMemo, useState } from "react";
import { fmt, fmtMoney, useApi } from "../lib/api";
import { Card, Chart, ErrorBox, Loading, Notes, PageHead, Pct } from "../components/ui";

export default function Review() {
  const { data, error } = useApi("/review?days=30", { withDate: false });
  const [day, setDay] = useState<string | null>(null);
  const option = useMemo(() => {
    const rows = data?.rows || [];
    return { tooltip: { trigger: "axis" }, legend: { top: 0 }, grid: { left: 50, right: 56, top: 36, bottom: 28 }, xAxis: { type: "category", data: rows.map((r: any) => r.date.slice(5)) },
      yAxis: [{ type: "value", name: "家数/分" }, { type: "value", name: "成交额(亿)" }],
      series: [{ name: "情绪评分", type: "line", data: rows.map((r: any) => r.emotion), itemStyle: { color: "#d6322a" } }, { name: "涨停", type: "bar", data: rows.map((r: any) => r.limit_up), itemStyle: { color: "rgba(214,50,42,.45)" } },
        { name: "跌停", type: "bar", data: rows.map((r: any) => r.limit_down), itemStyle: { color: "rgba(18,161,80,.55)" } }, { name: "炸板", type: "bar", data: rows.map((r: any) => r.broken), itemStyle: { color: "rgba(150,150,150,.5)" } },
        { name: "两市成交额(亿)", type: "line", yAxisIndex: 1, data: rows.map((r: any) => (r.amount ? +(r.amount / 1e8).toFixed(0) : null)), itemStyle: { color: "#1d4ed8" } }] };
  }, [data]);
  return (
    <>
      <PageHead title="历史复盘" desc="按日回看情绪、涨跌停、成交额；点击某一行查看当日详情" />
      {error && <ErrorBox msg={error} />}
      {!data && !error && <Loading />}
      {data && (
        <>
          <Notes items={[data.note]} />
          <Card title="近 30 个交易日趋势"><Chart option={option} height={320} /></Card>
          <Card title="逐日数据">
            <div className="tablewrap"><table className="t"><thead><tr><th className="l">日期</th><th>上证涨跌</th><th>两市成交额</th><th>上涨</th><th>下跌</th><th>涨停</th><th>跌停</th><th>炸板</th><th>情绪</th><th>覆盖率</th></tr></thead>
              <tbody>{[...data.rows].reverse().map((r: any) => (
                <tr key={r.date} onClick={() => setDay(r.date)} style={{ cursor: "pointer" }}>
                  <td className="l">{r.date}</td><td><Pct v={r.sh_pct} /></td><td>{fmtMoney(r.amount)}</td><td className="up">{r.up ?? "—"}</td><td className="down">{r.down ?? "—"}</td>
                  <td className="up">{r.limit_up ?? "—"}</td><td className="down">{r.limit_down ?? "—"}</td><td>{r.broken ?? "—"}</td><td>{r.emotion == null ? "—" : `${r.emotion} ${r.emotion_level}`}</td><td>{r.coverage == null ? "—" : `${fmt(r.coverage * 100, 0)}%`}</td>
                </tr>))}</tbody></table></div>
          </Card>
        </>
      )}
      {day && <DayDrawer date={day} onClose={() => setDay(null)} />}
    </>
  );
}

function DayDrawer({ date, onClose }: { date: string; onClose: () => void }) {
  const { data, error } = useApi(`/review/day?date_=${date}`, { withDate: false });
  return (
    <>
      <div className="mask" onClick={onClose} />
      <aside className="drawer">
        <div className="row" style={{ justifyContent: "space-between" }}><h2 style={{ margin: 0 }}>{date} 当日详情</h2><button className="btn" onClick={onClose}>关闭</button></div>
        {error && <ErrorBox msg={error} />}
        {!data && !error && <Loading />}
        {data && (
          <>
            <Card title="情绪评分">{data.emotion ? <><b style={{ fontSize: 28 }}>{data.emotion.score ?? "不可用"}</b> {data.emotion.level} <div className="muted small">{data.emotion.note}</div>
              {data.emotion.components.map((c: any) => <div key={c.key} className="small">{c.name}：{c.available ? `${fmt(c.score, 1)}/${c.weight}` : <span className="tag warn">缺失：{c.missing_reason}</span>}</div>)}</> : <span className="muted">无评分</span>}</Card>
            <Card title="涨停池（按连板）">{data.limit_up ? <div className="tablewrap"><table className="t"><thead><tr><th className="l">代码</th><th className="l">名称</th><th>连板</th><th className="l">行业</th><th>首封</th></tr></thead><tbody>{data.limit_up.map((r: any) => <tr key={r.code}><td className="l">{r.code}</td><td className="l">{r.name}</td><td>{r.consecutive_days ?? 1}</td><td className="l">{r.industry}</td><td>{r.first_time}</td></tr>)}</tbody></table></div> : <span className="muted">不可用（供应商仅保留约 30 个交易日）</span>}</Card>
            <Card title="行业板块">{data.sectors_top.length ? <div className="grid g2"><div>{data.sectors_top.map((s: any) => <div key={s.name} className="row" style={{ justifyContent: "space-between" }}><span>{s.name}</span><Pct v={s.pct_chg} /></div>)}</div><div>{data.sectors_bottom.map((s: any) => <div key={s.name} className="row" style={{ justifyContent: "space-between" }}><span>{s.name}</span><Pct v={s.pct_chg} /></div>)}</div></div> : <span className="muted">无板块数据</span>}</Card>
          </>
        )}
      </aside>
    </>
  );
}
