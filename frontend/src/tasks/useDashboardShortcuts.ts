import { useCallback, useEffect, useRef, useState } from 'react';

interface DashboardShortcutHandlers {
  /** No shortcut fires while a modal (editor, delete, palette, help) is open. */
  enabled: boolean;
  /** Row navigation (j/k/arrows/Enter) only applies in the list view. */
  listNavigationEnabled: boolean;
  onFocusSearch: () => void;
  onNewTask: () => void;
  onOpenHelp: () => void;
  onOpenPalette: () => void;
  /** Opens the task at the highlighted row (Enter). */
  onOpenTask: (taskId: string) => void;
  /** Ordered ids of the rows the highlight moves through. */
  taskIds: string[];
}

const TYPING_TAGS = new Set(['INPUT', 'TEXTAREA', 'SELECT']);

const isTypingTarget = (target: EventTarget | null): boolean =>
  target instanceof HTMLElement && (target.isContentEditable || TYPING_TAGS.has(target.tagName));

export function useDashboardShortcuts({
  enabled,
  listNavigationEnabled,
  onFocusSearch,
  onNewTask,
  onOpenHelp,
  onOpenPalette,
  onOpenTask,
  taskIds,
}: DashboardShortcutHandlers) {
  const [highlightedIndex, setHighlightedIndex] = useState(-1);
  const highlightRef = useRef(-1);

  const stateRef = useRef({ enabled, listNavigationEnabled, onOpenTask, taskIds });
  stateRef.current = { enabled, listNavigationEnabled, onOpenTask, taskIds };

  const setHighlight = useCallback((next: number) => {
    highlightRef.current = next;
    setHighlightedIndex(next);
  }, []);

  const clearHighlight = useCallback(() => setHighlight(-1), [setHighlight]);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented) {
        return;
      }
      const state = stateRef.current;

      // The palette shortcut works on every view while nothing is open.
      if (event.metaKey || event.ctrlKey) {
        if (state.enabled && !event.altKey && event.key.toLowerCase() === 'k') {
          event.preventDefault();
          onOpenPalette();
        }
        return;
      }
      if (event.altKey) {
        return;
      }
      if (isTypingTarget(event.target)) {
        return;
      }
      if (!state.enabled) {
        return;
      }

      switch (event.key) {
        case 'n': {
          if (event.repeat) {
            return;
          }
          event.preventDefault();
          onNewTask();
          break;
        }
        case '/': {
          if (event.repeat) {
            return;
          }
          event.preventDefault();
          onFocusSearch();
          break;
        }
        case '?': {
          if (event.repeat) {
            return;
          }
          event.preventDefault();
          onOpenHelp();
          break;
        }
        case 'j':
        case 'ArrowDown': {
          if (!state.listNavigationEnabled || state.taskIds.length === 0) {
            return;
          }
          event.preventDefault();
          setHighlight(Math.min(highlightRef.current + 1, state.taskIds.length - 1));
          break;
        }
        case 'k':
        case 'ArrowUp': {
          if (!state.listNavigationEnabled || state.taskIds.length === 0) {
            return;
          }
          event.preventDefault();
          setHighlight(Math.max(highlightRef.current - 1, 0));
          break;
        }
        case 'Enter': {
          if (!state.listNavigationEnabled) {
            return;
          }
          const taskId = state.taskIds[highlightRef.current];
          if (taskId !== undefined) {
            event.preventDefault();
            state.onOpenTask(taskId);
          }
          break;
        }
        case 'Escape': {
          clearHighlight();
          break;
        }
        default:
          break;
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [clearHighlight, onFocusSearch, onNewTask, onOpenHelp, onOpenPalette, setHighlight]);

  // Drop the highlight when the row set changes underneath it.
  useEffect(() => {
    if (highlightRef.current >= taskIds.length) {
      setHighlight(-1);
    }
  }, [setHighlight, taskIds]);

  return { clearHighlight, highlightedIndex };
}
