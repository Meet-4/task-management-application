import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type {
  AuthenticatedRequest,
  SortOrder,
  Task,
  TaskList,
  TaskPriority,
  TaskQuery,
  TaskSortBy,
  TaskStatus,
} from '../api/tasks';
import { listTasks } from '../api/tasks';
import { errorMessage } from '../api/http';
import { type DueFilter, dueFilterQuery } from './taskUtils';

export interface TaskListFilters {
  due: DueFilter;
  page: number;
  priority: 'all' | TaskPriority;
  search: string;
  sortBy: TaskSortBy;
  sortOrder: SortOrder;
  status: 'all' | TaskStatus;
  tagId: string;
}

export interface TaskListOptions {
  /** Page size used for every request. The API accepts at most 100. */
  pageSize?: number;
}

export const LIST_PAGE_SIZE = 12;
export const BOARD_PAGE_SIZE = 100;

export const defaultTaskFilters: TaskListFilters = {
  due: 'any',
  page: 1,
  priority: 'all',
  search: '',
  sortBy: 'updated_at',
  sortOrder: 'desc',
  status: 'all',
  tagId: '',
};

function useDebouncedValue(value: string, delay: number): string {
  const [debounced, setDebounced] = useState(value);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [delay, value]);

  return debounced;
}

export function useTaskList(request: AuthenticatedRequest, options: TaskListOptions = {}) {
  const pageSize = options.pageSize ?? LIST_PAGE_SIZE;
  const [filters, setFilters] = useState<TaskListFilters>(defaultTaskFilters);
  const [data, setData] = useState<TaskList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const requestSequence = useRef(0);
  const dataRef = useRef<TaskList | null>(null);
  const debouncedSearch = useDebouncedValue(filters.search, 300);

  useEffect(() => {
    dataRef.current = data;
  }, [data]);

  const query = useMemo<TaskQuery>(
    () => ({
      page: filters.page,
      pageSize,
      ...(filters.priority === 'all' ? {} : { priority: filters.priority }),
      ...(debouncedSearch.trim() ? { search: debouncedSearch.trim() } : {}),
      sortBy: filters.sortBy,
      sortOrder: filters.sortOrder,
      ...(filters.status === 'all' ? {} : { status: filters.status }),
      ...(filters.tagId ? { tagId: filters.tagId } : {}),
    }),
    [
      debouncedSearch,
      filters.page,
      filters.priority,
      filters.sortBy,
      filters.sortOrder,
      filters.status,
      filters.tagId,
      pageSize,
    ],
  );

  const loadTasks = useCallback(async () => {
    const sequence = ++requestSequence.current;
    setError(null);
    setRefreshing(dataRef.current !== null);

    try {
      const response = await listTasks(request, {
        ...query,
        ...dueFilterQuery(filters.due),
      });
      if (sequence !== requestSequence.current) {
        return;
      }
      if (response.pages > 0 && response.page > response.pages) {
        setFilters((current) => ({ ...current, page: response.pages }));
        return;
      }
      dataRef.current = response;
      setData(response);
    } catch (caught) {
      if (sequence === requestSequence.current) {
        setError(errorMessage(caught, 'Unable to load your tasks. Please try again.'));
      }
    } finally {
      if (sequence === requestSequence.current) {
        setRefreshing(false);
      }
    }
  }, [filters.due, query, request]);

  useEffect(() => {
    void loadTasks();

    return () => {
      requestSequence.current += 1;
    };
  }, [loadTasks]);

  const updateFilters = useCallback((patch: Partial<Omit<TaskListFilters, 'page'>>) => {
    setFilters((current) => ({ ...current, ...patch, page: 1 }));
  }, []);

  const setPage = useCallback((page: number) => {
    setFilters((current) => ({ ...current, page: Math.max(1, page) }));
  }, []);

  const clearFilters = useCallback(() => setFilters(defaultTaskFilters), []);
  const reload = useCallback(() => void loadTasks(), [loadTasks]);
  const resetToFirstPage = useCallback(() => {
    setFilters((current) => ({ ...current, page: 1 }));
    if (filters.page === 1) {
      void loadTasks();
    }
  }, [filters.page, loadTasks]);

  const replaceTask = useCallback((task: Task) => {
    setData((current) => {
      if (!current) {
        return current;
      }
      const next = {
        ...current,
        items: current.items.map((item) => (item.id === task.id ? task : item)),
      };
      dataRef.current = next;
      return next;
    });
  }, []);

  const removeTask = useCallback((taskId: string) => {
    setData((current) => {
      if (!current) {
        return current;
      }
      const next = {
        ...current,
        items: current.items.filter((item) => item.id !== taskId),
        total: Math.max(0, current.total - 1),
      };
      dataRef.current = next;
      return next;
    });
  }, []);

  const hasActiveFilters =
    filters.search.trim() !== '' ||
    filters.status !== 'all' ||
    filters.priority !== 'all' ||
    filters.due !== 'any' ||
    filters.tagId !== '' ||
    filters.sortBy !== defaultTaskFilters.sortBy ||
    filters.sortOrder !== defaultTaskFilters.sortOrder;

  return {
    clearFilters,
    data,
    error,
    filters,
    hasActiveFilters,
    loading: data === null && error === null,
    refreshing,
    reload,
    removeTask,
    replaceTask,
    resetToFirstPage,
    setPage,
    updateFilters,
  };
}
