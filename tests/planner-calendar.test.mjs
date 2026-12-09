import assert from "node:assert/strict";
import test from "node:test";
import fs from "node:fs";
import { fileURLToPath } from "node:url";
import Module from "node:module";
import ts from "typescript";

const filename = fileURLToPath(
  new URL("../lib/planner-calendar.ts", import.meta.url),
);
const compiled = ts.transpileModule(fs.readFileSync(filename, "utf8"), {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2020,
  },
});
const calendarModule = new Module(filename);
calendarModule._compile(compiled.outputText, filename);
const { clipToCalendarDay, layoutCalendarDay } = calendarModule.exports;

const day = "2026-11-17";
const at = (time) => `${day}T${time}:00+08:00`;
const block = (id, start, end) => ({
  id,
  start_at: at(start),
  end_at: at(end),
});

test("clips overnight events to each day without duplicating an event ending at midnight", () => {
  assert.deepEqual(
    clipToCalendarDay("2026-11-16T23:30:00+08:00", at("00:30"), day),
    {
      startMinute: 0,
      endMinute: 30,
    },
  );
  assert.equal(
    clipToCalendarDay("2026-11-16T23:30:00+08:00", at("00:00"), day),
    null,
  );
  assert.deepEqual(
    clipToCalendarDay(at("23:30"), "2026-11-18T00:30:00+08:00", day),
    {
      startMinute: 1410,
      endMinute: 1440,
    },
  );
});

test("aligns timestamps in different offsets to the Beijing time axis", () => {
  assert.deepEqual(
    clipToCalendarDay("2026-11-17T01:00:00Z", "2026-11-17T02:30:00Z", day),
    {
      startMinute: 540,
      endMinute: 630,
    },
  );
});

test("overlapping events sit side by side while a later event uses the full column", () => {
  const placements = layoutCalendarDay(
    [
      block("later", "11:00", "12:00"),
      block("first", "09:00", "11:00"),
      block("second", "09:30", "10:30"),
      block("third", "10:30", "11:00"),
    ],
    day,
  );
  assert.deepEqual(
    placements.map(({ block, column, columnCount }) => [
      block.id,
      column,
      columnCount,
    ]),
    [
      ["first", 0, 2],
      ["second", 1, 2],
      ["third", 1, 2],
      ["later", 0, 1],
    ],
  );
});

test("adjacent events share a column and chained overlaps reuse available space", () => {
  const adjacent = layoutCalendarDay(
    [block("a", "09:00", "10:00"), block("b", "10:00", "11:00")],
    day,
  );
  assert.deepEqual(
    adjacent.map((item) => item.columnCount),
    [1, 1],
  );
  const chained = layoutCalendarDay(
    [
      block("a", "09:00", "10:00"),
      block("b", "09:30", "10:30"),
      block("c", "10:00", "11:00"),
    ],
    day,
  );
  assert.deepEqual(
    chained.map((item) => [item.column, item.columnCount]),
    [
      [0, 2],
      [1, 2],
      [0, 2],
    ],
  );
});

test("short events remain visible without covering adjacent short events or extending past the day", () => {
  const short = layoutCalendarDay(
    [block("a", "09:00", "09:05"), block("b", "09:05", "09:10")],
    day,
  );
  assert.notEqual(short[0].column, short[1].column);
  const late = layoutCalendarDay([block("late", "23:58", "23:59")], day)[0];
  assert.equal(late.displayEndMinute, 1440);
  assert.equal(late.endMinute, 1439);
});

test("layout leaves saved event times and revisions intact", () => {
  const original = { ...block("saved", "09:00", "10:00"), revision: 7 };
  const snapshot = JSON.stringify(original);
  layoutCalendarDay([original], day);
  assert.equal(JSON.stringify(original), snapshot);
});
