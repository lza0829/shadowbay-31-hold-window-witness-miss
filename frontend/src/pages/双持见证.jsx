import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

export default function 页双持见证() {
  const [现场, set现场] = useState(null);
  const [工单, set工单] = useState([]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const 刷 = () => {
    get("/核证/双持见证")
      .then((x) => {
        set现场(x);
        setErr("");
      })
      .catch((e) => setErr(String(e.message || e)));
    get("/双持窗/工单").then(set工单).catch(() => {});
  };
  useEffect(() => {
    刷();
  }, []);
  const 抹 = (主键) =>
    post("/核证/双持见证/抹", { 见证主键: 主键 })
      .then((x) => {
        setMsg(`已抹见证 ${x.见证主键}：工单与集合保留，第三枚闸口转失败闭`);
        刷();
      })
      .catch((e) => setMsg(String(e)));
  return (
    <div>
      <h1 className="题">双持见证核证</h1>
      <p className="述">
        进入双持成功同票写集合见证行（轮号、活跃集合哈希、窗截止、见证时）。无见证禁止第三枚入集合或入廊，邻轮见证禁止串用。
        本表独立于凭证宽限截止凭证表，不混表；证据臂＝集合见证表臂，凭证轮不另写窗哈希字段（禁止双写）。
      </p>
      <div className="行">
        <button
          className="主钮"
          onClick={() =>
            post("/演示/双持第三枚")
              .then((x) => {
                setMsg(
                  `裸第三枚=${x.无工单裸第三枚拒.状态} · 扩枚后集合长度=${x.扩枚后集合.length} · ` +
                    `抹见证后集合长度=${x.抹后集合.length} 但第三枚=${x.抹后第三枚拒.状态}`
                );
                刷();
              })
              .catch((e) => setMsg(String(e)))
          }
        >
          跑第三枚分叉夹具
        </button>
        <button onClick={刷}>刷新</button>
        {现场 && (
          <span className="讯">
            证据臂 {现场.证据臂} · valid={String(现场.valid)} · {现场.表}
          </span>
        )}
        {msg && <span className="讯">{msg}</span>}
        {err && <pre className="码">{err}</pre>}
      </div>

      <h3 className="题">集合见证行</h3>
      <table>
        <thead>
          <tr>
            <th>见证主键</th>
            <th>设备</th>
            <th>窗号</th>
            <th>轮号</th>
            <th>集合哈希（摘要前八位）</th>
            <th>窗截止</th>
            <th>见证时</th>
            <th>工单</th>
            <th>状态</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {(现场?.证明 || []).map((r) => (
            <tr key={r.见证主键 || r.编号}>
              <td className="淡">{r.见证主键}</td>
              <td>{r.设备键}</td>
              <td className="淡">{r.窗号}</td>
              <td className="淡">{r.轮号}</td>
              <td className="淡" title={r.集合哈希}>
                {(r.集合哈希 || "").slice(0, 8)}
              </td>
              <td className="淡">{r.窗截止}</td>
              <td className="淡">{r.见证时}</td>
              <td className="淡">{r.工单 || "—"}</td>
              <td className={r.状态 === "有效" ? "好" : "坏"}>{r.状态}</td>
              <td>
                {r.状态 === "有效" && (
                  <button onClick={() => 抹(r.见证主键)}>抹见证（核证）</button>
                )}
              </td>
            </tr>
          ))}
          {(!现场 || 现场.证明.length === 0) && (
            <tr>
              <td className="淡" colSpan={10}>
                无见证行 · 开双持窗即写
              </td>
            </tr>
          )}
        </tbody>
      </table>

      <h3 className="题">扩窗工单（第三枚临时指纹 · 到期自动收回）</h3>
      <table>
        <thead>
          <tr>
            <th>工单号</th>
            <th>见证主键</th>
            <th>设备</th>
            <th>轮号</th>
            <th>临时指纹</th>
            <th>临时摘要</th>
            <th>登记时</th>
            <th>到期时</th>
            <th>状态</th>
          </tr>
        </thead>
        <tbody>
          {工单.map((g) => (
            <tr key={g.工单号}>
              <td className="淡">{g.工单号}</td>
              <td className="淡">{g.见证主键}</td>
              <td>{g.设备键}</td>
              <td className="淡">{g.轮号}</td>
              <td className="坏">{g.临时指纹}</td>
              <td className="淡">{g.临时摘要}</td>
              <td className="淡">{g.登记时}</td>
              <td className="淡">{g.到期时}</td>
              <td className={g.状态 === "在册" ? "好" : "淡"}>{g.状态}</td>
            </tr>
          ))}
          {工单.length === 0 && (
            <tr>
              <td className="淡" colSpan={9}>
                无扩窗工单
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
