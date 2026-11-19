import type { ComponentPropsWithoutRef } from 'react';
import { Link } from 'react-router-dom';

interface BrandProps extends ComponentPropsWithoutRef<'a'> {
  tone?: 'dark' | 'light';
}

export function Brand({ className = '', tone = 'light', ...props }: BrandProps) {
  const dark = tone === 'dark';
  return (
    <Link
      {...props}
      className={`inline-flex items-center gap-3 font-bold tracking-tight ${dark ? 'text-white' : 'text-slate-950'} ${className}`}
      to="/"
    >
      <span
        className={`grid size-10 place-items-center rounded-xl shadow-lg ${dark ? 'bg-white text-indigo-700 shadow-indigo-950/20' : 'bg-indigo-600 text-white shadow-indigo-200'}`}
        aria-hidden="true"
      >
        <svg aria-hidden="true" className="size-5" viewBox="0 0 24 24" fill="none">
          <path
            d="m7 12.5 3.2 3.2L17.5 8"
            stroke="currentColor"
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeWidth="2.5"
          />
        </svg>
      </span>
      <span className="text-xl">TaskFlow</span>
    </Link>
  );
}
