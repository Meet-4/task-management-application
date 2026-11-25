import { renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../api/http';
import type { AuthenticatedRequest, Task } from '../api/tasks';
import { useTaskStatusMove } from './useTaskStatusMove';

const apiMocks = vi.hoisted(() => ({
  getTask: vi.fn(),
  updateTask: vi.fn(),
}));

vi.mock('../api/tasks', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/tasks')>();
  return { ...actual, getTask: apiMocks.getTask, updateTask: apiMocks.updateTask };
});

const task = (overrides: Partial<Task> = {}): Task => ({
  id: 'task-1',
  ownerId: 'user-1',
  title: 'Drag me',
  description: null,
  status: 'todo',
  priority: 'medium',
  dueAt: null,
  deletedAt: null,
  remindMe: false,
  recurrence: 'none',
  version: 1,
  createdAt: '2026-11-18T09:00:00Z',
  updatedAt: '2026-11-18T10:00:00Z',
  assigneeEmail: null,
  assigneeId: null,
  etag: '"task-1-v1"',
  ...overrides,
});

const request: AuthenticatedRequest = vi.fn() as unknown as AuthenticatedRequest;

function setup() {
  const reload = vi.fn();
  const removeTask = vi.fn();
  const replaceTask = vi.fn();
  const { result } = renderHook(() =>
    useTaskStatusMove({ reload, removeTask, replaceTask, request }),
  );
  return { move: result.current, reload, removeTask, replaceTask };
}

describe('useTaskStatusMove', () => {
  beforeEach(() => {
    apiMocks.getTask.mockReset();
    apiMocks.updateTask.mockReset();
  });

  it('is a no-op when the task already sits in the target status', async () => {
    const { move, reload, removeTask, replaceTask } = setup();
    const current = task();

    const outcome = await move(current, 'todo');

    expect(outcome).toEqual({ kind: 'moved', task: current });
    expect(apiMocks.updateTask).not.toHaveBeenCalled();
    expect(replaceTask).not.toHaveBeenCalled();
    expect(reload).not.toHaveBeenCalled();
    expect(removeTask).not.toHaveBeenCalled();
  });

  it('moves optimistically, patches with the current etag, and reloads', async () => {
    const updated = task({
      status: 'in_progress',
      etag: '"task-1-v2"',
      version: 2,
      updatedAt: '2026-11-18T11:00:00Z',
    });
    apiMocks.updateTask.mockResolvedValue({ task: updated, nextTaskId: null });
    const { move, reload, removeTask, replaceTask } = setup();

    const outcome = await move(task(), 'in_progress');

    expect(apiMocks.updateTask).toHaveBeenCalledWith(request, 'task-1', '"task-1-v1"', {
      status: 'in_progress',
    });
    expect(replaceTask).toHaveBeenNthCalledWith(1, { ...task(), status: 'in_progress' });
    expect(replaceTask).toHaveBeenNthCalledWith(2, updated);
    expect(reload).toHaveBeenCalled();
    expect(removeTask).not.toHaveBeenCalled();
    expect(outcome).toEqual({ kind: 'moved', task: updated });
  });

  it('refetches the latest version on a 412 conflict', async () => {
    const latest = task({
      title: 'Drag me (renamed)',
      etag: '"task-1-v3"',
      version: 3,
      updatedAt: '2026-11-18T12:00:00Z',
    });
    apiMocks.updateTask.mockRejectedValue(new ApiError('Task changed', 412));
    apiMocks.getTask.mockResolvedValue(latest);
    const { move, reload, removeTask, replaceTask } = setup();

    const outcome = await move(task(), 'done');

    expect(apiMocks.getTask).toHaveBeenCalledWith(request, 'task-1');
    expect(replaceTask).toHaveBeenLastCalledWith(latest);
    expect(reload).toHaveBeenCalled();
    expect(removeTask).not.toHaveBeenCalled();
    expect(outcome).toEqual({ kind: 'conflict', latest });
  });

  it('treats a 412 followed by a missing task as removed', async () => {
    apiMocks.updateTask.mockRejectedValue(new ApiError('Task changed', 412));
    apiMocks.getTask.mockRejectedValue(new ApiError('Not found', 404));
    const { move, reload, removeTask } = setup();

    const outcome = await move(task(), 'done');

    expect(removeTask).toHaveBeenCalledWith('task-1');
    expect(reload).toHaveBeenCalled();
    expect(outcome).toEqual({ kind: 'missing', taskId: 'task-1' });
  });

  it('drops the card from the list when the patch returns 404', async () => {
    apiMocks.updateTask.mockRejectedValue(new ApiError('Not found', 404));
    const { move, reload, removeTask } = setup();

    const outcome = await move(task(), 'in_progress');

    expect(apiMocks.getTask).not.toHaveBeenCalled();
    expect(removeTask).toHaveBeenCalledWith('task-1');
    expect(reload).toHaveBeenCalled();
    expect(outcome).toEqual({ kind: 'missing', taskId: 'task-1' });
  });

  it('reverts the optimistic move and keeps the list untouched on other failures', async () => {
    apiMocks.updateTask.mockRejectedValue(new ApiError('Server error', 500));
    const original = task();
    const { move, reload, removeTask, replaceTask } = setup();

    const outcome = await move(original, 'in_progress');

    expect(replaceTask).toHaveBeenNthCalledWith(1, { ...original, status: 'in_progress' });
    expect(replaceTask).toHaveBeenNthCalledWith(2, original);
    expect(reload).not.toHaveBeenCalled();
    expect(removeTask).not.toHaveBeenCalled();
    expect(outcome).toEqual({ kind: 'failed', taskId: 'task-1' });
  });
});
