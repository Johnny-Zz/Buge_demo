"use client";

import { BookOpen, CalendarDays, FileText, Plus } from "lucide-react";
import {
  Block,
  PlannerState,
  dateOf,
  timeOf,
  shiftDate,
  blockOverlapsDate,
  blockTimeLabel,
} from "@/lib/planner-client";

type FreeSlot = PlannerState["free_slots"][number];

export function Calendar({
  state,
  date,
  week,
  onBlock,
  onDate,
  onFreeSlot,
}: {
  state: PlannerState;
  date: string;
  week: boolean;
  onBlock: (block: Block) => void;
  onDate: (date: string) => void;
  onFreeSlot: (slot: FreeSlot) => void;
}) {
  const day = new Date(date + "T12:00:00+08:00").getUTCDay();
  const monday = shiftDate(date, -((day + 6) % 7));
  const dates = week
    ? Array.from({ length: 7 }, (_, index) => shiftDate(monday, index))
    : [date];

  return (
    <div className={week ? "p-week" : "p-day"}>
      {dates.map((dayDate) => {
        const blocks = state.blocks.filter((block) =>
          blockOverlapsDate(block, dayDate),
        );
        const slots = state.free_slots.filter((slot) =>
          blockOverlapsDate(slot, dayDate),
        );
        const entries = [
          ...blocks.map((block) => ({
            kind: "block" as const,
            start: block.start_at,
            block,
          })),
          ...slots.map((slot) => ({
            kind: "slot" as const,
            start: slot.start_at,
            slot,
          })),
          ...(!week && dayDate === dateOf(state.now)
            ? [{ kind: "now" as const, start: state.now }]
            : []),
        ].sort(
          (first, second) =>
            new Date(first.start).getTime() - new Date(second.start).getTime(),
        );
        const weekday = new Date(dayDate + "T12:00:00+08:00").getUTCDay() || 7;
        const windows = state.availability.filter(
          (window) => window.weekday === weekday,
        );

        return (
          <section className="p-calendar-day" key={dayDate}>
            {week && (
              <button className="p-day-heading" onClick={() => onDate(dayDate)}>
                <span>
                  {new Intl.DateTimeFormat("zh-CN", {
                    weekday: "short",
                    timeZone: "Asia/Shanghai",
                  }).format(new Date(dayDate + "T12:00:00+08:00"))}
                </span>
                <strong>{Number(dayDate.slice(-2))}</strong>
                {dayDate === dateOf(state.now) && <em>今天</em>}
              </button>
            )}
            <p className="p-availability">
              {windows.length
                ? "可用时间 " +
                  windows
                    .map((window) => `${window.start}–${window.end}`)
                    .join(" / ")
                : "可用时间尚未设置"}
            </p>
            <div className="p-events">
              {entries.map((entry) =>
                entry.kind === "now" ? (
                  <div className="p-now-marker" key="now">
                    <time>{timeOf(state.now)}</time>
                    <span>
                      <i />
                      现在
                    </span>
                  </div>
                ) : (
                  <div
                    className="p-timeline-row"
                    key={
                      entry.kind === "block"
                        ? entry.block.id
                        : entry.slot.start_at
                    }
                  >
                    <time>
                      {dateOf(entry.start) < dayDate
                        ? "跨日"
                        : timeOf(entry.start)}
                    </time>
                    {entry.kind === "block" ? (
                      <button
                        className={
                          "p-event " +
                          (entry.block.kind === "fixed" ? "p-fixed " : "") +
                          (entry.block.conflicts?.length ? "p-conflicted" : "")
                        }
                        onClick={() => onBlock(entry.block)}
                      >
                        {entry.block.kind === "fixed" ? (
                          <BookOpen size={20} strokeWidth={1.4} />
                        ) : (
                          <FileText size={20} strokeWidth={1.4} />
                        )}
                        <span className="p-event-body">
                          <span className="p-event-time">
                            {blockTimeLabel(entry.block)}
                          </span>
                          <strong>
                            {entry.block.title ||
                              state.tasks.find(
                                (task) => task.id === entry.block.task_id,
                              )?.title}
                          </strong>
                          <small>
                            {entry.block.kind === "fixed"
                              ? "固定安排"
                              : "任务时段"}
                            {entry.block.repeat_weekly ? " · 每周重复" : ""}
                            {entry.block.conflicts?.length ? " · 存在冲突" : ""}
                          </small>
                        </span>
                      </button>
                    ) : (
                      <button
                        className="p-slot"
                        onClick={() => onFreeSlot(entry.slot)}
                      >
                        <Plus size={19} strokeWidth={1.4} />
                        <span>
                          <strong>{blockTimeLabel(entry.slot)}</strong>
                          <small>可用空档 · {entry.slot.minutes} 分钟</small>
                        </span>
                      </button>
                    )}
                  </div>
                ),
              )}
              {blocks.length === 0 && slots.length === 0 && (
                <div className="p-calendar-empty">
                  <CalendarDays size={28} strokeWidth={1.3} />
                  <strong>这一天还没有安排</strong>
                  <p>先收集任务，再为它留出时间。</p>
                </div>
              )}
            </div>
            {state.tasks
              .filter(
                (task) =>
                  task.deadline_date === dayDate &&
                  !["done", "cancelled"].includes(task.status),
              )
              .map((task) => (
                <div className="p-deadline" key={task.id}>
                  <span>截止</span>
                  {task.deadline_at
                    ? timeOf(task.deadline_at)
                    : "具体时刻未定"}{" "}
                  · {task.title}
                </div>
              ))}
          </section>
        );
      })}
    </div>
  );
}
