import { describe, expect, it } from 'vitest';

import {
  addMonths,
  buildMonthGrid,
  isCurrentMonth,
  localDayKey,
  monthBounds,
  monthTitle,
  todayCursor,
  todayKey,
} from './calendarUtils';

describe('calendarUtils month math', () => {
  it('returns the cursor for the current month', () => {
    expect(todayCursor(new Date('2026-11-08T10:30:00'))).toEqual({
      month: 10,
      year: 2026,
    });
  });

  it('reports which cursor matches the current month', () => {
    const now = new Date('2026-11-08T10:30:00');
    expect(isCurrentMonth({ month: 10, year: 2026 }, now)).toBe(true);
    expect(isCurrentMonth({ month: 11, year: 2026 }, now)).toBe(false);
    expect(isCurrentMonth({ month: 10, year: 2027 }, now)).toBe(false);
  });

  it('keys today by its local date', () => {
    expect(todayKey(new Date(2026, 10, 8, 23, 59))).toBe('2026-11-08');
  });

  it('moves across year boundaries in both directions', () => {
    expect(addMonths({ month: 11, year: 2026 }, 1)).toEqual({ month: 0, year: 2027 });
    expect(addMonths({ month: 0, year: 2027 }, -1)).toEqual({ month: 11, year: 2026 });
    expect(addMonths({ month: 4, year: 2026 }, 7)).toEqual({ month: 11, year: 2026 });
    expect(addMonths({ month: 4, year: 2026 }, -7)).toEqual({ month: 9, year: 2025 });
  });

  it('formats the month title', () => {
    expect(monthTitle({ month: 10, year: 2026 })).toBe('November 2026');
    expect(monthTitle({ month: 0, year: 2027 })).toBe('January 2027');
  });

  it('keys ISO timestamps by their local day', () => {
    expect(localDayKey('2026-11-05T22:30:00Z')).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(localDayKey('not-a-date')).toBeNull();
  });

  it('bounds a month from its first day to its final local second', () => {
    const cursor = { month: 10, year: 2026 };
    const { dueFrom, dueTo } = monthBounds(cursor);
    const from = new Date(dueFrom);
    const to = new Date(dueTo);
    expect(from.getDate()).toBe(1);
    expect(from.getHours()).toBe(0);
    expect(to.getDate()).toBe(30);
    expect(to.getHours()).toBe(23);
    expect(to.getMinutes()).toBe(59);
    expect(to.getMilliseconds()).toBe(999);
    expect(to.getMonth()).toBe(10);
    expect(new Date('2026-11-01T00:00:00').getTime()).toBeGreaterThanOrEqual(from.getTime());
    expect(new Date('2026-11-30T23:59:59.999').getTime()).toBeLessThanOrEqual(to.getTime());
  });

  it('bounds February in leap years', () => {
    const { dueFrom, dueTo } = monthBounds({ month: 1, year: 2028 });
    expect(new Date(dueTo).getDate()).toBe(29);
    expect(new Date(dueTo).getMonth()).toBe(1);
    expect(new Date(dueFrom).getDate()).toBe(1);
  });

  it('builds a complete Sunday-first grid with leading and trailing days', () => {
    // November 2026 starts on a Sunday, so the leading block is empty and
    // only one trailing week fills out the grid.
    const grid = buildMonthGrid({ month: 10, year: 2026 });
    expect(grid).toHaveLength(35);
    expect(grid[0]).toEqual({ dayNumber: 1, inMonth: true, isoDate: '2026-11-01' });
    expect(grid[29]).toEqual({ dayNumber: 30, inMonth: true, isoDate: '2026-11-30' });
    expect(grid[30]).toEqual({ dayNumber: 1, inMonth: false, isoDate: '2026-12-01' });
    expect(grid[34]).toEqual({ dayNumber: 5, inMonth: false, isoDate: '2026-12-05' });
    expect(grid.filter((day) => day.inMonth)).toHaveLength(30);
  });

  it('prepends leading days from the previous month', () => {
    // December 2026 starts on a Tuesday.
    const grid = buildMonthGrid({ month: 11, year: 2026 });
    expect(grid).toHaveLength(35);
    expect(grid[0]).toEqual({ dayNumber: 29, inMonth: false, isoDate: '2026-11-29' });
    expect(grid[1]).toEqual({ dayNumber: 30, inMonth: false, isoDate: '2026-11-30' });
    expect(grid[2]).toEqual({ dayNumber: 1, inMonth: true, isoDate: '2026-12-01' });
    expect(grid[32]).toEqual({ dayNumber: 31, inMonth: true, isoDate: '2026-12-31' });
    expect(grid[33]).toEqual({ dayNumber: 1, inMonth: false, isoDate: '2027-01-01' });
    expect(grid[34]).toEqual({ dayNumber: 2, inMonth: false, isoDate: '2027-01-02' });
    expect(grid.filter((day) => day.inMonth)).toHaveLength(31);
  });

  it('keeps every iso key unique and ordered', () => {
    const grid = buildMonthGrid({ month: 7, year: 2026 });
    const keys = grid.map((day) => day.isoDate);
    expect(new Set(keys).size).toBe(keys.length);
    expect(keys.slice().sort().join(',')).toBe(keys.join(','));
  });

  it('builds grids for every month of a year without gaps', () => {
    for (let month = 0; month < 12; month += 1) {
      const grid = buildMonthGrid({ month, year: 2025 });
      expect(grid.length % 7).toBe(0);
      expect(grid.length).toBeGreaterThanOrEqual(35);
      expect(grid.length).toBeLessThanOrEqual(42);
      const inMonth = grid.filter((day) => day.inMonth).map((day) => day.dayNumber);
      expect(inMonth).toEqual(Array.from({ length: inMonth.length }, (_, index) => index + 1));
    }
  });
});
