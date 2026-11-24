import { act, fireEvent, render, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { useDashboardShortcuts } from './useDashboardShortcuts';

interface HandlerOverrides {
  enabled?: boolean;
  listNavigationEnabled?: boolean;
  taskIds?: string[];
}

function setup(overrides: HandlerOverrides = {}) {
  const handlers = {
    enabled: true,
    listNavigationEnabled: true,
    onFocusSearch: vi.fn(),
    onNewTask: vi.fn(),
    onOpenHelp: vi.fn(),
    onOpenPalette: vi.fn(),
    onOpenTask: vi.fn(),
    taskIds: ['task-1', 'task-2', 'task-3'],
    ...overrides,
  };
  const { result } = renderHook(() => useDashboardShortcuts(handlers));
  return { handlers, result };
}

const press = (key: string, init: Record<string, unknown> = {}) => {
  fireEvent.keyDown(document.body, { key, ...init });
};

describe('useDashboardShortcuts', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('binds n, /, ?, and ctrl+k to their handlers', () => {
    const { handlers } = setup();

    press('n');
    press('/');
    press('?');
    press('k', { ctrlKey: true });
    press('k', { metaKey: true });

    expect(handlers.onNewTask).toHaveBeenCalledTimes(1);
    expect(handlers.onFocusSearch).toHaveBeenCalledTimes(1);
    expect(handlers.onOpenHelp).toHaveBeenCalledTimes(1);
    expect(handlers.onOpenPalette).toHaveBeenCalledTimes(2);
  });

  it('never fires while the user is typing in a field', () => {
    const { handlers } = setup();
    render(<input aria-label="Draft title" type="text" />);
    const field = document.querySelector('input');
    expect(field).not.toBeNull();

    for (const key of ['n', '/', '?', 'j', 'k', 'Enter']) {
      fireEvent.keyDown(field as Element, { key });
    }

    expect(handlers.onNewTask).not.toHaveBeenCalled();
    expect(handlers.onFocusSearch).not.toHaveBeenCalled();
    expect(handlers.onOpenHelp).not.toHaveBeenCalled();
    expect(handlers.onOpenTask).not.toHaveBeenCalled();
  });

  it('stays silent while a dialog is open (enabled = false)', () => {
    const { handlers } = setup({ enabled: false });

    press('n');
    press('/');
    press('k', { metaKey: true });

    expect(handlers.onNewTask).not.toHaveBeenCalled();
    expect(handlers.onFocusSearch).not.toHaveBeenCalled();
    expect(handlers.onOpenPalette).not.toHaveBeenCalled();
  });

  it('moves the row highlight with j/k and opens rows with Enter', () => {
    const { handlers, result } = setup();

    press('j');
    expect(result.current.highlightedIndex).toBe(0);
    press('j');
    expect(result.current.highlightedIndex).toBe(1);
    press('k');
    expect(result.current.highlightedIndex).toBe(0);
    press('Enter');

    expect(handlers.onOpenTask).toHaveBeenCalledTimes(1);
    expect(handlers.onOpenTask).toHaveBeenCalledWith('task-1');
  });

  it('supports arrow keys and clamps the highlight to the row count', () => {
    const { handlers, result } = setup();

    press('ArrowDown');
    press('ArrowDown');
    press('ArrowDown');
    press('ArrowDown');
    expect(result.current.highlightedIndex).toBe(2);
    press('ArrowUp');
    press('ArrowUp');
    press('ArrowUp');
    expect(result.current.highlightedIndex).toBe(0);
    press('Enter');

    expect(handlers.onOpenTask).toHaveBeenCalledWith('task-1');
  });

  it('clears the highlight with Escape and drops it when rows shrink', () => {
    const { result } = setup();

    press('j');
    press('j');
    press('Escape');
    expect(result.current.highlightedIndex).toBe(-1);
    press('Enter');

    expect(result.current.highlightedIndex).toBe(-1);
  });

  it('disables row navigation outside the list view', () => {
    const { handlers, result } = setup({ listNavigationEnabled: false });

    press('j');
    press('k');
    press('Enter');

    expect(result.current.highlightedIndex).toBe(-1);
    expect(handlers.onOpenTask).not.toHaveBeenCalled();
  });

  it('resets the highlight when the row set shrinks past it', () => {
    const { result, rerender } = renderHook(
      ({ taskIds }: { taskIds: string[] }) =>
        useDashboardShortcuts({
          enabled: true,
          listNavigationEnabled: true,
          onFocusSearch: vi.fn(),
          onNewTask: vi.fn(),
          onOpenHelp: vi.fn(),
          onOpenPalette: vi.fn(),
          onOpenTask: vi.fn(),
          taskIds,
        }),
      { initialProps: { taskIds: ['task-1', 'task-2', 'task-3'] } },
    );

    act(() => {
      press('j');
      press('j');
      press('j');
    });
    expect(result.current.highlightedIndex).toBe(2);

    rerender({ taskIds: ['task-1'] });
    expect(result.current.highlightedIndex).toBe(-1);
  });
});
