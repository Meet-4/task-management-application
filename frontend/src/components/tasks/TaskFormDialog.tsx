import { type FormEvent, useEffect, useRef, useState } from 'react';

import type { Task, TaskCreateInput, TaskUpdateInput } from '../../api/tasks';
import { errorMessage } from '../../api/http';
import {
  draftToCreateInput,
  draftToUpdateInput,
  hasTaskChanges,
  isValidEmail,
  type TaskDraft,
  taskToDraft,
} from '../../tasks/taskUtils';
import { InlineAlert } from '../InlineAlert';

export type TaskSaveOutcome = { kind: 'conflict'; latest: Task } | { kind: 'saved'; task: Task };

interface TaskFormDialogProps {
  onClose: () => void;
  onSave: (
    input: TaskCreateInput | TaskUpdateInput,
    etagOverride?: string,
  ) => Promise<TaskSaveOutcome>;
  task?: Task | null;
}

function SelectChevron() {
  return (
    <svg
      aria-hidden="true"
      className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-slate-500"
      viewBox="0 0 20 20"
      fill="none"
    >
      <path d="m6 8 4 4 4-4" stroke="currentColor" strokeLinecap="round" strokeWidth="1.8" />
    </svg>
  );
}

export function TaskFormDialog({ onClose, onSave, task }: TaskFormDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleRef = useRef<HTMLInputElement>(null);
  const assigneeRef = useRef<HTMLInputElement>(null);
  const [baseTask, setBaseTask] = useState<Task | null>(task ?? null);
  const [draft, setDraft] = useState<TaskDraft>(() => taskToDraft(task));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<Task | null>(null);
  const editing = baseTask !== null;

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) {
      return;
    }
    dialog.showModal();
    titleRef.current?.focus();
    return () => {
      if (dialog.open) {
        dialog.close();
      }
    };
  }, []);

  const close = () => {
    if (!saving) {
      dialogRef.current?.close();
      onClose();
    }
  };

  const inputForDraft = (): TaskCreateInput | TaskUpdateInput =>
    baseTask ? draftToUpdateInput(baseTask, draft) : draftToCreateInput(draft);

  const save = async (etagOverride?: string) => {
    setError(null);
    const title = draft.title.trim();
    if (!title) {
      setError('Title is required.');
      titleRef.current?.focus();
      return;
    }

    const assigneeEmail = draft.assigneeEmail.trim();
    if (assigneeEmail && !isValidEmail(assigneeEmail)) {
      setError('Enter a valid email address for the assignee, or leave it blank.');
      assigneeRef.current?.focus();
      return;
    }

    let input: TaskCreateInput | TaskUpdateInput;
    try {
      input = inputForDraft();
    } catch (caught) {
      setError(errorMessage(caught, 'Check the task details and try again.'));
      return;
    }

    if (baseTask && !hasTaskChanges(input)) {
      setError('Make at least one change before saving.');
      return;
    }

    setSaving(true);
    try {
      const outcome = await onSave(input, etagOverride ?? baseTask?.etag);
      if (outcome.kind === 'conflict') {
        setConflict(outcome.latest);
        setError(null);
        return;
      }
      dialogRef.current?.close();
      onClose();
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to save this task. Please try again.'));
    } finally {
      setSaving(false);
    }
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void save();
  };

  const loadLatest = () => {
    if (!conflict) {
      return;
    }
    setBaseTask(conflict);
    setDraft(taskToDraft(conflict));
    setConflict(null);
    setError(null);
    titleRef.current?.focus();
  };

  return (
    <dialog
      aria-labelledby="task-form-title"
      className="m-auto max-h-[calc(100svh-2rem)] w-[calc(100%-2rem)] max-w-2xl overflow-hidden rounded-3xl border-0 bg-white p-0 text-slate-950 shadow-2xl backdrop:bg-slate-950/60"
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      ref={dialogRef}
    >
      <form className="flex max-h-[calc(100svh-2rem)] flex-col" onSubmit={submit}>
        <header className="flex items-start justify-between gap-4 border-b border-slate-200 px-5 py-5 sm:px-7">
          <div>
            <p className="text-sm font-bold text-indigo-700">
              {editing ? 'Task details' : 'New task'}
            </p>
            <h2 className="mt-1 text-2xl font-bold tracking-tight" id="task-form-title">
              {editing ? 'Edit task' : 'Create a task'}
            </h2>
          </div>
          <button
            aria-label="Close task form"
            className="grid size-11 shrink-0 place-items-center rounded-xl text-slate-500 hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:opacity-50"
            disabled={saving}
            onClick={close}
            type="button"
          >
            <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
              <path
                d="m6 6 12 12M18 6 6 18"
                stroke="currentColor"
                strokeLinecap="round"
                strokeWidth="2"
              />
            </svg>
          </button>
        </header>

        <div className="overflow-y-auto px-5 py-6 sm:px-7">
          <div className="space-y-5">
            {error ? <InlineAlert message={error} /> : null}
            {conflict ? (
              <div className="rounded-2xl border border-amber-300 bg-amber-50 p-4" role="alert">
                <p className="font-bold text-amber-950">This task changed somewhere else.</p>
                <p className="mt-1 text-sm leading-6 text-amber-900">
                  Your draft is preserved. Load the latest version, or explicitly apply your changes
                  over the latest version.
                </p>
                <div className="mt-4 flex flex-col gap-2 sm:flex-row">
                  <button
                    className="min-h-11 rounded-xl border border-amber-400 bg-white px-4 py-2 text-sm font-bold text-amber-950 hover:bg-amber-100 focus-visible:outline-2 focus-visible:outline-amber-700"
                    onClick={loadLatest}
                    type="button"
                  >
                    Load latest version
                  </button>
                  <button
                    className="min-h-11 rounded-xl bg-amber-700 px-4 py-2 text-sm font-bold text-white hover:bg-amber-800 focus-visible:outline-2 focus-visible:outline-amber-700 disabled:opacity-60"
                    disabled={saving}
                    onClick={() => void save(conflict.etag)}
                    type="button"
                  >
                    Apply my changes
                  </button>
                </div>
              </div>
            ) : null}

            <div>
              <label className="mb-2 block text-sm font-bold text-slate-800" htmlFor="task-title">
                Title
              </label>
              <input
                className="min-h-12 w-full rounded-xl border border-slate-300 px-4 py-3 text-base shadow-sm focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
                id="task-title"
                maxLength={200}
                onChange={(event) =>
                  setDraft((current) => ({ ...current, title: event.target.value }))
                }
                placeholder="What needs to get done?"
                ref={titleRef}
                required
                value={draft.title}
              />
            </div>

            <div>
              <div className="mb-2 flex items-center justify-between gap-3">
                <label
                  className="block text-sm font-bold text-slate-800"
                  htmlFor="task-description"
                >
                  Description <span className="font-normal text-slate-500">(optional)</span>
                </label>
                <span className="text-sm text-slate-500">{draft.description.length}/10,000</span>
              </div>
              <textarea
                className="min-h-28 w-full resize-y rounded-xl border border-slate-300 px-4 py-3 text-base leading-6 shadow-sm focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
                id="task-description"
                maxLength={10_000}
                onChange={(event) =>
                  setDraft((current) => ({ ...current, description: event.target.value }))
                }
                placeholder="Add context, links, or next steps"
                value={draft.description}
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label
                  className="mb-2 block text-sm font-bold text-slate-800"
                  htmlFor="task-status"
                >
                  Status
                </label>
                <div className="relative">
                  <select
                    className="min-h-12 w-full appearance-none rounded-xl border border-slate-300 bg-white px-4 py-3 pr-10 text-base focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
                    id="task-status"
                    onChange={(event) =>
                      setDraft((current) => ({
                        ...current,
                        status: event.target.value as TaskDraft['status'],
                      }))
                    }
                    value={draft.status}
                  >
                    <option value="todo">To do</option>
                    <option value="in_progress">In progress</option>
                    <option value="done">Done</option>
                  </select>
                  <SelectChevron />
                </div>
              </div>
              <div>
                <label
                  className="mb-2 block text-sm font-bold text-slate-800"
                  htmlFor="task-priority"
                >
                  Priority
                </label>
                <div className="relative">
                  <select
                    className="min-h-12 w-full appearance-none rounded-xl border border-slate-300 bg-white px-4 py-3 pr-10 text-base focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
                    id="task-priority"
                    onChange={(event) =>
                      setDraft((current) => ({
                        ...current,
                        priority: event.target.value as TaskDraft['priority'],
                      }))
                    }
                    value={draft.priority}
                  >
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                  </select>
                  <SelectChevron />
                </div>
              </div>
              <div>
                <label
                  className="mb-2 block text-sm font-bold text-slate-800"
                  htmlFor="task-recurrence"
                >
                  Recurrence
                </label>
                <div className="relative">
                  <select
                    className="min-h-12 w-full appearance-none rounded-xl border border-slate-300 bg-white px-4 py-3 pr-10 text-base focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
                    id="task-recurrence"
                    onChange={(event) =>
                      setDraft((current) => ({
                        ...current,
                        recurrence: event.target.value as TaskDraft['recurrence'],
                      }))
                    }
                    value={draft.recurrence}
                  >
                    <option value="none">None</option>
                    <option value="daily">Daily</option>
                    <option value="weekly">Weekly</option>
                    <option value="monthly">Monthly</option>
                  </select>
                  <SelectChevron />
                </div>
                <p className="mt-2 text-sm leading-6 text-slate-500">
                  Completing a recurring task schedules its next occurrence.
                </p>
              </div>
            </div>

            <div>
              <label
                className="mb-2 block text-sm font-bold text-slate-800"
                htmlFor="task-assignee-email"
              >
                Share with <span className="font-normal text-slate-500">(optional)</span>
              </label>
              <input
                aria-describedby="task-assignee-email-help"
                className="min-h-12 w-full rounded-xl border border-slate-300 px-4 py-3 text-base shadow-sm focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
                id="task-assignee-email"
                maxLength={320}
                onChange={(event) =>
                  setDraft((current) => ({ ...current, assigneeEmail: event.target.value }))
                }
                placeholder="teammate@example.com"
                ref={assigneeRef}
                type="email"
                value={draft.assigneeEmail}
              />
              <p className="mt-2 text-sm leading-6 text-slate-500" id="task-assignee-email-help">
                {editing
                  ? 'Clear the email to stop sharing this task. Only you can change who it is shared with.'
                  : 'They will get an email and can mark the task complete.'}
              </p>
            </div>

            <div>
              <label className="mb-2 block text-sm font-bold text-slate-800" htmlFor="task-due-at">
                Due date <span className="font-normal text-slate-500">(optional)</span>
              </label>
              <input
                className="min-h-12 w-full rounded-xl border border-slate-300 px-4 py-3 text-base focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
                id="task-due-at"
                onChange={(event) =>
                  setDraft((current) => ({ ...current, dueAtLocal: event.target.value }))
                }
                type="datetime-local"
                value={draft.dueAtLocal}
              />
              <p className="mt-2 text-sm leading-6 text-slate-500">
                The time is interpreted in your current timezone.
              </p>
            </div>

            <label
              className="flex items-start gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3.5 text-sm leading-6"
              htmlFor="task-remind-me"
            >
              <input
                checked={draft.remindMe}
                className="mt-0.5 size-5 shrink-0 accent-indigo-600 focus-visible:outline-2 focus-visible:outline-indigo-600"
                id="task-remind-me"
                name="task-remind-me"
                onChange={(event) =>
                  setDraft((current) => ({ ...current, remindMe: event.target.checked }))
                }
                type="checkbox"
              />
              <span>
                <span className="block font-bold text-slate-900">
                  Email me a reminder on the day it is due
                </span>
                <span className="text-slate-600">
                  Include this task in your due-today digest email.
                </span>
              </span>
            </label>
          </div>
        </div>

        <footer className="flex flex-col-reverse gap-3 border-t border-slate-200 bg-slate-50 px-5 py-4 sm:flex-row sm:justify-end sm:px-7">
          <button
            className="min-h-12 rounded-xl border border-slate-300 bg-white px-5 py-3 text-base font-bold text-slate-700 hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:opacity-50"
            disabled={saving}
            onClick={close}
            type="button"
          >
            Cancel
          </button>
          <button
            className="min-h-12 rounded-xl bg-indigo-600 px-5 py-3 text-base font-bold text-white shadow-lg shadow-indigo-200 hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:opacity-60"
            disabled={saving || conflict !== null}
            type="submit"
          >
            {saving ? 'Saving…' : editing ? 'Save changes' : 'Create task'}
          </button>
        </footer>
      </form>
    </dialog>
  );
}
