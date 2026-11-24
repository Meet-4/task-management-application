import type { AuthenticatedRequest } from './tasks';

export interface Subtask {
  id: string;
  taskId: string;
  title: string;
  position: number;
  isDone: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface SubtaskList {
  items: Subtask[];
}

export interface SubtaskCreateInput {
  title: string;
  position?: number;
}

export interface SubtaskUpdateInput {
  title?: string;
  position?: number;
  isDone?: boolean;
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

const isNonNegativeInteger = (value: unknown): value is number =>
  typeof value === 'number' && Number.isInteger(value) && value >= 0;

function mapSubtask(value: unknown): Subtask {
  if (
    !isRecord(value) ||
    typeof value.id !== 'string' ||
    typeof value.task_id !== 'string' ||
    typeof value.title !== 'string' ||
    !isNonNegativeInteger(value.position) ||
    typeof value.is_done !== 'boolean' ||
    typeof value.created_at !== 'string' ||
    typeof value.updated_at !== 'string'
  ) {
    throw new Error('Task API returned an invalid subtask representation.');
  }

  return {
    id: value.id,
    taskId: value.task_id,
    title: value.title,
    position: value.position,
    isDone: value.is_done,
    createdAt: value.created_at,
    updatedAt: value.updated_at,
  };
}

function mapSubtaskList(value: unknown): SubtaskList {
  if (!isRecord(value) || !Array.isArray(value.items)) {
    throw new Error('Task API returned an invalid subtask list.');
  }

  return { items: value.items.map(mapSubtask) };
}

function subtaskPayload(input: SubtaskCreateInput | SubtaskUpdateInput): Record<string, unknown> {
  const payload: Record<string, unknown> = {};
  if (input.title !== undefined) payload.title = input.title;
  if (input.position !== undefined) payload.position = input.position;
  if ('isDone' in input && input.isDone !== undefined) payload.is_done = input.isDone;
  return payload;
}

export async function listSubtasks(
  request: AuthenticatedRequest,
  taskId: string,
): Promise<SubtaskList> {
  const response = await request<unknown>(`/tasks/${encodeURIComponent(taskId)}/subtasks`);
  return mapSubtaskList(response);
}

export async function createSubtask(
  request: AuthenticatedRequest,
  taskId: string,
  etag: string,
  input: SubtaskCreateInput,
): Promise<Subtask> {
  const response = await request<unknown>(`/tasks/${encodeURIComponent(taskId)}/subtasks`, {
    body: JSON.stringify(subtaskPayload(input)),
    headers: { 'If-Match': etag },
    method: 'POST',
  });
  return mapSubtask(response);
}

export async function updateSubtask(
  request: AuthenticatedRequest,
  taskId: string,
  subtaskId: string,
  etag: string,
  input: SubtaskUpdateInput,
): Promise<Subtask> {
  const response = await request<unknown>(
    `/tasks/${encodeURIComponent(taskId)}/subtasks/${encodeURIComponent(subtaskId)}`,
    {
      body: JSON.stringify(subtaskPayload(input)),
      headers: { 'If-Match': etag },
      method: 'PATCH',
    },
  );
  return mapSubtask(response);
}

export async function deleteSubtask(
  request: AuthenticatedRequest,
  taskId: string,
  subtaskId: string,
  etag: string,
): Promise<void> {
  await request<null>(
    `/tasks/${encodeURIComponent(taskId)}/subtasks/${encodeURIComponent(subtaskId)}`,
    {
      headers: { 'If-Match': etag },
      method: 'DELETE',
    },
  );
}
