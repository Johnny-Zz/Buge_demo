"use client";

import Image from "next/image";
import { useEffect, useRef, useState } from "react";
import { ImagePlus, Sparkles, X } from "lucide-react";
import {
  AiDraft,
  AiExtraction,
  AiModelStatus,
  api,
  iso,
  localValue,
  timeOf,
} from "@/lib/planner-client";

type Destination = "inbox" | "task_schedule" | "fixed";
type ReviewItem = AiDraft & { selected: boolean; destination: Destination };

export function AiCapture({
  initialText = "",
  onSaved,
  onClose,
  onSavingChange,
}: {
  initialText?: string;
  onSaved: () => Promise<void>;
  onClose: () => void;
  onSavingChange: (saving: boolean) => void;
}) {
  const [text, setText] = useState(initialText);
  const [image, setImage] = useState<string | null>(null);
  const [imageName, setImageName] = useState("");
  const [status, setStatus] = useState<AiModelStatus | null>(null);
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [extraction, setExtraction] = useState<AiExtraction | null>(null);
  const [requestId, setRequestId] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const [imageLoading, setImageLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");
  const controllerRef = useRef<AbortController | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    void fetch("/api/assistant", {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(async (response) => {
        if (response.ok) setStatus(await response.json());
      })
      .catch(() => {});
    return () => {
      controller.abort();
      controllerRef.current?.abort();
    };
  }, []);

  async function selectImage(file: File) {
    if (analyzing || imageLoading) return;
    setError("");
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
      setError("请选择 PNG、JPEG 或 WebP 图片。");
      return;
    }
    if (file.size > 8 * 1024 * 1024) {
      setError("图片最大支持 8 MB，请缩小后重试。");
      return;
    }
    setImageLoading(true);
    try {
      const data = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result));
        reader.onerror = () => reject(new Error("图片读取失败，请重新选择。"));
        reader.readAsDataURL(file);
      });
      setImage(data);
      setImageName(file.name || "粘贴的图片");
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setImageLoading(false);
    }
  }

  async function recognize() {
    if (analyzing || imageLoading || (!text.trim() && !image)) return;
    setAnalyzing(true);
    setError("");
    const controller = new AbortController();
    controllerRef.current = controller;
    try {
      const response = await fetch("/api/assistant", {
        method: "POST",
        signal: controller.signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, ...(image ? { image } : {}) }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "识别失败，请重试。");
      const result = data as AiExtraction;
      setExtraction(result);
      setItems(
        result.items.map((item) => ({
          ...item,
          selected: true,
          destination:
            item.kind === "fixed"
              ? "fixed"
              : item.start_at && item.end_at
                ? "task_schedule"
                : "inbox",
        })),
      );
      setRequestId(crypto.randomUUID());
    } catch (error) {
      if (!controller.signal.aborted) {
        setError(
          error instanceof TypeError || error instanceof SyntaxError
            ? "识别服务连接中断，请稍后重试。"
            : (error as Error).message,
        );
      }
    } finally {
      setAnalyzing(false);
    }
  }

  function update(index: number, patch: Partial<ReviewItem>) {
    setItems((current) =>
      current.map((item, position) =>
        position === index ? { ...item, ...patch } : item,
      ),
    );
  }

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving || saved) return;
    const selected = items.filter((item) => item.selected);
    if (!selected.length) return;
    setSaving(true);
    onSavingChange(true);
    setError("");
    try {
      const result = await api<{
        tasks: unknown[];
        blocks: { kind: string }[];
      }>("/imports", "POST", {
        request_id: requestId,
        items: selected.map((item) => ({
          title: item.title,
          destination: item.destination,
          deadline_date:
            item.destination === "fixed" ? null : item.deadline_date,
          deadline_at: item.destination === "fixed" ? null : item.deadline_at,
          remaining_min:
            item.destination === "fixed" ? null : item.remaining_min,
          notes: item.notes,
          start_at: item.destination === "inbox" ? null : item.start_at,
          end_at: item.destination === "inbox" ? null : item.end_at,
          repeat_weekly: item.destination === "fixed" && item.repeat_weekly,
        })),
      });
      const fixed = result.blocks.filter(
        (block) => block.kind === "fixed",
      ).length;
      const slots = result.blocks.length - fixed;
      setSaved(
        `已保存 ${result.tasks.length} 项任务、${fixed} 项固定日程，安排 ${slots} 个任务时段。`,
      );
      try {
        await onSaved();
      } catch {
        setError("内容已保存，列表刷新失败。关闭此窗口后可刷新页面查看。");
      }
    } catch (error) {
      setError(
        error instanceof TypeError || error instanceof SyntaxError
          ? "保存结果暂未确认，请保持当前草稿并重试保存。"
          : (error as Error).message,
      );
    } finally {
      setSaving(false);
      onSavingChange(false);
    }
  }

  return (
    <div className="p-ai-capture">
      {!extraction ? (
        <div className="p-form">
          <label>
            描述任务或粘贴通知
            <textarea
              aria-label="AI 任务描述"
              value={text}
              maxLength={10000}
              rows={5}
              disabled={analyzing || imageLoading}
              placeholder="例如：明天下午三点到四点开项目会，周五18点前交报告，报告还需90分钟。"
              onChange={(event) => setText(event.target.value)}
              onPaste={(event) => {
                const pasted = Array.from(event.clipboardData.files).find(
                  (file) => file.type.startsWith("image/"),
                );
                if (pasted) {
                  event.preventDefault();
                  void selectImage(pasted);
                }
              }}
            />
          </label>
          <input
            ref={fileRef}
            type="file"
            disabled={analyzing || imageLoading}
            hidden
            accept="image/png,image/jpeg,image/webp"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void selectImage(file);
              event.target.value = "";
            }}
          />
          {image && (
            <div className="p-ai-image">
              <Image
                src={image}
                alt="待识别的图片"
                width={200}
                height={130}
                unoptimized
                style={{ width: "auto", height: "auto" }}
              />
              <span>{imageName}</span>
              <button
                type="button"
                disabled={analyzing || imageLoading}
                aria-label="移除图片"
                onClick={() => {
                  setImage(null);
                  setImageName("");
                }}
              >
                <X size={16} />
              </button>
            </div>
          )}
          <div className="p-actions">
            <button
              type="button"
              disabled={analyzing || imageLoading}
              onClick={() => fileRef.current?.click()}
            >
              <ImagePlus size={16} />
              {image ? "更换图片" : "添加图片"}
            </button>
            <button
              type="button"
              className="p-primary"
              disabled={analyzing || imageLoading || (!text.trim() && !image)}
              onClick={() => void recognize()}
            >
              <Sparkles size={16} />
              {imageLoading
                ? "读取图片…"
                : analyzing
                  ? "正在识别…"
                  : "识别任务"}
            </button>
          </div>
          <p className="p-ai-hint">
            支持通知、课表和聊天截图，也可直接粘贴图片。单图最大8MB，每次最多30项。识别结果确认后保存。文字和图片将发送到你配置的模型服务。
          </p>
          {status && (
            <p className="p-ai-hint">
              {image ? "识图" : "文字"}模型 ·{" "}
              {(image ? status.vision_configured : status.text_configured)
                ? image
                  ? status.vision_model
                  : status.text_model
                : "待配置"}
            </p>
          )}
        </div>
      ) : (
        <form className="p-form" onSubmit={(event) => void save(event)}>
          <p className="p-ai-summary">{extraction.summary}</p>
          {extraction.warnings.map((warning, index) => (
            <p className="p-ai-warning" key={index}>
              {warning}
            </p>
          ))}
          <fieldset className="p-ai-review" disabled={saving || Boolean(saved)}>
            {items.map((item, index) => (
              <section className="p-ai-item" key={index}>
                <label className="p-check">
                  <input
                    type="checkbox"
                    aria-label={`保存第 ${index + 1} 项`}
                    checked={item.selected}
                    onChange={(event) =>
                      update(index, { selected: event.target.checked })
                    }
                  />
                  保存此项
                </label>
                <fieldset disabled={!item.selected}>
                  <label>
                    名称
                    <input
                      aria-label={`第 ${index + 1} 项名称`}
                      required
                      maxLength={200}
                      value={item.title}
                      onChange={(event) =>
                        update(index, { title: event.target.value })
                      }
                    />
                  </label>
                  <label>
                    保存方式
                    <select
                      value={item.destination}
                      aria-label={`第 ${index + 1} 项保存方式`}
                      onChange={(event) =>
                        update(index, {
                          destination: event.target.value as Destination,
                          repeat_weekly:
                            event.target.value === "fixed" &&
                            item.repeat_weekly,
                        })
                      }
                    >
                      <option value="inbox">任务 · 保存到收集箱</option>
                      <option value="task_schedule">
                        任务 · 同时安排执行时段
                      </option>
                      <option value="fixed">固定日程 · 加入日历</option>
                    </select>
                  </label>
                  {item.destination !== "fixed" && (
                    <>
                      <div className="p-fields">
                        <label>
                          截止日期
                          <input
                            type="date"
                            aria-label={`第 ${index + 1} 项截止日期`}
                            value={item.deadline_date || ""}
                            onChange={(event) =>
                              update(index, {
                                deadline_date: event.target.value || null,
                                deadline_at:
                                  event.target.value && item.deadline_at
                                    ? iso(
                                        `${event.target.value}T${timeOf(item.deadline_at)}`,
                                      )
                                    : null,
                              })
                            }
                          />
                        </label>
                        <label>
                          截止时刻
                          <input
                            type="time"
                            aria-label={`第 ${index + 1} 项截止时刻`}
                            disabled={!item.deadline_date}
                            value={
                              item.deadline_at ? timeOf(item.deadline_at) : ""
                            }
                            onChange={(event) =>
                              update(index, {
                                deadline_at:
                                  event.target.value && item.deadline_date
                                    ? iso(
                                        `${item.deadline_date}T${event.target.value}`,
                                      )
                                    : null,
                              })
                            }
                          />
                        </label>
                      </div>
                      <label>
                        预计剩余分钟
                        <input
                          type="number"
                          min={1}
                          max={525600}
                          aria-label={`第 ${index + 1} 项剩余分钟`}
                          value={item.remaining_min ?? ""}
                          onChange={(event) =>
                            update(index, {
                              remaining_min: event.target.value
                                ? Number(event.target.value)
                                : null,
                            })
                          }
                        />
                      </label>
                    </>
                  )}
                  {item.destination !== "inbox" && (
                    <>
                      <div className="p-fields">
                        <label>
                          执行开始
                          <input
                            type="datetime-local"
                            required
                            aria-label={`第 ${index + 1} 项执行开始`}
                            value={
                              item.start_at ? localValue(item.start_at) : ""
                            }
                            onChange={(event) =>
                              update(index, {
                                start_at: event.target.value
                                  ? iso(event.target.value)
                                  : null,
                              })
                            }
                          />
                        </label>
                        <label>
                          执行结束
                          <input
                            type="datetime-local"
                            required
                            aria-label={`第 ${index + 1} 项执行结束`}
                            value={item.end_at ? localValue(item.end_at) : ""}
                            onChange={(event) =>
                              update(index, {
                                end_at: event.target.value
                                  ? iso(event.target.value)
                                  : null,
                              })
                            }
                          />
                        </label>
                      </div>
                      {item.destination === "fixed" && (
                        <label className="p-check">
                          <input
                            type="checkbox"
                            checked={item.repeat_weekly}
                            onChange={(event) =>
                              update(index, {
                                repeat_weekly: event.target.checked,
                              })
                            }
                          />
                          每周重复
                        </label>
                      )}
                    </>
                  )}
                  <label>
                    备注
                    <textarea
                      rows={2}
                      value={item.notes}
                      maxLength={10000}
                      onChange={(event) =>
                        update(index, { notes: event.target.value })
                      }
                    />
                  </label>
                </fieldset>
                {item.warnings.map((warning, warningIndex) => (
                  <p className="p-ai-warning" key={warningIndex}>
                    {warning}
                  </p>
                ))}
                {item.source_excerpt && (
                  <details>
                    <summary>识别依据</summary>
                    <blockquote>{item.source_excerpt}</blockquote>
                  </details>
                )}
              </section>
            ))}
          </fieldset>
          {!items.length && <p>可以补充描述或更换更清晰的图片后重新识别。</p>}
          {saved && <p role="status">{saved}</p>}
          <div className="p-actions">
            {saved ? (
              <button type="button" className="p-primary" onClick={onClose}>
                完成
              </button>
            ) : (
              <>
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => {
                    setExtraction(null);
                    setItems([]);
                    setError("");
                  }}
                >
                  返回修改输入
                </button>
                <button
                  className="p-primary"
                  disabled={saving || !items.some((item) => item.selected)}
                >
                  {saving
                    ? "保存中…"
                    : `确认保存 ${items.filter((item) => item.selected).length} 项`}
                </button>
              </>
            )}
          </div>
        </form>
      )}
      {error && (
        <p role="alert" className="p-error">
          {error}
        </p>
      )}
    </div>
  );
}
