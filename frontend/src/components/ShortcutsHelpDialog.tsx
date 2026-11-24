import { useEffect, useRef, type KeyboardEvent } from 'react';

interface ShortcutsHelpDialogProps {
  onClose: () => void;
}

const shortcutRows: Array<[string, string]> = [
  ['N', 'Start a new task'],
  ['/', 'Focus the search field'],
  ['J or ↓', 'Highlight the next task'],
  ['K or ↑', 'Highlight the previous task'],
  ['Enter', 'Open the highlighted task'],
  ['Ctrl K / ⌘ K', 'Open the command palette'],
  ['?', 'Show this shortcut guide'],
  ['Esc', 'Clear the highlight or close a dialog'],
];

export function ShortcutsHelpDialog({ onClose }: ShortcutsHelpDialogProps) {
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    dialogRef.current?.focus();
  }, []);

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      onClose();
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
        aria-label="Keyboard shortcuts"
        aria-modal="true"
        className="fixed left-1/2 top-20 w-[min(28rem,calc(100vw-2rem))] -translate-x-1/2 overflow-hidden rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl"
        onKeyDown={handleKeyDown}
        ref={dialogRef}
        role="dialog"
        tabIndex={-1}
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-xl font-bold text-slate-950">Keyboard shortcuts</h2>
            <p className="mt-1 text-sm text-slate-600">
              Shortcuts pause while you type in a field.
            </p>
          </div>
          <button
            aria-label="Close shortcut guide"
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

        <dl className="mt-5 flex flex-col gap-1">
          {shortcutRows.map(([keys, description]) => (
            <div
              className="flex items-center justify-between gap-4 rounded-lg px-2 py-1.5 odd:bg-slate-50"
              key={keys}
            >
              <dt className="text-sm text-slate-700">{description}</dt>
              <dd className="shrink-0">
                <kbd className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs font-bold text-slate-600">
                  {keys}
                </kbd>
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}
