import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { localDayKey } from '../tasks/calendarUtils';
import { TaskCalendarPage } from './TaskCalendarPage';

const authMocks = vi.hoisted(() => ({
  request: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>(),
}));

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => ({
    request: authMocks.request,
    user: {
      displayName: 'Test User',
      email: 'test@example.com',
      id: 'user-1',
    },
  }),
}));

const NOW = new Date('2026-11-08T12:00:00');

const wireTask = (overrides: Record<string, unknown> = {}) => ({
  assignee_email: null,
  assignee_id: null,
  created_at: '2026-11-01T09:00:00Z',
  deleted_at: null,
  description: null,
  due_at: '2026-11-08T12:00:00Z',
  etag: '"task-1-v1"',
  id: 'task-1',
  owner_id: 'user-1',
  priority: 'high',
  remind_me: false,
  recurrence: 'none',
  status: 'todo',
  title: 'Ship the calendar',
  updated_at: '2026-11-02T10:00:00Z',
  version: 1,
  ...overrides,
});

const taskList = (items: unknown[]) => ({
  items,
  page: 1,
  page_size: 100,
  pages: items.length > 0 ? 1 : 0,
  total: items.length,
});

const dayLabel = (isoDay: string): string =>
  new Intl.DateTimeFormat(undefined, {
    day: 'numeric',
    month: 'long',
    timeZone: 'UTC',
  }).format(new Date(`${isoDay}T00:00:00Z`));

function renderCalendar() {
  return render(
    <MemoryRouter>
      <TaskCalendarPage />
    </MemoryRouter>,
  );
}

function queryParameters(path: string): URLSearchParams {
  const query = path.split('?')[1] ?? '';
  return new URLSearchParams(query);
}

function tasksFor(path: string): unknown[] {
  const parameters = queryParameters(path);
  const dueFrom = new Date(parameters.get('due_from') ?? '');
  const dueTo = new Date(parameters.get('due_to') ?? '');
  const all: Array<[string, Record<string, unknown>]> = [
    ['2026-11-08T12:00:00Z', { id: 'task-1', title: 'Ship the calendar' }],
    ['2026-11-24T12:00:00Z', { id: 'task-2', title: 'Write the newsletter' }],
    ['2026-10-31T12:00:00Z', { id: 'task-3', title: 'Audit the backlog' }],
    ['2026-12-05T12:00:00Z', { id: 'task-4', title: 'Plan the offsite' }],
  ];
  return all
    .filter(([due]) => {
      const time = new Date(due).getTime();
      return time >= dueFrom.getTime() && time <= dueTo.getTime();
    })
    .map(([due, overrides]) => wireTask({ ...overrides, due_at: due }));
}

describe('TaskCalendarPage', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(NOW);
    authMocks.request.mockReset();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('fetches the month window with page size 100 and renders due tasks', async () => {
    authMocks.request.mockImplementation(async (path: string) => {
      if (typeof path === 'string' && path.startsWith('/tasks')) {
        return taskList(tasksFor(path));
      }
      throw new Error(`unexpected request: ${path}`);
    });

    renderCalendar();

    expect(await screen.findByRole('heading', { name: 'November 2026' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Calendar' })).toBeInTheDocument();
    expect(screen.getByText('2 tasks are due in November 2026.')).toBeInTheDocument();

    const novemberCall = authMocks.request.mock.calls.find(
      ([path]) => typeof path === 'string' && path.startsWith('/tasks'),
    );
    const parameters = queryParameters(String(novemberCall?.[0]));
    expect(parameters.get('page_size')).toBe('100');
    expect(parameters.get('sort_by')).toBe('due_at');
    expect(parameters.get('sort_order')).toBe('asc');
    const from = new Date(parameters.get('due_from') ?? '');
    const to = new Date(parameters.get('due_to') ?? '');
    expect([from.getFullYear(), from.getMonth(), from.getDate()]).toEqual([2026, 10, 1]);
    expect(from.getHours()).toBe(0);
    expect([to.getFullYear(), to.getMonth(), to.getDate()]).toEqual([2026, 10, 30]);
    expect(to.getHours()).toBe(23);
    expect(to.getMinutes()).toBe(59);

    expect(screen.getByText('Ship the calendar')).toBeInTheDocument();
    expect(screen.getByText('Write the newsletter')).toBeInTheDocument();
    expect(screen.queryByText('Audit the backlog')).not.toBeInTheDocument();
    expect(screen.queryByText('Plan the offsite')).not.toBeInTheDocument();
  });

  it('marks overdue tasks with the overdue style inside their due cell', async () => {
    const overdue = wireTask({
      due_at: '2026-11-03T12:00:00Z',
      id: 'task-overdue',
      status: 'todo',
      title: 'Audit the backlog',
    });
    authMocks.request.mockResolvedValue(taskList([overdue]));

    renderCalendar();
    expect(await screen.findByText('Audit the backlog')).toBeInTheDocument();

    const chip = screen.getByText('Audit the backlog').parentElement;
    expect(chip?.className).toContain('bg-rose-50');
    expect(chip?.className).toContain('text-rose-700');
  });

  it('highlights today', async () => {
    authMocks.request.mockResolvedValue(taskList([]));

    renderCalendar();
    await screen.findByRole('heading', { name: 'November 2026' });

    const todayCell = screen
      .getAllByRole('button')
      .find((button) => button.getAttribute('aria-label') === dayLabel('2026-11-08'));
    expect(todayCell).toBeDefined();
    expect(todayCell?.className).toContain('ring-2');
  });

  it('navigates between months and refetches their bounds', async () => {
    const user = userEvent.setup();
    authMocks.request.mockImplementation(async (path: string) => {
      if (typeof path === 'string' && path.startsWith('/tasks')) {
        return taskList(tasksFor(path));
      }
      throw new Error(`unexpected request: ${path}`);
    });

    renderCalendar();
    await screen.findByRole('heading', { name: 'November 2026' });

    await user.click(screen.getByRole('button', { name: 'Previous month' }));
    expect(await screen.findByRole('heading', { name: 'October 2026' })).toBeInTheDocument();

    const octoberCall =
      authMocks.request.mock.calls
        .map(([path]) => String(path))
        .filter((path) => path.startsWith('/tasks'))
        .pop() ?? '';
    const octoberParameters = queryParameters(octoberCall);
    const octoberFrom = new Date(octoberParameters.get('due_from') ?? '');
    const octoberTo = new Date(octoberParameters.get('due_to') ?? '');
    expect([octoberFrom.getFullYear(), octoberFrom.getMonth(), octoberFrom.getDate()]).toEqual([
      2026, 9, 1,
    ]);
    expect([octoberTo.getFullYear(), octoberTo.getMonth(), octoberTo.getDate()]).toEqual([
      2026, 9, 31,
    ]);
    expect(screen.getByText('Audit the backlog')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Next month' }));
    expect(await screen.findByRole('heading', { name: 'November 2026' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Next month' }));
    expect(await screen.findByRole('heading', { name: 'December 2026' })).toBeInTheDocument();
    expect(screen.getByText('Plan the offsite')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Today' }));
    expect(await screen.findByRole('heading', { name: 'November 2026' })).toBeInTheDocument();
  });

  it('opens a day dialog with completion toggle and edit click-through', async () => {
    const user = userEvent.setup();
    authMocks.request.mockImplementation(async (path: string) => {
      if (typeof path === 'string' && path.startsWith('/tasks')) {
        return taskList([wireTask({ id: 'task-1', due_at: '2026-11-08T12:00:00Z' })]);
      }
      throw new Error(`unexpected request: ${path}`);
    });

    renderCalendar();
    await screen.findByText('Ship the calendar');

    const dayKey = localDayKey('2026-11-08T12:00:00Z') ?? '2026-11-08';
    const expectedLabel = `${dayLabel(dayKey)}, 1 tasks`;
    const cell = await screen.findByRole('button', { name: expectedLabel });
    await user.click(cell);

    const dayDialog = await screen.findByRole('dialog');
    expect(within(dayDialog).getByText('Ship the calendar')).toBeInTheDocument();

    await user.click(
      within(dayDialog).getByRole('button', { name: 'Mark Ship the calendar complete' }),
    );

    await waitFor(() => {
      const toggle = authMocks.request.mock.calls.find(
        ([path, init]) =>
          typeof path === 'string' && path.startsWith('/tasks/task-1') && init?.method === 'PATCH',
      );
      expect(toggle).toBeDefined();
      expect(JSON.parse(String(toggle?.[1]?.body))).toEqual({ status: 'done' });
      expect(toggle?.[1]?.headers).toEqual({ 'If-Match': '"task-1-v1"' });
    });
  });

  it('opens the edit dialog from the day dialog', async () => {
    const user = userEvent.setup();
    authMocks.request.mockImplementation(async (path: string) => {
      if (typeof path === 'string' && path.startsWith('/tasks')) {
        return taskList([wireTask()]);
      }
      throw new Error(`unexpected request: ${path}`);
    });

    renderCalendar();
    await screen.findByText('Ship the calendar');

    const dayKey = localDayKey('2026-11-08T12:00:00Z') ?? '2026-11-08';
    await user.click(screen.getByRole('button', { name: `${dayLabel(dayKey)}, 1 tasks` }));

    const dayDialog = await screen.findByRole('dialog');
    await user.click(within(dayDialog).getByRole('button', { name: 'Edit Ship the calendar' }));

    expect(await screen.findByRole('heading', { name: 'Edit task' })).toBeInTheDocument();
  });

  it('shows the empty state for a month without due tasks', async () => {
    authMocks.request.mockResolvedValue(taskList([]));

    renderCalendar();
    expect(
      await screen.findByRole('heading', { name: 'Nothing due in November 2026' }),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Go to your tasks' })).toHaveAttribute('href', '/app');
  });

  it('renders the loading skeleton before results arrive and shows load errors', async () => {
    let releaseTasks: (() => void) | undefined;
    authMocks.request.mockImplementation(
      (path: string) =>
        new Promise((resolve, reject) => {
          if (typeof path === 'string' && path.startsWith('/tasks')) {
            releaseTasks = () => resolve(taskList([]));
          } else {
            reject(new Error(`unexpected request: ${path}`));
          }
        }),
    );

    renderCalendar();
    expect(screen.getByRole('status')).toBeInTheDocument();

    releaseTasks?.();
    expect(
      await screen.findByRole('heading', { name: 'Nothing due in November 2026' }),
    ).toBeInTheDocument();
  });

  it('shows an error state with retry when the month cannot load', async () => {
    authMocks.request.mockRejectedValue(new Error('network down'));

    renderCalendar();
    expect(
      await screen.findByRole('heading', { name: 'Calendar could not be loaded' }),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it('links back to the dashboard', async () => {
    authMocks.request.mockResolvedValue(taskList([]));

    renderCalendar();
    expect(await screen.findByRole('link', { name: 'Back to tasks' })).toHaveAttribute(
      'href',
      '/app',
    );
  });
});
