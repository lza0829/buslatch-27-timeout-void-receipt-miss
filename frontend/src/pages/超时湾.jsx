import React, { useEffect, useState } from "react";
import { 取, 递 } from "../api.js";

function 毫秒文(ms) {
  const s = Math.max(0, Math.ceil(ms / 1000));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

export default function 超时湾() {
  const [台, set台] = useState(null);
  const [err, setErr] = useState("");
  const [翻号, set翻号] = useState("");
  const [翻, set翻] = useState(null);
  const [翻缺, set翻缺] = useState("");
  const [偏移, set偏移] = useState(0);

  const reload = () =>
    取("/超时湾")
      .then((d) => {
        set台(d);
        set偏移(0);
      })
      .catch((e) => setErr(String(e.message || e)));

  useEffect(() => {
    reload();
    const t = setInterval(() => set偏移((x) => x + 1000), 1000);
    return () => clearInterval(t);
  }, []);

  const 扫描 = () => {
    setErr("");
    递("/超时/扫描", {})
      .then(reload)
      .catch((e) => {
        setErr(String(e.message || e));
        reload();
      });
  };

  const 续租 = (租约号) => {
    setErr("");
    递("/租约/续租", { 租约号 })
      .then(reload)
      .catch((e) => {
        setErr(String(e.message || e));
        reload();
      });
  };

  const 回翻 = () => {
    set翻(null);
    set翻缺("");
    取(`/作废账/${encodeURIComponent(翻号.trim())}`)
      .then(set翻)
      .catch(() => set翻缺("无作废证据：该租约号不可回翻"));
  };

  const 租约 = 台?.租约 || [];

  const 灯类 = (灯) => (灯 === "已作废" ? "灯灭" : 灯 === "将到期" ? "灯警" : "灯亮");

  return (
    <div>
      <h1 className="题">超时湾</h1>
      <p className="述">
        超时扫描与作废证据同票（同票超时臂）：扫描后租约标作废、占用列空闲、作废账按租约号可回翻。
        下列倒计时仅展示换算，禁止冒充已作废；撕证后再读占用整拒。
      </p>
      {err && <pre className="码">{err}</pre>}

      <div className="行">
        <button className="主钮" onClick={扫描}>超时扫描</button>
        <button className="次" onClick={reload}>刷新</button>
      </div>

      {!!租约.length && (
        <div className="表壳">
          <table className="表">
            <thead>
              <tr>
                <th>租约号</th>
                <th>总线键</th>
                <th>世代</th>
                <th>态</th>
                <th>超时灯</th>
                <th>倒计时（展示）</th>
                <th>占用态</th>
                <th>作废有无</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {租约.map((t) => {
                const rem = Math.max(0, t.剩余毫秒 - 偏移);
                const 已废 = t.作废有无 && t.超时灯 === "已作废";
                return (
                  <tr key={t.租约号}>
                    <td>{t.租约号}</td>
                    <td>{t.总线键}</td>
                    <td>{t.世代}</td>
                    <td>{t.态}</td>
                    <td><span className={`灯 ${灯类(t.超时灯)}`}>{t.超时灯}</span></td>
                    <td className={已废 ? "灰秒" : rem <= 0 ? "灰秒" : "钟"}>
                      {已废 ? "已作废" : rem <= 0 ? "已到期" : 毫秒文(rem)}
                    </td>
                    {}
                    <td><span className={t.占用态 === "占用" ? "占绿" : "占灰"}>{t.占用态}</span></td>
                    <td>{t.作废有无 ? `有 · ${t.作废号}` : "无"}</td>
                    <td>
                      {t.态 === "有效" ? (
                        <button className="次" onClick={() => 续租(t.租约号)}>续租抬代</button>
                      ) : (
                        <span className="灰">—</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <h2 className="题 小节">作废账回翻</h2>
      <p className="述">按租约号回翻作废证据：根、到期时、记废时、原占用/原会话态。毫秒不得顶替作废证。</p>
      <div className="行">
        <input
          value={翻号}
          onChange={(e) => set翻号(e.target.value)}
          placeholder="租约-…"
          style={{ background: "#0d1b26", color: "#d8e8ef", border: "1px solid #1c3342", padding: "0.45rem 0.6rem" }}
        />
        <button className="次" onClick={回翻}>回翻</button>
      </div>
      {翻缺 && <pre className="码">{翻缺}</pre>}
      {翻 && (
        <div className="格">
          {Object.entries(翻).map(([k, v]) => (
            <div className="格项" key={k}><b>{String(v)}</b><span>{k}</span></div>
          ))}
        </div>
      )}
    </div>
  );
}
