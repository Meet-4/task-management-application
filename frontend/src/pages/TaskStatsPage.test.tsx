import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../api/http';
import { TaskStatsPage } from './TaskStatsPage';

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

const statsPayload = (overrides: Record<string, unknown> = {}) => ({
  completion_rate_30d: 66.7,
  current_streak: 3,
  activity_7d: [
    { completed: 0, day: '2026-11-18' },
    { completed: 2, day: '2026-11-19' },
    { completed: 0, day: '2026-11-20' },
    { completed: 4, day: '2026-11-21' },
    { completed: 1, day: '2026-11-22' },
    { completed: 0, day: '2026-11-23' },
    { completed: 3, day: '2026-11-24' },
  ],
  overdue_count: 2,
  open_by_priority: { high: 2, low: 5, medium: 1 },
  ...overrides,
});

function renderStatsPage() {
  return render(
    <MemoryRouter>
      <TaskStatsPage />
    </MemoryRouter>,
  );
}

describe('TaskStatsPage', () => {
  beforeEach(() => {
    authMocks.request.mockReset();
  });

  it('renders the fetched statistics with cards, chart, and breakdown', async () => {
    authMocks.request.mockResolvedValueOnce(statsPayload());

    renderStatsPage();

    expect(await screen.findByRole('heading', { level: 1, name: 'Statistics' }));
    expect(authMocks.request).toHaveBeenCalledWith('/tasks/stats');
    expect(screen.getByText('67%')).toBeInTheDocument();
    expect(screen.getByText('3 days')).toBeInTheDocument();
    expect(screen.getByText('2 tasks')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /completions per day/i })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Open by priority' })).toBeInTheDocument();
    expect(screen.getByText('High')).toBeInTheDocument();
    expect(screen.getByText('5')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Back to tasks' })).toHaveAttribute('href', '/app');
  });

  it('renders seven labelled activity bars with their counts', async () => {
    authMocks.request.mockResolvedValueOnce(statsPayload());

    renderStatsPage();
    const chart = await screen.findByRole('img', { name: /completions per day/i });
    const label = chart.getAttribute('aria-label') ?? '';

    expect(label).toContain('2026-11-18 0');
    expect(label).toContain('2026-11-21 4');
    expect(label).toContain('2026-11-24 3');
    expect(chart.textContent).toBe('2413');
  });

  it('shows the loading skeleton while statistics load', () => {
    authMocks.request.mockReturnValue(new Promise(() => undefined));

    renderStatsPage();

    expect(screen.getByRole('status', { name: 'Loading statistics' })).toBeInTheDocument();
    expect(screen.getByText('Loading your statistics…')).toBeInTheDocument();
  });

  it('offers retry when statistics cannot be loaded', async () => {
    const user = userEvent.setup();
    authMocks.request
      .mockRejectedValueOnce(new ApiError('Stats unavailable', 500))
      .mockResolvedValueOnce(statsPayload());

    renderStatsPage();

    expect(await screen.findByRole('heading', { name: 'Statistics could not be loaded' }));
    expect(screen.getByText('Stats unavailable')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await screen.findByText('67%')).toBeInTheDocument();
    expect(authMocks.request).toHaveBeenCalledTimes(2);
  });

  it('renders the empty state when every measure is zero', async () => {
    authMocks.request.mockResolvedValueOnce(
      statsPayload({
        completion_rate_30d: 0.0,
        current_streak: 0,
        overdue_count: 0,
        activity_7d: Array.from({ length: 7 }, (_, index) => ({
          completed: 0,
          day: `2026-11-1${index}`,
        })),
        open_by_priority: { high: 0, low: 0, medium: 0 },
      }),
    );

    renderStatsPage();

    expect(await screen.findByRole('heading', { name: 'No statistics yet' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Go to your tasks' })).toHaveAttribute('href', '/app');
    expect(screen.queryByText('0%')).not.toBeInTheDocument();
  });
});
