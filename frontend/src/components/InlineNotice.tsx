interface InlineNoticeProps {
  message: string;
  tone?: 'info' | 'success';
}

export function InlineNotice({ message, tone = 'info' }: InlineNoticeProps) {
  const palette =
    tone === 'success'
      ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
      : 'border-indigo-200 bg-indigo-50 text-indigo-900';

  return (
    <div
      aria-live="polite"
      className={`flex gap-3 rounded-xl border px-4 py-3 text-sm leading-6 ${palette}`}
      role="status"
    >
      <svg className="mt-0.5 size-5 shrink-0" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path
          d="m8 12 2.5 2.5L16 9m5 3a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z"
          stroke="currentColor"
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeWidth="2"
        />
      </svg>
      <span>{message}</span>
    </div>
  );
}
