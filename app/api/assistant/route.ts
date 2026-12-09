import { NextResponse } from "next/server";
import {
  extractionInputSchema,
  extractPlannerTasks,
  plannerModelStatus,
  PlannerAiError,
} from "@/lib/ai/planner";

export const runtime = "nodejs";
export const maxDuration = 90;
const MAX_BODY = 12 * 1024 * 1024;

export async function GET() {
  try {
    return NextResponse.json(plannerModelStatus(), {
      headers: { "Cache-Control": "no-store" },
    });
  } catch {
    return NextResponse.json(
      { detail: "模型服务配置无效，请检查本机配置。" },
      { status: 503 },
    );
  }
}

export async function POST(request: Request) {
  try {
    const reader = request.body?.getReader();
    if (!reader)
      return NextResponse.json(
        { detail: "请输入文字或添加图片。" },
        { status: 422 },
      );
    const chunks: Uint8Array[] = [];
    let length = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      length += value.byteLength;
      if (length > MAX_BODY) {
        await reader.cancel();
        throw new PlannerAiError(413, "上传内容过大，请缩小图片后重试。");
      }
      chunks.push(value);
    }
    let body: unknown;
    try {
      body = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    } catch {
      return NextResponse.json(
        { detail: "请求内容无效，请重新输入。" },
        { status: 422 },
      );
    }
    const parsed = extractionInputSchema.safeParse(body);
    if (!parsed.success)
      return NextResponse.json(
        { detail: "请输入不超过10000字的描述，或添加一张图片。" },
        { status: 422 },
      );
    return NextResponse.json(
      await extractPlannerTasks(parsed.data, new Date(), request.signal),
      {
        headers: { "Cache-Control": "no-store" },
      },
    );
  } catch (error) {
    return NextResponse.json(
      {
        detail:
          error instanceof PlannerAiError
            ? error.message
            : "识别服务暂时不可用，请检查模型配置。",
      },
      { status: error instanceof PlannerAiError ? error.status : 503 },
    );
  }
}
