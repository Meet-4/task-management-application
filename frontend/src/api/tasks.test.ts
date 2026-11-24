import {
  type AuthenticatedRequest,
  createTask,
  deleteTask,
  getTask,
  listTasks,
  restoreTask,
  taskQueryString,
  updateTask,
} from './tasks';

const wireTask = {
  id: 'c700475d-8f0a-4f06-b7de-bb1754c131f7',
  owner_id: 'd628a701-dc00-465f-b81a-cea73cf40a40',
  title: 'Prepare release',
  description: null,
  status: 'todo',
  priority: 'high',
  due_at: '2027-01-15T04:00:00Z',
  deleted_at: null,
  remind_me: false,
  version: 1,
  created_at: '2026-11-19T10:00:00Z',
  updated_at: '2026-11-19T10:00:00Z',
  etag: '"task:c700475d-8f0a-4f06-b7de-bb1754c131f7:v1"',
} as const;

type RequestMock = ReturnType<typeof vi.fn> & AuthenticatedRequest;

const requestMock = (): RequestMock => vi.fn() as unknown as RequestMock;

describe('taskQueryString', () => {
  it('serializes supported filters with API field names and URL encoding', () => {
    const result = taskQueryString({
      status: 'in_progress',
      priority: 'high',
      dueFrom: '2027-01-01T00:00:00+05:30',
      dueTo: '2027-02-01T00:00:00Z',
      search: '  100% review  ',
      page: 2,
      pageSize: 50,
      sortBy: 'due_at',
      sortOrder: 'asc',
    });
    const parameters = new URLSearchParams(result);

    expect(Object.fromEntries(parameters)).toEqual({
      status: 'in_progress',
      priority: 'high',
      due_from: '2027-01-01T00:00:00+05:30',
      due_to: '2027-02-01T00:00:00Z',
      search: '100% review',
      page: '2',
      page_size: '50',
      sort_by: 'due_at',
      sort_order: 'asc',
    });
  });

  it('omits undefined values and blank searches', () => {
    expect(taskQueryString({ search: '   ' })).toBe('');
  });
});

describe('Task API adapter', () => {
  it('maps paginated task list responses to camelCase', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce({
      items: [wireTask],
      total: 1,
      page: 1,
      page_size: 20,
      pages: 1,
    });

    await expect(listTasks(request, { status: 'todo', page: 1 })).resolves.toEqual({
      items: [
        {
          id: wireTask.id,
          ownerId: wireTask.owner_id,
          title: wireTask.title,
          description: null,
          status: 'todo',
          priority: 'high',
          dueAt: wireTask.due_at,
          deletedAt: null,
          remindMe: false,
          version: 1,
          createdAt: wireTask.created_at,
          updatedAt: wireTask.updated_at,
          etag: wireTask.etag,
        },
      ],
      total: 1,
      page: 1,
      pageSize: 20,
      pages: 1,
    });
    expect(request).toHaveBeenCalledWith('/tasks?status=todo&page=1');
  });

  it('requests and maps one encoded task identifier', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireTask);

    await expect(getTask(request, 'task/id')).resolves.toMatchObject({
      ownerId: wireTask.owner_id,
      dueAt: wireTask.due_at,
    });
    expect(request).toHaveBeenCalledWith('/tasks/task%2Fid');
  });

  it('maps create fields and preserves explicit nulls', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireTask);

    await createTask(request, {
      title: 'Prepare release',
      description: null,
      status: 'todo',
      priority: 'high',
      dueAt: null,
    });

    expect(request).toHaveBeenCalledWith('/tasks', {
      body: JSON.stringify({
        title: 'Prepare release',
        description: null,
        status: 'todo',
        priority: 'high',
        due_at: null,
      }),
      method: 'POST',
    });
  });

  it('sends an exact If-Match validator for partial updates', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce({ ...wireTask, status: 'done', version: 2 });

    await expect(
      updateTask(request, wireTask.id, wireTask.etag, { status: 'done', description: null }),
    ).resolves.toMatchObject({ status: 'done', version: 2 });
    expect(request).toHaveBeenCalledWith(`/tasks/${wireTask.id}`, {
      body: JSON.stringify({ description: null, status: 'done' }),
      headers: { 'If-Match': wireTask.etag },
      method: 'PATCH',
    });
  });

  it('sends an exact If-Match validator for deletion and maps the deleted task', async () => {
    const request = requestMock();
    const deleted = {
      ...wireTask,
      deleted_at: '2026-11-20T12:00:00Z',
      remind_me: true,
      version: 2,
      etag: '"task:c700475d-8f0a-4f06-b7de-bb1754c131f7:v2"',
    };
    request.mockResolvedValueOnce(deleted);

    await expect(deleteTask(request, wireTask.id, wireTask.etag)).resolves.toMatchObject({
      deletedAt: deleted.deleted_at,
      remindMe: true,
      version: 2,
      etag: deleted.etag,
    });
    expect(request).toHaveBeenCalledWith(`/tasks/${wireTask.id}`, {
      headers: { 'If-Match': wireTask.etag },
      method: 'DELETE',
    });
  });

  it('restores a deleted task with the deleted representation ETag', async () => {
    const request = requestMock();
    const deletedEtag = '"task:c700475d-8f0a-4f06-b7de-bb1754c131f7:v2"';
    const restored = {
      ...wireTask,
      deleted_at: null,
      remind_me: true,
      version: 3,
      etag: '"task:c700475d-8f0a-4f06-b7de-bb1754c131f7:v3"',
    };
    request.mockResolvedValueOnce(restored);

    await expect(restoreTask(request, wireTask.id, deletedEtag)).resolves.toMatchObject({
      deletedAt: null,
      remindMe: true,
      version: 3,
    });
    expect(request).toHaveBeenCalledWith(`/tasks/${wireTask.id}/restore`, {
      headers: { 'If-Match': deletedEtag },
      method: 'POST',
    });
  });

  it('encodes task identifiers in the restore path', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireTask);

    await expect(restoreTask(request, 'task/id', wireTask.etag)).resolves.toBeDefined();
    expect(request).toHaveBeenCalledWith('/tasks/task%2Fid/restore', {
      headers: { 'If-Match': wireTask.etag },
      method: 'POST',
    });
  });

  it('sends remind_me when a create opts into reminders', async () => {
    const request = requestMock();
    request.mockResolvedValueOnce(wireTask);

    await createTask(request, {
      title: 'Prepare release',
      remindMe: true,
    });

    expect(request).toHaveBeenCalledWith('/tasks', {
      body: JSON.stringify({ title: 'Prepare release', remind_me: true }),
      method: 'POST',
    });
  });

  it('rejects malformed task and list representations', async () => {
    const request = requestMock();
    request
      .mockResolvedValueOnce({ ...wireTask, status: 'invalid' })
      .mockResolvedValueOnce({ items: [], total: -1, page: 1, page_size: 20, pages: 0 });

    await expect(getTask(request, wireTask.id)).rejects.toThrow(/invalid task representation/i);
    await expect(listTasks(request)).rejects.toThrow(/invalid task list/i);
  });
});
