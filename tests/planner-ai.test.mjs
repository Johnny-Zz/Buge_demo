import assert from "node:assert/strict";
import test from "node:test";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import Module from "node:module";
import http from "node:http";
import ts from "typescript";

const filename = fileURLToPath(
  new URL("../lib/ai/planner.ts", import.meta.url),
);
const compiled = ts.transpileModule(fs.readFileSync(filename, "utf8"), {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2020,
    esModuleInterop: true,
  },
});
const aiModule = new Module(filename);
aiModule.paths = Module._nodeModulePaths(path.dirname(filename));
aiModule._compile(compiled.outputText, filename);
const {
  extractionInputSchema,
  extractionSchema,
  validateTaskImage,
  extractPlannerTasks,
  plannerModelStatus,
} = aiModule.exports;
const now = new Date("2026-12-08T07:10:00Z");
const item = {
  title: "交报告",
  kind: "task",
  deadline_date: "2026-12-11",
  deadline_at: null,
  remaining_min: null,
  notes: "",
  start_at: null,
  end_at: null,
  repeat_weekly: false,
  source_excerpt: "周五交报告",
  warnings: [],
};
const result = { summary: "识别到1项任务", items: [item], warnings: [] };
const png =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9ioAAAAASUVORK5CYII=";

test("input and output schemas reject blank input, invalid dates and incomplete intervals", () => {
  assert.equal(extractionInputSchema.safeParse({ text: " " }).success, false);
  assert.equal(
    extractionInputSchema.safeParse({ text: "", image: png }).success,
    true,
  );
  assert.equal(
    extractionSchema.safeParse({
      ...result,
      items: [{ ...item, deadline_date: "2026-02-30" }],
    }).success,
    false,
  );
  assert.equal(
    extractionSchema.safeParse({
      ...result,
      items: [{ ...item, start_at: "2026-12-09T15:00:00+08:00" }],
    }).success,
    false,
  );
  assert.equal(
    extractionSchema.safeParse({
      ...result,
      items: [{ ...item, deadline_at: "2026-12-10T18:00:00+08:00" }],
    }).success,
    false,
  );
});

test("images require a supported signature and an 8 MB bound", () => {
  assert.doesNotThrow(() => validateTaskImage(png));
  assert.throws(
    () => validateTaskImage("https://example.com/image.png"),
    (error) => error.status === 422,
  );
  assert.throws(
    () =>
      validateTaskImage(
        "data:image/png;base64," +
          Buffer.from("not-an-image").toString("base64"),
      ),
    (error) => error.status === 422,
  );
  const large = Buffer.alloc(8 * 1024 * 1024 + 1);
  assert.throws(
    () =>
      validateTaskImage("data:image/png;base64," + large.toString("base64")),
    (error) => error.status === 413,
  );
});

test("the model adapter uses live Beijing context, forwards images, validates output and sanitizes provider failures", async () => {
  const requests = [];
  const server = http.createServer(async (request, response) => {
    let body = "";
    for await (const chunk of request) body += chunk;
    const payload = JSON.parse(body);
    requests.push(payload);
    response.setHeader("Content-Type", "application/json");
    const text = payload.messages[1].content[0].text;
    if (text === "unauthorized") {
      response.statusCode = 401;
      response.end(
        JSON.stringify({
          error: { message: "test-only-secret should never be shown" },
        }),
      );
      return;
    }
    const content = text === "bad-json" ? "not JSON" : JSON.stringify(result);
    response.end(
      JSON.stringify({
        id: "test",
        object: "chat.completion",
        created: 1,
        model: "test-model",
        choices: [
          {
            index: 0,
            message: { role: "assistant", content },
            finish_reason: text === "truncated" ? "length" : "stop",
          },
        ],
      }),
    );
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const env = {
    DEEPSEEK_API_KEY: "legacy-test-only-secret",
    BUGE_AI_API_KEY: "test-only-secret",
    BUGE_AI_BASE_URL: `http://127.0.0.1:${server.address().port}`,
    BUGE_AI_MODEL: "test-text",
    BUGE_VISION_API_KEY: "test-only-secret",
    BUGE_VISION_MODEL: "test-vision",
    BUGE_VISION_BASE_URL: `http://127.0.0.1:${server.address().port}`,
  };
  const previous = Object.fromEntries(
    Object.keys(env).map((key) => [key, process.env[key]]),
  );
  Object.assign(process.env, env);
  try {
    const text = await extractPlannerTasks({ text: "周五交报告" }, now);
    assert.equal(text.items[0].start_at, null);
    assert.equal(text.items[0].remaining_min, null);
    const system = requests[0].messages[0].content;
    assert.ok(system.includes("2026年12月8日") && system.includes("15:10"));
    assert.equal(requests[0].response_format.type, "json_object");
    await extractPlannerTasks({ text: "通知截图", image: png }, now);
    assert.equal(requests[1].model, "test-vision");
    assert.equal(requests[1].messages[1].content[1].image_url.url, png);
    assert.ok(
      !JSON.stringify(plannerModelStatus()).includes("test-only-secret"),
    );
    await assert.rejects(
      extractPlannerTasks({ text: "unauthorized" }, now),
      (error) =>
        error.status === 503 && !error.message.includes("test-only-secret"),
    );
    await assert.rejects(
      extractPlannerTasks({ text: "bad-json" }, now),
      (error) => error.status === 502,
    );
    await assert.rejects(
      extractPlannerTasks({ text: "truncated" }, now),
      (error) => error.status === 502,
    );
    process.env.BUGE_VISION_BASE_URL = "https://unrelated.invalid/v1";
    delete process.env.BUGE_VISION_API_KEY;
    assert.equal(plannerModelStatus().vision_configured, false);
    await assert.rejects(
      extractPlannerTasks({ text: "图片", image: png }, now),
      (error) => error.status === 503,
    );
    delete process.env.BUGE_AI_API_KEY;
    assert.equal(plannerModelStatus().text_configured, false);
  } finally {
    for (const [key, value] of Object.entries(previous)) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
    server.closeAllConnections();
    await new Promise((resolve) => server.close(resolve));
  }
});
