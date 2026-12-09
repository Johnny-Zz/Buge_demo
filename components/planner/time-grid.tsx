"use client";

import { useEffect, useRef, type CSSProperties } from "react";
import {
  Block,
  PlannerState,
  dateOf,
  timeOf,
  shiftDate,
  blockTimeLabel,
} from "@/lib/planner-client";
import {
  HOUR_HEIGHT,
  clipToCalendarDay,
  layoutCalendarDay,
} from "@/lib/planner-calendar";

type FreeSlot = PlannerState["free_slots"][number];

export function TimeGrid({
  state,
  date,
  week,
  onDate,
  onBlock,
  onTask,
  onFreeSlot,
}: {
  state: PlannerState;
  date: string;
  week: boolean;
  onDate: (date: string) => void;
  onBlock: (block: Block) => void;
  onTask: (task: PlannerState["tasks"][number]) => void;
  onFreeSlot: (slot: FreeSlot) => void;
}) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const scrolledViewRef = useRef("");
  const weekday = new Date(date + "T12:00:00+08:00").getUTCDay();
  const monday = shiftDate(date, -((weekday + 6) % 7));
  const dates = week
    ? Array.from({ length: 7 }, (_, index) => shiftDate(monday, index))
    : [date];
  const today = dateOf(state.now);
  const nowMinute =
    (new Date(state.now).getTime() -
      new Date(today + "T00:00:00+08:00").getTime()) /
    60000;
  const hasToday = dates.includes(today);
  const tasks = new Map(state.tasks.map((task) => [task.id, task]));
  const deadlines = state.tasks.filter(
    (task) =>
      dates.includes(task.deadline_date || "") &&
      !["done", "cancelled"].includes(task.status),
  );

  useEffect(() => {
    const viewKey = `${date}:${week}`;
    if (scrolledViewRef.current === viewKey || !scrollRef.current) return;
    scrolledViewRef.current = viewKey;
    const hour = Number(timeOf(state.now).slice(0, 2));
    let startHour = 8;
    if (hasToday && hour < 8) startHour = Math.max(0, hour - 1);
    if (hasToday && hour >= 18) startHour = hour - 5;
    scrollRef.current.scrollTop = Math.max(0, startHour * HOUR_HEIGHT - 14);
    const selectedColumn = scrollRef.current.querySelector<HTMLElement>(
      `[data-date="${date}"]`,
    );
    if (selectedColumn) {
      const availableWidth = scrollRef.current.clientWidth - 56;
      scrollRef.current.scrollLeft = Math.max(
        0,
        selectedColumn.offsetLeft -
          56 -
          (availableWidth - selectedColumn.offsetWidth) / 2,
      );
    }
  }, [date, week, state.now, hasToday]);

  return (
    <div
      ref={scrollRef}
      className={`p-time-scroll ${week ? "is-week" : "is-day"}`}
      aria-label={week ? "每周时间网格" : "每日时间网格"}
      style={
        {
          "--calendar-days": dates.length,
          "--calendar-hour": `${HOUR_HEIGHT}px`,
        } as CSSProperties
      }
    >
      <div className="p-time-table">
        <div className="p-grid-header">
          <div className="p-grid-daynames">
            <div className="p-grid-timezone">GMT+8</div>
            {dates.map((day) => (
              <button
                key={day}
                className={`p-grid-date ${day === today ? "is-today" : ""}`}
                onClick={() => onDate(day)}
              >
                <span>
                  {new Intl.DateTimeFormat("zh-CN", {
                    weekday: "short",
                    timeZone: "Asia/Shanghai",
                  }).format(new Date(day + "T12:00:00+08:00"))}
                </span>
                <strong>{Number(day.slice(-2))}</strong>
              </button>
            ))}
          </div>
          {deadlines.length > 0 && (
            <div className="p-grid-deadlines">
              <div className="p-grid-timezone">截止</div>
              {dates.map((day) => (
                <div className="p-grid-deadline-day" key={day}>
                  {deadlines
                    .filter((task) => task.deadline_date === day)
                    .map((task) => (
                      <button
                        key={task.id}
                        onClick={() => onTask(task)}
                        title={`${task.title} · ${task.deadline_at ? timeOf(task.deadline_at) : "具体时刻未定"}截止`}
                      >
                        {task.deadline_at && (
                          <time>{timeOf(task.deadline_at)}</time>
                        )}
                        <span>{task.title}</span>
                      </button>
                    ))}
                </div>
              ))}
            </div>
          )}
        </div>
        <div className="p-grid-body" style={{ height: 24 * HOUR_HEIGHT }}>
          <div className="p-time-axis" aria-hidden="true">
            {Array.from({ length: 24 }, (_, hour) => (
              <span
                className="p-hour-label"
                key={hour}
                style={{
                  top: hour * HOUR_HEIGHT,
                  visibility:
                    hasToday && Math.abs(hour * 60 - nowMinute) < 15
                      ? "hidden"
                      : "visible",
                }}
              >
                {String(hour).padStart(2, "0")}:00
              </span>
            ))}
            {hasToday && (
              <time
                className="p-axis-now"
                style={{ top: Math.max(10, (nowMinute * HOUR_HEIGHT) / 60) }}
              >
                {timeOf(state.now)}
              </time>
            )}
          </div>
          {dates.map((day) => (
            <div
              key={day}
              className={`p-grid-column ${day === today ? "is-today" : ""}`}
              data-date={day}
            >
              {state.free_slots.map((slot) => {
                const interval = clipToCalendarDay(
                  slot.start_at,
                  slot.end_at,
                  day,
                );
                if (!interval) return null;
                const clippedSlot = {
                  start_at: new Date(
                    new Date(day + "T00:00:00+08:00").getTime() +
                      interval.startMinute * 60000,
                  ).toISOString(),
                  end_at: new Date(
                    new Date(day + "T00:00:00+08:00").getTime() +
                      interval.endMinute * 60000,
                  ).toISOString(),
                  minutes: Math.floor(
                    interval.endMinute - interval.startMinute,
                  ),
                };
                return (
                  <button
                    key={slot.start_at}
                    className="p-grid-free"
                    style={{
                      top: (interval.startMinute * HOUR_HEIGHT) / 60,
                      height:
                        ((interval.endMinute - interval.startMinute) *
                          HOUR_HEIGHT) /
                        60,
                    }}
                    title={`安排任务 · ${blockTimeLabel(clippedSlot)}`}
                    aria-label={`${day} ${blockTimeLabel(clippedSlot)} 可用空档，安排任务`}
                    onClick={() => onFreeSlot(clippedSlot)}
                  >
                    {interval.endMinute - interval.startMinute >= 30 && (
                      <span>＋ 可用空档</span>
                    )}
                  </button>
                );
              })}
              {layoutCalendarDay(state.blocks, day).map(
                ({
                  block,
                  startMinute,
                  endMinute,
                  displayEndMinute,
                  column,
                  columnCount,
                }) => {
                  const task = block.task_id
                    ? tasks.get(block.task_id)
                    : undefined;
                  const title = block.title || task?.title || "未命名安排";
                  const height =
                    ((displayEndMinute - startMinute) * HOUR_HEIGHT) / 60;
                  const startLabel =
                    startMinute === 0 ? "00:00" : timeOf(block.start_at);
                  const endLabel =
                    endMinute === 1440 ? "24:00" : timeOf(block.end_at);
                  return (
                    <button
                      key={block.id}
                      className={[
                        "p-grid-event",
                        block.kind === "fixed" ? "is-fixed" : "is-task",
                        task && ["done", "cancelled"].includes(task.status)
                          ? "is-completed"
                          : "",
                        block.conflicts?.length ? "is-conflicted" : "",
                        height < 38 ? "is-short" : "",
                      ].join(" ")}
                      style={{
                        top: (startMinute * HOUR_HEIGHT) / 60,
                        height: Math.max(1, height - 2),
                        left: `calc(${(column * 100) / columnCount}% + 3px)`,
                        width: `calc(${100 / columnCount}% - 6px)`,
                      }}
                      aria-label={`${title}，${blockTimeLabel(block)}${block.conflicts?.length ? "，存在冲突" : ""}`}
                      title={`${title}\n${blockTimeLabel(block)}${block.repeat_weekly ? " · 每周重复" : ""}${block.conflicts?.length ? " · 存在冲突" : ""}`}
                      onClick={() => onBlock(block)}
                    >
                      <strong>{title}</strong>
                      <time>
                        {startLabel}–{endLabel}
                      </time>
                      {height >= 70 && block.conflicts?.length ? (
                        <small>存在冲突</small>
                      ) : null}
                    </button>
                  );
                },
              )}
              {day === today && (
                <div
                  className="p-grid-now"
                  style={{ top: (nowMinute * HOUR_HEIGHT) / 60 }}
                  aria-label={`当前时间 ${timeOf(state.now)}`}
                />
              )}
            </div>
          ))}
          {hasToday && (
            <div
              className="p-grid-current-line"
              style={{ top: (nowMinute * HOUR_HEIGHT) / 60 }}
            />
          )}
        </div>
      </div>
    </div>
  );
}
