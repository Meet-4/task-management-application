export type TaskStatus = 'done' | 'in_progress' | 'todo';
export type TaskPriority = 'high' | 'low' | 'medium';
export type TaskRecurrence = 'daily' | 'monthly' | 'none' | 'weekly';
export type TaskSortBy = 'created_at' | 'due_at' | 'title' | 'updated_at';
export type SortOrder = 'asc' | 'desc';

export type AuthenticatedRequest = <T>(path: string, init?: RequestInit) => Promise<T>;

export interface Task {
  id: string;
  ownerId: string;
  assigneeId: string | null;
  assigneeEmail: string | null;
  title: string;
  description: string | null;
  status: TaskStatus;
  priority: TaskPriority;
  recurrence: TaskRecurrence;
  dueAt: string | null;
  deletedAt: string | null;
  remindMe: boolean;
  version: number;
  createdAt: string;
  updatedAt: string;
  etag: string;
}

export interface TaskUpdateResult {
  nextTaskId: string | null;
  task: Task;
}

export interface TaskStatsActivityDay {
  completed: number;
  day: string;
}

export interface TaskStats {
  completionRate30d: number;
  currentStreak: number;
  activity7d: TaskStatsActivityDay[];
  overdueCount: number;
  openByPriority: { high: number; low: number; medium: number };
}

export interface TaskList {
  items: Task[];
  total: number;
  page: number;
  pageSize: number;
  pages: number;
}

export interface TaskQuery {
  status?: TaskStatus;
  priority?: TaskPriority;
  dueFrom?: string;
  dueTo?: string;
  search?: string;
  tagId?: string;
  page?: number;
  pageSize?: number;
  sortBy?: TaskSortBy;
  sortOrder?: SortOrder;
}

export interface TaskCreateInput {
  title: string;
  description?: string | null;
  status?: TaskStatus;
  priority?: TaskPriority;
  recurrence?: TaskRecurrence;
  dueAt?: string | null;
  remindMe?: boolean;
  assigneeEmail?: string | null;
}

export interface TaskUpdateInput {
  title?: string;
  description?: string | null;
  status?: TaskStatus;
  priority?: TaskPriority;
  recurrence?: TaskRecurrence;
  dueAt?: string | null;
  remindMe?: boolean;
  assigneeEmail?: string | null;
}

const taskStatuses = new Set<TaskStatus>(['done', 'in_progress', 'todo']);
const taskPriorities = new Set<TaskPriority>(['high', 'low', 'medium']);
const taskRecurrences = new Set<TaskRecurrence>(['daily', 'monthly', 'none', 'weekly']);

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

const isNonNegativeInteger = (value: unknown): value is number =>
  typeof value === 'number' && Number.isInteger(value) && value >= 0;

const isNullableString = (value: unknown): value is string | null =>
  value === null || typeof value === 'string';

const isBoolean = (value: unknown): value is boolean => typeof value === 'boolean';

function mapTask(value: unknown): Task {
  if (
    !isRecord(value) ||
    typeof value.id !== 'string' ||
    typeof value.owner_id !== 'string' ||
    !isNullableString(value.assignee_id) ||
    !isNullableString(value.assignee_email) ||
    typeof value.title !== 'string' ||
    !isNullableString(value.description) ||
    typeof value.status !== 'string' ||
    !taskStatuses.has(value.status as TaskStatus) ||
    typeof value.priority !== 'string' ||
    !taskPriorities.has(value.priority as TaskPriority) ||
    typeof value.recurrence !== 'string' ||
    !taskRecurrences.has(value.recurrence as TaskRecurrence) ||
    !isNullableString(value.due_at) ||
    !isNullableString(value.deleted_at) ||
    !isBoolean(value.remind_me) ||
    !isNonNegativeInteger(value.version) ||
    value.version < 1 ||
    typeof value.created_at !== 'string' ||
    typeof value.updated_at !== 'string' ||
    typeof value.etag !== 'string'
  ) {
    throw new Error('Task API returned an invalid task representation.');
  }

  return {
    id: value.id,
    ownerId: value.owner_id,
    assigneeId: value.assignee_id,
    assigneeEmail: value.assignee_email,
    title: value.title,
    description: value.description,
    status: value.status as TaskStatus,
    priority: value.priority as TaskPriority,
    recurrence: value.recurrence as TaskRecurrence,
    dueAt: value.due_at,
    deletedAt: value.deleted_at,
    remindMe: value.remind_me,
    version: value.version,
    createdAt: value.created_at,
    updatedAt: value.updated_at,
    etag: value.etag,
  };
}

function mapTaskStats(value: unknown): TaskStats {
  if (
    !isRecord(value) ||
    typeof value.completion_rate_30d !== 'number' ||
    !Number.isFinite(value.completion_rate_30d) ||
    value.completion_rate_30d < 0 ||
    value.completion_rate_30d > 100 ||
    !isNonNegativeInteger(value.current_streak) ||
    !isNonNegativeInteger(value.overdue_count) ||
    !Array.isArray(value.activity_7d) ||
    value.activity_7d.length !== 7
  ) {
    throw new Error('Task API returned invalid statistics.');
  }

  const activity = value.activity_7d.map((day: unknown) => {
    if (!isRecord(day) || typeof day.day !== 'string' || !isNonNegativeInteger(day.completed)) {
      throw new Error('Task API returned invalid statistics.');
    }
    return { completed: day.completed, day: day.day };
  });

  const priorities = value.open_by_priority;
  if (
    !isRecord(priorities) ||
    !isNonNegativeInteger(priorities.low) ||
    !isNonNegativeInteger(priorities.medium) ||
    !isNonNegativeInteger(priorities.high)
  ) {
    throw new Error('Task API returned invalid statistics.');
  }

  return {
    completionRate30d: value.completion_rate_30d,
    currentStreak: value.current_streak,
    overdueCount: value.overdue_count,
    activity7d: activity,
    openByPriority: {
      high: priorities.high,
      low: priorities.low,
      medium: priorities.medium,
    },
  };
}

function mapTaskList(value: unknown): TaskList {
  if (
    !isRecord(value) ||
    !Array.isArray(value.items) ||
    !isNonNegativeInteger(value.total) ||
    !isNonNegativeInteger(value.page) ||
    value.page < 1 ||
    !isNonNegativeInteger(value.page_size) ||
    value.page_size < 1 ||
    !isNonNegativeInteger(value.pages)
  ) {
    throw new Error('Task API returned an invalid task list.');
  }

  return {
    items: value.items.map(mapTask),
    total: value.total,
    page: value.page,
    pageSize: value.page_size,
    pages: value.pages,
  };
}

function taskPayload(input: TaskCreateInput | TaskUpdateInput): Record<string, unknown> {
  const payload: Record<string, unknown> = {};
  if (input.title !== undefined) payload.title = input.title;
  if (input.description !== undefined) payload.description = input.description;
  if (input.status !== undefined) payload.status = input.status;
  if (input.priority !== undefined) payload.priority = input.priority;
  if (input.recurrence !== undefined) payload.recurrence = input.recurrence;
  if (input.dueAt !== undefined) payload.due_at = input.dueAt;
  if (input.remindMe !== undefined) payload.remind_me = input.remindMe;
  if (input.assigneeEmail !== undefined) payload.assignee_email = input.assigneeEmail;
  return payload;
}

export function taskQueryString(query: TaskQuery): string {
  const parameters = new URLSearchParams();
  if (query.status) parameters.set('status', query.status);
  if (query.priority) parameters.set('priority', query.priority);
  if (query.dueFrom) parameters.set('due_from', query.dueFrom);
  if (query.dueTo) parameters.set('due_to', query.dueTo);
  const search = query.search?.trim();
  if (search) parameters.set('search', search);
  if (query.tagId) parameters.set('tag_id', query.tagId);
  if (query.page !== undefined) parameters.set('page', String(query.page));
  if (query.pageSize !== undefined) parameters.set('page_size', String(query.pageSize));
  if (query.sortBy) parameters.set('sort_by', query.sortBy);
  if (query.sortOrder) parameters.set('sort_order', query.sortOrder);
  return parameters.toString();
}

export function parseTaskSnapshot(value: unknown): Task {
  return mapTask(value);
}

export async function listTasks(
  request: AuthenticatedRequest,
  query: TaskQuery = {},
): Promise<TaskList> {
  const queryString = taskQueryString(query);
  const response = await request<unknown>(queryString ? `/tasks?${queryString}` : '/tasks');
  return mapTaskList(response);
}

export async function listSharedTasks(
  request: AuthenticatedRequest,
  query: TaskQuery = {},
): Promise<TaskList> {
  const queryString = taskQueryString(query);
  const response = await request<unknown>(
    `/tasks/shared${queryString ? `?${queryString}` : ''}`,
  );
  return mapTaskList(response);
}

export async function getTask(request: AuthenticatedRequest, taskId: string): Promise<Task> {
  return mapTask(await request<unknown>(`/tasks/${encodeURIComponent(taskId)}`));
}

export async function createTask(
  request: AuthenticatedRequest,
  input: TaskCreateInput,
): Promise<Task> {
  const response = await request<unknown>('/tasks', {
    body: JSON.stringify(taskPayload(input)),
    method: 'POST',
  });
  return mapTask(response);
}

export async function getTaskStats(request: AuthenticatedRequest): Promise<TaskStats> {
  return mapTaskStats(await request<unknown>('/tasks/stats'));
}

export async function updateTask(
  request: AuthenticatedRequest,
  taskId: string,
  etag: string,
  input: TaskUpdateInput,
): Promise<TaskUpdateResult> {
  const value: unknown = await request<unknown>(`/tasks/${encodeURIComponent(taskId)}`, {
    body: JSON.stringify(taskPayload(input)),
    headers: { 'If-Match': etag },
    method: 'PATCH',
  });
  if (!isRecord(value)) {
    throw new Error('Task API returned an invalid task representation.');
  }
  const nextTaskId = value.next_task_id;
  if (nextTaskId !== null && typeof nextTaskId !== 'string') {
    throw new Error('Task API returned an invalid task representation.');
  }
  return { nextTaskId, task: mapTask(value) };
}

export async function deleteTask(
  request: AuthenticatedRequest,
  taskId: string,
  etag: string,
): Promise<Task> {
  const response = await request<unknown>(`/tasks/${encodeURIComponent(taskId)}`, {
    headers: { 'If-Match': etag },
    method: 'DELETE',
  });
  return mapTask(response);
}

export async function restoreTask(
  request: AuthenticatedRequest,
  taskId: string,
  etag: string,
): Promise<Task> {
  const response = await request<unknown>(`/tasks/${encodeURIComponent(taskId)}/restore`, {
    headers: { 'If-Match': etag },
    method: 'POST',
  });
  return mapTask(response);
}
