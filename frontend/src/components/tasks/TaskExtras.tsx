import { type ReactNode, useState } from 'react';

import type { AuthenticatedRequest, Task } from '../../api/tasks';
import { SubtaskList as SubtaskSection } from './SubtaskList';
import { TaskTagList as TagSection } from './TaskTagList';

interface TaskExtrasProps {
  onRequestRefreshed: (task: Task) => void;
  request: AuthenticatedRequest;
  task: Task;
}

/**
 * Lazy wrapper around a task's subtask checklist and tag chips.
 *
 * The heavy content is only rendered once the owner expands the card, and the
 * builder receives the freshest task representation so optimistic-concurrency
 * writers always use the latest ETag.
 */
export function TaskExtras({ onRequestRefreshed, request, task }: TaskExtrasProps) {
  const [expanded, setExpanded] = useState(false);

  let content: ReactNode = null;
  if (expanded) {
    content = (
      <div className="mt-4 space-y-3">
        <SubtaskSection onRequestRefreshed={onRequestRefreshed} request={request} task={task} />
        <TagSection onRequestRefreshed={onRequestRefreshed} request={request} task={task} />
      </div>
    );
  }

  return (
    <div className="mt-3">
      <button
        aria-expanded={expanded}
        className="inline-flex min-h-9 items-center gap-1.5 rounded-lg text-sm font-bold text-indigo-700 transition hover:bg-indigo-50 focus-visible:outline-2 focus-visible:outline-indigo-600"
        onClick={() => setExpanded((current) => !current)}
        type="button"
      >
        <svg
          aria-hidden="true"
          className={`size-4 transition ${expanded ? 'rotate-90' : ''}`}
          viewBox="0 0 24 24"
          fill="none"
        >
          <path
            d="m9 6 6 6-6 6"
            stroke="currentColor"
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeWidth="2"
          />
        </svg>
        {expanded ? 'Hide subtasks & tags' : 'Subtasks & tags'}
      </button>
      {content}
    </div>
  );
}
