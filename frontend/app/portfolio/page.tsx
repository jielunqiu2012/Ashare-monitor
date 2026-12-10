"use client";
import { useEffect, useState } from "react";
import { del, fmt, fmtMoney, post, put, useApi } from "../lib/api";
import { Card, DataStatus, ErrorBox, Loading, Notes, PageHead, Pct, Stat } from "../components/ui";

const empty = { code: "", name: "", quantity: "", cost_price: "", industry: "", is_margin: false, note: "" };

export default function Portfolio() {
  const { data, error, reload } = useApi("/portfolio", { withDate: false });
  const [f, setF] = useState<any>(empty);
  const [msg, setMsg] = useState("");
  const [hits, setHits] = useState<any[]>([]);
  const [acct, setAcct] = useState<any>({ cash: "", margin_debt: "", collateral_asset: "", net_asset: "" });
  useEffect(() => {
    const a = data?.account;
    if (a) setAcct({ cash: a.cash ?? "", margin_debt: a.margin_debt ?? "", collateral_asset: a.collateral_asset ?? "", net_asset: a.net_asset ?? "" });
  }, [data?.account?.net_asset, data?.account?.cash, data?.account?.margin_debt, data?.account?.collateral_asset]);
  useEffect(() => {
    if (!f.code || /^\d{6}$/.test(f.code)) { setHits([]); return; }
    const t = setTimeout(() => fetch(`/api/stocks/search?q=${encodeURIComponent(f.code)}`).then((r) => r.json()).then((d) => setHits(d.rows || [])), 250);
    return () => clearTimeout(t);
  }, [f.code]);
  const save = async () => {
    try { await post("/portfolio", { ...f, quantity: Number(f.quantity), cost_price: Number(f.cost_price), name: f.name || null, industry: f.industry || null, note: f.note || null }); setMsg("已保存"); setF(empty); reload(); }
    catch (e: any) { setMsg(`保存失败：${e.message}`); }
  };
  const num = (v: any) => (v === "" || v === null ? null : Number(v));
  const saveAcct = async () => { await put("/portfolio/account", { cash: num(acct.cash), margin_debt: num(acct.margin_debt), collateral_asset: num(acct.collateral_asset), net_asset: num(acct.net_asset) }); setMsg("账户信息已保存"); reload(); };
  const res = data?.result, sum = res?.summary;
  return (
    <>
      <PageHead title="我的持仓" desc="录入持仓，查看市值盈亏、仓位与行业集中度（数据仅存本地数据库）"
        actions={<button className="btn" onClick={async () => { try { await post("/portfolio/snapshot"); setMsg("已保存今日持仓快照"); } catch (e: any) { setMsg(e.message); } }}>保存今日快照</button>} />
      {error && <ErrorBox msg={error} />}
      {!data && !error && <Loading />}
      {data && <DataStatus market={data.market} />}
      <Card title="录入 / 修改持仓">
        <div className="formrow">
          <input placeholder="代码或名称" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} />
          {hits.length > 0 && <select onChange={(e) => { const h = hits.find((x) => x.code === e.target.value); if (h) setF({ ...f, code: h.code, name: h.name }); }} value=""><option value="">选择匹配项…</option>{hits.map((h) => <option key={h.code} value={h.code}>{h.code} {h.name}</option>)}</select>}
          <input placeholder="名称（可自动识别）" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <input type="number" placeholder="数量" value={f.quantity} onChange={(e) => setF({ ...f, quantity: e.target.value })} />
          <input type="number" placeholder="成本价" value={f.cost_price} onChange={(e) => setF({ ...f, cost_price: e.target.value })} />
          <input placeholder="所属行业（自填）" value={f.industry} onChange={(e) => setF({ ...f, industry: e.target.value })} />
          <label><input type="checkbox" checked={f.is_margin} onChange={(e) => setF({ ...f, is_margin: e.target.checked })} /> 融资买入</label>
          <button className="btn primary" disabled={!/^\d{6}$/.test(f.code) || !f.quantity || !f.cost_price} onClick={save}>保存</button>
          <span className="muted small">{msg}</span>
        </div>
      </Card>
      {sum && (
        <div className="grid g6">
          <Card><Stat label="已估值市值" value={fmtMoney(sum.total_market_value)} /></Card>
          <Card><Stat label="浮动盈亏（已估值部分）" value={fmtMoney(sum.total_pnl)} cls={sum.total_pnl >= 0 ? "up" : "down"} sub={<Pct v={sum.total_pnl_pct} />} /></Card>
          <Card><Stat label="持仓数 / 未估值" value={`${sum.count} / ${sum.unvalued_count}`} sub={sum.unvalued_count ? "未估值=无当日行情" : ""} /></Card>
          <Card><Stat label="最大单票占比" value={sum.top1_weight_pct == null ? "—" : `${fmt(sum.top1_weight_pct, 1)}%`} /></Card>
          <Card><Stat label="仓位（市值/净资产）" value={sum.position_pct == null ? "—" : `${fmt(sum.position_pct, 1)}%`} sub={sum.position_pct == null ? "填写净资产后显示" : ""} /></Card>
          <Card><Stat label="融资维持担保比例" value={sum.maintenance_ratio == null ? "—" : `${fmt(sum.maintenance_ratio, 0)}%`} /></Card>
        </div>
      )}
      <Card title="持仓明细">
        <div className="tablewrap">
          <table className="t"><thead><tr><th className="l">代码</th><th className="l">名称</th><th>数量</th><th>成本价</th><th>现价</th><th>今日涨跌</th><th>市值</th><th>盈亏</th><th>盈亏%</th><th>占比</th><th className="l">行业</th><th className="l">状态</th><th></th></tr></thead>
            <tbody>
              {(res?.positions || []).map((r: any) => (
                <tr key={r.code}>
                  <td className="l">{r.code}</td><td className="l">{r.name}{r.is_margin && <span className="tag warn">融资</span>}{r.is_st && <span className="tag warn">ST</span>}</td><td>{fmt(r.quantity, 0)}</td><td>{fmt(r.cost_price, 3)}</td>
                  <td>{r.valued ? fmt(r.price, 3) : "—"}</td><td><Pct v={r.pct_chg} /></td><td>{r.valued ? fmtMoney(r.market_value) : "未估值"}</td>
                  <td className={r.pnl >= 0 ? "up" : "down"}>{r.valued ? fmtMoney(r.pnl) : "—"}</td><td><Pct v={r.pnl_pct} /></td><td>{r.weight_pct == null ? "—" : `${fmt(r.weight_pct, 1)}%`}</td>
                  <td className="l">{r.industry || "未分类"}</td><td className="l">{r.valued ? (r.suspended ? "停牌" : "") : <span className="tag warn">{r.quote_status}</span>}</td>
                  <td><button className="btn sm" onClick={() => setF({ ...empty, code: r.code, name: r.name || "", quantity: String(r.quantity), cost_price: String(r.cost_price), industry: r.industry || "", is_margin: r.is_margin })}>编辑</button> <button className="btn sm danger" onClick={async () => { await del(`/portfolio/${r.code}`); reload(); }}>删除</button></td>
                </tr>
              ))}
              {res && res.positions.length === 0 && <tr><td colSpan={13} className="muted">暂无持仓，请在上方录入。</td></tr>}
            </tbody></table>
        </div>
      </Card>
      <div className="grid g2">
        <Card title="行业集中度（已估值部分）">
          {res?.industry_concentration?.length ? res.industry_concentration.map((x: any) => (
            <div key={x.industry} className="row" style={{ justifyContent: "space-between" }}><span>{x.industry}</span><span>{fmt(x.weight_pct, 1)}%　{fmtMoney(x.market_value)}</span></div>
          )) : <span className="muted">无数据</span>}
        </Card>
        <Card title="账户信息（手工填写）">
          <div className="formrow">
            {[["cash", "现金"], ["margin_debt", "融资负债"], ["collateral_asset", "担保资产"], ["net_asset", "净资产"]].map(([k, l]) => <input key={k} type="number" placeholder={l} value={acct[k]} onChange={(e) => setAcct({ ...acct, [k]: e.target.value })} />)}
            <button className="btn primary" onClick={saveAcct}>保存</button>
          </div>
        </Card>
      </div>
      <Notes items={data?.notes} />
    </>
  );
}
