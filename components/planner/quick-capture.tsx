"use client";

import { useState } from "react";
import { ArrowUp, Inbox, Plus, Sparkles } from "lucide-react";

export function QuickCapture({
  onSave,
  onDetailedEntry,
  onRecognize,
}: {
  onSave: (title: string) => Promise<void>;
  onDetailedEntry: () => void;
  onRecognize: (text: string) => void;
}) {
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  return (
    <form
      className="p-capture"
      onSubmit={async (event) => {
        event.preventDefault();
        const title = draft.trim();
        if (!title || saving) return;
        setSaving(true);
        setError("");
        try {
          await onSave(title);
          setDraft("");
          setMessage("已保存到收集箱");
        } catch (error) {
          setError((error as Error).message);
        } finally {
          setSaving(false);
        }
      }}
    >
      <textarea
        aria-label="快速收集任务"
        placeholder="记下一件事，保存到收集箱…"
        maxLength={200}
        rows={2}
        value={draft}
        disabled={saving}
        onChange={(event) => {
          setDraft(event.target.value);
          setMessage("");
        }}
        onKeyDown={(event) => {
          if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
            event.preventDefault();
            event.currentTarget.form?.requestSubmit();
          }
        }}
      />
      <div className="p-capture-toolbar">
        <button
          type="button"
          aria-label="添加详细任务"
          onClick={onDetailedEntry}
        >
          <Plus size={17} />
        </button>
        <span className="p-capture-context">
          <Inbox size={14} />
          收集箱
        </span>
        <button
          type="button"
          aria-label="AI 识别描述"
          disabled={saving}
          onClick={() => onRecognize(draft)}
        >
          <Sparkles size={15} />
          AI 识别
        </button>
        <span className="p-capture-status" role="status">
          {saving ? "保存中…" : message}
        </span>
        <span className="p-capture-shortcut">⌘ / Ctrl ↵</span>
        <button
          className="p-capture-send"
          aria-label="保存到收集箱"
          disabled={saving || !draft.trim()}
        >
          <ArrowUp size={19} />
        </button>
      </div>
      {error && (
        <p className="p-capture-error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
