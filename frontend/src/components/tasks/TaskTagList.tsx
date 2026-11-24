import { useCallback, useEffect, useRef, useState } from 'react';

import { ApiError, errorMessage } from '../../api/http';
import {
  attachTagToTask,
  createTag,
  detachTagFromTask,
  type Tag,
  listTags,
  listTaskTags,
} from '../../api/tags';
import { type AuthenticatedRequest, getTask, type Task } from '../../api/tasks';

interface TaskTagListProps {
  onRequestRefreshed: (task: Task) => void;
  request: AuthenticatedRequest;
  task: Task;
}

const NEW_TAG_COLOR = '#6366f1';

export function TaskTagList({ onRequestRefreshed, request, task }: TaskTagListProps) {
  const [library, setLibrary] = useState<Tag[] | null>(null);
  const [attached, setAttached] = useState<Tag[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [newTagName, setNewTagName] = useState('');
  const [newTagColor, setNewTagColor] = useState(NEW_TAG_COLOR);
  const loadSequence = useRef(0);

  const reload = useCallback(async () => {
    const sequence = ++loadSequence.current;
    try {
      const [libraryResponse, attachedResponse] = await Promise.all([
        listTags(request),
        listTaskTags(request, task.id),
      ]);
      if (sequence === loadSequence.current) {
        setLibrary(libraryResponse.items);
        setAttached(attachedResponse.items);
        setError(null);
      }
    } catch (caught) {
      if (sequence === loadSequence.current) {
        setError(errorMessage(caught, 'Unable to load tags. Please try again.'));
      }
    }
  }, [request, task.id]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const refreshTask = async () => {
    const latest = await getTask(request, task.id);
    onRequestRefreshed(latest);
    return latest;
  };

  const withBusy = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (caught) {
      if (caught instanceof ApiError && (caught.status === 412 || caught.status === 404)) {
        try {
          await refreshTask();
          setError('This task changed. Reopened the latest version — try again.');
          return;
        } catch {
          setError(errorMessage(caught, 'Unable to update tags. Please try again.'));
          return;
        }
      }
      setError(errorMessage(caught, 'Unable to update tags. Please try again.'));
    } finally {
      setBusy(false);
    }
  };

  const attach = (tag: Tag) =>
    withBusy(async () => {
      await attachTagToTask(request, task.id, tag.id, task.etag);
      await reload();
      await refreshTask();
    });

  const detach = (tag: Tag) =>
    withBusy(async () => {
      await detachTagFromTask(request, task.id, tag.id, task.etag);
      await reload();
      await refreshTask();
    });

  const addTag = () =>
    withBusy(async () => {
      const name = newTagName.trim();
      if (!name) {
        return;
      }
      try {
        await createTag(request, { color: newTagColor, name });
      } catch (caught) {
        if (!(caught instanceof ApiError && caught.status === 409)) {
          throw caught;
        }
      }
      await reload();
      const libraryResponse = await listTags(request);
      const match = libraryResponse.items.find((tag) => tag.name === name);
      if (match) {
        await attachTagToTask(request, task.id, match.id, task.etag);
        await reload();
        await refreshTask();
      }
      setNewTagName('');
      setNewTagColor(NEW_TAG_COLOR);
    });

  const attachedIds = new Set(attached?.map((tag) => tag.id) ?? []);
  const attachable = library?.filter((tag) => !attachedIds.has(tag.id)) ?? [];

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
      <h4 className="text-sm font-bold text-slate-900">Tags</h4>

      {error ? (
        <p className="mt-2 text-sm text-rose-700" role="alert">
          {error}
        </p>
      ) : null}

      {attached === null || library === null ? (
        <p className="mt-2 text-sm text-slate-500">Loading tags…</p>
      ) : null}

      {attached !== null && attached.length > 0 ? (
        <ul className="mt-3 flex flex-wrap gap-2">
          {attached.map((tag) => (
            <li key={tag.id}>
              <span
                className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-bold text-white ring-1 ring-inset ring-slate-300"
                style={{ backgroundColor: tag.color }}
              >
                <span className="size-2 rounded-full bg-white/80" aria-hidden="true" />
                {tag.name}
                <button
                  aria-label={`Remove tag ${tag.name} from ${task.title}`}
                  className="rounded-full p-0.5 text-white/80 transition hover:bg-white/20 hover:text-white focus-visible:outline-2 focus-visible:outline-white disabled:cursor-wait"
                  disabled={busy}
                  onClick={() => void detach(tag)}
                  type="button"
                >
                  <svg aria-hidden="true" className="size-3.5" viewBox="0 0 24 24" fill="none">
                    <path
                      d="m7 7 10 10M17 7 7 17"
                      stroke="currentColor"
                      strokeLinecap="round"
                      strokeWidth="2.4"
                    />
                  </svg>
                </button>
              </span>
            </li>
          ))}
        </ul>
      ) : null}

      {attached !== null && attached.length === 0 ? (
        <p className="mt-2 text-sm text-slate-500">No tags on this task yet.</p>
      ) : null}

      {attachable.length > 0 ? (
        <div className="mt-3 flex flex-wrap gap-2">
          {attachable.map((tag) => (
            <button
              key={tag.id}
              className="inline-flex items-center gap-1.5 rounded-full border border-slate-300 bg-white px-2.5 py-1 text-xs font-bold text-slate-700 transition hover:border-slate-400 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-wait disabled:opacity-60"
              disabled={busy}
              onClick={() => void attach(tag)}
              type="button"
            >
              <span
                className="size-2 rounded-full"
                style={{ backgroundColor: tag.color }}
                aria-hidden="true"
              />
              Attach {tag.name}
            </button>
          ))}
        </div>
      ) : null}

      <form
        className="mt-3 flex flex-wrap items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          void addTag();
        }}
      >
        <input
          aria-label={`New tag name for ${task.title}`}
          className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus-visible:outline-2 focus-visible:outline-indigo-600"
          maxLength={50}
          onChange={(event) => setNewTagName(event.target.value)}
          placeholder="New tag name"
          type="text"
          value={newTagName}
        />
        <input
          aria-label={`New tag color for ${task.title}`}
          className="size-9 cursor-pointer rounded-lg border border-slate-300 bg-white focus-visible:outline-2 focus-visible:outline-indigo-600"
          onChange={(event) => setNewTagColor(event.target.value)}
          type="color"
          value={newTagColor}
        />
        <button
          className="min-h-9 rounded-lg bg-indigo-600 px-3 py-2 text-sm font-bold text-white transition hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-wait disabled:opacity-60"
          disabled={busy || newTagName.trim() === ''}
          type="submit"
        >
          Create & attach
        </button>
      </form>
    </div>
  );
}
