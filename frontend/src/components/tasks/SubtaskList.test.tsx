import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { AuthenticatedRequest, Task } from '../../api/tasks';
import { SubtaskList } from './SubtaskList';

const task: Task = {
  createdAt: '2026-11-18T09:00:00Z',
  deletedAt: null,
  description: null,
  dueAt: null,
  assigneeEmail: null,
  assigneeId: null,
  etag: '"task-1-v1"',
  id: 'task-1',
  ownerId: 'user-1',
  priority: 'high',
  recurrence: 'none',
  remindMe: false,
  status: 'todo',
  title: 'Ship dashboard',
  updatedAt: '2026-11-18T10:00:00Z',
  version: 1,
};

const wireSubtask = (overrides: Record<string, unknown> = {}) => ({
  created_at: '2026-11-19T09:00:00Z',
  id: 'subtask-1',
  is_done: false,
  position: 0,
  task_id: 'task-1',
  title: 'Draft the release notes',
  updated_at: '2026-11-19T09:00:00Z',
  ...overrides,
});

const wireTask = (overrides: Record<string, unknown> = {}) => ({
  assignee_email: null,
  assignee_id: null,
  created_at: '2026-11-18T09:00:00Z',
  deleted_at: null,
  description: null,
  due_at: null,
  etag: '"task-1-v2"',
  id: 'task-1',
  owner_id: 'user-1',
  priority: 'high',
  recurrence: 'none',
  remind_me: false,
  status: 'todo',
  title: 'Ship dashboard',
  updated_at: '2026-11-18T10:00:00Z',
  version: 2,
  ...overrides,
});

type RequestMock = ReturnType<typeof vi.fn> & AuthenticatedRequest;

describe('SubtaskList', () => {
  let request: RequestMock;
  let refreshedTasks: Task[];

  beforeEach(() => {
    request = vi.fn() as unknown as RequestMock;
    refreshedTasks = [];
  });

  it('loads and renders the checklist with a progress summary', async () => {
    request.mockResolvedValue({
      items: [wireSubtask(), wireSubtask({ id: 'subtask-2', is_done: true, title: 'Second step' })],
    });

    render(
      <SubtaskList
        onRequestRefreshed={(latest) => refreshedTasks.push(latest)}
        request={request}
        task={task}
      />,
    );

    expect(await screen.findByText('Draft the release notes')).toBeInTheDocument();
    expect(screen.getByText('Second step')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Subtasks (1 of 2 done)' })).toBeInTheDocument();
    expect(request).toHaveBeenCalledWith('/tasks/task-1/subtasks');
  });

  it('adds a subtask with the task ETag and refreshes the task', async () => {
    const user = userEvent.setup();
    let created = false;
    request.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === '/tasks/task-1/subtasks' && init?.method === 'POST') {
        created = true;
        return wireSubtask();
      }
      if (path === '/tasks/task-1/subtasks') {
        return {
          items: created ? [wireSubtask()] : [],
        };
      }
      if (path === '/tasks/task-1') {
        return wireTask();
      }
      throw new Error(`Unexpected request: ${init?.method ?? 'GET'} ${path}`);
    });

    render(
      <SubtaskList
        onRequestRefreshed={(latest) => refreshedTasks.push(latest)}
        request={request}
        task={task}
      />,
    );

    const input = await screen.findByLabelText('Add a subtask to Ship dashboard');
    await user.type(input, '  Draft the release notes  ');
    await user.click(screen.getByRole('button', { name: 'Add step' }));

    await waitFor(() => expect(refreshedTasks).toHaveLength(1));
    const [, init] =
      request.mock.calls.find(
        ([path, calledInit]) => path === '/tasks/task-1/subtasks' && calledInit?.method === 'POST',
      ) ?? [];
    expect(JSON.parse(String((init as RequestInit | undefined)?.body))).toEqual({
      title: 'Draft the release notes',
    });
    expect((init as RequestInit | undefined)?.headers).toEqual({
      'If-Match': '"task-1-v1"',
    });
    expect(refreshedTasks[0]?.etag).toBe('"task-1-v2"');
    expect(screen.getByLabelText('Add a subtask to Ship dashboard')).toHaveValue('');
  });

  it('toggles completion with an If-Match precondition', async () => {
    const user = userEvent.setup();
    let toggled = false;
    request.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === '/tasks/task-1/subtasks/subtask-1' && (init?.method ?? '') === 'PATCH') {
        toggled = true;
        return wireSubtask({ is_done: true });
      }
      if (path === '/tasks/task-1/subtasks') {
        return {
          items: [wireSubtask({ is_done: toggled })],
        };
      }
      if (path === '/tasks/task-1') {
        return wireTask();
      }
      throw new Error(`Unexpected request: ${init?.method ?? 'GET'} ${path}`);
    });

    render(
      <SubtaskList
        onRequestRefreshed={(latest) => refreshedTasks.push(latest)}
        request={request}
        task={task}
      />,
    );

    await user.click(
      await screen.findByRole('button', {
        name: 'Mark Draft the release notes done',
      }),
    );

    await waitFor(() =>
      expect(
        screen.getByRole('button', {
          name: 'Mark Draft the release notes not done',
        }),
      ).toBeInTheDocument(),
    );
    const toggleCall = request.mock.calls.find(
      ([path, init]) => path === '/tasks/task-1/subtasks/subtask-1' && init?.method === 'PATCH',
    );
    expect(JSON.parse(String(toggleCall?.[1]?.body))).toEqual({
      is_done: true,
    });
    expect(toggleCall?.[1]?.headers).toEqual({ 'If-Match': '"task-1-v1"' });
    expect(refreshedTasks).toHaveLength(1);
  });

  it('deletes a subtask and reports the emptied checklist', async () => {
    const user = userEvent.setup();
    let deleted = false;
    request.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === '/tasks/task-1/subtasks/subtask-1' && (init?.method ?? '') === 'DELETE') {
        deleted = true;
        return null;
      }
      if (path === '/tasks/task-1/subtasks') {
        return { items: deleted ? [] : [wireSubtask()] };
      }
      if (path === '/tasks/task-1') {
        return wireTask();
      }
      throw new Error(`Unexpected request: ${init?.method ?? 'GET'} ${path}`);
    });

    render(
      <SubtaskList
        onRequestRefreshed={(latest) => refreshedTasks.push(latest)}
        request={request}
        task={task}
      />,
    );

    await user.click(
      await screen.findByRole('button', {
        name: 'Delete subtask Draft the release notes',
      }),
    );

    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'Subtasks' })).toBeInTheDocument(),
    );
    expect(screen.getByText('Break this task into smaller steps.')).toBeInTheDocument();
    expect(refreshedTasks).toHaveLength(1);
  });

  it('surfaces load failures without crashing the card', async () => {
    request.mockRejectedValue(new TypeError('fetch failed'));

    render(<SubtaskList onRequestRefreshed={() => undefined} request={request} task={task} />);

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Unable to reach the server. Check your connection and try again.',
    );
  });
});
