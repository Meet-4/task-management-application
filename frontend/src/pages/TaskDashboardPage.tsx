import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';

import { ApiError, errorMessage } from '../api/http';
import { listTags, type Tag } from '../api/tags';
import {
  createTask,
  deleteTask,
  getTask,
  restoreTask,
  type Task,
  type TaskCreateInput,
  type TaskStatus,
  type TaskUpdateInput,
  updateTask,
} from '../api/tasks';
import { useAuth } from '../auth/AuthContext';
import { env } from '../config/env';
import { Brand } from '../components/Brand';
import { CommandPalette } from '../components/CommandPalette';
import { InlineAlert } from '../components/InlineAlert';
import { InlineNotice } from '../components/InlineNotice';
import { OnlineStatusBanner } from '../components/OnlineStatusBanner';
import { ShortcutsHelpDialog } from '../components/ShortcutsHelpDialog';
import { DeleteTaskDialog } from '../components/tasks/DeleteTaskDialog';
import { TaskBoard } from '../components/tasks/TaskBoard';
import { TaskCard } from '../components/tasks/TaskCard';
import { TaskExtras } from '../components/tasks/TaskExtras';
import { TaskFormDialog, type TaskSaveOutcome } from '../components/tasks/TaskFormDialog';
import { TaskListSkeleton } from '../components/tasks/TaskListSkeleton';
import { TaskPagination } from '../components/tasks/TaskPagination';
import { TaskToolbar } from '../components/tasks/TaskToolbar';
import { formatShortDate, statusLabel } from '../tasks/taskUtils';
import { useDashboardShortcuts } from '../tasks/useDashboardShortcuts';
import { useTaskChannel } from '../tasks/useTaskChannel';
import { useTaskList, BOARD_PAGE_SIZE, LIST_PAGE_SIZE } from '../tasks/useTaskList';
import { useTaskStatusMove } from '../tasks/useTaskStatusMove';
import { useTaskViewPreference } from '../tasks/taskView';

const initials = (displayName: string): string =>
  displayName
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join('') || 'U';

const NOTICE_TIMEOUT_MS = 8_000;

export function TaskDashboardPage() {
  const { getAccessToken, logout, request, user } = useAuth();
  const { view, setView } = useTaskViewPreference();
  const searchInputRef = useRef<HTMLInputElement>(null);
  const [signingOut, setSigningOut] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState('');
  const [recurrenceNotice, setRecurrenceNotice] = useState<string | null>(null);
  const [editorTask, setEditorTask] = useState<Task | null | undefined>(undefined);
  const [deleteTarget, setDeleteTarget] = useState<Task | null>(null);
  const [undoable, setUndoable] = useState<Task | null>(null);
  const [restoring, setRestoring] = useState(false);
  const [busyTaskIds, setBusyTaskIds] = useState<Set<string>>(() => new Set());
  const [helpOpen, setHelpOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [tags, setTags] = useState<Tag[]>([]);

  const taskList = useTaskList(request, {
    pageSize: view === 'board' ? BOARD_PAGE_SIZE : LIST_PAGE_SIZE,
  });

  useEffect(() => {
    let cancelled = false;
    listTags(request)
      .then((tagList) => {
        if (!cancelled) {
          setTags(tagList.items);
        }
      })
      .catch(() => {
        // Without the tag list the filter select simply keeps its
        // "All tags" default; task results are unaffected.
      });
    return () => {
      cancelled = true;
    };
  }, [request]);
  const moveTaskStatus = useTaskStatusMove({
    reload: taskList.reload,
    removeTask: taskList.removeTask,
    replaceTask: taskList.replaceTask,
    request,
  });

  const liveChannel = useTaskChannel(getAccessToken, env.apiBaseUrl, {
    onEvent: (event) => {
      if (event.type === 'task.deleted') {
        taskList.removeTask(event.task.id);
        setAnnouncement(`${event.task.title} was deleted.`);
        return;
      }
      taskList.replaceTask(event.task);
      setAnnouncement(`${event.task.title} changed.`);
    },
    taskId: editorTask ? editorTask.id : null,
  });

  const shortcuts = useDashboardShortcuts({
    enabled: editorTask === undefined && deleteTarget === null && !helpOpen && !paletteOpen,
    listNavigationEnabled: view === 'list',
    onFocusSearch: () => searchInputRef.current?.focus(),
    onNewTask: () => setEditorTask(null),
    onOpenHelp: () => setHelpOpen(true),
    onOpenPalette: () => setPaletteOpen(true),
    onOpenTask: (taskId) => {
      const task = taskList.data?.items.find((item) => item.id === taskId);
      if (task) {
        setEditorTask(task);
      }
    },
    taskIds: view === 'list' && taskList.data ? taskList.data.items.map((item) => item.id) : [],
  });

  const changeView = (nextView: typeof view) => {
    setView(nextView);
    taskList.resetToFirstPage();
  };

  useEffect(() => {
    if (recurrenceNotice === null) {
      return undefined;
    }
    const timer = window.setTimeout(() => setRecurrenceNotice(null), NOTICE_TIMEOUT_MS);
    return () => window.clearTimeout(timer);
  }, [recurrenceNotice]);

  if (!user) {
    return null;
  }

  const announceReschedule = async (nextTaskId: string | null, title: string) => {
    if (nextTaskId === null) {
      return;
    }
    try {
      const regenerated = await getTask(request, nextTaskId);
      setRecurrenceNotice(
        regenerated.dueAt
          ? `${title} rescheduled to ${formatShortDate(regenerated.dueAt)}.`
          : `${title} rescheduled.`,
      );
    } catch {
      setRecurrenceNotice(`${title} rescheduled.`);
    }
  };

  const signOut = async () => {
    setError(null);
    setSigningOut(true);
    try {
      await logout();
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to sign out. Please try again.'));
      setSigningOut(false);
    }
  };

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

  const saveTask = async (
    input: TaskCreateInput | TaskUpdateInput,
    etagOverride?: string,
  ): Promise<TaskSaveOutcome> => {
    setError(null);
    if (editorTask === null) {
      const created = await createTask(request, input as TaskCreateInput);
      setAnnouncement(`Created ${created.title}.`);
      taskList.resetToFirstPage();
      return { kind: 'saved', task: created };
    }
    if (!editorTask) {
      throw new Error('Choose a task before saving.');
    }

    setTaskBusy(editorTask.id, true);
    try {
      const { nextTaskId, task: updated } = await updateTask(
        request,
        editorTask.id,
        etagOverride ?? editorTask.etag,
        input as TaskUpdateInput,
      );
      taskList.replaceTask(updated);
      taskList.reload();
      setAnnouncement(`Updated ${updated.title}.`);
      if (nextTaskId !== null) {
        await announceReschedule(nextTaskId, updated.title);
      }
      return { kind: 'saved', task: updated };
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 412) {
        try {
          const latest = await getTask(request, editorTask.id);
          taskList.replaceTask(latest);
          taskList.reload();
          return { kind: 'conflict', latest };
        } catch (latestError) {
          if (latestError instanceof ApiError && latestError.status === 404) {
            taskList.removeTask(editorTask.id);
            taskList.reload();
            throw new Error('This task is no longer available.');
          }
          throw latestError;
        }
      }
      if (caught instanceof ApiError && caught.status === 404) {
        taskList.removeTask(editorTask.id);
        taskList.reload();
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
      const { nextTaskId, task: updated } = await updateTask(request, task.id, task.etag, {
        status: task.status === 'done' ? 'todo' : 'done',
      });
      taskList.replaceTask(updated);
      taskList.reload();
      setAnnouncement(
        updated.status === 'done'
          ? `Marked ${updated.title} complete.`
          : `Reopened ${updated.title}.`,
      );
      if (nextTaskId !== null) {
        await announceReschedule(nextTaskId, updated.title);
      }
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 412) {
        try {
          const latest = await getTask(request, task.id);
          taskList.replaceTask(latest);
          taskList.reload();
          setAnnouncement(`Loaded a newer version of ${latest.title}. Review it and try again.`);
        } catch (latestError) {
          if (latestError instanceof ApiError && latestError.status === 404) {
            taskList.removeTask(task.id);
            taskList.reload();
            setAnnouncement('That task is no longer available.');
          } else {
            setError(errorMessage(latestError, 'Unable to refresh the changed task.'));
          }
        }
      } else if (caught instanceof ApiError && caught.status === 404) {
        taskList.removeTask(task.id);
        taskList.reload();
        setAnnouncement('That task is no longer available.');
      } else {
        setError(errorMessage(caught, 'Unable to update this task. Please try again.'));
      }
    } finally {
      setTaskBusy(task.id, false);
    }
  };

  const moveStatus = async (task: Task, status: TaskStatus) => {
    setError(null);
    const outcome = await moveTaskStatus(task, status);
    if (outcome.kind === 'moved') {
      setAnnouncement(`Moved ${outcome.task.title} to ${statusLabel[status]}.`);
      return;
    }
    if (outcome.kind === 'conflict') {
      setAnnouncement(
        `${outcome.latest.title} changed somewhere else. Showing the latest version.`,
      );
      return;
    }
    if (outcome.kind === 'missing') {
      setAnnouncement('That task is no longer available.');
      return;
    }
    setError('Unable to move that task. Please try again.');
  };

  const confirmDelete = async () => {
    if (!deleteTarget) {
      return;
    }
    const task = deleteTarget;
    setTaskBusy(task.id, true);
    setError(null);
    try {
      const deleted = await deleteTask(request, task.id, task.etag);
      taskList.removeTask(task.id);
      taskList.reload();
      setUndoable(deleted);
      setAnnouncement(`Deleted ${task.title}. You can undo this for 5 minutes.`);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 412) {
        try {
          const latest = await getTask(request, task.id);
          taskList.replaceTask(latest);
          taskList.reload();
          setDeleteTarget(latest);
          throw new Error('This task changed. Review the latest title and confirm deletion again.');
        } catch (latestError) {
          if (latestError instanceof ApiError && latestError.status === 404) {
            taskList.removeTask(task.id);
            taskList.reload();
            setAnnouncement('That task was already removed.');
            return;
          }
          throw latestError;
        }
      }
      if (caught instanceof ApiError && caught.status === 404) {
        taskList.removeTask(task.id);
        taskList.reload();
        setAnnouncement('That task was already removed.');
        return;
      }
      throw caught;
    } finally {
      setTaskBusy(task.id, false);
    }
  };

  const undoDelete = async () => {
    if (!undoable || restoring) {
      return;
    }
    const task = undoable;
    setRestoring(true);
    setError(null);
    try {
      const restored = await restoreTask(request, task.id, task.etag);
      setUndoable(null);
      taskList.resetToFirstPage();
      setAnnouncement(`Restored ${restored.title}.`);
    } catch (caught) {
      setUndoable(null);
      if (caught instanceof ApiError && caught.status === 410) {
        setError('The 5-minute restore window has closed, so this task can no longer be restored.');
        taskList.reload();
      } else if (caught instanceof ApiError && caught.status === 404) {
        setAnnouncement('That task is no longer available to restore.');
        taskList.reload();
      } else {
        setError(errorMessage(caught, 'Unable to restore this task. Please try again.'));
        taskList.reload();
      }
    } finally {
      setRestoring(false);
    }
  };

  return (
    <div className="min-h-svh bg-slate-100 text-slate-950">
      <p className="sr-only" aria-live="polite" aria-atomic="true">
        {announcement}
      </p>
      <OnlineStatusBanner onReconnect={taskList.reload} />
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-5 py-4 sm:px-8">
          <Brand />
          <div className="flex items-center gap-3">
            <div className="hidden text-right sm:block">
              <p className="text-sm font-bold text-slate-900">{user.displayName}</p>
              <p className="text-sm text-slate-500">{user.email}</p>
            </div>
            <span className="grid size-10 place-items-center rounded-full bg-indigo-100 text-sm font-bold text-indigo-800">
              {initials(user.displayName)}
            </span>
            <Link
              aria-label="Shared with you"
              className="inline-flex size-10 items-center justify-center gap-2 rounded-xl border border-slate-300 text-sm font-bold text-slate-700 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600 sm:w-auto sm:px-4"
              to="/shared"
            >
              <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
                <path
                  d="M16.5 8.5a2.5 2.5 0 1 0-5 0 2.5 2.5 0 0 0 5 0Zm-9.7 8.4c.9-2 2.7-3.4 5.2-3.4 2.5 0 4.3 1.4 5.2 3.4M3.5 8.5a2.5 2.5 0 1 0 5 0 2.5 2.5 0 0 0-5 0Zm0 8.4c.5-1.1 1.3-2 2.3-2.6"
                  stroke="currentColor"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="1.8"
                />
              </svg>
              <span className="sr-only sm:not-sr-only">Shared with you</span>
            </Link>
            <Link
              className="inline-flex size-10 items-center justify-center gap-2 rounded-xl border border-slate-300 text-sm font-bold text-slate-700 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600 sm:w-auto sm:px-4"
              to="/calendar"
            >
              <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
                <path
                  d="M5 5.5h14v14H5v-14Zm3.5-3v3m7-3v3M5 10h14"
                  stroke="currentColor"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="1.8"
                />
              </svg>
              <span className="sr-only sm:not-sr-only">Calendar</span>
            </Link>
            <Link
              className="inline-flex size-10 items-center justify-center gap-2 rounded-xl border border-slate-300 text-sm font-bold text-slate-700 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600 sm:w-auto sm:px-4"
              to="/stats"
            >
              <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
                <path
                  d="M4.5 19.5V10m5 9.5V4.5m5 15v-7m5 7v-11"
                  stroke="currentColor"
                  strokeLinecap="round"
                  strokeWidth="1.8"
                />
              </svg>
              <span className="sr-only sm:not-sr-only">Stats</span>
            </Link>
            <Link
              className="inline-flex size-10 items-center justify-center gap-2 rounded-xl border border-slate-300 text-sm font-bold text-slate-700 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600 sm:w-auto sm:px-4"
              to="/settings/security"
            >
              <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
                <path
                  d="M12 14.5a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm7-3.1v1.2l-2 .7a6 6 0 0 1-.7 1.6l.9 1.9-.9.9-1.9-.9a6 6 0 0 1-1.6.7l-.7 2h-1.2l-.7-2a6 6 0 0 1-1.6-.7l-1.9.9-.9-.9.9-1.9a6 6 0 0 1-.7-1.6l-2-.7v-1.2l2-.7a6 6 0 0 1 .7-1.6l-.9-1.9.9-.9 1.9.9a6 6 0 0 1 1.6-.7l.7-2h1.2l.7 2a6 6 0 0 1 1.6.7l1.9-.9.9.9-.9 1.9a6 6 0 0 1 .7 1.6l2 .7Z"
                  stroke="currentColor"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="1.5"
                />
              </svg>
              <span className="sr-only sm:not-sr-only">Security</span>
            </Link>
            <button
              className="min-h-10 rounded-xl border border-slate-300 px-4 py-2 text-sm font-bold text-slate-700 transition hover:border-slate-400 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:opacity-60"
              disabled={signingOut}
              onClick={() => void signOut()}
              type="button"
            >
              {signingOut ? 'Signing out…' : 'Sign out'}
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-5 py-8 sm:px-8 sm:py-10">
        {error ? (
          <div className="mb-6">
            <InlineAlert message={error} />
          </div>
        ) : null}
        {recurrenceNotice !== null ? (
          <div className="mb-6">
            <InlineNotice message={recurrenceNotice} tone="success" />
          </div>
        ) : null}
        {liveChannel.reconnecting ? (
          <div className="mb-6">
            <InlineNotice message="Live updates were interrupted. Reconnecting…" />
          </div>
        ) : null}

        {undoable ? (
          <div
            className="mb-6 flex flex-col gap-3 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
            role="status"
          >
            <p className="break-words text-sm leading-6 text-amber-950">
              Deleted <span className="font-bold">{undoable.title}</span>. You can restore it for
              the next 5 minutes.
            </p>
            <div className="flex shrink-0 items-center gap-2">
              <button
                className="min-h-11 rounded-xl bg-amber-700 px-4 py-2 text-sm font-bold text-white hover:bg-amber-800 focus-visible:outline-2 focus-visible:outline-amber-700 disabled:cursor-not-allowed disabled:opacity-60"
                disabled={restoring}
                onClick={() => void undoDelete()}
                type="button"
              >
                {restoring ? 'Restoring…' : 'Undo delete'}
              </button>
              <button
                className="min-h-11 rounded-xl border border-amber-400 bg-white px-4 py-2 text-sm font-bold text-amber-950 hover:bg-amber-100 focus-visible:outline-2 focus-visible:outline-amber-700 disabled:opacity-60"
                disabled={restoring}
                onClick={() => setUndoable(null)}
                type="button"
              >
                Dismiss
              </button>
            </div>
          </div>
        ) : null}

        <section
          className="mb-7 flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between"
          aria-labelledby="dashboard-title"
        >
          <div>
            <p className="text-sm font-bold text-indigo-700">Your workspace</p>
            <h1 className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl" id="dashboard-title">
              My tasks
            </h1>
            <p className="mt-2 text-base leading-7 text-slate-600">
              {taskList.data
                ? `${taskList.data.total} ${taskList.data.total === 1 ? 'task' : 'tasks'} match this view.`
                : 'Plan, prioritize, and keep work moving.'}
            </p>
          </div>
          <button
            className="inline-flex min-h-12 items-center justify-center gap-2 rounded-xl bg-indigo-600 px-5 py-3 text-base font-bold text-white shadow-lg shadow-indigo-200 transition hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600"
            onClick={() => setEditorTask(null)}
            type="button"
          >
            <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
              <path
                d="M12 5v14M5 12h14"
                stroke="currentColor"
                strokeLinecap="round"
                strokeWidth="2"
              />
            </svg>
            New task
          </button>
        </section>

        <TaskToolbar
          filters={taskList.filters}
          hasActiveFilters={taskList.hasActiveFilters}
          onChange={taskList.updateFilters}
          onClear={taskList.clearFilters}
          refreshing={taskList.refreshing}
          searchInputRef={searchInputRef}
          tags={tags}
          view={view}
          onViewChange={changeView}
        />

        {view === 'list' ? (
          <section className="mt-6" aria-labelledby="task-list-title">
            <div className="mb-4 flex min-h-8 items-center justify-between gap-4">
              <h2 className="text-lg font-bold" id="task-list-title">
                Task list
              </h2>
              <div className="flex items-center gap-3">
                {taskList.refreshing ? (
                  <span className="inline-flex items-center gap-2 text-sm font-semibold text-slate-500">
                    <span className="size-4 animate-spin rounded-full border-2 border-slate-300 border-t-indigo-600" />
                    Updating
                  </span>
                ) : null}
                <button
                  aria-label="Refresh tasks"
                  className="grid size-10 place-items-center rounded-xl text-slate-500 hover:bg-white hover:text-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600"
                  onClick={taskList.reload}
                  type="button"
                >
                  <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
                    <path
                      d="M19 8V4m0 0h-4m4 0-3.1 3.1A7 7 0 1 0 19 13"
                      stroke="currentColor"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth="1.8"
                    />
                  </svg>
                </button>
              </div>
            </div>

            {taskList.loading ? <TaskListSkeleton /> : null}

            {!taskList.loading && taskList.error && !taskList.data ? (
              <div className="rounded-2xl border border-rose-200 bg-white p-8 text-center shadow-sm">
                <h3 className="text-xl font-bold">Tasks could not be loaded</h3>
                <p className="mt-2 text-base text-slate-600">{taskList.error}</p>
                <button
                  className="mt-5 min-h-11 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600"
                  onClick={taskList.reload}
                  type="button"
                >
                  Try again
                </button>
              </div>
            ) : null}

            {taskList.data && taskList.error ? (
              <div
                className="mb-4 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950"
                role="status"
              >
                {taskList.error} Your existing results are still shown.
              </div>
            ) : null}

            {taskList.data?.items.length === 0 ? (
              <div className="rounded-3xl border border-dashed border-slate-300 bg-white px-6 py-14 text-center">
                <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-indigo-50 text-indigo-700">
                  <svg aria-hidden="true" className="size-7" viewBox="0 0 24 24" fill="none">
                    <path
                      d="M8 7h10M8 12h10M8 17h6M4 7h.01M4 12h.01M4 17h.01"
                      stroke="currentColor"
                      strokeLinecap="round"
                      strokeWidth="2"
                    />
                  </svg>
                </span>
                <h3 className="mt-5 text-xl font-bold">
                  {taskList.hasActiveFilters ? 'No tasks match these filters' : 'No tasks yet'}
                </h3>
                <p className="mx-auto mt-2 max-w-md text-base leading-7 text-slate-600">
                  {taskList.hasActiveFilters
                    ? 'Try a different search or clear the current filters.'
                    : 'Create your first task and turn a plan into progress.'}
                </p>
                <button
                  className="mt-6 min-h-11 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600"
                  onClick={
                    taskList.hasActiveFilters ? taskList.clearFilters : () => setEditorTask(null)
                  }
                  type="button"
                >
                  {taskList.hasActiveFilters ? 'Clear filters' : 'Create first task'}
                </button>
              </div>
            ) : null}

            {taskList.data && taskList.data.items.length > 0 ? (
              <ul className="space-y-4" aria-label="Tasks">
                {taskList.data.items.map((task, index) => (
                  <li key={task.id}>
                    <TaskCard
                      busy={busyTaskIds.has(task.id)}
                      extras={
                        <TaskExtras
                          onRequestRefreshed={taskList.replaceTask}
                          request={request}
                          task={task}
                        />
                      }
                      highlighted={shortcuts.highlightedIndex === index}
                      onDelete={setDeleteTarget}
                      onEdit={setEditorTask}
                      onToggle={(selected) => void toggleTask(selected)}
                      task={task}
                    />
                  </li>
                ))}
              </ul>
            ) : null}

            {taskList.data ? (
              <TaskPagination
                onPageChange={taskList.setPage}
                page={taskList.data.page}
                pageSize={taskList.data.pageSize}
                pages={taskList.data.pages}
                total={taskList.data.total}
              />
            ) : null}
          </section>
        ) : (
          <section className="mt-6" aria-labelledby="task-board-title">
            <div className="mb-4 flex min-h-8 items-center justify-between gap-4">
              <h2 className="text-lg font-bold" id="task-board-title">
                Task board
              </h2>
              <div className="flex items-center gap-3">
                {taskList.refreshing ? (
                  <span className="inline-flex items-center gap-2 text-sm font-semibold text-slate-500">
                    <span className="size-4 animate-spin rounded-full border-2 border-slate-300 border-t-indigo-600" />
                    Updating
                  </span>
                ) : null}
                <button
                  aria-label="Refresh tasks"
                  className="grid size-10 place-items-center rounded-xl text-slate-500 hover:bg-white hover:text-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600"
                  onClick={taskList.reload}
                  type="button"
                >
                  <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
                    <path
                      d="M19 8V4m0 0h-4m4 0-3.1 3.1A7 7 0 1 0 19 13"
                      stroke="currentColor"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth="1.8"
                    />
                  </svg>
                </button>
              </div>
            </div>

            {taskList.loading ? <TaskListSkeleton /> : null}

            {!taskList.loading && taskList.error && !taskList.data ? (
              <div className="rounded-2xl border border-rose-200 bg-white p-8 text-center shadow-sm">
                <h3 className="text-xl font-bold">Tasks could not be loaded</h3>
                <p className="mt-2 text-base text-slate-600">{taskList.error}</p>
                <button
                  className="mt-5 min-h-11 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600"
                  onClick={taskList.reload}
                  type="button"
                >
                  Try again
                </button>
              </div>
            ) : null}

            {taskList.data && taskList.error ? (
              <div
                className="mb-4 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950"
                role="status"
              >
                {taskList.error} Your existing results are still shown.
              </div>
            ) : null}

            {taskList.data ? (
              <TaskBoard
                onEdit={setEditorTask}
                onMoveStatus={(task, status) => void moveStatus(task, status)}
                tasks={taskList.data.items}
              />
            ) : null}
          </section>
        )}
      </main>

      {paletteOpen ? (
        <CommandPalette
          commands={[
            {
              id: 'new-task',
              title: 'New task',
              hint: 'N',
              run: () => setEditorTask(null),
            },
            {
              id: 'toggle-view',
              title: view === 'list' ? 'Toggle to board view' : 'Toggle to list view',
              run: () => changeView(view === 'list' ? 'board' : 'list'),
            },
            {
              id: 'focus-search',
              title: 'Focus search',
              hint: '/',
              run: () => searchInputRef.current?.focus(),
            },
            {
              id: 'shortcut-help',
              title: 'Open shortcut help',
              hint: '?',
              run: () => setHelpOpen(true),
            },
          ]}
          onClose={() => setPaletteOpen(false)}
          onSelectTask={(task) => {
            setPaletteOpen(false);
            setEditorTask(task);
          }}
          request={request}
        />
      ) : null}
      {helpOpen ? <ShortcutsHelpDialog onClose={() => setHelpOpen(false)} /> : null}

      {editorTask !== undefined ? (
        <TaskFormDialog
          onClose={() => setEditorTask(undefined)}
          onSave={saveTask}
          task={editorTask}
        />
      ) : null}
      {deleteTarget ? (
        <DeleteTaskDialog
          onClose={() => setDeleteTarget(null)}
          onConfirm={confirmDelete}
          task={deleteTarget}
        />
      ) : null}
    </div>
  );
}
