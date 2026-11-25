import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { Tag } from '../../api/tags';
import { TaskToolbar } from './TaskToolbar';
import { defaultTaskFilters } from '../../tasks/useTaskList';
import type { TaskListFilters } from '../../tasks/useTaskList';

const tags: Tag[] = [
  {
    color: '#dc2626',
    createdAt: '2026-11-19T08:00:00Z',
    id: 'tag-urgent',
    name: 'Urgent',
    ownerId: 'user-1',
    updatedAt: '2026-11-19T08:00:00Z',
  },
  {
    color: '#64748b',
    createdAt: '2026-11-19T08:00:00Z',
    id: 'tag-focus',
    name: 'Focus',
    ownerId: 'user-1',
    updatedAt: '2026-11-19T08:00:00Z',
  },
];

function renderToolbar(overrides: Partial<TaskListFilters> = {}) {
  const filters: TaskListFilters = { ...defaultTaskFilters, ...overrides };
  const onChange = vi.fn();
  const onClear = vi.fn();
  render(
    <TaskToolbar
      filters={filters}
      hasActiveFilters={false}
      onChange={onChange}
      onClear={onClear}
      refreshing={false}
      tags={tags}
      view="list"
      onViewChange={() => undefined}
    />,
  );
  return { onChange, onClear };
}

describe('TaskToolbar tag filter', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('offers an All tags default followed by the available tags', () => {
    renderToolbar();

    const select = screen.getByRole('combobox', { name: 'Tag' }) as HTMLSelectElement;
    const options = Array.from(select.options).map((option) => ({
      label: option.textContent ?? '',
      value: option.value,
    }));

    expect(options).toEqual([
      { label: 'All tags', value: '' },
      { label: 'Urgent', value: 'tag-urgent' },
      { label: 'Focus', value: 'tag-focus' },
    ]);
    expect(select.value).toBe('');
  });

  it('passes the selected tag id through the change handler', async () => {
    const user = userEvent.setup();
    const { onChange } = renderToolbar();

    await user.selectOptions(screen.getByRole('combobox', { name: 'Tag' }), 'tag-urgent');

    expect(onChange).toHaveBeenCalledWith({ tagId: 'tag-urgent' });
    expect(onChange).toHaveBeenCalledTimes(1);
  });

  it('keeps the selected tag highlighted in the select', () => {
    renderToolbar({ tagId: 'tag-focus' });

    expect((screen.getByRole('combobox', { name: 'Tag' }) as HTMLSelectElement).value).toBe(
      'tag-focus',
    );
  });

  it('falls back to All tags when no tags exist', () => {
    const filters: TaskListFilters = { ...defaultTaskFilters };
    render(
      <TaskToolbar
        filters={filters}
        hasActiveFilters={false}
        onChange={() => undefined}
        onClear={() => undefined}
        refreshing={false}
        tags={[]}
        view="list"
        onViewChange={() => undefined}
      />,
    );

    const select = screen.getByRole('combobox', { name: 'Tag' }) as HTMLSelectElement;
    const [onlyOption] = select.options;
    expect(select.options).toHaveLength(1);
    expect(onlyOption?.textContent).toBe('All tags');
  });
});
