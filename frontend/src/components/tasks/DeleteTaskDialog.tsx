import { useEffect, useRef, useState } from 'react';

import type { Task } from '../../api/tasks';
import { errorMessage } from '../../api/http';
import { InlineAlert } from '../InlineAlert';

interface DeleteTaskDialogProps {
  onClose: () => void;
  onConfirm: () => Promise<void>;
  task: Task;
}

export function DeleteTaskDialog({ onClose, onConfirm, task }: DeleteTaskDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    dialog?.showModal();
    cancelRef.current?.focus();
    return () => {
      if (dialog?.open) {
        dialog.close();
      }
    };
  }, []);

  const close = () => {
    if (!deleting) {
      dialogRef.current?.close();
      onClose();
    }
  };

  const confirm = async () => {
    setDeleting(true);
    setError(null);
    try {
      await onConfirm();
      dialogRef.current?.close();
      onClose();
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to delete this task. Please try again.'));
      setDeleting(false);
    }
  };

  return (
    <dialog
      aria-labelledby="delete-task-title"
      className="m-auto w-[calc(100%-2rem)] max-w-md rounded-3xl border-0 bg-white p-0 text-slate-950 shadow-2xl backdrop:bg-slate-950/60"
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      ref={dialogRef}
    >
      <div className="p-6 sm:p-7">
        <span className="grid size-12 place-items-center rounded-2xl bg-rose-100 text-rose-700">
          <svg aria-hidden="true" className="size-6" viewBox="0 0 24 24" fill="none">
            <path
              d="M12 8v5m0 3h.01M10.2 4.8 3.4 17a2 2 0 0 0 1.8 3h13.6a2 2 0 0 0 1.8-3L13.8 4.8a2 2 0 0 0-3.6 0Z"
              stroke="currentColor"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth="1.8"
            />
          </svg>
        </span>
        <h2 className="mt-5 text-2xl font-bold tracking-tight" id="delete-task-title">
          Delete this task?
        </h2>
        <p className="mt-3 break-words text-base leading-7 text-slate-600">
          <span className="font-bold text-slate-900">{task.title}</span> will be removed from your
          list. You can undo this for 5 minutes from the dashboard.
        </p>
        {error ? (
          <div className="mt-5">
            <InlineAlert message={error} />
          </div>
        ) : null}
        <div className="mt-7 flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
          <button
            className="min-h-12 rounded-xl border border-slate-300 bg-white px-5 py-3 text-base font-bold text-slate-700 hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:opacity-50"
            disabled={deleting}
            onClick={close}
            ref={cancelRef}
            type="button"
          >
            Keep task
          </button>
          <button
            className="min-h-12 rounded-xl bg-rose-600 px-5 py-3 text-base font-bold text-white shadow-lg shadow-rose-200 hover:bg-rose-700 focus-visible:outline-2 focus-visible:outline-rose-600 disabled:cursor-not-allowed disabled:opacity-60"
            disabled={deleting}
            onClick={() => void confirm()}
            type="button"
          >
            {deleting ? 'Deleting…' : 'Delete task'}
          </button>
        </div>
      </div>
    </dialog>
  );
}
