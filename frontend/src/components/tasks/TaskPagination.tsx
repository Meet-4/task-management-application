interface TaskPaginationProps {
  onPageChange: (page: number) => void;
  page: number;
  pageSize: number;
  pages: number;
  total: number;
}

export function TaskPagination({
  onPageChange,
  page,
  pageSize,
  pages,
  total,
}: TaskPaginationProps) {
  if (total === 0) {
    return null;
  }
  const first = (page - 1) * pageSize + 1;
  const last = Math.min(page * pageSize, total);

  return (
    <nav
      className="mt-6 flex flex-col items-center justify-between gap-4 border-t border-slate-200 pt-6 sm:flex-row"
      aria-label="Task pages"
    >
      <p className="text-sm text-slate-600">
        Showing <span className="font-bold text-slate-900">{first}</span>–
        <span className="font-bold text-slate-900">{last}</span> of{' '}
        <span className="font-bold text-slate-900">{total}</span>
      </p>
      <div className="flex items-center gap-2">
        <button
          className="min-h-11 rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-bold text-slate-700 transition hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:opacity-45"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          type="button"
        >
          Previous
        </button>
        <span className="min-w-20 text-center text-sm font-semibold text-slate-600">
          Page {page} of {Math.max(1, pages)}
        </span>
        <button
          className="min-h-11 rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-bold text-slate-700 transition hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:opacity-45"
          disabled={pages === 0 || page >= pages}
          onClick={() => onPageChange(page + 1)}
          type="button"
        >
          Next
        </button>
      </div>
    </nav>
  );
}
