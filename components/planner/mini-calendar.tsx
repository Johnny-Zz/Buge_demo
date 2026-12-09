"use client";

import { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { shiftDate } from "@/lib/planner-client";

export function MiniCalendar({
  date,
  today,
  week,
  onDate,
}: {
  date: string;
  today: string;
  week: boolean;
  onDate: (date: string) => void;
}) {
  const [monthOffset, setMonthOffset] = useState(0);
  const month = new Date(
    Date.UTC(
      Number(date.slice(0, 4)),
      Number(date.slice(5, 7)) - 1 + monthOffset,
      1,
    ),
  );
  const monthStart = month.toISOString().slice(0, 10);
  const gridStart = shiftDate(monthStart, -((month.getUTCDay() + 6) % 7));
  const selectedWeekday = new Date(date + "T12:00:00+08:00").getUTCDay();
  const weekStart = shiftDate(date, -((selectedWeekday + 6) % 7));
  const weekEnd = shiftDate(weekStart, 6);

  return (
    <div className="p-mini-calendar" aria-label="迷你月历">
      <div className="p-mini-toolbar">
        <strong>
          {month.getUTCFullYear()}年 {month.getUTCMonth() + 1}月
        </strong>
        <div>
          <button
            aria-label="月历上个月"
            onClick={() => setMonthOffset(monthOffset - 1)}
          >
            <ChevronLeft size={14} />
          </button>
          <button
            aria-label="月历下个月"
            onClick={() => setMonthOffset(monthOffset + 1)}
          >
            <ChevronRight size={14} />
          </button>
        </div>
      </div>
      <div className="p-mini-weekdays" aria-hidden="true">
        {["一", "二", "三", "四", "五", "六", "日"].map((day) => (
          <span key={day}>{day}</span>
        ))}
      </div>
      <div className="p-mini-dates">
        {Array.from({ length: 42 }, (_, index) => {
          const day = shiftDate(gridStart, index);
          const inSelection = week
            ? day >= weekStart && day <= weekEnd
            : day === date;
          return (
            <button
              key={day}
              aria-label={`跳转到 ${day}`}
              aria-pressed={day === date}
              aria-current={day === today ? "date" : undefined}
              className={[
                day.slice(0, 7) !== monthStart.slice(0, 7) ? "outside" : "",
                inSelection ? "in-selection" : "",
                day === today ? "is-today" : "",
              ].join(" ")}
              onClick={() => onDate(day)}
            >
              <span>{Number(day.slice(-2))}</span>
            </button>
          );
        })}
      </div>
      <div className="p-calendar-legend" aria-label="日历图例">
        <span>
          <i className="fixed" />
          固定安排
        </span>
        <span>
          <i className="task" />
          任务时段
        </span>
        <span>
          <i className="free" />
          可用空档
        </span>
      </div>
    </div>
  );
}
