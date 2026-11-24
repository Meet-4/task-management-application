import { useCallback, useState } from 'react';

export type TaskView = 'board' | 'list';

const TASK_VIEW_STORAGE_KEY = 'task-manager:dashboard-view';

const isTaskView = (value: unknown): value is TaskView => value === 'board' || value === 'list';

interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

export function readTaskViewPreference(storage: StorageLike): TaskView {
  try {
    const stored = storage.getItem(TASK_VIEW_STORAGE_KEY);
    return isTaskView(stored) ? stored : 'list';
  } catch {
    return 'list';
  }
}

export function writeTaskViewPreference(view: TaskView, storage: StorageLike): void {
  try {
    storage.setItem(TASK_VIEW_STORAGE_KEY, view);
  } catch {
    // Storage can be unavailable (private mode, blocked cookies). The view still works.
  }
}

export function useTaskViewPreference() {
  const [view, setView] = useState<TaskView>(() => readTaskViewPreference(window.localStorage));

  const changeView = useCallback((nextView: TaskView) => {
    setView(nextView);
    writeTaskViewPreference(nextView, window.localStorage);
  }, []);

  return { view, setView: changeView };
}
