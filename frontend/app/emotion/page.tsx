"use client";
import { useMemo } from "react";
import { fmt, useApi } from "../lib/api";
import { Card, Chart, DataStatus, ErrorBox, Loading, Notes, PageHead, Unavailable } from "../components/ui";

export default function Emotion() {
  const { data, error } = useApi("/emotion");
  const option = useMemo(() => {
    if (!data?.history) return {};
    const h = data.history;
    return {
      legend: { top: 0 }, tooltip: { trigger: "axis" }, grid: { left: 40, right: 36, top: 36, bottom: 28 },
      xAxis: { type: "category", data: h.map((x: any) => x.date.slice(5)) }, yAxis: { type: "value", min: 0, max: 100 },
      series: [{ name: "情绪评分", type: "line", smooth: true, data: h.map((x: any) => x.score), itemStyle: { color: "#d6322a" },
        markLine: { symbol: "none", label: { position: "end" }, data: [{ yAxis: 80, name: "极度活跃" }, { yAxis: 60, name: "偏强" }, { yAxis: 40, name: "分化" }, { yAxis: 20, name: "偏弱" }], lineStyle: { color: "#9ca3af", type: "dashed" } } },
        { name: "数据覆盖率(%)", type: "bar", data: h.map((x: any) => (x.coverage == null ? null : Math.round(x.coverage * 100))), itemStyle: { color: "rgba(29,78,216,.25)" } }],
    };
  }, [data]);
  return (
    <>
      <PageHead title="情绪周期" desc="综合评分及各分项的原始数据、权重、公式；缺失分项按有效权重归一化，不按 0 分计" />
      {error && <ErrorBox msg={error} />}
      {!data && !error && <Loading />}
      {data && <DataStatus market={data.market} sources={data.sources} />}
      {data && !data.available && <Unavailable reason={data.reason} />}
      {data?.available && (
        <div className="grid g2" style={{ gridTemplateColumns: "minmax(280px, 1fr) 2fr" }}>
          <Card title="情绪评分">
            <div className="score">{data.score}</div>
            <div style={{ fontSize: 20, margin: "6px 0" }}>{data.level}</div>
            <div className="muted small">数据覆盖率 {fmt((data.coverage || 0) * 100, 0)}%</div>
            {data.low_coverage && <div className="alert warn">覆盖率低于 60%，评分仅供参考</div>}
            <div className="muted small" style={{ marginTop: 8 }}>{data.note}</div>
            <hr />
            {data.levels.map((l: any) => <div key={l.range} className="small row" style={{ justifyContent: "space-between" }}><span>{l.range}</span><span>{l.label}</span></div>)}
          </Card>
          <Card title="近期走势（柱：数据覆盖率）"><Chart option={option} height={300} /></Card>
        </div>
      )}
      {data?.components && (
        <Card title="分项明细">
          {data.components.map((c: any) => (
            <div key={c.key} className={`comp ${c.available ? "" : "miss"}`}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <b>{c.name}（权重 {c.weight}）</b>
                {c.available ? <b>{fmt(c.score, 1)} / {c.weight}</b> : <span className="tag warn">缺失，不计入</span>}
              </div>
              {c.available ? <div className="small muted">{Object.entries(c.raw).map(([k, v]) => `${k}=${typeof v === "number" ? fmt(v, 4).replace(/\.?0+$/, "") : String(v)}`).join("　")}</div> : <div className="small">缺失原因：{c.missing_reason}</div>}
              <div className="small muted">公式：{c.formula}</div>
            </div>
          ))}
        </Card>
      )}
      <Notes items={["评分是经验型规则指标，不是预测信号。", "历史日期没有当日涨跌家数快照，涨跌家数分项缺失，覆盖率最高 80%。"]} />
    </>
  );
}
