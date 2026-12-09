"use client";

import Link from "next/link";
import { useEffect } from "react";

export default function ErrorPage({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-background px-6 text-foreground">
      <div className="w-full max-w-lg rounded-2xl border border-border bg-card p-8 shadow-sm">
        <p className="mb-3 text-sm font-medium text-destructive">页面暂时无法加载</p>
        <h1 className="text-2xl font-semibold tracking-tight">出了点问题</h1>
        <p className="mt-3 text-sm leading-6 text-muted-foreground">
          数据不会因为这次错误被清空。可以先重试；如果仍然失败，回到工作台后检查
          Python 服务是否在 8000 端口运行。
        </p>
        {error.digest ? (
          <p className="mt-3 font-mono text-xs text-muted-foreground">错误编号：{error.digest}</p>
        ) : null}
        <div className="mt-6 flex flex-wrap gap-3">
          <button
            type="button"
            onClick={reset}
            className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition hover:opacity-90"
          >
            重试
          </button>
          <Link
            href="/"
            className="rounded-lg border border-border px-4 py-2 text-sm font-medium transition hover:bg-accent"
          >
            回到工作台
          </Link>
        </div>
      </div>
    </main>
  );
}
