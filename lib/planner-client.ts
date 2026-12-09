export interface Task {
  id: string;
  title: string;
  deadline_date: string | null;
  deadline_at: string | null;
  remaining_min: number | null;
  notes: string;
  status: "todo" | "doing" | "done" | "cancelled";
  revision: number;
  started_at: string | null;
  completed_at: string | null;
}
export interface Block {
  id: string;
  source_id?: string;
  title: string;
  notes?: string;
  task_id: string | null;
  kind: "fixed" | "task";
  start_at: string;
  end_at: string;
  repeat_weekly: boolean;
  revision: number;
  conflicts?: { title: string; start_at?: string; end_at?: string }[];
}

export interface AiDraft {
  title: string;
  kind: "task" | "fixed";
  deadline_date: string | null;
  deadline_at: string | null;
  remaining_min: number | null;
  notes: string;
  start_at: string | null;
  end_at: string | null;
  repeat_weekly: boolean;
  source_excerpt: string;
  warnings: string[];
}

export interface AiExtraction {
  summary: string;
  items: AiDraft[];
  warnings: string[];
}

export interface AiModelStatus {
  text_configured: boolean;
  text_model: string | null;
  vision_configured: boolean;
  vision_model: string | null;
}
export interface Availability {
  weekday: number;
  start: string;
  end: string;
}
export interface Risk {
  id: string;
  task_id: string | null;
  task_ids?: string[];
  reason: string;
  title: string;
  detail: string;
  shortfall_min?: number;
  snoozed: boolean;
  disabled: boolean;
}
export interface Reminder {
  id: string;
  task_id: string;
  block_id: string | null;
  target: string;
  lead_min: number;
  due_at: string;
  status: string;
  error: string | null;
}
export interface PlannerState {
  now: string;
  date: string;
  tasks: Task[];
  blocks: Block[];
  fixed_rules: Block[];
  all_task_blocks?: Block[];
  availability: Availability[];
  reminders: Reminder[];
  risks: Risk[];
  free_slots: { start_at: string; end_at: string; minutes: number }[];
  capacities: {
    task_id: string;
    available_min: number;
    planned_min: number;
    shortfall_min: number;
  }[];
  settings: {
    email: string;
    email_verified: boolean;
    email_enabled: boolean;
    smtp_configured: boolean;
  };
}
export async function api<T = unknown>(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const r = await fetch("/api/planner" + path, {
    method,
    signal,
    headers: { "Content-Type": "application/json" },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  const data = await r.json();
  if (!r.ok)
    throw new Error(
      typeof data.detail === "string"
        ? r.status === 409 && data.detail.includes("记录已经更新")
          ? "记录已经更新。输入已保留，请关闭并重新打开表单加载最新记录后重试。"
          : data.detail
        : "操作未完成，请检查输入后重试",
    );
  return data;
}
export const dateOf = (value: string) =>
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(value));
export const timeOf = (value: string) =>
  new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(value));
export const localValue = (value: string) =>
  dateOf(value) + "T" + timeOf(value);
export const iso = (value: string) => value + ":00+08:00";
export const shiftDate = (date: string, days: number) =>
  new Date(new Date(date + "T12:00:00+08:00").getTime() + days * 86400000)
    .toISOString()
    .slice(0, 10);

export function blockTimePayload(
  startAt: string,
  endAt: string,
  repeatWeekly: boolean,
  occurrence?: Block,
  source?: Block,
) {
  if (!occurrence?.repeat_weekly || !repeatWeekly) {
    return { start_at: startAt, end_at: endAt };
  }
  if (!source) throw new Error("未找到每周规则，请刷新后重试");
  const translate = (input: string, shown: string, anchor: string) =>
    new Date(
      new Date(anchor).getTime() +
        new Date(input).getTime() -
        new Date(shown).getTime(),
    ).toISOString();
  return {
    start_at: translate(startAt, occurrence.start_at, source.start_at),
    end_at: translate(endAt, occurrence.end_at, source.end_at),
  };
}

export function blockOverlapsDate(
  block: Pick<Block, "start_at" | "end_at">,
  date: string,
) {
  const dayStart = new Date(date + "T00:00:00+08:00").getTime();
  const nextDayStart = dayStart + 86_400_000;
  return (
    new Date(block.start_at).getTime() < nextDayStart &&
    new Date(block.end_at).getTime() > dayStart
  );
}

export function blockTimeLabel(block: Pick<Block, "start_at" | "end_at">) {
  if (dateOf(block.start_at) === dateOf(block.end_at)) {
    return `${timeOf(block.start_at)} — ${timeOf(block.end_at)}`;
  }
  return `${dateOf(block.start_at).slice(5)} ${timeOf(block.start_at)} — ${dateOf(block.end_at).slice(5)} ${timeOf(block.end_at)}`;
}
