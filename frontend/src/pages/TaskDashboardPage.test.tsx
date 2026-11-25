import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../api/http';
import { TaskDashboardPage } from './TaskDashboardPage';

const authMocks = vi.hoisted(() => ({
  getAccessToken: vi.fn<() => Promise<string | null>>(),
  logout: vi.fn<() => Promise<void>>(),
  request: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>(),
}));

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => ({
    getAccessToken: authMocks.getAccessToken,
    logout: authMocks.logout,
    request: authMocks.request,
    user: {
      displayName: 'Test User',
      email: 'test@example.com',
      id: 'user-1',
    },
  }),
}));

const task = (overrides: Record<string, unknown> = {}) => ({
  assignee_email: null,
  assignee_id: null,
  created_at: '2026-11-18T09:00:00Z',
  deleted_at: null,
  description: 'Confirm all dashboard interactions',
  due_at: null,
  etag: '"task-1-v1"',
  id: 'task-1',
  owner_id: 'user-1',
  priority: 'high',
  remind_me: false,
  recurrence: 'none',
  status: 'todo',
  title: 'Ship dashboard',
  updated_at: '2026-11-18T10:00:00Z',
  version: 1,
  ...overrides,
});

const taskList = (items: unknown[] = []) => ({
  items,
  page: 1,
  page_size: 12,
  pages: items.length > 0 ? 1 : 0,
  total: items.length,
});

function renderDashboard() {
  return render(
    <MemoryRouter>
      <TaskDashboardPage />
    </MemoryRouter>,
  );
}

function matchingCalls(path: string, method?: string) {
  return authMocks.request.mock.calls.filter(
    ([calledPath, init]) =>
      calledPath === path && (method === undefined || (init?.method ?? 'GET') === method),
  );
}

describe('TaskDashboardPage', () => {
  beforeEach(() => {
    authMocks.getAccessToken.mockReset().mockResolvedValue('test-access-token');
    authMocks.logout.mockReset().mockResolvedValue(undefined);
    authMocks.request.mockReset();
  });

  it('loads the authenticated task list and renders task content', async () => {
    authMocks.request.mockResolvedValue(taskList([task()]));

    renderDashboard();

    expect(await screen.findByRole('heading', { name: 'Ship dashboard' })).toBeInTheDocument();
    expect(screen.getByText('Confirm all dashboard interactions')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /security/i })).toHaveAttribute(
      'href',
      '/settings/security',
    );
    expect(screen.getByRole('link', { name: /stats/i })).toHaveAttribute('href', '/stats');
    expect(authMocks.request).toHaveBeenCalledWith(
      '/tasks?page=1&page_size=12&sort_by=updated_at&sort_order=desc',
    );
  });

  it('distinguishes the first-use empty state', async () => {
    authMocks.request.mockResolvedValue(taskList());

    renderDashboard();

    expect(await screen.findByRole('heading', { name: 'No tasks yet' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Create first task' })).toBeInTheDocument();
  });

  it('debounces and trims task searches before requesting results', async () => {
    const user = userEvent.setup();
    authMocks.request.mockResolvedValue(taskList());
    renderDashboard();
    await screen.findByRole('heading', { name: 'No tasks yet' });

    await user.type(screen.getByRole('searchbox', { name: 'Search tasks' }), '  roadmap  ');

    await waitFor(() =>
      expect(
        authMocks.request.mock.calls.some(([path]) => {
          const [pathname, query = ''] = path.split('?');
          const parameters = new URLSearchParams(query);
          return (
            pathname === '/tasks' &&
            parameters.get('page') === '1' &&
            parameters.get('search') === 'roadmap'
          );
        }),
      ).toBe(true),
    );
  });

  it('passes a selected tag into the list query and clears it with the filters', async () => {
    const user = userEvent.setup();
    authMocks.request.mockImplementation(async (path) => {
      if (path === '/tags') {
        return {
          items: [
            {
              color: '#dc2626',
              created_at: '2026-11-19T08:00:00Z',
              id: 'tag-urgent',
              name: 'Urgent',
              owner_id: 'user-1',
              updated_at: '2026-11-19T08:00:00Z',
            },
          ],
        };
      }
      if (path.startsWith('/tasks?')) {
        return taskList([task()]);
      }
      throw new Error(`Unexpected request: ${path}`);
    });

    renderDashboard();
    await screen.findByRole('heading', { name: 'Ship dashboard' });

    await user.selectOptions(screen.getByRole('combobox', { name: 'Tag' }), 'tag-urgent');

    await waitFor(() =>
      expect(
        authMocks.request.mock.calls.some(([path]) => {
          const [pathname, query = ''] = path.split('?');
          return pathname === '/tasks' && new URLSearchParams(query).get('tag_id') === 'tag-urgent';
        }),
      ).toBe(true),
    );

    expect((screen.getByRole('combobox', { name: 'Tag' }) as HTMLSelectElement).value).toBe(
      'tag-urgent',
    );

    await user.click(screen.getByRole('button', { name: 'Clear filters' }));

    await waitFor(() => {
      const [, query = ''] = authMocks.request.mock.calls
        .map(([path]) => path)
        .filter((path) => path.startsWith('/tasks?'))
        .pop()
        ?.split('?') ?? [''];
      expect(new URLSearchParams(query).get('tag_id')).toBeNull();
    });
    expect((screen.getByRole('combobox', { name: 'Tag' }) as HTMLSelectElement).value).toBe('');
  });

  it('creates a normalized task and refreshes the current list', async () => {
    const user = userEvent.setup();
    const created = task({
      description: null,
      etag: '"task-1-v1"',
      priority: 'medium',
      title: 'Prepare release notes',
    });
    let createdTask = false;
    authMocks.request.mockImplementation(async (path, init) => {
      if (path === '/tasks' && init?.method === 'POST') {
        createdTask = true;
        return created;
      }
      if (path.startsWith('/tasks?')) {
        return taskList(createdTask ? [created] : []);
      }
      throw new Error(`Unexpected request: ${init?.method ?? 'GET'} ${path}`);
    });

    renderDashboard();
    await screen.findByRole('heading', { name: 'No tasks yet' });
    await user.click(screen.getByRole('button', { name: 'New task' }));
    await user.type(screen.getByLabelText('Title'), '  Prepare release notes  ');
    await user.click(screen.getByRole('button', { name: 'Create task' }));

    await waitFor(() => expect(matchingCalls('/tasks', 'POST')).toHaveLength(1));
    const [, init] = matchingCalls('/tasks', 'POST')[0] ?? [];
    expect(JSON.parse(String(init?.body))).toEqual({
      description: null,
      due_at: null,
      priority: 'medium',
      recurrence: 'none',
      status: 'todo',
      title: 'Prepare release notes',
    });
    expect(
      await screen.findByRole('heading', { name: 'Prepare release notes' }),
    ).toBeInTheDocument();
  });

  it('uses the exact returned ETags for completion and deletion', async () => {
    const user = userEvent.setup();
    let currentTask: ReturnType<typeof task> | null = task();
    authMocks.request.mockImplementation(async (path, init) => {
      if (path.startsWith('/tasks?')) {
        return taskList(currentTask ? [currentTask] : []);
      }
      if (path === '/tasks/task-1' && init?.method === 'PATCH') {
        currentTask = task({ etag: '"task-1-v2"', status: 'done', version: 2 });
        return { ...currentTask, next_task_id: null };
      }
      if (path === '/tasks/task-1' && init?.method === 'DELETE') {
        currentTask = task({
          deleted_at: '2026-11-18T11:00:00Z',
          etag: '"task-1-v3"',
          version: 3,
        });
        return currentTask;
      }
      throw new Error(`Unexpected request: ${init?.method ?? 'GET'} ${path}`);
    });

    renderDashboard();
    await screen.findByRole('heading', { name: 'Ship dashboard' });
    await user.click(screen.getByRole('button', { name: 'Mark Ship dashboard complete' }));

    await waitFor(() => expect(matchingCalls('/tasks/task-1', 'PATCH')).toHaveLength(1));
    const [, patchInit] = matchingCalls('/tasks/task-1', 'PATCH')[0] ?? [];
    expect(patchInit?.headers).toEqual({ 'If-Match': '"task-1-v1"' });
    expect(JSON.parse(String(patchInit?.body))).toEqual({ status: 'done' });

    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: 'Mark Ship dashboard not complete' }),
      ).toBeInTheDocument(),
    );
    await user.click(screen.getByRole('button', { name: 'Delete Ship dashboard' }));
    await user.click(screen.getByRole('button', { name: 'Delete task' }));

    await waitFor(() => expect(matchingCalls('/tasks/task-1', 'DELETE')).toHaveLength(1));
    const [, deleteInit] = matchingCalls('/tasks/task-1', 'DELETE')[0] ?? [];
    expect(deleteInit?.headers).toEqual({ 'If-Match': '"task-1-v2"' });
    await user.click(screen.getByRole('button', { name: 'Dismiss' }));
  });

  it('deletes, offers an undo, and restores with the deleted ETag', async () => {
    const user = userEvent.setup();
    const deleted = task({
      deleted_at: '2026-11-18T11:00:00Z',
      etag: '"task-1-v2"',
      version: 2,
    });
    const restored = task({ etag: '"task-1-v3"', version: 3 });
    let deletedYet = false;
    let restoredYet = false;
    authMocks.request.mockImplementation(async (path, init) => {
      if (path.startsWith('/tasks?')) {
        if (restoredYet) {
          return taskList([restored]);
        }
        return taskList(deletedYet ? [] : [task()]);
      }
      if (path === '/tasks/task-1' && init?.method === 'DELETE') {
        deletedYet = true;
        return deleted;
      }
      if (path === '/tasks/task-1/restore' && init?.method === 'POST') {
        restoredYet = true;
        return restored;
      }
      throw new Error(`Unexpected request: ${init?.method ?? 'GET'} ${path}`);
    });

    renderDashboard();
    await screen.findByRole('heading', { name: 'Ship dashboard' });
    await user.click(screen.getByRole('button', { name: 'Delete Ship dashboard' }));
    await user.click(screen.getByRole('button', { name: 'Delete task' }));

    expect(await screen.findByText(/restore it for the next 5 minutes/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Undo delete' })).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByRole('heading', { name: 'Ship dashboard' })).not.toBeInTheDocument(),
    );

    await user.click(screen.getByRole('button', { name: 'Undo delete' }));

    await waitFor(() => expect(matchingCalls('/tasks/task-1/restore', 'POST')).toHaveLength(1));
    const [, restoreInit] = matchingCalls('/tasks/task-1/restore', 'POST')[0] ?? [];
    expect(restoreInit?.headers).toEqual({ 'If-Match': '"task-1-v2"' });
    expect(await screen.findByRole('heading', { name: 'Ship dashboard' })).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Undo delete' })).not.toBeInTheDocument(),
    );
  });

  it('clears the undo banner when the restore window has expired', async () => {
    const user = userEvent.setup();
    const deleted = task({
      deleted_at: '2026-11-18T11:00:00Z',
      etag: '"task-1-v2"',
      version: 2,
    });
    let deletedYet = false;
    authMocks.request.mockImplementation(async (path, init) => {
      if (path.startsWith('/tasks?')) {
        return taskList(deletedYet ? [] : [task()]);
      }
      if (path === '/tasks/task-1' && init?.method === 'DELETE') {
        deletedYet = true;
        return deleted;
      }
      if (path === '/tasks/task-1/restore' && init?.method === 'POST') {
        throw new ApiError('This task can no longer be restored', 410);
      }
      throw new Error(`Unexpected request: ${init?.method ?? 'GET'} ${path}`);
    });

    renderDashboard();
    await screen.findByRole('heading', { name: 'Ship dashboard' });
    await user.click(screen.getByRole('button', { name: 'Delete Ship dashboard' }));
    await user.click(screen.getByRole('button', { name: 'Delete task' }));

    expect(await screen.findByText(/restore it for the next 5 minutes/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Undo delete' }));

    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Undo delete' })).not.toBeInTheDocument(),
    );
    expect(await screen.findByText(/restore window has closed/i)).toBeInTheDocument();
  });

  it('preserves an edit draft on conflict and requires an explicit retry', async () => {
    const user = userEvent.setup();
    const latest = task({
      etag: '"task-1-v2"',
      title: 'Server title',
      updated_at: '2026-11-19T10:00:00Z',
      version: 2,
    });
    let patchCount = 0;
    authMocks.request.mockImplementation(async (path, init) => {
      if (path.startsWith('/tasks?')) {
        return taskList([task()]);
      }
      if (path === '/tasks/task-1' && init?.method === 'PATCH') {
        patchCount += 1;
        if (patchCount === 1) {
          throw new ApiError('Task changed', 412);
        }
        return {
          ...task({ etag: '"task-1-v3"', title: 'My preserved draft', version: 3 }),
          next_task_id: null,
        };
      }
      if (path === '/tasks/task-1' && init?.method === undefined) {
        return latest;
      }
      throw new Error(`Unexpected request: ${init?.method ?? 'GET'} ${path}`);
    });

    renderDashboard();
    await screen.findByRole('heading', { name: 'Ship dashboard' });
    await user.click(screen.getByRole('button', { name: 'Edit Ship dashboard' }));
    const title = screen.getByLabelText('Title');
    await user.clear(title);
    await user.type(title, 'My preserved draft');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(await screen.findByText('This task changed somewhere else.')).toBeInTheDocument();
    expect(screen.getByLabelText('Title')).toHaveValue('My preserved draft');
    expect(matchingCalls('/tasks/task-1', 'PATCH')).toHaveLength(1);

    await user.click(screen.getByRole('button', { name: 'Apply my changes' }));
    await waitFor(() => expect(matchingCalls('/tasks/task-1', 'PATCH')).toHaveLength(2));
    const [, retryInit] = matchingCalls('/tasks/task-1', 'PATCH')[1] ?? [];
    expect(retryInit?.headers).toEqual({ 'If-Match': '"task-1-v2"' });
    expect(JSON.parse(String(retryInit?.body))).toEqual({ title: 'My preserved draft' });
  });

  it('switches to the board view, fetches up to 100 tasks, and keeps the list untouched', async () => {
    const user = userEvent.setup();
    authMocks.request.mockResolvedValue(taskList([task()]));

    renderDashboard();
    await screen.findByRole('heading', { name: 'Ship dashboard' });

    await user.click(screen.getByRole('button', { name: 'Board' }));

    expect(await screen.findByRole('region', { name: 'To do column' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'In progress column' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Done column' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Refresh tasks' })).toBeInTheDocument();

    await waitFor(() =>
      expect(
        authMocks.request.mock.calls.some(([path]) => {
          const [pathname, query = ''] = path.split('?');
          const parameters = new URLSearchParams(query);
          return pathname === '/tasks' && parameters.get('page_size') === '100';
        }),
      ).toBe(true),
    );

    await user.click(screen.getByRole('button', { name: 'List' }));
    await waitFor(() =>
      expect(
        authMocks.request.mock.calls.some(([path]) => {
          const [pathname, query = ''] = path.split('?');
          const parameters = new URLSearchParams(query);
          return pathname === '/tasks' && parameters.get('page_size') === '12';
        }),
      ).toBe(true),
    );
    expect(await screen.findByRole('heading', { name: 'Ship dashboard' })).toBeInTheDocument();
  });

  it('announces the rescheduled due date when a recurring task is completed', async () => {
    const user = userEvent.setup();
    const regeneratedDueAt = '2027-03-31T17:00:00Z';
    let currentTask: ReturnType<typeof task> | null = task({ recurrence: 'weekly' });
    authMocks.request.mockImplementation(async (path, init) => {
      if (path.startsWith('/tasks?')) {
        return taskList(currentTask ? [currentTask] : []);
      }
      if (path === '/tasks/task-1' && init?.method === 'PATCH') {
        currentTask = task({ etag: '"task-1-v2"', status: 'done', version: 2 });
        return { ...currentTask, next_task_id: 'task-2' };
      }
      if (path === '/tasks/task-2') {
        return task({ due_at: regeneratedDueAt, etag: '"task-2-v1"', id: 'task-2' });
      }
      throw new Error(`Unexpected request: ${init?.method ?? 'GET'} ${path}`);
    });

    renderDashboard();
    await screen.findByRole('heading', { name: 'Ship dashboard' });
    await user.click(screen.getByRole('button', { name: 'Mark Ship dashboard complete' }));

    const expectedDate = new Intl.DateTimeFormat(undefined, {
      day: 'numeric',
      month: 'short',
    }).format(new Date(regeneratedDueAt));
    expect(
      await screen.findByText(`Ship dashboard rescheduled to ${expectedDate}.`),
    ).toBeInTheDocument();
    expect(authMocks.request).toHaveBeenCalledWith('/tasks/task-2');
  });
});
