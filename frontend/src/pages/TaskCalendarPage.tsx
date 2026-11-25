import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';

import { ApiError, errorMessage } from '../api/http';
import { getTask, type Task, listTasks, type TaskUpdateInput, updateTask } from '../api/tasks';
import { useAuth } from '../auth/AuthContext';
import { Brand } from '../components/Brand';
import { InlineAlert } from '../components/InlineAlert';
import { TaskFormDialog, type TaskSaveOutcome } from '../components/tasks/TaskFormDialog';
import { isOverdue } from '../tasks/taskUtils';
import {
  addMonths,
  buildMonthGrid,
  localDayKey,
  monthBounds,
  monthTitle,
  todayCursor,
  todayKey,
  WEEKDAY_LABELS,
  type MonthCursor,
} from '../tasks/calendarUtils';

const CALENDAR_PAGE_SIZE = 100;

function CalendarSkeleton() {
  return (
    <div role="status" aria-label="Loading calendar" className="animate-pulse">
      <div className="grid grid-cols-7 gap-2">
        {[0, 1, 2, 3, 4].map((week) => (
          <div className="col-span-7 grid grid-cols-7 gap-2" key={week}>
            {[0, 1, 2, 3, 4, 5, 6].map((day) => (
              <div className="h-24 rounded-xl bg-slate-100" key={day} />
            ))}
          </div>
        ))}
      </div>
      <span className="sr-only">Loading your calendar…</span>
    </div>
  );
}

function MonthNavigation({
  label,
  onNext,
  onPrevious,
  onToday,
}: {
  label: string;
  onNext: () => void;
  onPrevious: () => void;
  onToday: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-2">
        <button
          aria-label="Previous month"
          className="grid min-h-11 min-w-11 place-items-center rounded-xl border border-slate-300 text-slate-700 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600"
          onClick={onPrevious}
          type="button"
        >
          <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
            <path
              d="m14.5 6.5-6 5.5 6 5.5"
              stroke="currentColor"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth="1.8"
            />
          </svg>
        </button>
        <button
          aria-label="Next month"
          className="grid min-h-11 min-w-11 place-items-center rounded-xl border border-slate-300 text-slate-700 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600"
          onClick={onNext}
          type="button"
        >
          <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
            <path
              d="m9.5 6.5 6 5.5-6 5.5"
              stroke="currentColor"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth="1.8"
            />
          </svg>
        </button>
      </div>
      <h2 className="order-first text-xl font-bold text-slate-950 sm:order-none">{label}</h2>
      <button
        className="min-h-11 rounded-xl border border-slate-300 px-4 py-2 text-sm font-bold text-slate-700 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600"
        onClick={onToday}
        type="button"
      >
        Today
      </button>
    </div>
  );
}

interface DayTasksDialogProps {
  dayLabel: string;
  busyTaskIds: Set<string>;
  onClose: () => void;
  onEdit: (task: Task) => void;
  onToggle: (task: Task) => void;
  tasks: Task[];
}

function DayTasksDialog({
  dayLabel,
  busyTaskIds,
  onClose,
  onEdit,
  onToggle,
  tasks,
}: DayTasksDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) {
      return;
    }
    dialog.showModal();
    return () => {
      if (dialog.open) {
        dialog.close();
      }
    };
  }, []);

  return (
    <dialog
      aria-label={`Tasks due ${dayLabel}`}
      className="m-auto w-[min(28rem,calc(100vw-2.5rem))] rounded-2xl border border-slate-200 bg-white p-0 shadow-xl"
      ref={dialogRef}
    >
      <div className="p-6">
        <div className="flex items-start justify-between gap-4">
          <h3 className="text-lg font-bold text-slate-950">Tasks due {dayLabel}</h3>
          <button
            aria-label="Close day tasks"
            className="grid size-9 shrink-0 place-items-center rounded-xl text-slate-500 transition hover:bg-slate-100 hover:text-slate-800 focus-visible:outline-2 focus-visible:outline-indigo-600"
            onClick={onClose}
            type="button"
          >
            <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
              <path
                d="m6.5 6.5 11 11m0-11-11 11"
                stroke="currentColor"
                strokeLinecap="round"
                strokeWidth="1.8"
              />
            </svg>
          </button>
        </div>

        {tasks.length === 0 ? (
          <p className="mt-4 text-base leading-7 text-slate-600">
            Nothing is due this day. Enjoy the calm.
          </p>
        ) : (
          <ul className="mt-4 space-y-3">
            {tasks.map((task) => {
              const completed = task.status === 'done';
              const busy = busyTaskIds.has(task.id);
              return (
                <li
                  className="flex items-center gap-3 rounded-xl border border-slate-200 px-3 py-2.5"
                  key={task.id}
                >
                  <button
                    aria-label={
                      completed ? `Mark ${task.title} not complete` : `Mark ${task.title} complete`
                    }
                    className={`grid size-9 shrink-0 place-items-center rounded-lg border-2 transition focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-wait ${
                      completed
                        ? 'border-emerald-500 bg-emerald-500 text-white'
                        : 'border-slate-300 bg-white text-transparent hover:border-indigo-500 hover:text-indigo-500'
                    }`}
                    disabled={busy}
                    onClick={() => onToggle(task)}
                    type="button"
                  >
                    <svg aria-hidden="true" className="size-4" viewBox="0 0 24 24" fill="none">
                      <path
                        d="m6.5 12.5 3.5 3.5 7.5-8"
                        stroke="currentColor"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        strokeWidth="2.5"
                      />
                    </svg>
                  </button>
                  <span
                    className={`min-w-0 flex-1 break-words text-sm font-semibold ${
                      completed
                        ? 'text-slate-500 line-through decoration-slate-400'
                        : 'text-slate-950'
                    }`}
                  >
                    {task.title}
                  </span>
                  <button
                    aria-label={`Edit ${task.title}`}
                    className="grid size-9 shrink-0 place-items-center rounded-lg text-slate-500 transition hover:bg-indigo-50 hover:text-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-wait"
                    disabled={busy}
                    onClick={() => onEdit(task)}
                    type="button"
                  >
                    <svg aria-hidden="true" className="size-4" viewBox="0 0 24 24" fill="none">
                      <path
                        d="M13.5 6.5 17.5 10.5M5 19l3.8-.8L18.4 7.6a2.1 2.1 0 0 0-3-3L5.8 14.2 5 19Z"
                        stroke="currentColor"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        strokeWidth="1.8"
                      />
                    </svg>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </dialog>
  );
}

export function TaskCalendarPage() {
  const { request, user } = useAuth();
  const [cursor, setCursor] = useState<MonthCursor>(() => todayCursor());
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedDay, setSelectedDay] = useState<string | null>(null);
  const [editorTask, setEditorTask] = useState<Task | undefined>(undefined);
  const [busyTaskIds, setBusyTaskIds] = useState<Set<string>>(() => new Set());

  const loading = tasks === null && error === null;
  const today = todayKey();

  const loadMonth = useCallback(async () => {
    setError(null);
    try {
      const response = await listTasks(request, {
        ...monthBounds(cursor),
        page: 1,
        pageSize: CALENDAR_PAGE_SIZE,
        sortBy: 'due_at',
        sortOrder: 'asc',
      });
      setTasks(response.items);
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to load your calendar. Please try again.'));
    }
  }, [cursor, request]);

  useEffect(() => {
    void loadMonth();
  }, [loadMonth]);

  const tasksByDay = useMemo(() => {
    const grouped = new Map<string, Task[]>();
    for (const task of tasks ?? []) {
      if (!task.dueAt) {
        continue;
      }
      const key = localDayKey(task.dueAt);
      if (key === null) {
        continue;
      }
      const bucket = grouped.get(key);
      if (bucket) {
        bucket.push(task);
      } else {
        grouped.set(key, [task]);
      }
    }
    return grouped;
  }, [tasks]);

  if (!user) {
    return null;
  }

  const label = monthTitle(cursor);
  const grid = buildMonthGrid(cursor);
  const monthTotal = tasks?.length ?? 0;

  const setTaskBusy = (taskId: string, busy: boolean) => {
    setBusyTaskIds((current) => {
      const next = new Set(current);
      if (busy) {
        next.add(taskId);
      } else {
        next.delete(taskId);
      }
      return next;
    });
  };

  const replaceTask = (updated: Task) => {
    setTasks((current) =>
      current ? current.map((item) => (item.id === updated.id ? updated : item)) : current,
    );
  };

  const removeTask = (taskId: string) => {
    setTasks((current) => (current ? current.filter((item) => item.id !== taskId) : current));
  };

  const fetchTask = async (taskId: string): Promise<Task | null> => {
    try {
      return await getTask(request, taskId);
    } catch {
      return null;
    }
  };

  const saveTask = async (
    input: TaskUpdateInput,
    etagOverride?: string,
  ): Promise<TaskSaveOutcome> => {
    if (!editorTask) {
      throw new Error('Choose a task before saving.');
    }
    setTaskBusy(editorTask.id, true);
    try {
      const { task: updated } = await updateTask(
        request,
        editorTask.id,
        etagOverride ?? editorTask.etag,
        input,
      );
      replaceTask(updated);
      return { kind: 'saved', task: updated };
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 412) {
        const latest = await fetchTask(editorTask.id);
        if (latest) {
          replaceTask(latest);
          return { kind: 'conflict', latest };
        }
      }
      if (caught instanceof ApiError && caught.status === 404) {
        removeTask(editorTask.id);
        throw new Error('This task is no longer available.');
      }
      throw caught;
    } finally {
      setTaskBusy(editorTask.id, false);
    }
  };

  const toggleTask = async (task: Task) => {
    setTaskBusy(task.id, true);
    setError(null);
    try {
      const { task: updated } = await updateTask(request, task.id, task.etag, {
        status: task.status === 'done' ? 'todo' : 'done',
      });
      replaceTask(updated);
    } catch (caught) {
      if (caught instanceof ApiError && (caught.status === 412 || caught.status === 404)) {
        const latest = await fetchTask(task.id);
        if (latest) {
          replaceTask(latest);
        } else {
          removeTask(task.id);
          setSelectedDay(null);
        }
      } else {
        setError(errorMessage(caught, 'Unable to update this task. Please try again.'));
      }
    } finally {
      setTaskBusy(task.id, false);
    }
  };

  const selectedTasks = selectedDay !== null ? (tasksByDay.get(selectedDay) ?? []) : [];
  const selectedLabel =
    selectedDay !== null
      ? new Intl.DateTimeFormat(undefined, {
          day: 'numeric',
          month: 'long',
          timeZone: 'UTC',
        }).format(new Date(`${selectedDay}T00:00:00Z`))
      : '';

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
        <section className="mb-7" aria-labelledby="calendar-title">
          <p className="text-sm font-bold text-indigo-700">Your workspace</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl" id="calendar-title">
            Calendar
          </h1>
          <p className="mt-2 text-base leading-7 text-slate-600">
            {tasks
              ? `${monthTotal} ${monthTotal === 1 ? 'task is' : 'tasks are'} due in ${label}.`
              : 'See what is due, day by day.'}
          </p>
        </section>

        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
          <MonthNavigation
            label={label}
            onNext={() => setCursor(addMonths(cursor, 1))}
            onPrevious={() => setCursor(addMonths(cursor, -1))}
            onToday={() => setCursor(todayCursor())}
          />

          <div className="mt-5 grid grid-cols-7 gap-1.5 sm:gap-2">
            {WEEKDAY_LABELS.map((weekday) => (
              <div
                aria-hidden="true"
                className="pb-1 text-center text-xs font-bold uppercase tracking-wide text-slate-500"
                key={weekday}
              >
                <span className="hidden sm:inline">{weekday}</span>
                <span className="sm:hidden">{weekday.slice(0, 1)}</span>
              </div>
            ))}
          </div>

          {error !== null && tasks === null ? (
            <div className="mt-4 rounded-2xl border border-rose-200 bg-white p-8 text-center shadow-sm">
              <h2 className="text-xl font-bold">Calendar could not be loaded</h2>
              <div className="mx-auto mt-2 max-w-md text-left">
                <InlineAlert message={error} />
              </div>
              <button
                className="mt-5 min-h-11 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600"
                onClick={() => void loadMonth()}
                type="button"
              >
                Try again
              </button>
            </div>
          ) : null}

          {loading ? (
            <div className="mt-2">
              <CalendarSkeleton />
            </div>
          ) : null}

          {!loading && tasks !== null ? (
            <ol className="mt-1.5 grid grid-cols-7 gap-1.5 sm:gap-2">
              {grid.map((day) => {
                const dayTasks = tasksByDay.get(day.isoDate) ?? [];
                const isToday = day.isoDate === today;
                const dayTitle = new Intl.DateTimeFormat(undefined, {
                  day: 'numeric',
                  month: 'long',
                  timeZone: 'UTC',
                }).format(new Date(`${day.isoDate}T00:00:00Z`));
                return (
                  <li key={day.isoDate}>
                    <button
                      aria-label={`${dayTitle}${
                        dayTasks.length > 0 ? `, ${dayTasks.length} tasks` : ''
                      }`}
                      className={`flex min-h-20 w-full flex-col gap-1 rounded-xl border p-1.5 text-left transition focus-visible:outline-2 focus-visible:outline-indigo-600 sm:min-h-28 sm:p-2 ${
                        day.inMonth
                          ? 'border-slate-200 bg-white hover:border-indigo-300 hover:shadow-sm'
                          : 'border-transparent bg-slate-50/60'
                      } ${isToday ? 'ring-2 ring-indigo-500 ring-offset-1' : ''}`}
                      onClick={() => setSelectedDay(day.isoDate)}
                      type="button"
                    >
                      <span
                        className={`grid size-6 shrink-0 place-items-center rounded-full text-xs font-bold ${
                          isToday
                            ? 'bg-indigo-600 text-white'
                            : day.inMonth
                              ? 'text-slate-800'
                              : 'text-slate-400'
                        }`}
                      >
                        {day.dayNumber}
                      </span>
                      <span className="flex min-w-0 flex-col gap-1">
                        {dayTasks.slice(0, 3).map((task) => {
                          const overdue = isOverdue(task);
                          return (
                            <span
                              className={`flex min-w-0 items-center gap-1 truncate rounded-md px-1.5 py-0.5 text-[11px] font-semibold leading-4 ${
                                task.status === 'done'
                                  ? 'bg-emerald-50 text-emerald-700 line-through decoration-emerald-400'
                                  : overdue
                                    ? 'bg-rose-50 text-rose-700'
                                    : 'bg-indigo-50 text-indigo-700'
                              }`}
                              key={task.id}
                            >
                              {overdue ? (
                                <span
                                  aria-hidden="true"
                                  className="size-1.5 shrink-0 rounded-full bg-rose-500"
                                />
                              ) : (
                                <span
                                  aria-hidden="true"
                                  className="size-1.5 shrink-0 rounded-full bg-indigo-500"
                                />
                              )}
                              <span className="truncate">{task.title}</span>
                            </span>
                          );
                        })}
                        {dayTasks.length > 3 ? (
                          <span className="px-1.5 text-[11px] font-bold text-slate-500">
                            +{dayTasks.length - 3} more
                          </span>
                        ) : null}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ol>
          ) : null}
        </div>

        {!loading && tasks !== null && monthTotal === 0 ? (
          <div className="mt-6 rounded-3xl border border-dashed border-slate-300 bg-white px-6 py-14 text-center">
            <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-indigo-50 text-indigo-700">
              <svg aria-hidden="true" className="size-7" viewBox="0 0 24 24" fill="none">
                <path
                  d="M5 5.5h14v14H5v-14Zm3.5-3v3m7-3v3M5 10h14"
                  stroke="currentColor"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="1.8"
                />
              </svg>
            </span>
            <h2 className="mt-5 text-xl font-bold">Nothing due in {label}</h2>
            <p className="mx-auto mt-2 max-w-md text-base leading-7 text-slate-600">
              Add due dates to your tasks and they will show up here.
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

      {selectedDay !== null && !loading ? (
        <DayTasksDialog
          busyTaskIds={busyTaskIds}
          dayLabel={selectedLabel}
          tasks={selectedTasks}
          onClose={() => setSelectedDay(null)}
          onEdit={(task) => {
            setSelectedDay(null);
            setEditorTask(task);
          }}
          onToggle={(task) => void toggleTask(task)}
        />
      ) : null}

      {editorTask !== undefined ? (
        <TaskFormDialog
          onClose={() => setEditorTask(undefined)}
          onSave={saveTask}
          task={editorTask}
        />
      ) : null}
    </div>
  );
}
