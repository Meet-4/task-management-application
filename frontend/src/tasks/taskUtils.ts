import type {
  Task,
  TaskCreateInput,
  TaskPriority,
  TaskQuery,
  TaskRecurrence,
  TaskStatus,
  TaskUpdateInput,
} from '../api/tasks';

export type DueFilter = 'any' | 'overdue' | 'today' | 'week';

export interface TaskDraft {
  assigneeEmail: string;
  description: string;
  dueAtLocal: string;
  priority: TaskPriority;
  remindMe: boolean;
  recurrence: TaskRecurrence;
  status: TaskStatus;
  title: string;
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function isValidEmail(value: string): boolean {
  return EMAIL_PATTERN.test(value.trim());
}

export const statusLabel: Record<TaskStatus, string> = {
  done: 'Done',
  in_progress: 'In progress',
  todo: 'To do',
};

export const priorityLabel: Record<TaskPriority, string> = {
  high: 'High priority',
  low: 'Low priority',
  medium: 'Medium priority',
};

export const recurrenceLabel: Record<TaskRecurrence, string> = {
  daily: 'Daily',
  monthly: 'Monthly',
  none: 'None',
  weekly: 'Weekly',
};

export function toLocalDateTimeInput(isoValue: string | null): string {
  if (!isoValue) {
    return '';
  }
  const date = new Date(isoValue);
  if (Number.isNaN(date.getTime())) {
    return '';
  }
  const localTime = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return localTime.toISOString().slice(0, 16);
}

export function localDateTimeToIso(value: string): string | null {
  if (!value) {
    return null;
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    throw new Error('Enter a valid due date and time.');
  }
  return date.toISOString();
}

export function taskToDraft(task?: Task | null): TaskDraft {
  return {
    assigneeEmail: task?.assigneeEmail ?? '',
    description: task?.description ?? '',
    dueAtLocal: toLocalDateTimeInput(task?.dueAt ?? null),
    priority: task?.priority ?? 'medium',
    remindMe: task?.remindMe ?? false,
    recurrence: task?.recurrence ?? 'none',
    status: task?.status ?? 'todo',
    title: task?.title ?? '',
  };
}

const normalizedDraft = (draft: TaskDraft) => ({
  description: draft.description.trim() || null,
  dueAt: localDateTimeToIso(draft.dueAtLocal),
  priority: draft.priority,
  recurrence: draft.recurrence,
  status: draft.status,
  title: draft.title.trim(),
});

export function draftToCreateInput(draft: TaskDraft): TaskCreateInput {
  const normalized = normalizedDraft(draft);
  return {
    description: normalized.description,
    dueAt: normalized.dueAt,
    priority: normalized.priority,
    recurrence: normalized.recurrence,
    status: normalized.status,
    title: normalized.title,
    ...(draft.remindMe ? { remindMe: true } : {}),
    ...(draft.assigneeEmail.trim() ? { assigneeEmail: draft.assigneeEmail.trim() } : {}),
  };
}

export function draftToUpdateInput(task: Task, draft: TaskDraft): TaskUpdateInput {
  const normalized = normalizedDraft(draft);
  const update: TaskUpdateInput = {};

  if (normalized.title !== task.title) {
    update.title = normalized.title;
  }
  if (normalized.description !== task.description) {
    update.description = normalized.description;
  }
  if (normalized.status !== task.status) {
    update.status = normalized.status;
  }
  if (normalized.priority !== task.priority) {
    update.priority = normalized.priority;
  }
  if (draft.remindMe !== task.remindMe) {
    update.remindMe = draft.remindMe;
  }
  if (normalized.recurrence !== task.recurrence) {
    update.recurrence = normalized.recurrence;
  }

  if (draft.dueAtLocal !== toLocalDateTimeInput(task.dueAt)) {
    update.dueAt = normalized.dueAt;
  }
  if (draft.assigneeEmail.trim() !== (task.assigneeEmail ?? '')) {
    update.assigneeEmail = draft.assigneeEmail.trim();
  }

  return update;
}

export function hasTaskChanges(update: TaskUpdateInput): boolean {
  return Object.keys(update).length > 0;
}

export function dueFilterQuery(
  filter: DueFilter,
  now = new Date(),
): Pick<TaskQuery, 'dueFrom' | 'dueTo'> {
  if (filter === 'any') {
    return {};
  }
  if (filter === 'overdue') {
    return { dueTo: now.toISOString() };
  }

  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  const end = new Date(now);
  if (filter === 'today') {
    end.setHours(23, 59, 59, 999);
  } else {
    end.setDate(end.getDate() + 7);
    end.setHours(23, 59, 59, 999);
  }
  return { dueFrom: start.toISOString(), dueTo: end.toISOString() };
}

export function isOverdue(task: Task, now = new Date()): boolean {
  return (
    task.status !== 'done' && task.dueAt !== null && new Date(task.dueAt).getTime() < now.getTime()
  );
}

const isSameLocalDay = (a: Date, b: Date): boolean =>
  a.getFullYear() === b.getFullYear() &&
  a.getMonth() === b.getMonth() &&
  a.getDate() === b.getDate();

export function isDueToday(task: Task, now = new Date()): boolean {
  if (task.status === 'done' || task.dueAt === null) {
    return false;
  }
  const due = new Date(task.dueAt);
  return !Number.isNaN(due.getTime()) && isSameLocalDay(due, now);
}

const dueDateFormatter = new Intl.DateTimeFormat(undefined, {
  day: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
  month: 'short',
});

export function formatDueDate(value: string): string {
  return dueDateFormatter.format(new Date(value));
}

const shortDateFormatter = new Intl.DateTimeFormat(undefined, {
  day: 'numeric',
  month: 'short',
});

export function formatShortDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    throw new Error('Enter a valid date.');
  }
  return shortDateFormatter.format(date);
}
