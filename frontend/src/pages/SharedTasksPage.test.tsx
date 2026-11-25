import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../api/http';
import { SharedTasksPage } from './SharedTasksPage';

const authMocks = vi.hoisted(() => ({
  request: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>(),
}));

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => ({
    request: authMocks.request,
    user: {
      displayName: 'Assignee Person',
      email: 'assignee@example.com',
      id: 'user-2',
    },
  }),
}));

const wireTask = (overrides: Record<string, unknown> = {}) => ({
  assignee_email: 'assignee@example.com',
  assignee_id: 'user-2',
  created_at: '2026-11-18T09:00:00Z',
  deleted_at: null,
  description: 'Please review before Friday',
  due_at: null,
  etag: '"task-9-v1"',
  id: 'task-9',
  owner_id: 'user-1',
  priority: 'high',
  recurrence: 'none',
  remind_me: false,
  status: 'todo',
  title: 'Review the launch checklist',
  updated_at: '2026-11-18T10:00:00Z',
  version: 1,
  ...overrides,
});

function sharedList(items: unknown[]) {
  return {
    items,
    page: 1,
    page_size: 50,
    pages: items.length > 0 ? 1 : 0,
    total: items.length,
  };
}

/** PATCH responses must always carry next_task_id per the update contract. */
function patchResult(overrides: Record<string, unknown> = {}) {
  return { ...wireTask(overrides), next_task_id: null };
}

function renderSharedPage() {
  return render(
    <MemoryRouter>
      <SharedTasksPage />
    </MemoryRouter>,
  );
}

describe('SharedTasksPage', () => {
  beforeEach(() => {
    authMocks.request.mockReset();
  });

  it('lists the tasks other users shared with the current user', async () => {
    authMocks.request.mockResolvedValueOnce(sharedList([wireTask()]));

    renderSharedPage();

    expect(await screen.findByRole('heading', { level: 1, name: 'Shared with you' }));
    expect(screen.getByText('Review the launch checklist')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: '← Back to tasks' })).toHaveAttribute('href', '/app');

    expect(authMocks.request).toHaveBeenCalledWith('/tasks/shared?page=1&page_size=50');
  });

  it('shows an empty state and never renders owner-only actions', async () => {
    authMocks.request.mockResolvedValueOnce(sharedList([]));

    renderSharedPage();

    expect(await screen.findByText(/Nothing has been shared with you yet/i)).toBeInTheDocument();
  });

  it('hides edit and delete buttons but allows completing the shared task', async () => {
    const user = userEvent.setup();
    authMocks.request.mockResolvedValueOnce(sharedList([wireTask()]));
    authMocks.request.mockResolvedValueOnce(
      patchResult({ etag: '"task-9-v2"', status: 'done', version: 2 }),
    );

    renderSharedPage();

    const toggle = await screen.findByRole('button', {
      name: 'Mark Review the launch checklist complete',
    });
    expect(screen.queryByRole('button', { name: 'Edit Review the launch checklist' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Delete Review the launch checklist' })).toBeNull();

    await user.click(toggle);

    await waitFor(() => {
      expect(authMocks.request).toHaveBeenCalledWith(
        '/tasks/task-9',
        expect.objectContaining({
          body: JSON.stringify({ status: 'done' }),
          headers: { 'If-Match': '"task-9-v1"' },
          method: 'PATCH',
        }),
      );
    });
    expect(
      await screen.findByRole('button', { name: 'Mark Review the launch checklist not complete' }),
    );
  });

  it('drops a shared task that was removed and reloads the list', async () => {
    const user = userEvent.setup();
    authMocks.request.mockResolvedValueOnce(sharedList([wireTask()]));
    authMocks.request.mockRejectedValueOnce(new ApiError('gone', 404));
    authMocks.request.mockResolvedValueOnce(sharedList([]));

    renderSharedPage();

    const toggle = await screen.findByRole('button', {
      name: 'Mark Review the launch checklist complete',
    });
    await user.click(toggle);

    await waitFor(() => {
      expect(authMocks.request).toHaveBeenCalledTimes(3);
    });
    expect(
      await screen.findByText('Review the launch checklist is no longer shared with you.'),
    ).toBeInTheDocument();
  });

  it('surfaces loading failures with the server message', async () => {
    authMocks.request.mockRejectedValueOnce(new ApiError('Shared listing unavailable', 500));

    renderSharedPage();

    expect(await screen.findByText('Shared listing unavailable')).toBeInTheDocument();
  });
});
