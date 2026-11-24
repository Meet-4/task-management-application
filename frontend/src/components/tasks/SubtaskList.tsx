import { useEffect, useRef, useState } from 'react';

import { ApiError, errorMessage } from '../../api/http';
import {
  createSubtask,
  deleteSubtask,
  type Subtask,
  updateSubtask,
  listSubtasks,
} from '../../api/subtasks';
import { type AuthenticatedRequest, getTask, type Task } from '../../api/tasks';

interface SubtaskListProps {
  onRequestRefreshed: (task: Task) => void;
  request: AuthenticatedRequest;
  task: Task;
}

export function SubtaskList({ onRequestRefreshed, request, task }: SubtaskListProps) {
  const [subtasks, setSubtasks] = useState<Subtask[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [title, setTitle] = useState('');
  const [loadedTaskId, setLoadedTaskId] = useState(task.id);
  const listSequence = useRef(0);

  useEffect(() => {
    if (loadedTaskId === task.id) {
      return;
    }
    setLoadedTaskId(task.id);
    setSubtasks(null);
  }, [loadedTaskId, task.id]);

  useEffect(() => {
    const sequence = ++listSequence.current;
    let active = true;

    const load = async () => {
      try {
        const response = await listSubtasks(request, task.id);
        if (active && sequence === listSequence.current) {
          setSubtasks(response.items);
          setError(null);
        }
      } catch (caught) {
        if (active && sequence === listSequence.current) {
          setError(errorMessage(caught, 'Unable to load subtasks. Please try again.'));
        }
      }
    };

    void load();
    return () => {
      active = false;
    };
  }, [request, task.id]);

  const refreshTask = async () => {
    const latest = await getTask(request, task.id);
    onRequestRefreshed(latest);
    return latest;
  };

  const withBusy = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (caught) {
      if (caught instanceof ApiError && (caught.status === 412 || caught.status === 404)) {
        try {
          await refreshTask();
          setError('This task changed. Reopened the latest version — try again.');
          return;
        } catch {
          setError(errorMessage(caught, 'Unable to update subtasks. Please try again.'));
          return;
        }
      }
      setError(errorMessage(caught, 'Unable to update subtasks. Please try again.'));
    } finally {
      setBusy(false);
    }
  };

  const addSubtask = () =>
    withBusy(async () => {
      const trimmed = title.trim();
      if (!trimmed) {
        return;
      }
      await createSubtask(request, task.id, task.etag, { title: trimmed });
      setTitle('');
      const response = await listSubtasks(request, task.id);
      setSubtasks(response.items);
      await refreshTask();
    });

  const toggle = (subtask: Subtask) =>
    withBusy(async () => {
      await updateSubtask(request, task.id, subtask.id, task.etag, {
        isDone: !subtask.isDone,
      });
      const response = await listSubtasks(request, task.id);
      setSubtasks(response.items);
      await refreshTask();
    });

  const remove = (subtask: Subtask) =>
    withBusy(async () => {
      await deleteSubtask(request, task.id, subtask.id, task.etag);
      const response = await listSubtasks(request, task.id);
      setSubtasks(response.items);
      await refreshTask();
    });

  const done = subtasks?.filter((subtask) => subtask.isDone).length ?? 0;
  const total = subtasks?.length ?? 0;

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
      <h4 className="text-sm font-bold text-slate-900">
        Subtasks{total > 0 ? ` (${done} of ${total} done)` : ''}
      </h4>

      {error ? (
        <p className="mt-2 text-sm text-rose-700" role="alert">
          {error}
        </p>
      ) : null}

      {subtasks === null && !error ? (
        <p className="mt-2 text-sm text-slate-500">Loading subtasks…</p>
      ) : null}

      {subtasks !== null && total === 0 ? (
        <p className="mt-2 text-sm text-slate-500">Break this task into smaller steps.</p>
      ) : null}

      {total > 0 ? (
        <ul className="mt-3 space-y-2">
          {subtasks?.map((subtask) => (
            <li className="flex items-center gap-3" key={subtask.id}>
              <button
                aria-label={
                  subtask.isDone ? `Mark ${subtask.title} not done` : `Mark ${subtask.title} done`
                }
                aria-pressed={subtask.isDone}
                className={`grid size-6 shrink-0 place-items-center rounded-md border-2 transition focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-wait ${
                  subtask.isDone
                    ? 'border-emerald-500 bg-emerald-500 text-white'
                    : 'border-slate-300 bg-white text-transparent hover:border-indigo-500'
                }`}
                disabled={busy}
                onClick={() => void toggle(subtask)}
                type="button"
              >
                <svg aria-hidden="true" className="size-3.5" viewBox="0 0 24 24" fill="none">
                  <path
                    d="m6.5 12.5 3.5 3.5 7.5-8"
                    stroke="currentColor"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth="3"
                  />
                </svg>
              </button>
              <span
                className={`min-w-0 flex-1 break-words text-sm ${
                  subtask.isDone ? 'text-slate-500 line-through' : 'text-slate-900'
                }`}
              >
                {subtask.title}
              </span>
              <button
                aria-label={`Delete subtask ${subtask.title}`}
                className="grid size-6 shrink-0 place-items-center rounded-md text-slate-400 transition hover:bg-rose-50 hover:text-rose-600 focus-visible:outline-2 focus-visible:outline-rose-600 disabled:cursor-wait"
                disabled={busy}
                onClick={() => void remove(subtask)}
                type="button"
              >
                <svg aria-hidden="true" className="size-4" viewBox="0 0 24 24" fill="none">
                  <path
                    d="M6 7h12M10 7V5h4v2m-6 0 .6 12h8.8L18 7"
                    stroke="currentColor"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth="1.8"
                  />
                </svg>
              </button>
            </li>
          ))}
        </ul>
      ) : null}

      <form
        className="mt-3 flex gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          void addSubtask();
        }}
      >
        <input
          aria-label={`Add a subtask to ${task.title}`}
          className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus-visible:outline-2 focus-visible:outline-indigo-600"
          maxLength={200}
          onChange={(event) => setTitle(event.target.value)}
          placeholder="Add a step"
          type="text"
          value={title}
        />
        <button
          className="min-h-9 rounded-lg bg-indigo-600 px-3 py-2 text-sm font-bold text-white transition hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-wait disabled:opacity-60"
          disabled={busy || title.trim() === ''}
          type="submit"
        >
          Add step
        </button>
      </form>
    </div>
  );
}
