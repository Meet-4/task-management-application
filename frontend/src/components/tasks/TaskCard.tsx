import type { ReactNode } from 'react';

import type { Task } from '../../api/tasks';
import {
  formatDueDate,
  isDueToday,
  isOverdue,
  priorityLabel,
  statusLabel,
} from '../../tasks/taskUtils';

interface TaskCardProps {
  busy: boolean;
  /** Marks the row the keyboard highlight (j/k) currently sits on. */
  highlighted?: boolean;
  onDelete?: (task: Task) => void;
  onEdit?: (task: Task) => void;
  onToggle: (task: Task) => void;
  /** Hide the owner-only edit/delete buttons for shared (read-only) tasks. */
  showActions?: boolean;
  task: Task;
  extras?: ReactNode;
}

const statusStyle: Record<Task['status'], string> = {
  done: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  in_progress: 'bg-indigo-50 text-indigo-700 ring-indigo-200',
  todo: 'bg-slate-100 text-slate-700 ring-slate-200',
};

const priorityStyle: Record<Task['priority'], string> = {
  high: 'bg-rose-50 text-rose-700 ring-rose-200',
  low: 'bg-sky-50 text-sky-700 ring-sky-200',
  medium: 'bg-amber-50 text-amber-800 ring-amber-200',
};

export function TaskCard({
  busy,
  extras,
  highlighted = false,
  onDelete,
  onEdit,
  onToggle,
  showActions = true,
  task,
}: TaskCardProps) {
  const completed = task.status === 'done';
  const overdue = isOverdue(task);
  const dueToday = !overdue && isDueToday(task);

  return (
    <article
      className={`group rounded-2xl border bg-white p-5 shadow-sm transition sm:p-6 ${
        busy
          ? 'border-indigo-200 opacity-70 shadow-indigo-100'
          : 'border-slate-200 hover:border-slate-300 hover:shadow-md'
      } ${highlighted ? 'ring-2 ring-indigo-500 ring-offset-2' : ''}`}
      aria-current={highlighted ? 'true' : undefined}
      aria-busy={busy}
    >
      <div className="flex items-start gap-4">
        <button
          aria-label={completed ? `Mark ${task.title} not complete` : `Mark ${task.title} complete`}
          className={`mt-0.5 grid size-11 shrink-0 place-items-center rounded-xl border-2 transition focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-wait ${
            completed
              ? 'border-emerald-500 bg-emerald-500 text-white hover:bg-emerald-600'
              : 'border-slate-300 bg-white text-transparent hover:border-indigo-500 hover:text-indigo-500'
          }`}
          disabled={busy}
          onClick={() => onToggle(task)}
          type="button"
        >
          <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
            <path
              d="m6.5 12.5 3.5 3.5 7.5-8"
              stroke="currentColor"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth="2.5"
            />
          </svg>
        </button>

        <div className="min-w-0 flex-1">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <h3
                className={`break-words text-lg font-bold leading-7 ${
                  completed ? 'text-slate-500 line-through decoration-slate-400' : 'text-slate-950'
                }`}
              >
                {task.title}
              </h3>
              {task.description ? (
                <p className="mt-1 line-clamp-2 break-words text-base leading-6 text-slate-600">
                  {task.description}
                </p>
              ) : null}
            </div>

            <div className="flex shrink-0 items-center gap-1 sm:opacity-70 sm:transition sm:group-hover:opacity-100 sm:group-focus-within:opacity-100">
              {showActions && onEdit ? (
                <button
                  aria-label={`Edit ${task.title}`}
                  className="grid min-h-11 min-w-11 place-items-center rounded-xl text-slate-500 transition hover:bg-indigo-50 hover:text-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-wait"
                  disabled={busy}
                  onClick={() => onEdit(task)}
                  type="button"
                >
                  <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
                    <path
                      d="M13.5 6.5 17.5 10.5M5 19l3.8-.8L18.4 7.6a2.1 2.1 0 0 0-3-3L5.8 14.2 5 19Z"
                      stroke="currentColor"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth="1.8"
                    />
                  </svg>
                </button>
              ) : null}
              {showActions && onDelete ? (
                <button
                  aria-label={`Delete ${task.title}`}
                  className="grid min-h-11 min-w-11 place-items-center rounded-xl text-slate-500 transition hover:bg-rose-50 hover:text-rose-700 focus-visible:outline-2 focus-visible:outline-rose-600 disabled:cursor-wait"
                  disabled={busy}
                  onClick={() => onDelete(task)}
                  type="button"
                >
                  <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
                    <path
                      d="M4.5 7h15M9 7V4.5h6V7m-8 0 .7 12h8.6L17 7M10 10.5v5m4-5v5"
                      stroke="currentColor"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth="1.8"
                    />
                  </svg>
                </button>
              ) : null}
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2 text-sm">
            <span
              className={`rounded-full px-2.5 py-1 font-bold ring-1 ring-inset ${statusStyle[task.status]}`}
            >
              {statusLabel[task.status]}
            </span>
            <span
              className={`rounded-full px-2.5 py-1 font-bold ring-1 ring-inset ${priorityStyle[task.priority]}`}
            >
              {priorityLabel[task.priority]}
            </span>
            {task.dueAt ? (
              <time
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-semibold ${
                  overdue
                    ? 'bg-rose-50 text-rose-700'
                    : dueToday
                      ? 'bg-indigo-50 text-indigo-700'
                      : 'bg-slate-50 text-slate-600'
                }`}
                dateTime={task.dueAt}
              >
                <svg aria-hidden="true" className="size-4" viewBox="0 0 24 24" fill="none">
                  <path
                    d="M7 3v3m10-3v3M4.5 9h15M5 5.5h14v14H5v-14Z"
                    stroke="currentColor"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth="1.8"
                  />
                </svg>
                {overdue ? 'Overdue · ' : dueToday ? 'Due today · ' : 'Due · '}
                {formatDueDate(task.dueAt)}
              </time>
            ) : null}
            {task.remindMe ? (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-1 font-semibold text-amber-800">
                <svg aria-hidden="true" className="size-4" viewBox="0 0 24 24" fill="none">
                  <path
                    d="M12 8.5a2.5 2.5 0 0 1 2.5 2.5v3.5h-5V11a2.5 2.5 0 0 1 2.5-2.5Zm0 0V6m-5 6a5 5 0 0 1 10 0v2.5h1.5v4h-13v-4H7V12Z"
                    stroke="currentColor"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth="1.8"
                  />
                </svg>
                Reminder on
              </span>
            ) : null}
            {busy ? <span className="sr-only">Updating task…</span> : null}
          </div>

          {extras}
        </div>
      </div>
    </article>
  );
}
