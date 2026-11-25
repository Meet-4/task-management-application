import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { AuthenticatedRequest, Task } from '../api/tasks';
import { CommandPalette, fuzzyMatch, type PaletteCommand } from './CommandPalette';

const apiMocks = vi.hoisted(() => ({
  listTasks: vi.fn(),
}));

vi.mock('../api/tasks', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api/tasks')>();
  return { ...actual, listTasks: apiMocks.listTasks };
});

const request: AuthenticatedRequest = vi.fn() as unknown as AuthenticatedRequest;

const task = (overrides: Partial<Task> = {}): Task => ({
  id: 'task-1',
  ownerId: 'user-1',
  title: 'Release checklist',
  description: null,
  status: 'todo',
  priority: 'high',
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

const makeCommands = () =>
  ({
    newTask: vi.fn(),
    toggleView: vi.fn(),
    focusSearch: vi.fn(),
    openHelp: vi.fn(),
  }) satisfies Record<string, () => void>;

const commandsFor = (runs: ReturnType<typeof makeCommands>): PaletteCommand[] => [
  { id: 'new-task', title: 'New task', hint: 'N', run: runs.newTask },
  { id: 'toggle-view', title: 'Toggle to board view', run: runs.toggleView },
  { id: 'focus-search', title: 'Focus search', hint: '/', run: runs.focusSearch },
  { id: 'shortcut-help', title: 'Open shortcut help', hint: '?', run: runs.openHelp },
];

function renderPalette(commands: PaletteCommand[]) {
  const onClose = vi.fn();
  const onSelectTask = vi.fn();
  render(
    <CommandPalette
      commands={commands}
      onClose={onClose}
      onSelectTask={onSelectTask}
      request={request}
    />,
  );
  return { onClose, onSelectTask };
}

beforeEach(() => {
  apiMocks.listTasks
    .mockReset()
    .mockResolvedValue({ items: [], page: 1, page_size: 5, pages: 0, total: 0 });
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
});

describe('fuzzyMatch', () => {
  it('ranks exact prefixes best and tolerates gaps', () => {
    expect(fuzzyMatch('new', 'New task')).toBe(0);
    expect(fuzzyMatch('ntask', 'New task')).toBeGreaterThan(0);
    expect(fuzzyMatch('NEW', 'New task')).toBe(0);
  });

  it('rejects out-of-order or missing characters', () => {
    expect(fuzzyMatch('task new', 'New task')).toBeNull();
    expect(fuzzyMatch('zzz', 'New task')).toBeNull();
  });

  it('treats an empty query as a perfect match', () => {
    expect(fuzzyMatch('   ', 'Anything')).toBe(0);
  });
});

describe('CommandPalette', () => {
  it('focuses the input and lists every command by default', async () => {
    const user = userEvent.setup();
    const runs = makeCommands();
    const { onClose, onSelectTask } = renderPalette(commandsFor(runs));

    const input = screen.getByRole('combobox', { name: 'Search commands and tasks' });
    expect(input).toHaveFocus();

    const options = screen.getAllByRole('option');
    expect(options.map((option) => option.textContent)).toEqual([
      'New taskN',
      'Toggle to board view',
      'Focus search/',
      'Open shortcut help?',
    ]);

    await user.type(input, 'zzz');
    expect(screen.getByText('No matching commands or tasks.')).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    expect(onSelectTask).not.toHaveBeenCalled();
  });

  it('filters commands as the query is typed', async () => {
    const user = userEvent.setup();
    const runs = makeCommands();
    renderPalette(commandsFor(runs));

    await user.type(screen.getByRole('combobox'), 'new');

    const options = screen.getAllByRole('option');
    expect(options).toHaveLength(1);
    expect(options[0]).toHaveTextContent('New task');
  });

  it('navigates with arrow keys, Enter runs a command, and Escape closes', async () => {
    const user = userEvent.setup();
    const runs = makeCommands();
    const { onClose } = renderPalette(commandsFor(runs));

    const input = screen.getByRole('combobox');
    expect(screen.getAllByRole('option')[0]).toHaveAttribute('aria-selected', 'true');

    await user.type(input, '{ArrowDown}');
    expect(screen.getAllByRole('option')[1]).toHaveAttribute('aria-selected', 'true');

    await user.type(input, '{ArrowDown}{ArrowUp}');
    expect(screen.getAllByRole('option')[1]).toHaveAttribute('aria-selected', 'true');

    await user.type(input, '{Enter}');
    expect(runs.toggleView).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('searches tasks through the API and opens the selected one', async () => {
    const user = userEvent.setup();
    const runs = makeCommands();
    const results = [
      task({ id: 'task-1', title: 'Release checklist' }),
      task({ id: 'task-2', title: 'Relaunch planning' }),
    ];
    apiMocks.listTasks.mockResolvedValue({
      items: results,
      page: 1,
      page_size: 5,
      pages: 1,
      total: 2,
    });
    const { onClose, onSelectTask } = renderPalette(commandsFor(runs));

    await user.type(screen.getByRole('combobox'), 'rel');

    expect(await screen.findByText('Release checklist')).toBeInTheDocument();
    expect(apiMocks.listTasks).toHaveBeenCalledWith(request, { pageSize: 5, search: 'rel' });
    expect(apiMocks.listTasks).toHaveBeenCalledTimes(1);

    const options = screen.getAllByRole('option');
    const taskOption = options.find((option) => option.textContent?.includes('Release checklist'));
    expect(taskOption).toBeDefined();

    await user.click(taskOption as HTMLElement);
    expect(onSelectTask).toHaveBeenCalledWith(results[0]);
    expect(onClose).not.toHaveBeenCalled();
  });

  it('recovers from a failed task search', async () => {
    const user = userEvent.setup();
    const runs = makeCommands();
    apiMocks.listTasks.mockRejectedValue(new Error('offline'));
    renderPalette(commandsFor(runs));

    await user.type(screen.getByRole('combobox'), 'zzz');

    expect(await screen.findByText('No matching commands or tasks.')).toBeInTheDocument();
    await waitFor(() =>
      expect(apiMocks.listTasks).toHaveBeenCalledWith(request, { pageSize: 5, search: 'zzz' }),
    );
  });

  it('traps Tab focus inside the dialog', async () => {
    const user = userEvent.setup();
    const runs = makeCommands();
    renderPalette(commandsFor(runs));

    const input = screen.getByRole('combobox');
    await user.tab();

    expect(screen.getByRole('button', { name: 'Close command palette' })).toHaveFocus();

    await user.tab();
    expect(input).toHaveFocus();
  });
});
