/** Month-grid date math for the calendar view. No calendar libraries. */

export interface MonthCursor {
  year: number;
  /** 0-based month index, matching `Date`'s month numbering. */
  month: number;
}

export interface CalendarDay {
  /** Local calendar date as `YYYY-MM-DD`; the cell's stable key. */
  isoDate: string;
  /** 1-31 day number rendered inside the cell. */
  dayNumber: number;
  /** True when the cell belongs to the displayed month. */
  inMonth: boolean;
}

export const WEEKDAY_LABELS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'] as const;

const pad = (value: number): string => String(value).padStart(2, '0');

/** Local `YYYY-MM-DD` key for an ISO timestamp, or null when unparseable. */
export function localDayKey(isoValue: string): string | null {
  const date = new Date(isoValue);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function todayCursor(now = new Date()): MonthCursor {
  return { month: now.getMonth(), year: now.getFullYear() };
}

/** True when `cursor` is the calendar month that contains `now`. */
export function isCurrentMonth(cursor: MonthCursor, now = new Date()): boolean {
  const today = todayCursor(now);
  return cursor.year === today.year && cursor.month === today.month;
}

/** Local `YYYY-MM-DD` key for today. */
export function todayKey(now = new Date()): string {
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export function addMonths(cursor: MonthCursor, delta: number): MonthCursor {
  const zeroBased = cursor.year * 12 + cursor.month + delta;
  const year = Math.floor(zeroBased / 12);
  const month = zeroBased - year * 12;
  return { month, year };
}

export function monthTitle(cursor: MonthCursor, locale = undefined): string {
  return new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric' }).format(
    new Date(cursor.year, cursor.month, 1),
  );
}

/** Inclusive local bounds of one calendar month, as ISO timestamps. */
export function monthBounds(cursor: MonthCursor): { dueFrom: string; dueTo: string } {
  const start = new Date(cursor.year, cursor.month, 1, 0, 0, 0, 0);
  const end = new Date(cursor.year, cursor.month + 1, 0, 23, 59, 59, 999);
  return { dueFrom: start.toISOString(), dueTo: end.toISOString() };
}

/**
 * Build the 6x7 day-cell grid for one month, Sunday-first. Leading and
 * trailing cells come from the adjacent months and are flagged `inMonth:
 * false` so the view can dim them.
 */
export function buildMonthGrid(cursor: MonthCursor): CalendarDay[] {
  const firstOfMonth = new Date(cursor.year, cursor.month, 1);
  const daysInMonth = new Date(cursor.year, cursor.month + 1, 0).getDate();

  const leading = firstOfMonth.getDay();
  const cells: CalendarDay[] = [];

  for (let offset = 1; offset <= leading; offset += 1) {
    const date = new Date(cursor.year, cursor.month, 1 - offset);
    cells.push({
      dayNumber: date.getDate(),
      inMonth: false,
      isoDate: `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`,
    });
  }
  cells.reverse();

  for (let day = 1; day <= daysInMonth; day += 1) {
    cells.push({
      dayNumber: day,
      inMonth: true,
      isoDate: `${cursor.year}-${pad(cursor.month + 1)}-${pad(day)}`,
    });
  }

  let nextDay = 1;
  while (cells.length % 7 !== 0 || cells.length < 35) {
    const date = new Date(cursor.year, cursor.month + 1, nextDay);
    cells.push({
      dayNumber: date.getDate(),
      inMonth: false,
      isoDate: `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`,
    });
    nextDay += 1;
  }

  return cells;
}
