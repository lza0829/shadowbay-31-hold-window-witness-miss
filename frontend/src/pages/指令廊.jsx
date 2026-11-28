import React, { useEffect, useState } from "react";
import { get, post } from "../api.js";

export default function 指令廊() {
  const [rows, setRows] = useState([]);
  const [last, setLast] = useState(null);
  const 刷 = () => get("/指令廊").then(setRows);
  useEffect(() => {
    刷();
  }, []);
  const 推 = (指纹, 标签) =>
    post("/指令廊/下发", { 设备键: "dev-hold-31", 动作: "读配置", 载荷: {}, 凭证指纹: 指纹 })
      .then((x) => {
        setLast(x);
        刷();
      });
  return (
    <div>
      <h2 className="题">指令廊</h2>
      <p className="述">
        在线直达为送达；离线入在途并进补投条；指纹不在活跃集合即拒令。第三枚（集合外）须过集合见证闸口：无见证/无在册扩窗工单即拒，
        拒令回执携带见证主键与集合指纹摘要前八位。
      </p>
      <div className="行">
        <button className="主钮" onClick={() => post("/演示/下发").then((x) => { setLast(x); 刷(); })}>
          推演示令
        </button>
        <button onClick={() => 推("fp-c", "第三枚")}>下发第三枚 fp-c（无工单应拒）</button>
        <button onClick={刷}>刷新</button>
        {last && (
          <span className="讯">
            最近 {last.令号 || "—"} · {last.状态} · 见证 {last.见证主键 || "空"} · 摘要 {last.集合摘要 || "—"}
          </span>
        )}
      </div>
      <table>
        <thead>
          <tr>
            <th>令号</th>
            <th>设备</th>
            <th>动作</th>
            <th>状态</th>
            <th>指纹</th>
            <th>见证主键</th>
            <th>集合摘要</th>
            <th>说明</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.令号}>
              <td>{r.令号}</td>
              <td>{r.设备键}</td>
              <td>{r.动作}</td>
              <td className={r.状态 === "拒令" ? "坏" : r.状态 === "送达" ? "好" : "淡"}>{r.状态}</td>
              <td className="淡">{r.凭证指纹}</td>
              <td className="淡">{r.见证主键 || "—"}</td>
              <td className="淡">{r.集合摘要 || "—"}</td>
              <td className="淡">{r.说明}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
