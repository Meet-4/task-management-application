import type { Ref } from 'react';

import type { Tag } from '../../api/tags';
import type { SortOrder, TaskPriority, TaskSortBy, TaskStatus } from '../../api/tasks';
import type { DueFilter } from '../../tasks/taskUtils';
import type { TaskView } from '../../tasks/taskView';
import type { TaskListFilters } from '../../tasks/useTaskList';

interface TaskToolbarProps {
  filters: TaskListFilters;
  hasActiveFilters: boolean;
  onChange: (patch: Partial<Omit<TaskListFilters, 'page'>>) => void;
  onClear: () => void;
  refreshing: boolean;
  searchInputRef?: Ref<HTMLInputElement>;
  tags: Tag[];
  view: TaskView;
  onViewChange: (view: TaskView) => void;
}

const viewOptions: Array<{ label: string; value: TaskView }> = [
  { label: 'List', value: 'list' },
  { label: 'Board', value: 'board' },
];

const statuses: Array<{ label: string; value: 'all' | TaskStatus }> = [
  { label: 'All', value: 'all' },
  { label: 'To do', value: 'todo' },
  { label: 'In progress', value: 'in_progress' },
  { label: 'Done', value: 'done' },
];

const sortOptions: Array<{ label: string; order: SortOrder; value: TaskSortBy }> = [
  { label: 'Recently updated', order: 'desc', value: 'updated_at' },
  { label: 'Oldest updated', order: 'asc', value: 'updated_at' },
  { label: 'Due soon', order: 'asc', value: 'due_at' },
  { label: 'Due latest', order: 'desc', value: 'due_at' },
  { label: 'Title A–Z', order: 'asc', value: 'title' },
  { label: 'Newest created', order: 'desc', value: 'created_at' },
];

function SelectChevron() {
  return (
    <svg
      aria-hidden="true"
      className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-slate-500"
      viewBox="0 0 20 20"
      fill="none"
    >
      <path
        d="m6 8 4 4 4-4"
        stroke="currentColor"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth="1.8"
      />
    </svg>
  );
}

export function TaskToolbar({
  filters,
  hasActiveFilters,
  onChange,
  onClear,
  refreshing,
  searchInputRef,
  tags,
  view,
  onViewChange,
}: TaskToolbarProps) {
  return (
    <section
      className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5"
      aria-label="Task filters"
    >
      <div className="flex flex-col gap-4 xl:flex-row xl:items-center">
        <div className="relative min-w-0 flex-1">
          <label className="sr-only" htmlFor="task-search">
            Search tasks
          </label>
          <svg
            aria-hidden="true"
            className="pointer-events-none absolute left-4 top-1/2 size-5 -translate-y-1/2 text-slate-400"
            viewBox="0 0 24 24"
            fill="none"
          >
            <path
              d="m20 20-4.4-4.4m2.4-4.1a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0Z"
              stroke="currentColor"
              strokeLinecap="round"
              strokeWidth="1.8"
            />
          </svg>
          <input
            className="min-h-12 w-full rounded-xl border border-slate-300 bg-white py-3 pl-11 pr-4 text-base text-slate-950 shadow-sm placeholder:text-slate-400 focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
            id="task-search"
            maxLength={100}
            onChange={(event) => onChange({ search: event.target.value })}
            placeholder="Search titles and descriptions"
            ref={searchInputRef}
            type="search"
            value={filters.search}
          />
        </div>

        <div className="flex min-w-0 gap-2">
          <fieldset className="m-0 flex min-w-0 gap-1 overflow-x-auto rounded-xl border-0 bg-slate-100 p-1">
            <legend className="sr-only">Status</legend>
            {statuses.map((status) => (
              <button
                aria-pressed={filters.status === status.value}
                className={`min-h-10 shrink-0 rounded-lg px-3 py-2 text-sm font-bold transition focus-visible:outline-2 focus-visible:outline-indigo-600 ${
                  filters.status === status.value
                    ? 'bg-white text-indigo-700 shadow-sm'
                    : 'text-slate-600 hover:text-slate-950'
                }`}
                key={status.value}
                onClick={() => onChange({ status: status.value })}
                type="button"
              >
                {status.label}
              </button>
            ))}
          </fieldset>

          <fieldset className="m-0 flex shrink-0 gap-1 self-start rounded-xl border-0 bg-slate-100 p-1">
            <legend className="sr-only">View</legend>
            {viewOptions.map((option) => (
              <button
                aria-pressed={view === option.value}
                className={`min-h-10 shrink-0 rounded-lg px-3 py-2 text-sm font-bold transition focus-visible:outline-2 focus-visible:outline-indigo-600 ${
                  view === option.value
                    ? 'bg-white text-indigo-700 shadow-sm'
                    : 'text-slate-600 hover:text-slate-950'
                }`}
                key={option.value}
                onClick={() => onViewChange(option.value)}
                type="button"
              >
                {option.label}
              </button>
            ))}
          </fieldset>
        </div>
      </div>

      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-[1fr_1fr_1fr_1.25fr_auto]">
        <div>
          <label
            className="mb-1.5 block text-sm font-bold text-slate-700"
            htmlFor="priority-filter"
          >
            Priority
          </label>
          <div className="relative">
            <select
              className="min-h-11 w-full appearance-none rounded-xl border border-slate-300 bg-white px-3 py-2 pr-9 text-base text-slate-800 focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
              id="priority-filter"
              onChange={(event) =>
                onChange({ priority: event.target.value as 'all' | TaskPriority })
              }
              value={filters.priority}
            >
              <option value="all">Any priority</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
            <SelectChevron />
          </div>
        </div>

        <div>
          <label className="mb-1.5 block text-sm font-bold text-slate-700" htmlFor="due-filter">
            Due date
          </label>
          <div className="relative">
            <select
              className="min-h-11 w-full appearance-none rounded-xl border border-slate-300 bg-white px-3 py-2 pr-9 text-base text-slate-800 focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
              id="due-filter"
              onChange={(event) => onChange({ due: event.target.value as DueFilter })}
              value={filters.due}
            >
              <option value="any">Any time</option>
              <option value="overdue">Past due date</option>
              <option value="today">Due today</option>
              <option value="week">Next 7 days</option>
            </select>
            <SelectChevron />
          </div>
        </div>

        <div>
          <label className="mb-1.5 block text-sm font-bold text-slate-700" htmlFor="tag-filter">
            Tag
          </label>
          <div className="relative">
            <select
              className="min-h-11 w-full appearance-none rounded-xl border border-slate-300 bg-white px-3 py-2 pr-9 text-base text-slate-800 focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
              id="tag-filter"
              onChange={(event) => onChange({ tagId: event.target.value })}
              value={filters.tagId}
            >
              <option value="">All tags</option>
              {tags.map((tag) => (
                <option key={tag.id} value={tag.id}>
                  {tag.name}
                </option>
              ))}
            </select>
            <SelectChevron />
          </div>
        </div>

        <div>
          <label className="mb-1.5 block text-sm font-bold text-slate-700" htmlFor="task-sort">
            Sort
          </label>
          <div className="relative">
            <select
              className="min-h-11 w-full appearance-none rounded-xl border border-slate-300 bg-white px-3 py-2 pr-9 text-base text-slate-800 focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
              id="task-sort"
              onChange={(event) => {
                const [sortBy, sortOrder] = event.target.value.split(':') as [
                  TaskSortBy,
                  SortOrder,
                ];
                onChange({ sortBy, sortOrder });
              }}
              value={`${filters.sortBy}:${filters.sortOrder}`}
            >
              {sortOptions.map((option) => (
                <option
                  key={`${option.value}:${option.order}`}
                  value={`${option.value}:${option.order}`}
                >
                  {option.label}
                </option>
              ))}
            </select>
            <SelectChevron />
          </div>
        </div>

        <div className="flex items-end">
          <button
            className="min-h-11 w-full rounded-xl px-4 py-2 text-sm font-bold text-indigo-700 transition hover:bg-indigo-50 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:text-slate-400 disabled:hover:bg-transparent lg:w-auto"
            disabled={!hasActiveFilters}
            onClick={onClear}
            type="button"
          >
            Clear filters
          </button>
        </div>
      </div>

      <p className="sr-only" aria-live="polite">
        {refreshing ? 'Updating task results' : ''}
      </p>
    </section>
  );
}
