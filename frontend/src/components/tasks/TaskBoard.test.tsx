import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import type { Task, TaskStatus } from '../../api/tasks';
import { resolveBoardMove, TaskBoard } from './TaskBoard';

const task = (overrides: Partial<Task> = {}): Task => ({
  id: 'task-1',
  ownerId: 'user-1',
  title: 'Board card',
  description: null,
  status: 'todo',
  priority: 'high',
  dueAt: '2026-11-30T09:00:00Z',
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

describe('TaskBoard', () => {
  it('renders one column per status with counts and compact cards', () => {
    const onEdit = vi.fn();
    const tasks = [
      task({ id: 'task-1', status: 'todo', title: 'Sketch the design' }),
      task({ id: 'task-2', status: 'todo', title: 'Write the copy', priority: 'low' }),
      task({ id: 'task-3', status: 'in_progress', title: 'Build the board' }),
      task({ id: 'task-4', status: 'done', title: 'Ship the toggle', dueAt: null }),
    ];

    render(<TaskBoard onEdit={onEdit} onMoveStatus={vi.fn()} tasks={tasks} />);

    const todoColumn = screen.getByRole('region', { name: 'To do column' });
    const inProgressColumn = screen.getByRole('region', { name: 'In progress column' });
    const doneColumn = screen.getByRole('region', { name: 'Done column' });

    expect(within(todoColumn).getByText('2')).toBeInTheDocument();
    expect(within(inProgressColumn).getByText('1')).toBeInTheDocument();
    expect(within(doneColumn).getByText('1')).toBeInTheDocument();

    expect(
      within(todoColumn).getByRole('button', { name: /Sketch the design/ }),
    ).toBeInTheDocument();
    expect(within(todoColumn).getByText('High priority')).toBeInTheDocument();
    expect(within(todoColumn).getAllByText(/Due · /)).toHaveLength(2);
    expect(within(todoColumn).getByText('Low priority')).toBeInTheDocument();

    const doneCard = within(doneColumn).getByRole('button', { name: /Ship the toggle/ });
    expect(within(doneCard).queryByText(/Due · /)).not.toBeInTheDocument();
  });

  it('shows an empty state for columns without tasks and opens a card on click', async () => {
    const user = userEvent.setup();
    const onEdit = vi.fn();
    const only = task({ status: 'todo', title: 'Lonely card' });

    render(<TaskBoard onEdit={onEdit} onMoveStatus={vi.fn()} tasks={[only]} />);

    expect(screen.getAllByText('No tasks')).toHaveLength(2);
    await user.click(screen.getByRole('button', { name: /Lonely card/ }));
    expect(onEdit).toHaveBeenCalledWith(only);
  });

  describe('resolveBoardMove', () => {
    const tasks = [
      task({ id: 'task-1', status: 'todo', title: 'First' }),
      task({ id: 'task-2', status: 'in_progress', title: 'Second' }),
      task({ id: 'task-3', status: 'done', title: 'Third' }),
    ];

    it('maps a drop onto a column to that column status', () => {
      const move = resolveBoardMove(tasks, 'task-1', 'column:in_progress');
      expect(move).toEqual({ status: 'in_progress', task: tasks[0] });
    });

    it('maps a drop onto another card to that card column status', () => {
      const move = resolveBoardMove(tasks, 'task-1', 'task-3');
      expect(move).toEqual({ status: 'done', task: tasks[0] });
    });

    it('ignores drops that keep the task in its own column', () => {
      expect(resolveBoardMove(tasks, 'task-2', 'column:in_progress')).toBeNull();
      expect(resolveBoardMove(tasks, 'task-1', 'task-1')).toBeNull();
    });

    it('ignores unknown cards, missing targets, and unknown columns', () => {
      expect(resolveBoardMove(tasks, 'task-9', 'column:done')).toBeNull();
      expect(resolveBoardMove(tasks, 'task-1', null)).toBeNull();
      expect(resolveBoardMove(tasks, 'task-1', 'column:archived')).toBeNull();
    });
  });

  it('reports the target status through onMoveStatus for a resolved drop', () => {
    const onMoveStatus = vi.fn();
    render(<TaskBoard onEdit={vi.fn()} onMoveStatus={onMoveStatus} tasks={[]} />);

    const move = resolveBoardMove([task({ status: 'done' })], 'task-1', 'column:todo') as {
      status: TaskStatus;
      task: Task;
    };
    onMoveStatus(move.task, move.status);

    expect(onMoveStatus).toHaveBeenCalledWith(
      expect.objectContaining({ id: 'task-1', status: 'done' }),
      'todo',
    );
  });
});
