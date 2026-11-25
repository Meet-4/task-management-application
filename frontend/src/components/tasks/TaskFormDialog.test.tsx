import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { Task } from '../../api/tasks';
import { taskToDraft } from '../../tasks/taskUtils';
import { TaskFormDialog, type TaskSaveOutcome } from './TaskFormDialog';

const task = (overrides: Partial<Task> = {}): Task => ({
  createdAt: '2026-11-18T09:00:00Z',
  deletedAt: null,
  description: 'Check the irrigation lines',
  dueAt: '2027-03-24T17:00:00Z',
  assigneeEmail: null,
  assigneeId: null,
  etag: '"task-1-v1"',
  id: 'task-1',
  ownerId: 'user-1',
  priority: 'high',
  recurrence: 'none',
  remindMe: false,
  status: 'todo',
  title: 'Water the plants',
  updatedAt: '2026-11-18T10:00:00Z',
  version: 1,
  ...overrides,
});

describe('TaskFormDialog recurrence select', () => {
  let onSave: ReturnType<typeof vi.fn<(input: object, etag?: string) => Promise<TaskSaveOutcome>>>;

  beforeEach(() => {
    onSave = vi.fn<(input: object, etag?: string) => Promise<TaskSaveOutcome>>();
    onSave.mockResolvedValue({ kind: 'saved', task: task() } as TaskSaveOutcome);
  });

  function renderDialog(editTask?: Task | null) {
    return render(
      <MemoryRouter>
        <TaskFormDialog
          onClose={() => undefined}
          onSave={(input, etag) => onSave(input, etag)}
          task={editTask ?? null}
        />
      </MemoryRouter>,
    );
  }

  it('defaults to no recurrence when creating a task', () => {
    renderDialog();

    expect(screen.getByLabelText('Recurrence')).toHaveValue('none');
    expect(
      screen.getByRole('combobox', { name: 'Recurrence' }).querySelectorAll('option'),
    ).toHaveLength(4);
  });

  it('sends the selected recurrence when creating a task', async () => {
    const user = userEvent.setup();
    renderDialog();

    await user.type(screen.getByLabelText('Title'), 'Weekly report');
    await user.selectOptions(screen.getByLabelText('Recurrence'), 'weekly');
    await user.click(screen.getByRole('button', { name: 'Create task' }));

    expect(onSave).toHaveBeenCalledTimes(1);
    const [input] = onSave.mock.calls[0] ?? [];
    expect(input).toMatchObject({ recurrence: 'weekly', title: 'Weekly report' });
  });

  it('edits an existing recurrence and sends only the change', async () => {
    const user = userEvent.setup();
    const existing = task({ recurrence: 'weekly' });
    renderDialog(existing);

    expect(screen.getByLabelText('Recurrence')).toHaveValue('weekly');
    await user.selectOptions(screen.getByLabelText('Recurrence'), 'monthly');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(onSave).toHaveBeenCalledWith({ recurrence: 'monthly' }, '"task-1-v1"');
  });

  it('keeps the draft cadence when nothing else changes', () => {
    renderDialog(task({ recurrence: 'daily' }));

    expect(taskToDraft(task({ recurrence: 'daily' })).recurrence).toBe('daily');
    expect(screen.getByLabelText('Recurrence')).toHaveValue('daily');
  });
});

describe('TaskFormDialog assignee email', () => {
  let onSave: ReturnType<typeof vi.fn<(input: object, etag?: string) => Promise<TaskSaveOutcome>>>;

  beforeEach(() => {
    onSave = vi.fn<(input: object, etag?: string) => Promise<TaskSaveOutcome>>();
    onSave.mockResolvedValue({ kind: 'saved', task: task() } as TaskSaveOutcome);
  });

  function renderDialog(editTask?: Task | null) {
    return render(
      <MemoryRouter>
        <TaskFormDialog
          onClose={() => undefined}
          onSave={(input, etag) => onSave(input, etag)}
          task={editTask ?? null}
        />
      </MemoryRouter>,
    );
  }

  it('starts empty for a new task', () => {
    renderDialog();
    expect(screen.getByLabelText(/Share with/)).toHaveValue('');
  });

  it('shows the current assignee email when editing', () => {
    renderDialog(task({ assigneeEmail: 'mate@example.io' }));
    expect(screen.getByLabelText(/Share with/)).toHaveValue('mate@example.io');
  });

  it('rejects a malformed email before saving', async () => {
    const user = userEvent.setup();
    renderDialog();

    await user.type(screen.getByLabelText('Title'), 'Review the deck');
    // "a@b" passes the browser's email-input validation but not our stricter rule.
    await user.type(screen.getByLabelText(/Share with/), 'a@b');
    await user.click(screen.getByRole('button', { name: 'Create task' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/valid email address/i);
    expect(onSave).not.toHaveBeenCalled();
  });

  it('sends the trimmed assignee email when creating a task', async () => {
    const user = userEvent.setup();
    renderDialog();

    await user.type(screen.getByLabelText('Title'), 'Review the deck');
    await user.type(screen.getByLabelText(/Share with/), '  mate@example.io  ');
    await user.click(screen.getByRole('button', { name: 'Create task' }));

    expect(onSave).toHaveBeenCalledWith(
      expect.objectContaining({ assigneeEmail: 'mate@example.io' }),
      undefined,
    );
  });

  it('sends an empty assignee email when the owner clears the assignment', async () => {
    const user = userEvent.setup();
    renderDialog(task({ assigneeEmail: 'mate@example.io' }));

    await user.clear(screen.getByLabelText(/Share with/));
    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(onSave).toHaveBeenCalledWith({ assigneeEmail: '' }, '"task-1-v1"');
  });
});
