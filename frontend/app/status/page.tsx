"use client";
import { fmtTime, useApi } from "../lib/api";
import { Card, ErrorBox, Loading, PageHead } from "../components/ui";

export default function Status() {
  const { data, error, reload } = useApi("/refresh/status", { withDate: false });
  return (
    <>
      <PageHead title="数据状态" desc="各数据源最近成功/失败时间与错误原因；页面异常时先看这里" actions={<button className="btn" onClick={reload}>重新读取</button>} />
      {error && <ErrorBox msg={error} />}
      {!data && !error && <Loading />}
      {data && (
        <>
          <Card title="数据源接口"><div className="tablewrap"><table className="t"><thead><tr><th className="l">接口</th><th className="l">来源</th><th>最近成功</th><th>返回行数</th><th>最近失败</th><th className="l">失败原因</th></tr></thead>
            <tbody>{data.providers.map((p: any) => <tr key={p.endpoint}><td className="l">{p.endpoint}</td><td className="l">{p.group}</td><td>{fmtTime(p.last_ok_at)}</td><td>{p.last_rows ?? "—"}</td><td>{fmtTime(p.last_fail_at)}</td>
              <td className="l" style={{ whiteSpace: "normal", maxWidth: 420 }}>{p.last_error ? <><span className="tag bad">{p.error_kind}</span> {p.last_error}</> : "—"}</td></tr>)}</tbody></table></div></Card>
          <Card title="最近刷新任务">{data.jobs.map((j: any) => <div key={j.id} className="small">#{j.id} {j.label} · {j.status} · {fmtTime(j.created_at)}{j.error ? ` · ${j.error}` : ""}</div>)}</Card>
          <Card title="刷新日志（最近 60 条）"><div className="tablewrap" style={{ maxHeight: 420, overflowY: "auto" }}><table className="t"><thead><tr><th className="l">时间</th><th className="l">模块</th><th className="l">状态</th><th className="l">交易日/阶段</th><th>行数</th><th className="l">信息</th></tr></thead>
            <tbody>{data.logs.map((l: any, i: number) => <tr key={i}><td className="l">{fmtTime(l.created_at)}</td><td className="l">{l.module}{l.ref ? `:${l.ref}` : ""}</td><td className="l"><span className={`tag ${l.status === "ok" ? "ok" : l.status === "partial" ? "warn" : "bad"}`}>{l.status}</span></td>
              <td className="l">{l.trade_date ?? "—"} {l.phase ?? ""}</td><td>{l.rows ?? "—"}</td><td className="l" style={{ whiteSpace: "normal", maxWidth: 520 }}>{l.message}</td></tr>)}</tbody></table></div></Card>
        </>
      )}
    </>
  );
}
