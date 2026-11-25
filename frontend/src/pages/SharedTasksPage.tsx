import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';

import { ApiError, errorMessage } from '../api/http';
import { listSharedTasks, type Task, type TaskStatus } from '../api/tasks';
import { updateTask } from '../api/tasks';
import { useAuth } from '../auth/AuthContext';
import { InlineAlert } from '../components/InlineAlert';
import { TaskCard } from '../components/tasks/TaskCard';
import { TaskListSkeleton } from '../components/tasks/TaskListSkeleton';

const SHARED_PAGE_SIZE = 50;

const statusToggle: Record<TaskStatus, TaskStatus> = {
  done: 'todo',
  in_progress: 'todo',
  todo: 'done',
};

export function SharedTasksPage() {
  const { request, user } = useAuth();
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState('');
  const [busyTaskIds, setBusyTaskIds] = useState<Set<string>>(() => new Set());
  const requestSequence = useRef(0);

  const loadTasks = useCallback(async () => {
    const sequence = ++requestSequence.current;
    setError(null);
    try {
      const response = await listSharedTasks(request, { page: 1, pageSize: SHARED_PAGE_SIZE });
      if (sequence === requestSequence.current) {
        setTasks(response.items);
      }
    } catch (caught) {
      if (sequence === requestSequence.current) {
        setTasks([]);
        setError(errorMessage(caught, 'Unable to load shared tasks. Please try again.'));
      }
    }
  }, [request]);

  useEffect(() => {
    void loadTasks();
    return () => {
      requestSequence.current += 1;
    };
  }, [loadTasks]);

  const toggleTask = async (task: Task) => {
    setBusyTaskIds((current) => new Set(current).add(task.id));
    setError(null);
    try {
      const { task: updated } = await updateTask(request, task.id, task.etag, {
        status: statusToggle[task.status],
      });
      setTasks((current) =>
        current ? current.map((item) => (item.id === updated.id ? updated : item)) : current,
      );
      setAnnouncement(
        updated.status === 'done'
          ? `Marked ${updated.title} complete.`
          : `Reopened ${updated.title}.`,
      );
    } catch (caught) {
      if (caught instanceof ApiError && (caught.status === 412 || caught.status === 404)) {
        setTasks((current) =>
          current ? current.filter((item) => item.id !== task.id) : current,
        );
        setAnnouncement(
          caught.status === 404
            ? `${task.title} is no longer shared with you.`
            : `${task.title} changed somewhere else. Loading the latest version…`,
        );
        await loadTasks();
      } else {
        setError(errorMessage(caught, 'Unable to update this shared task. Please try again.'));
      }
    } finally {
      setBusyTaskIds((current) => {
        const next = new Set(current);
        next.delete(task.id);
        return next;
      });
    }
  };

  if (!user) {
    return null;
  }

  return (
    <div className="min-h-svh bg-slate-100 text-slate-950">
      <p className="sr-only" aria-live="polite" aria-atomic="true">
        {announcement}
      </p>
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-5 py-4 sm:px-8">
          <Link
            className="text-sm font-bold text-indigo-700 transition hover:text-indigo-900 focus-visible:outline-2 focus-visible:outline-indigo-600"
            to="/app"
          >
            ← Back to tasks
          </Link>
          <p className="text-sm font-bold text-slate-900">{user.displayName}</p>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-5 py-8 sm:px-8 sm:py-10">
        <h1 className="text-3xl font-bold tracking-tight text-slate-950">Shared with you</h1>
        <p className="mt-2 max-w-2xl text-base leading-7 text-slate-600">
          Tasks other people assigned to you. You can mark them complete; everything else belongs
          to the task owner.
        </p>

        {error ? (
          <div className="mt-6">
            <InlineAlert message={error} />
          </div>
        ) : null}

        {tasks === null ? (
          <div className="mt-8 space-y-4">
            <TaskListSkeleton />
          </div>
        ) : tasks.length === 0 ? (
          <p className="mt-10 rounded-2xl border border-slate-200 bg-white px-6 py-10 text-center text-base text-slate-600">
            Nothing has been shared with you yet. When someone assigns you a task, it will appear
            here.
          </p>
        ) : (
          <ul className="mt-8 space-y-4">
            {tasks.map((task) => (
              <li key={task.id}>
                <TaskCard
                  busy={busyTaskIds.has(task.id)}
                  onToggle={(current) => void toggleTask(current)}
                  showActions={false}
                  task={task}
                />
              </li>
            ))}
          </ul>
        )}
      </main>
    </div>
  );
}
