import type { Block } from "./planner-client";

export const HOUR_HEIGHT = 64;
const MINUTES_PER_DAY = 1440;
const MIN_EVENT_MINUTES = 18;

export function clipToCalendarDay(
  startAt: string,
  endAt: string,
  date: string,
) {
  const dayStart = new Date(date + "T00:00:00+08:00").getTime();
  const startMinute = Math.max(
    0,
    (new Date(startAt).getTime() - dayStart) / 60000,
  );
  const endMinute = Math.min(
    MINUTES_PER_DAY,
    (new Date(endAt).getTime() - dayStart) / 60000,
  );
  return startMinute < endMinute ? { startMinute, endMinute } : null;
}

export interface CalendarPlacement {
  block: Block;
  startMinute: number;
  endMinute: number;
  displayEndMinute: number;
  column: number;
  columnCount: number;
}

export function layoutCalendarDay(
  blocks: Block[],
  date: string,
): CalendarPlacement[] {
  const placements: CalendarPlacement[] = [];
  for (const block of blocks) {
    const interval = clipToCalendarDay(block.start_at, block.end_at, date);
    if (interval) {
      placements.push({
        block,
        ...interval,
        displayEndMinute: Math.min(
          MINUTES_PER_DAY,
          Math.max(
            interval.endMinute,
            interval.startMinute + MIN_EVENT_MINUTES,
          ),
        ),
        column: 0,
        columnCount: 1,
      });
    }
  }
  placements.sort(
    (first, second) =>
      first.startMinute - second.startMinute ||
      second.endMinute - first.endMinute,
  );

  let group: CalendarPlacement[] = [];
  let groupEnd = 0;
  let columnEnds: number[] = [];
  const finishGroup = () => {
    for (const placement of group) placement.columnCount = columnEnds.length;
  };

  for (const placement of placements) {
    if (placement.startMinute >= groupEnd) {
      finishGroup();
      group = [];
      columnEnds = [];
    }
    let column = columnEnds.findIndex((end) => end <= placement.startMinute);
    if (column === -1) column = columnEnds.length;
    placement.column = column;
    columnEnds[column] = placement.displayEndMinute;
    group.push(placement);
    groupEnd = Math.max(...columnEnds);
  }
  finishGroup();
  return placements;
}
