import type { AuthenticatedRequest } from './tasks';

export interface Tag {
  id: string;
  ownerId: string;
  name: string;
  color: string;
  createdAt: string;
  updatedAt: string;
}

export interface TagList {
  items: Tag[];
}

export interface TagCreateInput {
  name: string;
  color?: string;
}

export interface TagUpdateInput {
  name?: string;
  color?: string;
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

function mapTag(value: unknown): Tag {
  if (
    !isRecord(value) ||
    typeof value.id !== 'string' ||
    typeof value.owner_id !== 'string' ||
    typeof value.name !== 'string' ||
    typeof value.color !== 'string' ||
    typeof value.created_at !== 'string' ||
    typeof value.updated_at !== 'string'
  ) {
    throw new Error('Task API returned an invalid tag representation.');
  }

  return {
    id: value.id,
    ownerId: value.owner_id,
    name: value.name,
    color: value.color,
    createdAt: value.created_at,
    updatedAt: value.updated_at,
  };
}

function mapTagList(value: unknown): TagList {
  if (!isRecord(value) || !Array.isArray(value.items)) {
    throw new Error('Task API returned an invalid tag list.');
  }

  return { items: value.items.map(mapTag) };
}

function tagPayload(input: TagCreateInput | TagUpdateInput): Record<string, unknown> {
  const payload: Record<string, unknown> = {};
  if (input.name !== undefined) payload.name = input.name;
  if (input.color !== undefined) payload.color = input.color;
  return payload;
}

export async function listTags(request: AuthenticatedRequest): Promise<TagList> {
  return mapTagList(await request<unknown>('/tags'));
}

export async function createTag(
  request: AuthenticatedRequest,
  input: TagCreateInput,
): Promise<Tag> {
  const response = await request<unknown>('/tags', {
    body: JSON.stringify(tagPayload(input)),
    method: 'POST',
  });
  return mapTag(response);
}

export async function updateTag(
  request: AuthenticatedRequest,
  tagId: string,
  input: TagUpdateInput,
): Promise<Tag> {
  const response = await request<unknown>(`/tags/${encodeURIComponent(tagId)}`, {
    body: JSON.stringify(tagPayload(input)),
    method: 'PATCH',
  });
  return mapTag(response);
}

export async function deleteTag(request: AuthenticatedRequest, tagId: string): Promise<void> {
  await request<null>(`/tags/${encodeURIComponent(tagId)}`, { method: 'DELETE' });
}

export async function listTaskTags(
  request: AuthenticatedRequest,
  taskId: string,
): Promise<TagList> {
  const response = await request<unknown>(`/tasks/${encodeURIComponent(taskId)}/tags`);
  return mapTagList(response);
}

export async function attachTagToTask(
  request: AuthenticatedRequest,
  taskId: string,
  tagId: string,
  etag: string,
): Promise<Tag> {
  const response = await request<unknown>(
    `/tasks/${encodeURIComponent(taskId)}/tags/${encodeURIComponent(tagId)}`,
    {
      headers: { 'If-Match': etag },
      method: 'PUT',
    },
  );
  return mapTag(response);
}

export async function detachTagFromTask(
  request: AuthenticatedRequest,
  taskId: string,
  tagId: string,
  etag: string,
): Promise<void> {
  await request<null>(`/tasks/${encodeURIComponent(taskId)}/tags/${encodeURIComponent(tagId)}`, {
    headers: { 'If-Match': etag },
    method: 'DELETE',
  });
}
