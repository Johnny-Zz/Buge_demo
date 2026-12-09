"use client";
import Link from "next/link";
import Image from "next/image";
import { useCallback, useEffect, useRef, useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import {
  CalendarDays,
  Inbox,
  Settings2,
  Plus,
  ChevronLeft,
  ChevronRight,
  ArrowUpRight,
  Check,
  UserRound,
  TriangleAlert,
  Sparkles,
} from "lucide-react";
import {
  api,
  PlannerState,
  Task,
  Block,
  dateOf,
  timeOf,
  shiftDate,
  iso,
  localValue,
  blockTimePayload,
  blockTimeLabel,
} from "@/lib/planner-client";
import { TaskForm } from "./task-form";
import { Calendar } from "./calendar";
import { TimeGrid } from "./time-grid";
import { MiniCalendar } from "./mini-calendar";
import { QuickCapture } from "./quick-capture";
import { Settings } from "./settings";
import { AiCapture } from "./ai-capture";
type Modal =
  | { kind: "new" }
  | { kind: "assistant"; text?: string }
  | { kind: "task"; task: Task }
  | { kind: "edit"; task: Task }
  | { kind: "schedule"; task: Task; slot?: PlannerState["free_slots"][number] }
  | { kind: "choose-task"; slot: PlannerState["free_slots"][number] }
  | { kind: "fixed" }
  | { kind: "block"; block: Block }
  | null;
const statusText = {
  todo: "待开始",
  doing: "进行中",
  done: "已完成",
  cancelled: "已取消",
};
export function Planner() {
  const [state, setState] = useState<PlannerState | null>(null);
  const [date, setDate] = useState("");
  const [view, setView] = useState("today");
  const [week, setWeek] = useState(false);
  const [todayRequest, setTodayRequest] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [aiSaving, setAiSaving] = useState(false);
  const [modal, setModal] = useState<Modal>(null);
  const requestRef = useRef<AbortController | null>(null);
  const dateRef = useRef("");
  const followTodayRef = useRef(true);
  const refresh = useCallback(async () => {
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    // An omitted date asks the server for today, including after midnight.
    const selectedDate = followTodayRef.current ? "" : dateRef.current;
    try {
      const s = await api<PlannerState>(
        "/state" + (selectedDate ? "?date=" + selectedDate : ""),
        "GET",
        undefined,
        controller.signal,
      );
      if (controller.signal.aborted) return;
      setState(s);
      setError("");
      if (!selectedDate) setDate(s.date);
      setModal((current) => {
        // Editing modals retain the record and revision captured when opened.
        if (current?.kind === "task") {
          const task = s.tasks.find((task) => task.id === current.task.id);
          return task ? { ...current, task } : null;
        }
        return current;
      });
    } catch (error) {
      if (!controller.signal.aborted) throw error;
    }
  }, []);
  useEffect(() => {
    dateRef.current = date;
    void refresh().catch((error: Error) => setError(error.message));
    return () => requestRef.current?.abort();
  }, [date, refresh]);
  useEffect(() => {
    const update = () => {
      if (document.visibilityState === "visible") {
        void refresh().catch((error: Error) => setError(error.message));
      }
    };
    const interval = window.setInterval(update, 30_000);
    window.addEventListener("focus", update);
    document.addEventListener("visibilitychange", update);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("focus", update);
      document.removeEventListener("visibilitychange", update);
    };
  }, [refresh]);
  function selectDate(selected: string) {
    followTodayRef.current = false;
    dateRef.current = selected;
    setDate(selected);
  }
  function goToday() {
    followTodayRef.current = true;
    setTodayRequest((current) => current + 1);
    void refresh().catch((error: Error) => setError(error.message));
  }
  async function run(f: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await f();
      await refresh();
    } catch (e) {
      setError((e as Error).message);
      throw e;
    } finally {
      setBusy(false);
    }
  }
  const safeRun = (f: () => Promise<unknown>) => run(f).catch(() => {});
  const mutateTask = (task: Task, status: string) =>
    safeRun(() =>
      api("/tasks/" + task.id, "PATCH", { status, revision: task.revision }),
    );
  const active =
    state?.tasks.filter((t) => !["done", "cancelled"].includes(t.status)) || [];
  const risks = state?.risks || [];
  const activeRiskCount = risks.filter(
    (risk) => !risk.disabled && !risk.snoozed,
  ).length;
  const calendarView = view === "calendar";
  const showCalendar = view === "today" || calendarView;
  const arrangementLabel = (taskId: string) => {
    const minutes = (state?.all_task_blocks || state?.blocks || [])
      .filter((block) => block.task_id === taskId)
      .reduce(
        (total, block) =>
          total +
          (new Date(block.end_at).getTime() -
            new Date(block.start_at).getTime()) /
            60000,
        0,
      );
    return minutes ? `已安排 ${Math.round(minutes)} 分钟` : "未安排";
  };
  return (
    <div className={`planner-app${calendarView ? " p-calendar-app" : ""}`}>
      <aside className="p-sidebar">
        <Link className="p-brand" href="/">
          <Image src="/icon.svg?v=buge-2" alt="" width={29} height={29} />
          <span>不鸽 Buge</span>
        </Link>

        <nav>
          {[
            { id: "today", label: "今日", icon: CalendarDays },
            { id: "inbox", label: "收集箱", icon: Inbox },
            { id: "calendar", label: "日历", icon: CalendarDays },
          ].map((n) => (
            <button
              key={n.id}
              className={view === n.id ? "active" : ""}
              onClick={() => {
                setView(n.id);
                if (n.id === "today" || n.id === "calendar")
                  setWeek(n.id === "calendar");
                if (n.id === "today") goToday();
              }}
            >
              <n.icon size={19} />
              {n.label}
              {n.id === "inbox" && <small>{active.length}</small>}
            </button>
          ))}
        </nav>
        {calendarView && state && date && (
          <MiniCalendar
            key={`${date.slice(0, 7)}:${todayRequest}`}
            date={date}
            today={dateOf(state.now)}
            week={week}
            onDate={selectDate}
          />
        )}
        <div className="p-sidebar-bottom">
          <button
            className={view === "settings" ? "active" : ""}
            onClick={() => setView("settings")}
          >
            <Settings2 size={18} />
            设置
          </button>
          <div className="p-personal-space">
            <UserRound size={19} />
            <span>个人工作台</span>
          </div>
        </div>
      </aside>
      <main className="p-main">
        <header className="p-topbar">
          <span>
            工作台 <span className="p-top-separator">/</span>{" "}
            {view === "settings"
              ? "偏好设置"
              : view === "inbox"
                ? "任务收集箱"
                : calendarView
                  ? "日历"
                  : "今日"}
          </span>
          <div className="p-topbar-actions">
            {state && (
              <time
                className="p-mode"
                dateTime={state.now}
                title={`北京时间 ${dateOf(state.now)} ${timeOf(state.now)}`}
              >
                北京时间{" "}
                <span className="p-clock-date">{dateOf(state.now)} </span>
                {timeOf(state.now)}
              </time>
            )}
            {view !== "settings" && (
              <button
                className="p-ai-launch"
                onClick={() => setModal({ kind: "assistant" })}
              >
                <Sparkles size={16} />
                AI 录入
              </button>
            )}
            {view !== "settings" && (
              <button onClick={() => setModal({ kind: "new" })}>
                <Plus size={16} />
                新建任务
              </button>
            )}
          </div>
        </header>
        <div className="p-content">
          {!calendarView && (
            <div className="p-page-title">
              <div>
                <h1>
                  {view === "settings"
                    ? "偏好设置"
                    : view === "inbox"
                      ? "任务收集箱"
                      : week
                        ? "本周安排"
                        : "今日安排"}
                </h1>
              </div>
              {state && view !== "settings" && (
                <p className="p-date-caption">
                  {new Intl.DateTimeFormat("zh-CN", {
                    month: "long",
                    day: "numeric",
                    weekday: "long",
                    timeZone: "Asia/Shanghai",
                  }).format(
                    new Date((date || dateOf(state.now)) + "T12:00:00+08:00"),
                  )}
                  <span>
                    {active.length} 项待办 · {activeRiskCount} 项需要留意
                  </span>
                </p>
              )}
            </div>
          )}
          {error && (
            <div className="p-error" role="alert">
              {error}
              <button onClick={() => safeRun(refresh)}>重试</button>
            </div>
          )}
          {busy && (
            <div className="p-saving" role="status">
              正在保存…
            </div>
          )}
          {!state ? (
            <div className="p-loading">正在整理你的时间…</div>
          ) : view === "settings" ? (
            <Settings state={state} run={safeRun} />
          ) : (
            <>
              <div className={showCalendar ? "p-workspace" : "p-inbox-layout"}>
                {showCalendar && (
                  <section className="p-calendar-card">
                    <div className="p-calendar-toolbar">
                      <div>
                        {calendarView && (
                          <h1 className="p-calendar-month">
                            {date.slice(0, 4)}年 {Number(date.slice(5, 7))}月
                          </h1>
                        )}
                        <div className="p-date-nav">
                          <button
                            aria-label="上一天或周"
                            onClick={() =>
                              selectDate(shiftDate(date, week ? -7 : -1))
                            }
                          >
                            <ChevronLeft size={17} />
                          </button>
                          <button onClick={goToday}>今天</button>
                          <button
                            aria-label="下一天或周"
                            onClick={() =>
                              selectDate(shiftDate(date, week ? 7 : 1))
                            }
                          >
                            <ChevronRight size={17} />
                          </button>
                          <input
                            aria-label="选择日期"
                            type="date"
                            value={date}
                            onChange={(e) =>
                              e.target.value && selectDate(e.target.value)
                            }
                          />
                        </div>
                      </div>
                      <div className="p-calendar-tools">
                        <div className="p-segment">
                          <button
                            className={!week ? "selected" : ""}
                            onClick={() => setWeek(false)}
                          >
                            日
                          </button>
                          <button
                            className={week ? "selected" : ""}
                            onClick={() => {
                              setWeek(true);
                              setView("calendar");
                            }}
                          >
                            周
                          </button>
                        </div>
                        <button onClick={() => setModal({ kind: "fixed" })}>
                          ＋ 固定安排
                        </button>
                      </div>
                    </div>
                    {calendarView ? (
                      <TimeGrid
                        key={todayRequest}
                        onFreeSlot={(slot) =>
                          setModal({ kind: "choose-task", slot })
                        }
                        onTask={(task) => setModal({ kind: "task", task })}
                        state={state}
                        date={date}
                        week={week}
                        onDate={(day) => {
                          selectDate(day);
                          setWeek(false);
                        }}
                        onBlock={(block) => setModal({ kind: "block", block })}
                      />
                    ) : (
                      <Calendar
                        onFreeSlot={(slot) =>
                          setModal({ kind: "choose-task", slot })
                        }
                        state={state}
                        date={date}
                        week={week}
                        onDate={(d) => {
                          selectDate(d);
                          setWeek(false);
                        }}
                        onBlock={(block) => setModal({ kind: "block", block })}
                      />
                    )}
                    {!calendarView && (
                      <QuickCapture
                        onRecognize={(text) =>
                          setModal({ kind: "assistant", text })
                        }
                        onSave={async (title) => {
                          await api("/tasks", "POST", { title });
                          try {
                            await refresh();
                          } catch {
                            setError(
                              "任务已保存，列表刷新失败。请重试刷新列表。",
                            );
                          }
                        }}
                        onDetailedEntry={() => setModal({ kind: "new" })}
                      />
                    )}
                  </section>
                )}
                {!calendarView && (
                  <aside className="p-right">
                    <section className="p-task-panel">
                      <div className="p-section-heading">
                        <h2>{view === "inbox" ? "全部任务" : "待完成"}</h2>
                        <button
                          className="p-panel-add"
                          aria-label="添加待办"
                          onClick={() => setModal({ kind: "new" })}
                        >
                          <Plus size={17} />
                        </button>
                      </div>
                      {(view === "inbox" ? state.tasks : active).map((t) => (
                        <div className="p-task" key={t.id}>
                          <button
                            className={
                              "p-task-check " +
                              (t.status === "done" ? "done" : "")
                            }
                            aria-label={"完成 " + t.title}
                            disabled={
                              t.status === "done" || t.status === "cancelled"
                            }
                            onClick={() => mutateTask(t, "done")}
                          >
                            {t.status === "done" && <Check size={13} />}
                          </button>
                          <button
                            className="p-task-info"
                            onClick={() => setModal({ kind: "task", task: t })}
                          >
                            <strong>{t.title}</strong>
                            <span>
                              {t.remaining_min
                                ? `${t.remaining_min} 分钟`
                                : "待估时"}
                              <i>·</i>
                              {t.deadline_date
                                ? `${t.deadline_date.slice(5)}${t.deadline_at ? " " + timeOf(t.deadline_at) : " · 具体时刻未定"} 截止`
                                : "无截止日期"}
                            </span>
                            <small>{arrangementLabel(t.id)}</small>
                            {t.status !== "todo" && (
                              <small>{statusText[t.status]}</small>
                            )}
                          </button>
                          <button
                            className="p-schedule-icon"
                            aria-label={"安排 " + t.title}
                            onClick={() =>
                              setModal({ kind: "schedule", task: t })
                            }
                          >
                            <ArrowUpRight size={17} />
                          </button>
                        </div>
                      ))}
                      {!active.length && (
                        <p className="p-empty">
                          暂无待办，可快速添加一项任务。
                        </p>
                      )}
                      <button
                        className="p-add-task"
                        onClick={() => setModal({ kind: "new" })}
                      >
                        <Plus size={16} />
                        记下一件事
                      </button>
                    </section>
                    <section className="p-risk-panel">
                      <div className="p-section-heading">
                        <h2>需要留意</h2>
                        <span className="p-risk-count">{activeRiskCount}</span>
                      </div>
                      {risks.map((r) => (
                        <article className="p-risk" key={r.id}>
                          <strong>
                            <TriangleAlert size={18} strokeWidth={1.5} />
                            {r.title}
                          </strong>
                          <p>{r.detail}</p>
                          {(r.disabled || r.snoozed) && (
                            <small>
                              {r.disabled ? "此类提醒已关闭" : "已稍后提醒"}
                            </small>
                          )}
                          {!!r.shortfall_min && (
                            <small>时间缺口 {r.shortfall_min} 分钟</small>
                          )}
                          <div className="p-risk-actions">
                            {r.reason === "conflict" && (
                              <button
                                onClick={() => {
                                  const block = state.blocks.find(
                                    (block) =>
                                      block.conflicts?.length &&
                                      (!r.task_id ||
                                        block.task_id === r.task_id),
                                  );
                                  if (block) setModal({ kind: "block", block });
                                  else {
                                    setView("today");
                                    setError("请切换到冲突发生日期查看时段。");
                                  }
                                }}
                              >
                                查看冲突时段
                              </button>
                            )}

                            {(r.disabled || r.snoozed) && (
                              <button
                                onClick={() =>
                                  safeRun(() =>
                                    api("/risk-preferences", "POST", {
                                      task_id: r.task_ids?.length
                                        ? "shared"
                                        : r.task_id || "shared",
                                      reason: r.reason,
                                      disabled: false,
                                      snooze_until: null,
                                    }),
                                  )
                                }
                              >
                                恢复提醒
                              </button>
                            )}

                            <button
                              onClick={() => {
                                const t =
                                  state.tasks.find((t) => t.id === r.task_id) ||
                                  state.tasks.find((t) =>
                                    r.task_ids?.includes(t.id),
                                  );
                                if (t) setModal({ kind: "schedule", task: t });
                              }}
                            >
                              安排时间 ↗
                            </button>
                            <button
                              onClick={() => {
                                const t = state.tasks.find(
                                  (t) => t.id === r.task_id,
                                );
                                if (t) setModal({ kind: "edit", task: t });
                              }}
                            >
                              编辑
                            </button>
                            <button
                              onClick={() => {
                                const t = state.tasks.find(
                                  (t) => t.id === r.task_id,
                                );
                                if (t) setModal({ kind: "task", task: t });
                              }}
                            >
                              状态
                            </button>
                            <button
                              onClick={() =>
                                safeRun(() =>
                                  api("/risk-preferences", "POST", {
                                    task_id: r.task_ids?.length
                                      ? "shared"
                                      : r.task_id || "shared",
                                    reason: r.reason,
                                    snooze_until: new Date(
                                      new Date(state.now).getTime() + 86400000,
                                    ).toISOString(),
                                  }),
                                )
                              }
                            >
                              明天再看
                            </button>
                            <button
                              onClick={() =>
                                safeRun(() =>
                                  api("/risk-preferences", "POST", {
                                    task_id: r.task_ids?.length
                                      ? "shared"
                                      : r.task_id || "shared",
                                    reason: r.reason,
                                    disabled: true,
                                    snooze_until: null,
                                  }),
                                )
                              }
                            >
                              关闭此类
                            </button>
                          </div>
                        </article>
                      ))}
                      {!risks.length && (
                        <p className="p-empty">眼下没有需要处理的风险。</p>
                      )}
                    </section>
                  </aside>
                )}
              </div>
            </>
          )}
        </div>
      </main>
      <Dialog.Root
        open={!!modal}
        onOpenChange={(open) => !open && !aiSaving && setModal(null)}
      >
        <Dialog.Portal>
          <Dialog.Overlay className="p-overlay" />
          <Dialog.Content
            className={`p-dialog${modal?.kind === "assistant" ? " p-ai-dialog" : ""}`}
          >
            <Dialog.Title>
              {modal?.kind === "assistant"
                ? "AI 识别任务与日程"
                : modal?.kind === "choose-task"
                  ? "选择要安排的任务"
                  : modal?.kind === "new"
                    ? "记下一件事"
                    : modal?.kind === "edit"
                      ? "编辑任务"
                      : modal?.kind === "schedule"
                        ? "安排一个时段"
                        : modal?.kind === "fixed"
                          ? "添加固定安排"
                          : modal?.kind === "block"
                            ? "时段详情"
                            : "任务详情"}
            </Dialog.Title>
            <Dialog.Description className="p-dialog-description">
              {modal?.kind === "assistant"
                ? "输入文字或上传图片，核对识别结果后保存。"
                : modal?.kind === "schedule"
                  ? "为任务选一段真实可用的时间。"
                  : "让每一步安排清晰可见。"}
            </Dialog.Description>
            <Dialog.Close
              className="p-dialog-close"
              aria-label="关闭"
              disabled={aiSaving}
            >
              ×
            </Dialog.Close>
            {modal?.kind === "assistant" && (
              <AiCapture
                initialText={modal.text}
                onSaved={refresh}
                onClose={() => setModal(null)}
                onSavingChange={setAiSaving}
              />
            )}
            {state &&
              modal &&
              (modal.kind === "new" || modal.kind === "edit") && (
                <TaskForm
                  task={modal.kind === "edit" ? modal.task : undefined}
                  onClose={() => setModal(null)}
                  onSave={(data) =>
                    run(() =>
                      api(
                        modal.kind === "edit"
                          ? "/tasks/" + modal.task.id
                          : "/tasks",
                        modal.kind === "edit" ? "PATCH" : "POST",
                        data,
                      ),
                    )
                  }
                />
              )}{" "}
            {state &&
              modal &&
              (modal.kind === "schedule" || modal.kind === "fixed") && (
                <BlockForm
                  state={state}
                  date={date}
                  slot={modal.kind === "schedule" ? modal.slot : undefined}
                  task={modal.kind === "schedule" ? modal.task : undefined}
                  onSave={(data) => run(() => api("/blocks", "POST", data))}
                  onClose={() => setModal(null)}
                />
              )}{" "}
            {state && modal?.kind === "choose-task" && (
              <div className="p-task-picker">
                <p>
                  {blockTimeLabel(modal.slot)} · {modal.slot.minutes} 分钟空档
                </p>
                {active.map((task) => (
                  <button
                    key={task.id}
                    onClick={() =>
                      setModal({ kind: "schedule", task, slot: modal.slot })
                    }
                  >
                    {task.title}
                    <ArrowUpRight size={16} />
                  </button>
                ))}
                {!active.length && (
                  <button onClick={() => setModal({ kind: "new" })}>
                    <Plus size={16} />
                    先创建一项任务
                  </button>
                )}
              </div>
            )}
            {state && modal?.kind === "task" && (
              <div className="p-task-detail">
                <h3>{modal.task.title}</h3>
                <p>
                  {statusText[modal.task.status]} · 剩余{" "}
                  {modal.task.remaining_min ?? "未估算"} 分钟
                </p>
                <p>{arrangementLabel(modal.task.id)}</p>
                <p>
                  截止时间 ·{" "}
                  {modal.task.deadline_at
                    ? localValue(modal.task.deadline_at).replace("T", " ")
                    : modal.task.deadline_date
                      ? `${modal.task.deadline_date} · 具体时刻未定`
                      : "未设置"}
                </p>
                {modal.task.started_at && (
                  <p>
                    开始于 ·{" "}
                    {localValue(modal.task.started_at).replace("T", " ")}
                  </p>
                )}
                {modal.task.completed_at && (
                  <p>
                    完成于 ·{" "}
                    {localValue(modal.task.completed_at).replace("T", " ")}
                  </p>
                )}
                <p>{modal.task.notes || "暂无备注"}</p>
                <div className="p-actions">
                  <button
                    onClick={() => setModal({ kind: "edit", task: modal.task })}
                  >
                    编辑
                  </button>
                  <button onClick={() => mutateTask(modal.task, "doing")}>
                    开始
                  </button>
                  <button onClick={() => mutateTask(modal.task, "done")}>
                    标为完成
                  </button>
                  <button
                    className="p-danger"
                    onClick={() => mutateTask(modal.task, "cancelled")}
                  >
                    取消任务
                  </button>
                  <button
                    className="p-primary"
                    onClick={() =>
                      setModal({ kind: "schedule", task: modal.task })
                    }
                  >
                    安排时间
                  </button>
                </div>
                <h4>已安排的时段</h4>
                {(state.all_task_blocks || state.blocks)
                  .filter((b) => b.task_id === modal.task.id)
                  .map((b) => (
                    <div className="p-detail-row" key={b.id + b.start_at}>
                      <span>
                        {dateOf(b.start_at)} · {blockTimeLabel(b)}
                      </span>
                      <button
                        onClick={() =>
                          safeRun(() =>
                            api("/blocks/" + (b.source_id || b.id), "DELETE"),
                          )
                        }
                      >
                        取消安排
                      </button>
                    </div>
                  ))}
                <ReminderForm task={modal.task} state={state} run={safeRun} />
              </div>
            )}{" "}
            {state && modal?.kind === "block" && (
              <div className="p-task-detail">
                <h3>
                  {modal.block.title ||
                    state.tasks.find((t) => t.id === modal.block.task_id)
                      ?.title}
                </h3>
                <p>
                  {localValue(modal.block.start_at).replace("T", " ")} 至{" "}
                  {localValue(modal.block.end_at).replace("T", " ")}
                </p>
                {modal.block.conflicts?.map((c, i) => (
                  <p className="p-error" key={i}>
                    与 {c.title} 冲突
                    {c.start_at && c.end_at && (
                      <>
                        {" "}
                        · {localValue(c.start_at).replace("T", " ")} 至{" "}
                        {localValue(c.end_at).replace("T", " ")}
                      </>
                    )}
                  </p>
                ))}
                <BlockForm
                  state={state}
                  date={date}
                  block={modal.block}
                  task={state.tasks.find((t) => t.id === modal.block.task_id)}
                  onSave={(data) =>
                    run(() =>
                      api(
                        "/blocks/" + (modal.block.source_id || modal.block.id),
                        "PATCH",
                        { ...data, revision: modal.block.revision },
                      ),
                    )
                  }
                  onClose={() => setModal(null)}
                />
                <button
                  className="p-danger"
                  onClick={() =>
                    safeRun(async () => {
                      await api(
                        "/blocks/" + (modal.block.source_id || modal.block.id),
                        "DELETE",
                      );
                      setModal(null);
                    })
                  }
                >
                  取消此安排
                </button>
                {modal.block.task_id && (
                  <ReminderForm
                    task={
                      state.tasks.find((t) => t.id === modal.block.task_id)!
                    }
                    block={modal.block}
                    state={state}
                    run={safeRun}
                  />
                )}
              </div>
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}
function BlockForm({
  state,
  date,
  slot: selectedSlot,
  task,
  block,
  onSave,
  onClose,
}: {
  state: PlannerState;
  date: string;
  slot?: PlannerState["free_slots"][number];
  task?: Task;
  block?: Block;
  onSave: (d: Record<string, unknown>) => Promise<void>;
  onClose: () => void;
}) {
  const [error, setError] = useState("");
  const slot =
    selectedSlot || state.free_slots.find((s) => dateOf(s.start_at) === date);
  const slotEnd = (start: string, minutes: number) =>
    localValue(
      new Date(
        new Date(start).getTime() +
          Math.min(minutes, task?.remaining_min || 60) * 60000,
      ).toISOString(),
    );
  const [start, setStart] = useState(
    block
      ? localValue(block.start_at)
      : slot
        ? localValue(slot.start_at)
        : date + "T09:00",
  );
  const [end, setEnd] = useState(
    block
      ? localValue(block.end_at)
      : slot
        ? slotEnd(slot.start_at, slot.minutes)
        : date + "T10:00",
  );
  return (
    <form
      className="p-form"
      onSubmit={async (e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        try {
          await onSave({
            ...(!block
              ? {
                  kind: task ? "task" : "fixed",
                  ...(task ? { task_id: task.id } : {}),
                }
              : {}),
            title: f.get("title") || task?.title,
            ...(!task ? { notes: String(f.get("notes") || "") } : {}),
            ...blockTimePayload(
              iso(String(f.get("start"))),
              iso(String(f.get("end"))),
              f.get("repeat") === "on",
              block,
              state.fixed_rules.find(
                (rule) => rule.id === (block?.source_id || block?.id),
              ),
            ),
            repeat_weekly: f.get("repeat") === "on",
          });
          onClose();
        } catch (e) {
          setError((e as Error).message);
        }
      }}
    >
      {task ? (
        <p className="p-form-task">
          {task.title} · 剩余 {task.remaining_min ?? "未估算"} 分钟
        </p>
      ) : (
        <label>
          安排名称
          <input name="title" required defaultValue={block?.title} />
        </label>
      )}
      {task && !block && (
        <div className="p-slot-options">
          <strong>已知可用时段</strong>
          {state.free_slots.length ? (
            state.free_slots.map((slot) => (
              <button
                type="button"
                key={slot.start_at}
                onClick={() => {
                  setStart(localValue(slot.start_at));
                  setEnd(slotEnd(slot.start_at, slot.minutes));
                }}
              >
                {dateOf(slot.start_at)} {timeOf(slot.start_at)}–
                {timeOf(slot.end_at)} · {slot.minutes} 分钟
              </button>
            ))
          ) : (
            <p>当前范围没有已知空档，可修改可用时间或手动选择。</p>
          )}
        </div>
      )}
      <label>
        开始时间
        <input
          name="start"
          type="datetime-local"
          required
          value={start}
          onChange={(event) => setStart(event.target.value)}
        />
      </label>
      <label>
        结束时间
        <input
          name="end"
          type="datetime-local"
          required
          value={end}
          onChange={(event) => setEnd(event.target.value)}
        />
      </label>
      {block?.repeat_weekly && (
        <p className="p-form-task">
          正在编辑整条每周规则，修改将应用到所有周次。取消每周重复会将整条规则转换为当前选中日期的一次性安排。
        </p>
      )}
      {!task && (
        <label>
          安排备注
          <textarea name="notes" rows={2} defaultValue={block?.notes || ""} />
        </label>
      )}
      {!task && (
        <label className="p-check">
          <input
            name="repeat"
            type="checkbox"
            defaultChecked={block?.repeat_weekly}
          />
          每周重复
        </label>
      )}
      {task && <small>选择时段不会自动扣减工作量，完成后请手动更新。</small>}
      {error && (
        <p className="p-error" role="alert">
          {error}
        </p>
      )}
      <button className="p-primary">保存安排</button>
    </form>
  );
}
function ReminderForm({
  task,
  block,
  state,
  run,
}: {
  task: Task;
  block?: Block;
  state: PlannerState;
  run: (f: () => Promise<unknown>) => Promise<void>;
}) {
  const [error, setError] = useState("");
  const [lead, setLead] = useState(10);
  const [sendNow, setSendNow] = useState(false);
  if (!task) return null;
  return (
    <section className="p-reminder">
      <h4>邮件提醒</h4>
      <p>
        {state.settings.email_enabled ? "邮件已启用" : "邮件未启用"} ·{" "}
        {state.settings.email_verified ? "邮箱已验证" : "邮箱未验证"}
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            try {
              await api("/reminders", "POST", {
                task_id: task.id,
                ...(block ? { block_id: block.source_id || block.id } : {}),
                target: block ? "block" : "deadline",
                lead_min: lead,
                send_now: sendNow,
              });
              setError("");
            } catch (e) {
              setError((e as Error).message);
            }
          });
        }}
      >
        <label>
          {block ? "时段开始" : "任务截止"}前{" "}
          <input
            aria-label="提前分钟"
            type="number"
            min="0"
            value={lead}
            onChange={(e) => setLead(Number(e.target.value))}
          />{" "}
          分钟
        </label>
        <label className="p-check">
          <input
            type="checkbox"
            checked={sendNow}
            onChange={(e) => setSendNow(e.target.checked)}
          />
          若提醒时间已过，立即发送
        </label>
        <button>添加提醒</button>
      </form>
      {error && <p className="p-error">{error}</p>}
      {state.reminders
        .filter((r) => r.task_id === task.id)
        .map((r) => (
          <div className="p-detail-row" key={r.id}>
            <span>
              {dateOf(r.due_at)} {timeOf(r.due_at)} ·{" "}
              {{
                pending: "待发送",
                sent: "通道已接收",
                failed: "发送失败",
                uncertain: "发送结果待确认",
                cancelled: "已取消",
              }[r.status] || r.status}
              {r.error && <small>{r.error}</small>}
            </span>
            {r.status === "pending" && (
              <button
                onClick={() => run(() => api("/reminders/" + r.id, "DELETE"))}
              >
                取消
              </button>
            )}
          </div>
        ))}
    </section>
  );
}
