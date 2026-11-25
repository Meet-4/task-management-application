import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { AuthenticatedRequest, Task } from '../../api/tasks';
import { TaskTagList } from './TaskTagList';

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

const wireTag = (overrides: Record<string, unknown> = {}) => ({
  color: '#dc2626',
  created_at: '2026-11-19T08:00:00Z',
  id: 'tag-urgent',
  name: 'Urgent',
  owner_id: 'user-1',
  updated_at: '2026-11-19T08:00:00Z',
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

describe('TaskTagList', () => {
  let request: RequestMock;
  let refreshedTasks: Task[];

  beforeEach(() => {
    request = vi.fn() as unknown as RequestMock;
    refreshedTasks = [];
  });

  it('renders attached chips and attachable library tags', async () => {
    request.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === '/tags') {
        return {
          items: [wireTag(), wireTag({ color: '#1e9fff', id: 'tag-focus', name: 'Focus' })],
        };
      }
      if (path === '/tasks/task-1/tags') {
        return { items: [wireTag()] };
      }
      throw new Error(`Unexpected request: ${init?.method ?? 'GET'} ${path}`);
    });

    render(
      <TaskTagList
        onRequestRefreshed={(latest) => refreshedTasks.push(latest)}
        request={request}
        task={task}
      />,
    );

    expect(await screen.findByText('Urgent')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Attach Focus' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Attach Urgent' })).not.toBeInTheDocument();
    expect(screen.queryByText('No tags on this task yet.')).not.toBeInTheDocument();
  });

  it('attaches a library tag with the task ETag and refreshes the task', async () => {
    const user = userEvent.setup();
    const attached: string[] = [];
    request.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === '/tasks/task-1/tags/tag-focus' && (init?.method ?? '') === 'PUT') {
        attached.push('tag-focus');
        return wireTag({ id: 'tag-focus', name: 'Focus' });
      }
      if (path === '/tags') {
        return {
          items: [wireTag(), wireTag({ color: '#1e9fff', id: 'tag-focus', name: 'Focus' })],
        };
      }
      if (path === '/tasks/task-1/tags') {
        const items = [
          wireTag(),
          ...(attached.includes('tag-focus')
            ? [wireTag({ color: '#1e9fff', id: 'tag-focus', name: 'Focus' })]
            : []),
        ];
        return { items };
      }
      if (path === '/tasks/task-1') {
        return wireTask();
      }
      throw new Error(`Unexpected request: ${init?.method ?? 'GET'} ${path}`);
    });

    render(
      <TaskTagList
        onRequestRefreshed={(latest) => refreshedTasks.push(latest)}
        request={request}
        task={task}
      />,
    );

    await user.click(await screen.findByRole('button', { name: 'Attach Focus' }));

    await waitFor(() => expect(refreshedTasks).toHaveLength(1));
    const attachCall = request.mock.calls.find(
      ([path, init]) => path === '/tasks/task-1/tags/tag-focus' && init?.method === 'PUT',
    );
    expect(attachCall?.[1]?.headers).toEqual({ 'If-Match': '"task-1-v1"' });
    expect(refreshedTasks[0]?.etag).toBe('"task-1-v2"');
    await waitFor(() =>
      expect(
        screen.getByRole('button', {
          name: 'Remove tag Focus from Ship dashboard',
        }),
      ),
    );
  });

  it('creates a new tag and attaches it in one flow', async () => {
    const user = userEvent.setup();
    let created = false;
    request.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === '/tags' && (init?.method ?? '') === 'POST') {
        created = true;
        return wireTag({ color: '#6366f1', id: 'tag-later', name: 'Later' });
      }
      if (path === '/tasks/task-1/tags/tag-later' && (init?.method ?? '') === 'PUT') {
        return wireTag({ color: '#6366f1', id: 'tag-later', name: 'Later' });
      }
      if (path === '/tags') {
        return {
          items: [
            wireTag(),
            ...(created ? [wireTag({ color: '#6366f1', id: 'tag-later', name: 'Later' })] : []),
          ],
        };
      }
      if (path === '/tasks/task-1/tags') {
        return { items: [wireTag()] };
      }
      if (path === '/tasks/task-1') {
        return wireTask();
      }
      throw new Error(`Unexpected request: ${init?.method ?? 'GET'} ${path}`);
    });

    render(
      <TaskTagList
        onRequestRefreshed={(latest) => refreshedTasks.push(latest)}
        request={request}
        task={task}
      />,
    );

    const nameInput = await screen.findByLabelText('New tag name for Ship dashboard');
    await user.type(nameInput, '  Later  ');
    await user.click(screen.getByRole('button', { name: 'Create & attach' }));

    await waitFor(() => expect(refreshedTasks).toHaveLength(1));
    const createCall = request.mock.calls.find(
      ([path, init]) => path === '/tags' && init?.method === 'POST',
    );
    expect(JSON.parse(String(createCall?.[1]?.body))).toEqual({
      color: '#6366f1',
      name: 'Later',
    });
    const attachCall = request.mock.calls.find(
      ([path, init]) => path === '/tasks/task-1/tags/tag-later' && init?.method === 'PUT',
    );
    expect(attachCall?.[1]?.headers).toEqual({ 'If-Match': '"task-1-v1"' });
  });

  it('detaches an attached chip with the task ETag', async () => {
    const user = userEvent.setup();
    let detached = false;
    request.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === '/tasks/task-1/tags/tag-urgent' && (init?.method ?? '') === 'DELETE') {
        detached = true;
        return null;
      }
      if (path === '/tags') {
        return { items: [wireTag()] };
      }
      if (path === '/tasks/task-1/tags') {
        return { items: detached ? [] : [wireTag()] };
      }
      if (path === '/tasks/task-1') {
        return wireTask();
      }
      throw new Error(`Unexpected request: ${init?.method ?? 'GET'} ${path}`);
    });

    render(
      <TaskTagList
        onRequestRefreshed={(latest) => refreshedTasks.push(latest)}
        request={request}
        task={task}
      />,
    );

    await user.click(
      await screen.findByRole('button', {
        name: 'Remove tag Urgent from Ship dashboard',
      }),
    );

    await waitFor(() => expect(screen.getByText('No tags on this task yet.')).toBeInTheDocument());
    const detachCall = request.mock.calls.find(
      ([path, init]) => path === '/tasks/task-1/tags/tag-urgent' && init?.method === 'DELETE',
    );
    expect(detachCall?.[1]?.headers).toEqual({ 'If-Match': '"task-1-v1"' });
    expect(refreshedTasks).toHaveLength(1);
  });
});
