import type { Task } from '../api/tasks';
import {
  draftToCreateInput,
  draftToUpdateInput,
  dueFilterQuery,
  hasTaskChanges,
  isDueToday,
  isOverdue,
  isValidEmail,
  localDateTimeToIso,
  taskToDraft,
  toLocalDateTimeInput,
} from './taskUtils';

const task: Task = {
  assigneeEmail: null,
  assigneeId: null,
  createdAt: '2026-11-19T10:00:00Z',
  deletedAt: null,
  description: 'Original description',
  dueAt: '2027-01-15T04:00:00Z',
  etag: '"opaque"',
  id: 'task-id',
  ownerId: 'owner-id',
  priority: 'medium',
  remindMe: false,
  recurrence: 'none',
  status: 'todo',
  title: 'Original title',
  updatedAt: '2026-11-19T10:00:00Z',
  version: 1,
};

describe('task form conversion', () => {
  it('round-trips an API due date through a local datetime input', () => {
    const local = toLocalDateTimeInput(task.dueAt);
    expect(new Date(localDateTimeToIso(local) ?? '').getTime()).toBe(
      new Date(task.dueAt ?? '').getTime(),
    );
  });

  it('normalizes create fields and explicit null values', () => {
    expect(
      draftToCreateInput({
        assigneeEmail: '',
        description: '   ',
        dueAtLocal: '',
        priority: 'high',
        remindMe: false,
        recurrence: 'weekly',
        status: 'in_progress',
        title: '  Ship release  ',
      }),
    ).toEqual({
      description: null,
      dueAt: null,
      priority: 'high',
      recurrence: 'weekly',
      status: 'in_progress',
      title: 'Ship release',
    });
  });

  it('builds a minimal PATCH and sends null when optional fields are cleared', () => {
    const draft = taskToDraft(task);
    expect(hasTaskChanges(draftToUpdateInput(task, draft))).toBe(false);

    const update = draftToUpdateInput(task, {
      ...draft,
      description: ' ',
      dueAtLocal: '',
      title: '  Updated title ',
    });
    expect(update).toEqual({ description: null, dueAt: null, title: 'Updated title' });
  });

  it('includes recurrence only when the cadence changes', () => {
    const draft = taskToDraft(task);
    expect(draftToUpdateInput(task, { ...draft, recurrence: 'monthly' })).toEqual({
      recurrence: 'monthly',
    });
    expect(taskToDraft({ ...task, recurrence: 'daily' }).recurrence).toBe('daily');
  });

  it('preserves due-date seconds when an unrelated field changes', () => {
    const taskWithSeconds = { ...task, dueAt: '2027-01-15T04:00:23.456Z' };
    const draft = taskToDraft(taskWithSeconds);

    expect(draftToUpdateInput(taskWithSeconds, { ...draft, title: 'Updated title' })).toEqual({
      title: 'Updated title',
    });
  });

  it('rejects invalid local due dates', () => {
    expect(() => localDateTimeToIso('not-a-date')).toThrow(/valid due date/i);
  });

  it('omits remind_me by default and sends it only when it changes', () => {
    expect(draftToCreateInput({ ...taskToDraft(task), title: 'New task' })).not.toHaveProperty(
      'remindMe',
    );

    const update = draftToUpdateInput(task, { ...taskToDraft(task), remindMe: true });
    expect(update).toEqual({ remindMe: true });

    const unchanged = draftToUpdateInput(
      { ...task, remindMe: true },
      taskToDraft({ ...task, remindMe: true }),
    );
    expect(hasTaskChanges(unchanged)).toBe(false);
  });
});

describe('task date helpers', () => {
  it('builds local day and upcoming-week ISO bounds', () => {
    const now = new Date('2027-01-15T12:00:00');
    expect(dueFilterQuery('today', now).dueFrom).toBeDefined();
    expect(dueFilterQuery('today', now).dueTo).toBeDefined();
    expect(dueFilterQuery('week', now).dueTo).not.toBe(dueFilterQuery('today', now).dueTo);
    expect(dueFilterQuery('any', now)).toEqual({});
    expect(dueFilterQuery('overdue', now)).toEqual({ dueTo: now.toISOString() });
  });

  it('does not mark completed tasks overdue', () => {
    const now = new Date('2027-01-16T00:00:00Z');
    expect(isOverdue(task, now)).toBe(true);
    expect(isOverdue({ ...task, status: 'done' }, now)).toBe(false);
  });

  it('flags tasks due on the current local day', () => {
    const now = new Date('2027-01-15T18:30:00');
    const dueLaterToday = { ...task, dueAt: now.toISOString() };
    const dueTomorrow = { ...task, dueAt: new Date(now.getTime() + 48 * 3_600_000).toISOString() };
    const overdueToday = {
      ...task,
      dueAt: new Date(now.getTime() - 6 * 3_600_000).toISOString(),
    };

    expect(isDueToday(dueLaterToday, now)).toBe(true);
    expect(isDueToday(overdueToday, now)).toBe(true);
    expect(isDueToday(dueTomorrow, now)).toBe(false);
    expect(isDueToday({ ...dueLaterToday, status: 'done' }, now)).toBe(false);
    expect(isDueToday({ ...task, dueAt: null }, now)).toBe(false);
  });
});

describe('task assignee email', () => {
  it('accepts simple valid emails and rejects malformed ones', () => {
    expect(isValidEmail('person@example.io')).toBe(true);
    expect(isValidEmail(' Person@Example.IO ')).toBe(true);
    expect(isValidEmail('missing-at.example.io')).toBe(false);
    expect(isValidEmail('a@b')).toBe(false);
    expect(isValidEmail('   ')).toBe(false);
  });

  it('carries the assignee email into create payloads', () => {
    const draft = taskToDraft(task);
    expect(draft.assigneeEmail).toBe('');

    expect(draftToCreateInput({ ...draft, assigneeEmail: '  mate@example.io ' })).toMatchObject({
      assigneeEmail: 'mate@example.io',
    });
  });

  it('sends the assignment only when it changes for updates', () => {
    const assigned = { ...task, assigneeEmail: 'mate@example.io' };
    const draft = taskToDraft(assigned);
    expect(draft.assigneeEmail).toBe('mate@example.io');
    expect(hasTaskChanges(draftToUpdateInput(assigned, draft))).toBe(false);

    expect(
      draftToUpdateInput(assigned, { ...draft, assigneeEmail: 'other@example.io' }),
    ).toEqual({ assigneeEmail: 'other@example.io' });

    expect(draftToUpdateInput(assigned, { ...draft, assigneeEmail: '   ' })).toEqual({
      assigneeEmail: '',
    });
  });
});
