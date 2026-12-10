"use client";
import { useEffect, useMemo, useState } from "react";
import { del, fmt, fmtMoney, fmtPct, post, useApi } from "../lib/api";
import { Card, Chart, DataStatus, ErrorBox, Loading, Notes, PageHead, Pct, Unavailable } from "../components/ui";

const SORTS: any = { amount: "成交额", pct_chg: "涨跌幅", premium: "溢价率", share_change_3: "3日份额变", amount_change_3: "3日额变", scale: "估算规模" };

export default function EtfPage() {
  const [tab, setTab] = useState<"list" | "linkage">("list");
  const [cat, setCat] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("amount");
  const [order, setOrder] = useState("desc");
  const [watch, setWatch] = useState(false);
  const [hold, setHold] = useState(false);
  const [sel, setSel] = useState<string | null>(null);
  const cats = useApi("/etf/categories", { withDate: false });
  const qs = `/etf?${cat ? `category=${cat}&` : ""}${q ? `q=${encodeURIComponent(q)}&` : ""}sort=${sort}&order=${order}${watch ? "&watch=true" : ""}${hold ? "&hold=true" : ""}&limit=300`;
  const { data, error, reload } = useApi(tab === "list" ? qs : null);
  const link = useApi(tab === "linkage" ? "/etf/linkage" : null);

  const toggleWatch = async (r: any) => { r.watch ? await del(`/etf/watchlist/${r.code}`) : await post("/etf/watchlist", { code: r.code }); reload(); };
  return (
    <>
      <PageHead title="ETF 监控" desc="成交额 / 份额 / 净值变化分列展示；份额为交易所披露（T+1）"
        actions={<><button className="btn" onClick={() => (globalThis as any).__startRefresh?.("etf")}>刷新 ETF 行情/净值</button><button className="btn" onClick={() => (globalThis as any).__startRefresh?.("etf_shares")}>刷新份额</button></>} />
      <div className="seg" style={{ marginBottom: 10 }}>
        <button className={tab === "list" ? "on" : ""} onClick={() => setTab("list")}>ETF 列表</button>
        <button className={tab === "linkage" ? "on" : ""} onClick={() => setTab("linkage")}>与行业联动</button>
      </div>
      {tab === "list" && (
        <>
          <div className="row" style={{ marginBottom: 8 }}>
            <div className="seg">
              <button className={!cat ? "on" : ""} onClick={() => setCat("")}>全部</button>
              {cats.data?.categories?.map((c: any) => <button key={c.code} className={cat === c.code ? "on" : ""} onClick={() => setCat(c.code)}>{c.name} {c.count}</button>)}
            </div>
            <input placeholder="搜索代码/名称" value={q} onChange={(e) => setQ(e.target.value)} />
            <select value={sort} onChange={(e) => setSort(e.target.value)}>{Object.keys(SORTS).map((k) => <option key={k} value={k}>按{SORTS[k]}</option>)}</select>
            <button className="btn" onClick={() => setOrder(order === "desc" ? "asc" : "desc")}>{order === "desc" ? "降序 ↓" : "升序 ↑"}</button>
            <label><input type="checkbox" checked={watch} onChange={(e) => setWatch(e.target.checked)} /> 仅收藏</label>
            <label><input type="checkbox" checked={hold} onChange={(e) => setHold(e.target.checked)} /> 仅持仓</label>
          </div>
          {error && <ErrorBox msg={error} />}
          {!data && !error && <Loading />}
          {data && <DataStatus market={data.market} sources={data.sources} />}
          {data && !data.available && <Unavailable reason={data.reason} />}
          {data?.available && (
            <>
              <Notes items={[...data.notes, data.flow_estimate_date ? `变化指标基于 ${data.flow_estimate_date} 的计算结果` : "变化指标尚未计算（刷新后生成）"]} />
              <Card title={`共 ${data.total} 只（显示 ${data.rows.length}）`}>
                <div className="tablewrap" style={{ maxHeight: 640, overflowY: "auto" }}>
                  <table className="t">
                    <thead><tr><th></th><th>代码</th><th className="l">名称</th><th className="l">分类/方向</th><th>现价</th><th>涨跌幅</th><th>成交额</th><th>同类排名</th><th>换手率*</th><th>净值(日期)</th><th>折溢价</th>
                      <th>份额(披露日)</th><th>估算规模</th><th>3日额变</th><th>5日额变</th><th>3日份额变</th><th>5日份额变</th><th>20日份额变</th><th>估算申赎(3日)</th></tr></thead>
                    <tbody>
                      {data.rows.map((r: any) => (
                        <tr key={r.code}>
                          <td><button className="btn sm" onClick={() => toggleWatch(r)} title="收藏">{r.watch ? "★" : "☆"}</button></td>
                          <td>{r.code}</td>
                          <td className="l"><a style={{ cursor: "pointer" }} onClick={() => setSel(r.code)}>{r.name}</a>{r.hold && <span className="tag">持仓</span>}{r.cross_border && <span className="tag warn">跨境</span>}</td>
                          <td className="l">{r.category_name || "未分类"}{r.direction ? ` · ${r.direction}` : ""}</td>
                          <td>{fmt(r.price, 3)}</td><td><Pct v={r.pct_chg} /></td><td>{fmtMoney(r.amount)}</td>
                          <td>{r.rank ? `${r.rank[0]}/${r.rank[1]}` : "—"}</td><td>{r.turnover_rate_est == null ? "—" : `${fmt(r.turnover_rate_est, 2)}%`}</td>
                          <td>{r.nav == null ? "—" : `${fmt(r.nav, 4)} (${r.nav_date?.slice(5)})`}</td>
                          <td>{r.premium_pct == null ? "—" : <span className={r.premium_alert ? (r.premium_alert === "high" ? "tag bad" : "tag warn") : ""}>{fmtPct(r.premium_pct)}</span>}</td>
                          <td>{r.shares == null ? "—" : `${fmtMoney(r.shares).replace("元", "")} (${r.shares_date?.slice(5)})`}</td><td>{fmtMoney(r.scale_est)}</td>
                          <td><Pct v={r.amount_change_3} d={1} /></td><td><Pct v={r.amount_change_5} d={1} /></td>
                          <td><Pct v={r.share_change_3} d={2} /></td><td><Pct v={r.share_change_5} d={2} /></td><td><Pct v={r.share_change_20} d={2} /></td><td>{fmtMoney(r.est_net_creation_3)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
            </>
          )}
        </>
      )}
      {tab === "linkage" && (
        <>
          {link.error && <ErrorBox msg={link.error} />}
          {!link.data && !link.error && <Loading />}
          {link.data && !link.data.available && <Unavailable reason={link.data.reason} />}
          {link.data?.available && (
            <Card title="ETF 与行业板块联动" extra={<span className="muted small">{link.data.note}</span>}>
              <div className="tablewrap"><table className="t"><thead><tr><th className="l">ETF</th><th className="l">方向</th><th>ETF涨跌</th><th>行业涨跌</th><th>行业上涨占比</th><th className="l">联动行业</th><th className="l">提示</th></tr></thead>
                <tbody>{link.data.rows.map((r: any) => (
                  <tr key={r.code}>
                    <td className="l"><a style={{ cursor: "pointer" }} onClick={() => setSel(r.code)}>{r.name}</a></td><td className="l">{r.direction}</td><td><Pct v={r.etf_pct} /></td>
                    <td>{r.status === "ok" ? <Pct v={r.sector_pct} /> : "—"}</td><td>{r.sector_up_ratio == null ? "—" : `${fmt(r.sector_up_ratio * 100, 0)}%`}</td>
                    <td className="l">{r.status === "ok" ? r.matched.join("、") : <span className="tag warn">板块未匹配</span>}</td>
                    <td className="l" style={{ whiteSpace: "normal", minWidth: 260 }}>{r.signals.map((s: any) => <div key={s.code} className={s.level === "warn" ? "tag warn" : "muted small"}>{s.text}</div>)}</td>
                  </tr>))}</tbody></table></div>
            </Card>
          )}
        </>
      )}
      {sel && <Detail code={sel} onClose={() => setSel(null)} onChange={reload} />}
    </>
  );
}

function Detail({ code, onClose, onChange }: { code: string; onClose: () => void; onChange: () => void }) {
  const { data, error, reload } = useApi(`/etf/${code}`);
  const [qty, setQty] = useState("");
  const [cost, setCost] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => { if (data?.holding) { setQty(String(data.holding.quantity)); setCost(String(data.holding.cost_price)); } }, [data?.holding?.quantity, data?.holding?.cost_price]);
  const option = useMemo(() => {
    if (!data) return {};
    const d = data.daily;
    return { tooltip: { trigger: "axis" }, legend: { top: 0 }, grid: { left: 50, right: 50, top: 36, bottom: 24 }, xAxis: { type: "category", data: d.map((x: any) => x.date.slice(5)) },
      yAxis: [{ type: "value", scale: true }, { type: "value" }],
      series: [{ name: "收盘价", type: "line", data: d.map((x: any) => x.price), itemStyle: { color: "#d6322a" } }, { name: "成交额(亿)", type: "bar", yAxisIndex: 1, data: d.map((x: any) => (x.amount ? +(x.amount / 1e8).toFixed(2) : null)), itemStyle: { color: "rgba(29,78,216,.3)" } }] };
  }, [data]);
  const shareOpt = useMemo(() => {
    if (!data) return {};
    return { tooltip: { trigger: "axis" }, legend: { top: 0 }, grid: { left: 60, right: 20, top: 36, bottom: 24 }, xAxis: { type: "category", data: data.shares.map((x: any) => x.date.slice(5)) }, yAxis: { type: "value", scale: true },
      series: [{ name: "份额(亿份)", type: "line", data: data.shares.map((x: any) => +(x.shares / 1e8).toFixed(3)) }] };
  }, [data]);
  const save = async () => { try { await post("/etf/holdings", { code, quantity: Number(qty), cost_price: Number(cost) }); setMsg("已保存"); reload(); onChange(); } catch (e: any) { setMsg(e.message); } };
  return (
    <>
      <div className="mask" onClick={onClose} />
      <aside className="drawer">
        <div className="row" style={{ justifyContent: "space-between" }}><h2 style={{ margin: 0 }}>{data ? `${data.name}（${code}）` : code}</h2><button className="btn" onClick={onClose}>关闭</button></div>
        {error && <ErrorBox msg={error} />}
        {!data && !error && <Loading />}
        {data && (
          <>
            <div className="muted small">{data.category_name || "未分类"} · {data.direction || "—"} {data.cross_border && <span className="tag warn">跨境</span>}</div>
            {data.quote && <div style={{ margin: "8px 0" }}><b style={{ fontSize: 22 }}>{fmt(data.quote.price, 3)}</b> <Pct v={data.quote.pct_chg} /> <span className="muted">成交 {fmtMoney(data.quote.amount)}</span></div>}
            <div className="row">
              <span>净值 {data.premium.nav ?? "—"}（{data.premium.nav_date ?? "—"}）</span>
              <span>折溢价 {data.premium.value == null ? "—" : <span className={data.premium.alert ? "tag warn" : ""}>{fmtPct(data.premium.value)}</span>}</span>
            </div>
            {data.notes.map((n: string, i: number) => <div key={i} className="alert info">{n}</div>)}
            <Card title="价格与成交额（收盘）"><Chart option={option} height={230} /></Card>
            <Card title="份额（交易所披露）">{data.shares.length >= 2 ? <Chart option={shareOpt} height={200} /> : <div className="muted">份额历史不足 2 个披露日。</div>}</Card>
            <Card title="变化指标（分列）">
              <table className="t"><thead><tr><th>窗口</th><th>成交额变化</th><th>份额变化</th><th>净值变化</th><th>估算申赎(份额变×净值)</th><th>份额区间</th></tr></thead>
                <tbody>{data.flow.map((f: any) => <tr key={f.window}><td>{f.window === 1 ? "对前日" : `${f.window}日`}</td><td><Pct v={f.amount_change_pct} d={1} /></td><td><Pct v={f.share_change_pct} /></td><td><Pct v={f.nav_change_pct} /></td><td>{fmtMoney(f.est_net_creation)}</td><td className="small">{f.share_from ? `${f.share_from.slice(5)}→${f.share_to.slice(5)}` : "—"}</td></tr>)}</tbody></table>
              {data.flow.length === 0 && <div className="muted">暂无变化指标，请刷新。</div>}
            </Card>
            <Card title="行业联动">
              {data.linkage.sector ? <div>联动行业 {data.linkage.sector.matched.join("、")}：涨跌 <Pct v={data.linkage.sector.pct_chg} />，上涨占比 {data.linkage.sector.up_ratio == null ? "—" : `${fmt(data.linkage.sector.up_ratio * 100, 0)}%`}</div> : <span className="tag warn">板块未匹配</span>}
              {data.linkage.signals.map((s: any) => <div key={s.code} className="alert warn">{s.text}</div>)}
            </Card>
            <Card title="我的持仓与收藏">
              <div className="formrow"><input type="number" placeholder="份额" value={qty} onChange={(e) => setQty(e.target.value)} /><input type="number" placeholder="成本价" value={cost} onChange={(e) => setCost(e.target.value)} />
                <button className="btn primary" onClick={save} disabled={!qty || !cost}>保存持仓</button>
                <button className="btn danger" onClick={async () => { await del(`/etf/holdings/${code}`); setMsg("已删除持仓"); setQty(""); setCost(""); reload(); onChange(); }}>删除</button><span className="muted small">{msg}</span></div>
            </Card>
          </>
        )}
      </aside>
    </>
  );
}
