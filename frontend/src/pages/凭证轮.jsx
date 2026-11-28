import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { get, post } from "../api.js";

export default function 凭证轮() {
  const 导航 = useNavigate();
  const [rows, setRows] = useState([]);
  const [双持, set双持] = useState({ 配置: {}, 窗: [] });
  const [审计, set审计] = useState([]);
  const [窗长, set窗长] = useState("");
  const [msg, setMsg] = useState("");
  const 刷 = () => {
    get("/凭证轮").then(setRows);
    get("/双持窗").then((x) => {
      set双持(x);
      set窗长(String(x.配置.窗长秒 ?? ""));
    });
    get("/双持窗/审计").then(set审计);
  };
  useEffect(() => {
    刷();
  }, []);
  const 存配置 = () =>
    post("/双持窗/配置", { 窗长秒: Number(窗长) })
      .then((x) => {
        setMsg(`窗长秒=${x.窗长秒} · 审计已记`);
        刷();
      })
      .catch((e) => setMsg(String(e)));
  const 切模式 = (模式) =>
    post("/双持窗/配置", { 模式 })
      .then((x) => {
        setMsg(`模式=${x.模式} · 审计已记`);
        刷();
      })
      .catch((e) => setMsg(String(e)));
  const 扩枚 = (设备键) =>
    post("/双持窗/扩窗工单", { 设备键, 临时指纹: "fp-c" })
      .then((x) => {
        if (x.ok) {
          setMsg(`扩窗工单 ${x.工单号} · 见证 ${x.见证主键} · 集合枚举变三，到期 ${x.到期时} 自动收回`);
        } else {
          setMsg(`扩枚拒登：${x.说明} · 见证 ${x.见证主键 || "空"} · 摘要 ${x.集合摘要 || "—"}`);
        }
        刷();
      })
      .catch((e) => setMsg(String(e)));
  const 跳见证 = () => 导航("/双持见证");
  return (
    <div>
      <h2 className="题">凭证轮</h2>
      <p className="述">
        轮换即在册指纹切换并开双持窗：真双持窗内新旧两枚均受理，展示双持只认当前单枚；关窗收敛单指纹，旧指纹再下即拒。不是站点
        TLS 证更。
      </p>
      <div className="行">
        <button
          className="主钮"
          onClick={() =>
            post("/凭证轮/轮换", { 设备键: "dev-bay-01", 新指纹: "fp-rotated-01" })
              .then((x) => {
                setMsg(`轮号 ${x.轮号} · 窗止 ${x.双持窗 ? x.双持窗.窗止时 : "无窗"}`);
                刷();
              })
              .catch((e) => setMsg(String(e)))
          }
        >
          轮换到 fp-rotated-01（双持开窗）
        </button>
        <button
          onClick={() =>
            post("/演示/双持闭环")
              .then((x) => {
                setMsg(
                  `窗内旧令 ${x.窗内旧令.状态} · 窗内新令 ${x.窗内新令.状态} · 关窗后旧令 ${x.关窗后旧令.状态}`
                );
                刷();
              })
              .catch((e) => setMsg(String(e)))
          }
        >
          跑双持闭环夹具
        </button>
        <button onClick={刷}>刷新</button>
        {msg && <span className="讯">{msg}</span>}
      </div>
      <div className="行">
        <span className="淡">双持配置</span>
        <button
          className={双持.配置.模式 === "真双持" ? "主钮" : ""}
          onClick={() => 切模式("真双持")}
        >
          真双持
        </button>
        <button
          className={双持.配置.模式 === "展示双持" ? "主钮" : ""}
          onClick={() => 切模式("展示双持")}
        >
          展示双持
        </button>
        <label className="淡">
          窗长秒
          <input
            style={{ width: "6rem", marginLeft: "0.4rem" }}
            value={窗长}
            onChange={(e) => set窗长(e.target.value)}
          />
        </label>
        <button onClick={存配置}>存窗长</button>
      </div>

      <h3 className="题">双持集合</h3>
      <table>
        <thead>
          <tr>
            <th>窗号</th>
            <th>设备</th>
            <th>模式</th>
            <th>状态</th>
            <th>活跃指纹集合</th>
            <th>集合枚举长度</th>
            <th>见证主键</th>
            <th>集合哈希</th>
            <th>开窗时</th>
            <th>窗止时</th>
            <th>关窗时</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {双持.窗.map((w) => (
            <tr key={w.窗号}>
              <td>{w.窗号}</td>
              <td>{w.设备键}</td>
              <td>{w.模式}</td>
              <td className={w.状态 === "开窗中" ? "好" : "淡"}>{w.状态}</td>
              <td className="淡">{(w.活跃指纹集合 || []).join(" · ")}</td>
              <td className={w.活跃指纹集合?.length > 2 ? "坏" : "淡"}>{(w.活跃指纹集合 || []).length}</td>
              <td className="淡">
                {w.见证主键 ? (
                  <button onClick={跳见证} title="点进集合见证主键（双持见证台）">
                    {w.见证主键}
                  </button>
                ) : (
                  "—"
                )}
              </td>
              <td className="淡" title={w.集合哈希}>{(w.集合哈希 || "").slice(0, 8) || "—"}</td>
              <td className="淡">{w.开窗时}</td>
              <td className="淡">{w.窗止时}</td>
              <td className="淡">{w.关窗时 || "—"}</td>
              <td>
                {w.状态 === "开窗中" && w.模式 === "真双持" && (
                  <button onClick={() => 扩枚(w.设备键)}>扩枚第三枚 fp-c</button>
                )}
                {w.状态 === "开窗中" && (
                  <button
                    onClick={() =>
                      post("/双持窗/关窗", { 设备键: w.设备键 })
                        .then(() => {
                          setMsg(`${w.设备键} 已关窗·第三枚随窗收回`);
                          刷();
                        })
                        .catch((e) => setMsg(String(e)))
                    }
                  >
                    关窗
                  </button>
                )}
                <button
                  onClick={() =>
                    post("/双持窗/查验", { 设备键: w.设备键 })
                      .then((x) =>
                        setMsg(
                          `查验 ${x.设备键} valid=${x.valid} 集合=${x.活跃指纹集合.join("/")} 见证=${x.见证主键 || "空"} 窗截止=${x.窗截止 || "—"}`
                        )
                      )
                      .catch((e) => setMsg(String(e)))
                  }
                >
                  查验
                </button>
              </td>
            </tr>
          ))}
          {双持.窗.length === 0 && (
            <tr>
              <td className="淡" colSpan={12}>
                无双持窗 · 轮换即开
              </td>
            </tr>
          )}
        </tbody>
      </table>

      <h3 className="题">轮换时间线</h3>
      <table>
        <thead>
          <tr>
            <th>轮号</th>
            <th>设备</th>
            <th>旧指纹</th>
            <th>新指纹</th>
            <th>生效时</th>
            <th>进入双持</th>
            <th>离开双持</th>
            <th>窗态</th>
            <th>集合见证行号</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.轮号}>
              <td>{r.轮号}</td>
              <td>{r.设备键}</td>
              <td className="淡">{r.旧指纹}</td>
              <td className="好">{r.新指纹}</td>
              <td className="淡">{r.生效时}</td>
              <td className="淡">{r.开窗时 || "—"}</td>
              <td className="淡">{r.关窗时 || (r.窗状态 === "开窗中" ? `止 ${r.窗止时}` : "—")}</td>
              <td className={r.窗状态 === "开窗中" ? "好" : "淡"}>{r.窗状态 || "无窗"}</td>
              <td className="淡">
                {r.见证主键 ? (
                  <button onClick={跳见证} title="进入/离开双持跳同一见证行号">
                    {r.见证主键}
                  </button>
                ) : (
                  "—"
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3 className="题">双持审计</h3>
      <table>
        <thead>
          <tr>
            <th>审号</th>
            <th>动作</th>
            <th>设备</th>
            <th>详情</th>
            <th>发生时</th>
          </tr>
        </thead>
        <tbody>
          {审计.map((a) => (
            <tr key={a.审号}>
              <td>{a.审号}</td>
              <td>{a.动作}</td>
              <td className="淡">{a.设备键 || "—"}</td>
              <td className="淡">{a.详情}</td>
              <td className="淡">{a.发生时}</td>
            </tr>
          ))}
          {审计.length === 0 && (
            <tr>
              <td className="淡" colSpan={5}>
                无审计行
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
