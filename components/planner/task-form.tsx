"use client";
import { useState } from "react";
import { Task } from "@/lib/planner-client";
export function TaskForm({
  task,
  onSave,
  onClose,
}: {
  task?: Task;
  onSave: (data: Record<string, unknown>) => Promise<void>;
  onClose: () => void;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="p-form"
      onSubmit={async (e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        setBusy(true);
        setError("");
        try {
          await onSave({
            title: f.get("title"),
            deadline_date: f.get("date") || null,
            deadline_at:
              f.get("date") && f.get("time")
                ? `${f.get("date")}T${f.get("time")}:00+08:00`
                : null,
            remaining_min: f.get("minutes") ? Number(f.get("minutes")) : null,
            notes: f.get("notes"),
            ...(task ? { revision: task.revision } : {}),
          });
          onClose();
        } catch (e) {
          setError((e as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      <label>
        任务名称
        <input
          name="title"
          required
          autoFocus
          placeholder="有什么事想要完成？"
          defaultValue={task?.title}
        />
      </label>
      <div className="p-fields">
        <label>
          截止日期 · 可选
          <input
            type="date"
            name="date"
            defaultValue={task?.deadline_date || ""}
          />
        </label>
        <label>
          具体时间 · 可选
          <input
            type="time"
            name="time"
            defaultValue={
              task?.deadline_at
                ? new Date(task.deadline_at).toLocaleTimeString("en-GB", {
                    timeZone: "Asia/Shanghai",
                    hour: "2-digit",
                    minute: "2-digit",
                  })
                : ""
            }
          />
        </label>
      </div>
      <label>
        还需多少分钟 · 可选
        <input
          name="minutes"
          type="number"
          min="1"
          step="1"
          placeholder="例如 60"
          defaultValue={task?.remaining_min ?? ""}
        />
      </label>
      <label>
        备注
        <textarea name="notes" rows={3} defaultValue={task?.notes} />
      </label>
      {error && (
        <p role="alert" className="p-error">
          {error}
        </p>
      )}
      <div className="p-actions">
        <button type="button" onClick={onClose}>
          取消
        </button>
        <button className="p-primary" disabled={busy}>
          {busy ? "保存中…" : "保存任务"}
        </button>
      </div>
    </form>
  );
}
