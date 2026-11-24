import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

import { errorMessage } from '../api/http';
import { getTaskStats, type TaskStats } from '../api/tasks';
import { useAuth } from '../auth/AuthContext';
import { Brand } from '../components/Brand';

const ACTIVITY_DAYS = 7;

const dayLabel = (isoDay: string): string => {
  const date = new Date(`${isoDay}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) {
    return isoDay;
  }
  return new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', weekday: 'short' }).format(date);
};

const dayNumber = (isoDay: string): string => {
  const date = new Date(`${isoDay}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) {
    return isoDay;
  }
  return new Intl.DateTimeFormat(undefined, { day: 'numeric', timeZone: 'UTC' }).format(date);
};

function StatsSkeleton() {
  return (
    <div role="status" aria-label="Loading statistics" className="animate-pulse">
      <div className="grid gap-5 sm:grid-cols-3">
        {[0, 1, 2].map((item) => (
          <div className="rounded-3xl border border-slate-200 bg-white p-6 shadow-sm" key={item}>
            <div className="h-4 w-2/5 rounded bg-slate-100" />
            <div className="mt-4 h-10 w-1/3 rounded bg-slate-200" />
            <div className="mt-4 h-4 w-4/5 rounded bg-slate-100" />
          </div>
        ))}
      </div>
      <div className="mt-6 rounded-3xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <div className="h-5 w-1/3 rounded bg-slate-100" />
        <div className="mt-6 flex h-40 items-end gap-3">
          {[0, 1, 2, 3, 4, 5, 6].map((item) => (
            <div
              className="flex-1 rounded-t-lg bg-slate-100"
              key={item}
              style={{ height: '35%' }}
            />
          ))}
        </div>
      </div>
      <span className="sr-only">Loading your statistics…</span>
    </div>
  );
}

interface StatCardProps {
  label: string;
  sublabel: string;
  value: string;
}

function StatCard({ label, sublabel, value }: StatCardProps) {
  return (
    <div className="rounded-3xl border border-slate-200 bg-white p-6 shadow-sm sm:p-7">
      <p className="text-sm font-bold text-indigo-700">{label}</p>
      <p className="mt-3 text-4xl font-bold tracking-tight text-slate-950">{value}</p>
      <p className="mt-3 text-sm leading-6 text-slate-600">{sublabel}</p>
    </div>
  );
}

function ActivityChart({ stats }: { stats: TaskStats }) {
  const maxCompleted = Math.max(...stats.activity7d.map((day) => day.completed), 1);

  return (
    <section
      className="mt-6 rounded-3xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8"
      aria-labelledby="activity-title"
    >
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="text-lg font-bold" id="activity-title">
          Completed per day
        </h2>
        <p className="text-sm text-slate-500">Last 7 days · UTC days</p>
      </div>
      <div
        className="mt-6 flex h-44 items-end gap-3 sm:gap-4"
        role="img"
        aria-label={`Completions per day over the last ${ACTIVITY_DAYS} days: ${stats.activity7d
          .map((day) => `${day.day} ${day.completed}`)
          .join(', ')}`}
      >
        {stats.activity7d.map((day) => {
          const height = Math.max(4, Math.round((day.completed / maxCompleted) * 100));
          return (
            <div className="flex h-full flex-1 flex-col justify-end gap-2" key={day.day}>
              <span className="text-center text-sm font-semibold text-slate-700">
                {day.completed > 0 ? day.completed : ''}
              </span>
              <div
                aria-hidden="true"
                className={`w-full rounded-t-lg ${
                  day.completed > 0 ? 'bg-indigo-500' : 'bg-slate-100'
                }`}
                style={{ height: `${height}%` }}
              />
            </div>
          );
        })}
      </div>
      <div className="mt-3 flex gap-3 sm:gap-4" aria-hidden="true">
        {stats.activity7d.map((day) => (
          <div className="flex-1 text-center" key={day.day}>
            <p className="text-sm font-semibold text-slate-600">{dayLabel(day.day)}</p>
            <p className="text-xs text-slate-400">{dayNumber(day.day)}</p>
          </div>
        ))}
      </div>
    </section>
  );
}

function PriorityBreakdown({ stats }: { stats: TaskStats }) {
  const entries: { count: number; dot: string; key: 'high' | 'low' | 'medium'; label: string }[] = [
    { count: stats.openByPriority.high, dot: 'bg-rose-500', key: 'high', label: 'High' },
    { count: stats.openByPriority.medium, dot: 'bg-amber-500', key: 'medium', label: 'Medium' },
    { count: stats.openByPriority.low, dot: 'bg-sky-500', key: 'low', label: 'Low' },
  ];
  const total = Math.max(
    entries.reduce((sum, entry) => sum + entry.count, 0),
    1,
  );

  return (
    <section
      className="mt-6 rounded-3xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8"
      aria-labelledby="priority-title"
    >
      <h2 className="text-lg font-bold" id="priority-title">
        Open by priority
      </h2>
      <ul className="mt-5 space-y-4">
        {entries.map((entry) => (
          <li className="flex items-center gap-4" key={entry.key}>
            <span className={`size-3 shrink-0 rounded-full ${entry.dot}`} aria-hidden="true" />
            <span className="w-16 shrink-0 text-sm font-semibold text-slate-700">
              {entry.label}
            </span>
            <div className="h-3 flex-1 overflow-hidden rounded-full bg-slate-100">
              <div
                className={`h-full rounded-full ${entry.dot}`}
                style={{ width: `${Math.round((entry.count / total) * 100)}%` }}
              />
            </div>
            <span className="w-8 shrink-0 text-right text-sm font-bold text-slate-900">
              {entry.count}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

const hasAnySignal = (stats: TaskStats): boolean =>
  stats.overdueCount > 0 ||
  stats.currentStreak > 0 ||
  stats.completionRate30d > 0 ||
  stats.activity7d.some((day) => day.completed > 0) ||
  stats.openByPriority.high + stats.openByPriority.low + stats.openByPriority.medium > 0;

export function TaskStatsPage() {
  const { request, user } = useAuth();
  const [stats, setStats] = useState<TaskStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  const loading = stats === null && error === null;

  const loadStats = useCallback(async () => {
    setError(null);
    try {
      setStats(await getTaskStats(request));
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to load your statistics. Please try again.'));
    }
  }, [request]);

  useEffect(() => {
    void loadStats();
  }, [loadStats]);

  if (!user) {
    return null;
  }

  return (
    <div className="min-h-svh bg-slate-100 text-slate-950">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-5 py-4 sm:px-8">
          <Brand />
          <Link
            className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl border border-slate-300 px-4 py-2 text-sm font-bold text-slate-700 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600"
            to="/app"
          >
            <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
              <path
                d="M10.5 19 5 13.5l1.4-1.4 4.1 4.1 8.1-8.1L20 9.5 10.5 19Z"
                stroke="currentColor"
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth="1.8"
              />
            </svg>
            Back to tasks
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-5 py-8 sm:px-8 sm:py-10">
        <section className="mb-7" aria-labelledby="stats-title">
          <p className="text-sm font-bold text-indigo-700">Your workspace</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl" id="stats-title">
            Statistics
          </h1>
          <p className="mt-2 text-base leading-7 text-slate-600">
            See how your work moves: completion, streaks, and what is still open.
          </p>
        </section>

        {error !== null ? (
          <div className="rounded-2xl border border-rose-200 bg-white p-8 text-center shadow-sm">
            <h2 className="text-xl font-bold">Statistics could not be loaded</h2>
            <p className="mt-2 text-base text-slate-600">{error}</p>
            <button
              className="mt-5 min-h-11 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600"
              onClick={() => void loadStats()}
              type="button"
            >
              Try again
            </button>
          </div>
        ) : null}

        {loading && error === null ? <StatsSkeleton /> : null}

        {stats !== null && hasAnySignal(stats) ? (
          <>
            <div className="grid gap-5 sm:grid-cols-3">
              <StatCard
                label="Completion rate"
                sublabel="Tasks completed versus created in the last 30 days"
                value={`${Math.round(stats.completionRate30d)}%`}
              />
              <StatCard
                label="Current streak"
                sublabel="Consecutive days, ending today or yesterday, with at least one completion"
                value={stats.currentStreak === 1 ? '1 day' : `${stats.currentStreak} days`}
              />
              <StatCard
                label="Overdue"
                sublabel="Open tasks whose due date has already passed"
                value={stats.overdueCount === 1 ? '1 task' : `${stats.overdueCount} tasks`}
              />
            </div>
            <ActivityChart stats={stats} />
            <PriorityBreakdown stats={stats} />
          </>
        ) : null}

        {stats !== null && !hasAnySignal(stats) ? (
          <div className="rounded-3xl border border-dashed border-slate-300 bg-white px-6 py-14 text-center">
            <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-indigo-50 text-indigo-700">
              <svg aria-hidden="true" className="size-7" viewBox="0 0 24 24" fill="none">
                <path
                  d="M4.5 19.5V10m5 9.5V4.5m5 15v-7m5 7v-11"
                  stroke="currentColor"
                  strokeLinecap="round"
                  strokeWidth="1.8"
                />
              </svg>
            </span>
            <h2 className="mt-5 text-xl font-bold">No statistics yet</h2>
            <p className="mx-auto mt-2 max-w-md text-base leading-7 text-slate-600">
              Create and complete a few tasks to see your completion rate, streak, and backlog here.
            </p>
            <Link
              className="mt-6 inline-flex min-h-11 items-center rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600"
              to="/app"
            >
              Go to your tasks
            </Link>
          </div>
        ) : null}
      </main>
    </div>
  );
}
