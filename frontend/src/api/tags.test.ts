import {
  attachTagToTask,
  createTag,
  deleteTag,
  detachTagFromTask,
  listTags,
  listTaskTags,
  updateTag,
} from './tags';
import type { AuthenticatedRequest } from './tasks';

const wireTag = {
  id: 'b2c3d4e5-0002-4002-8002-000000000002',
  owner_id: 'd628a701-dc00-465f-b81a-cea73cf40a40',
  name: 'Urgent',
  color: '#dc2626',
  created_at: '2026-11-20T08:00:00Z',
  updated_at: '2026-11-20T08:00:00Z',
} as const;

const taskEtag = '"task:c700475d-8f0a-4f06-b7de-bb1754c131f7:v1"';

type RequestMock = ReturnType<typeof vi.fn> & AuthenticatedRequest;

const requestMock = (): RequestMock => vi.fn() as unknown as RequestMock;

describe('Tag API adapter', () => {
  it('maps tag list responses to camelCase', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce({ items: [wireTag] });

    await expect(listTags(request)).resolves.toEqual({
      items: [
        {
          id: wireTag.id,
          ownerId: wireTag.owner_id,
          name: 'Urgent',
          color: '#dc2626',
          createdAt: wireTag.created_at,
          updatedAt: wireTag.updated_at,
        },
      ],
    });
    expect(request).toHaveBeenCalledWith('/tags');
  });

  it('creates a tag with a snake_case payload', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireTag);

    await createTag(request, { color: '#dc2626', name: 'Urgent' });

    expect(request).toHaveBeenCalledWith('/tags', {
      body: JSON.stringify({ name: 'Urgent', color: '#dc2626' }),
      method: 'POST',
    });
  });

  it('updates a tag without an If-Match precondition', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce({ ...wireTag, name: 'Critical' });

    await expect(updateTag(request, 'tag/1', { name: 'Critical' })).resolves.toMatchObject({
      name: 'Critical',
    });
    expect(request).toHaveBeenCalledWith('/tags/tag%2F1', {
      body: JSON.stringify({ name: 'Critical' }),
      method: 'PATCH',
    });
  });

  it('deletes a tag', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(null);

    await expect(deleteTag(request, wireTag.id)).resolves.toBeUndefined();
    expect(request).toHaveBeenCalledWith(`/tags/${wireTag.id}`, {
      method: 'DELETE',
    });
  });

  it('lists the tags attached to one task', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce({ items: [wireTag] });

    await expect(listTaskTags(request, 'task/1')).resolves.toMatchObject({
      items: [{ name: 'Urgent' }],
    });
    expect(request).toHaveBeenCalledWith('/tasks/task%2F1/tags');
  });

  it('attaches a tag with the exact If-Match validator', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireTag);

    await expect(attachTagToTask(request, 'task-1', wireTag.id, taskEtag)).resolves.toMatchObject({
      name: 'Urgent',
    });
    expect(request).toHaveBeenCalledWith(`/tasks/task-1/tags/${wireTag.id}`, {
      headers: { 'If-Match': taskEtag },
      method: 'PUT',
    });
  });

  it('detaches a tag with the exact If-Match validator', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(null);

    await expect(
      detachTagFromTask(request, 'task-1', wireTag.id, taskEtag),
    ).resolves.toBeUndefined();
    expect(request).toHaveBeenCalledWith(`/tasks/task-1/tags/${wireTag.id}`, {
      headers: { 'If-Match': taskEtag },
      method: 'DELETE',
    });
  });

  it('rejects malformed tag and list representations', async () => {
    const request = requestMock();
    request
      .mockResolvedValueOnce({ ...wireTag, color: 6 })
      .mockResolvedValueOnce({ items: 'nope' });

    await expect(listTags(request)).rejects.toThrow(/invalid tag/i);
    await expect(listTags(request)).rejects.toThrow(/invalid tag list/i);
  });
});
