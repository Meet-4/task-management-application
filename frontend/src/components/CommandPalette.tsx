import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';

import { listTasks, type AuthenticatedRequest, type Task } from '../api/tasks';

export interface PaletteCommand {
  id: string;
  title: string;
  hint?: string;
  run: () => void;
}

interface CommandPaletteProps {
  commands: PaletteCommand[];
  onClose: () => void;
  onSelectTask: (task: Task) => void;
  request: AuthenticatedRequest;
}

const RESULT_LIST_ID = 'command-palette-results';
const TASK_RESULT_LIMIT = 5;
const SEARCH_DEBOUNCE_MS = 200;

/**
 * Fuzzy-ish matcher: every query character must appear in order. Lower scores
 * rank first; exact prefixes win, tight subsequence matches beat sparse ones.
 */
export function fuzzyMatch(query: string, text: string): number | null {
  const needle = query.trim().toLowerCase();
  const haystack = text.toLowerCase();
  if (!needle) {
    return 0;
  }

  let score = 1;
  let haystackIndex = 0;
  for (const char of needle) {
    if (char === ' ') {
      continue;
    }
    const found = haystack.indexOf(char, haystackIndex);
    if (found === -1) {
      return null;
    }
    score += found === haystackIndex ? 0 : found - haystackIndex + 1;
    haystackIndex = found + 1;
  }
  return haystack.startsWith(needle) ? 0 : score;
}

type PaletteItem = { kind: 'command'; command: PaletteCommand } | { kind: 'task'; task: Task };

const optionId = (index: number): string => `command-palette-option-${index}`;

export function CommandPalette({ commands, onClose, onSelectTask, request }: CommandPaletteProps) {
  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [tasks, setTasks] = useState<Task[]>([]);
  const [activeIndex, setActiveIndex] = useState(0);
  const [searching, setSearching] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const searchSequence = useRef(0);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedQuery(query), SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    const trimmed = debouncedQuery.trim();
    if (!trimmed) {
      searchSequence.current += 1;
      setTasks([]);
      setSearching(false);
      return;
    }

    const sequence = ++searchSequence.current;
    let cancelled = false;
    setSearching(true);
    listTasks(request, { pageSize: TASK_RESULT_LIMIT, search: trimmed })
      .then((result) => {
        if (!cancelled && sequence === searchSequence.current) {
          setTasks(result.items.slice(0, TASK_RESULT_LIMIT));
        }
      })
      .catch(() => {
        if (!cancelled && sequence === searchSequence.current) {
          setTasks([]);
        }
      })
      .finally(() => {
        if (!cancelled && sequence === searchSequence.current) {
          setSearching(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [debouncedQuery, request]);

  const items = useMemo<PaletteItem[]>(() => {
    const commandItems = commands
      .map((command) => ({ command, score: fuzzyMatch(query, command.title) }))
      .filter((entry): entry is { command: PaletteCommand; score: number } => entry.score !== null)
      .sort((a, b) => a.score - b.score)
      .map((entry) => ({ kind: 'command' as const, command: entry.command }));

    const taskItems = tasks.map((task) => ({ kind: 'task' as const, task }));
    return [...commandItems, ...taskItems];
  }, [commands, query, tasks]);

  useEffect(() => {
    setActiveIndex((current) => Math.min(current, Math.max(items.length - 1, 0)));
  }, [items]);

  const select = (item: PaletteItem) => {
    if (item.kind === 'command') {
      item.command.run();
      onClose();
      return;
    }
    onSelectTask(item.task);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      onClose();
      return;
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActiveIndex((current) => Math.min(current + 1, items.length - 1));
      return;
    }
    if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActiveIndex((current) => Math.max(current - 1, 0));
      return;
    }
    if (event.key === 'Home') {
      event.preventDefault();
      setActiveIndex(0);
      return;
    }
    if (event.key === 'End') {
      event.preventDefault();
      setActiveIndex(Math.max(items.length - 1, 0));
      return;
    }
    if (event.key === 'Enter') {
      const item = items[activeIndex];
      if (item) {
        event.preventDefault();
        select(item);
      }
      return;
    }
    if (event.key === 'Tab') {
      // Focus trap: cycle between the focusable elements inside the dialog.
      event.preventDefault();
      const focusables = dialogRef.current?.querySelectorAll<HTMLElement>(
        'input, button, [href], [tabindex]:not([tabindex="-1"])',
      );
      if (!focusables || focusables.length === 0) {
        return;
      }
      const current = Array.prototype.indexOf.call(focusables, document.activeElement);
      const next = event.shiftKey
        ? (current - 1 + focusables.length) % focusables.length
        : (current + 1) % focusables.length;
      focusables[next]?.focus();
    }
  };

  return (
    <div className="fixed inset-0 z-50">
      <div
        aria-hidden="true"
        className="absolute inset-0 bg-slate-900/40 backdrop-blur-sm"
        onClick={onClose}
      />
      <div
        aria-label="Command palette"
        aria-modal="true"
        className="fixed left-1/2 top-16 w-[min(32rem,calc(100vw-2rem))] -translate-x-1/2 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl"
        onKeyDown={handleKeyDown}
        ref={dialogRef}
        role="dialog"
      >
        <div className="flex items-center gap-3 border-b border-slate-200 px-4">
          <svg
            aria-hidden="true"
            className="size-5 shrink-0 text-slate-400"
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
            aria-activedescendant={items.length > 0 ? optionId(activeIndex) : undefined}
            aria-controls={RESULT_LIST_ID}
            aria-expanded="true"
            aria-label="Search commands and tasks"
            autoComplete="off"
            className="min-h-13 w-full border-0 bg-transparent py-3.5 text-base text-slate-950 outline-none placeholder:text-slate-400"
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Type a command or search tasks…"
            ref={inputRef}
            role="combobox"
            type="text"
            value={query}
          />
          <button
            aria-label="Close command palette"
            className="grid size-9 shrink-0 place-items-center rounded-xl text-slate-500 hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-indigo-600"
            onClick={onClose}
            type="button"
          >
            <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
              <path
                d="m6 6 12 12M18 6 6 18"
                stroke="currentColor"
                strokeLinecap="round"
                strokeWidth="1.8"
              />
            </svg>
          </button>
        </div>

        {items.length > 0 ? (
          <ul
            aria-label="Commands and tasks"
            className="max-h-80 overflow-y-auto p-2"
            id={RESULT_LIST_ID}
            // biome-ignore lint/a11y/noNoninteractiveElementToInteractiveRole: the WAI-ARIA combobox pattern pairs this input with a listbox of options referenced by aria-activedescendant.
            role="listbox"
          >
            {items.map((item, index) => (
              <li
                aria-selected={index === activeIndex}
                className={`flex cursor-pointer items-center justify-between gap-3 rounded-xl px-3 py-2.5 text-sm ${
                  index === activeIndex
                    ? 'bg-indigo-50 font-bold text-indigo-800'
                    : 'text-slate-700'
                }`}
                id={optionId(index)}
                key={
                  item.kind === 'command' ? `command:${item.command.id}` : `task:${item.task.id}`
                }
                onClick={() => select(item)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    select(item);
                  }
                }}
                onMouseEnter={() => setActiveIndex(index)}
                ref={
                  index === activeIndex
                    ? (element) => element?.scrollIntoView({ block: 'nearest' })
                    : undefined
                }
                // biome-ignore lint/a11y/noNoninteractiveElementToInteractiveRole: WAI-ARIA combobox options are list items referenced by aria-activedescendant, never tabbed to directly.
                role="option"
                tabIndex={-1}
              >
                <span className="min-w-0 flex-1 truncate">
                  {item.kind === 'command' ? item.command.title : item.task.title}
                </span>
                {item.kind === 'command' ? (
                  item.command.hint ? (
                    <kbd className="shrink-0 rounded-md border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-xs font-bold text-slate-500">
                      {item.command.hint}
                    </kbd>
                  ) : null
                ) : (
                  <span className="shrink-0 text-xs font-semibold text-slate-400">Task</span>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="px-4 py-6 text-center text-sm text-slate-500" role="status">
            {searching ? 'Searching tasks…' : 'No matching commands or tasks.'}
          </p>
        )}
      </div>
    </div>
  );
}
