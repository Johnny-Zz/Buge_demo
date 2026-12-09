"use client";
import { useEffect, useState } from "react";
import {
  api,
  PlannerState,
  Availability,
  AiModelStatus,
} from "@/lib/planner-client";
export function Settings({
  state,
  run,
}: {
  state: PlannerState;
  run: (f: () => Promise<unknown>) => Promise<void>;
}) {
  const [windows, setWindows] = useState<Availability[]>(state.availability);
  const [notice, setNotice] = useState("");
  const [models, setModels] = useState<AiModelStatus | null>(null);
  const [modelError, setModelError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    void fetch("/api/assistant", {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(async (response) => {
        if (!response.ok)
          throw new Error("模型配置暂时不可用，请检查本机配置后重新打开设置。");
        setModels(await response.json());
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setModelError("模型配置暂时不可用，请检查本机配置后重新打开设置。");
      });
    return () => controller.abort();
  }, []);
  return (
    <div className="p-settings">
      <section>
        <h3>模型识别</h3>
        {models ? (
          <>
            <p>
              文字识别 · {models.text_configured ? models.text_model : "待配置"}
            </p>
            <p>
              图片识别 ·{" "}
              {models.vision_configured ? models.vision_model : "待配置"}
            </p>
          </>
        ) : modelError ? (
          <p role="alert">{modelError}</p>
        ) : (
          <p>正在读取模型配置…</p>
        )}
      </section>
      <section>
        <h3>我的可用时间</h3>
        <p>未设置的日期视为未知，不会假设你全天有空。</p>
        {windows.map((w, i) => (
          <div className="p-window" key={i}>
            <select
              aria-label="星期"
              value={w.weekday}
              onChange={(e) =>
                setWindows(
                  windows.map((v, n) =>
                    n === i ? { ...v, weekday: Number(e.target.value) } : v,
                  ),
                )
              }
            >
              {["一", "二", "三", "四", "五", "六", "日"].map((d, n) => (
                <option value={n + 1} key={d}>
                  周{d}
                </option>
              ))}
            </select>
            <input
              aria-label="开始时间"
              type="time"
              value={w.start}
              onChange={(e) =>
                setWindows(
                  windows.map((v, n) =>
                    n === i ? { ...v, start: e.target.value } : v,
                  ),
                )
              }
            />
            <span>至</span>
            <input
              aria-label="结束时间"
              type="time"
              value={w.end}
              onChange={(e) =>
                setWindows(
                  windows.map((v, n) =>
                    n === i ? { ...v, end: e.target.value } : v,
                  ),
                )
              }
            />
            <button
              aria-label="移除时间"
              onClick={() => setWindows(windows.filter((_, n) => n !== i))}
            >
              ×
            </button>
          </div>
        ))}
        <div className="p-actions">
          <button
            onClick={() =>
              setWindows([
                ...windows,
                { weekday: 1, start: "09:00", end: "18:00" },
              ])
            }
          >
            ＋ 添加时间
          </button>
          <button
            className="p-primary"
            onClick={() => run(() => api("/availability", "PUT", { windows }))}
          >
            保存时间
          </button>
        </div>
      </section>
      <section>
        <h3>邮件提醒</h3>
        <p>
          SMTP {state.settings.smtp_configured ? "已就绪" : "未配置"} · 邮箱
          {state.settings.email_verified ? "已验证" : "未验证"}
        </p>
        <fieldset>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const email = new FormData(e.currentTarget).get("email");
              void run(async () => {
                await api("/email/request-verification", "POST", { email });
                setNotice("验证码已发送，请查看邮箱。");
              });
            }}
          >
            <label>
              接收邮箱
              <input
                type="email"
                name="email"
                required
                defaultValue={state.settings.email}
              />
            </label>
            <button>发送验证码</button>
          </form>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const code = new FormData(e.currentTarget).get("code");
              void run(() => api("/email/verify", "POST", { code }));
            }}
          >
            <label>
              验证码
              <input name="code" required autoComplete="one-time-code" />
            </label>
            <button>验证邮箱</button>
          </form>
          {notice && <p role="status">{notice}</p>}
          <label className="p-check">
            <input
              type="checkbox"
              checked={state.settings.email_enabled}
              onChange={(e) =>
                run(() =>
                  api("/settings", "PATCH", {
                    email_enabled: e.target.checked,
                  }),
                )
              }
            />
            启用邮件提醒
          </label>
        </fieldset>
      </section>
    </div>
  );
}
