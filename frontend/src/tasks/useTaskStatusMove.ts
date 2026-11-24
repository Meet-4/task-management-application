import { useCallback } from 'react';

import { ApiError } from '../api/http';
import {
  getTask,
  type AuthenticatedRequest,
  type Task,
  type TaskStatus,
  updateTask,
} from '../api/tasks';

export type TaskMoveOutcome =
  | { kind: 'moved'; task: Task }
  | { kind: 'conflict'; latest: Task }
  | { kind: 'missing'; taskId: string }
  | { kind: 'failed'; taskId: string };

interface TaskStatusMoveOptions {
  /** Refreshes the current list from the server after a settled move. */
  reload: () => void;
  removeTask: (taskId: string) => void;
  /** Swaps one task in the current list without refetching. */
  replaceTask: (task: Task) => void;
  request: AuthenticatedRequest;
}

/**
 * Moves a task to another status column via the existing PATCH endpoint.
 *
 * The card moves optimistically, then the PATCH is sent with the task's
 * current ETag. On a 412 conflict the latest version is refetched and shown;
 * on any other failure the original task is restored so the caller can show
 * an error notice.
 */
export function useTaskStatusMove({
  reload,
  removeTask,
  replaceTask,
  request,
}: TaskStatusMoveOptions) {
  return useCallback(
    async (task: Task, status: TaskStatus): Promise<TaskMoveOutcome> => {
      if (task.status === status) {
        return { kind: 'moved', task };
      }

      replaceTask({ ...task, status });

      try {
        const result = await updateTask(request, task.id, task.etag, { status });
        replaceTask(result.task);
        reload();
        return { kind: 'moved', task: result.task };
      } catch (caught) {
        if (caught instanceof ApiError && caught.status === 412) {
          try {
            const latest = await getTask(request, task.id);
            replaceTask(latest);
            reload();
            return { kind: 'conflict', latest };
          } catch (latestError) {
            if (latestError instanceof ApiError && latestError.status === 404) {
              removeTask(task.id);
              reload();
              return { kind: 'missing', taskId: task.id };
            }
          }
        }
        if (caught instanceof ApiError && caught.status === 404) {
          removeTask(task.id);
          reload();
          return { kind: 'missing', taskId: task.id };
        }
        replaceTask(task);
        return { kind: 'failed', taskId: task.id };
      }
    },
    [reload, removeTask, replaceTask, request],
  );
}
