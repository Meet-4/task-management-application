import { useState } from 'react';

interface PasswordFieldProps {
  autoComplete: 'current-password' | 'new-password';
  describedBy?: string;
  id: string;
  minLength?: number;
  onChange: (value: string) => void;
  value: string;
}

export function PasswordField({
  autoComplete,
  describedBy,
  id,
  minLength,
  onChange,
  value,
}: PasswordFieldProps) {
  const [visible, setVisible] = useState(false);

  return (
    <div className="relative">
      <input
        aria-describedby={describedBy}
        autoComplete={autoComplete}
        className="min-h-12 w-full rounded-xl border border-slate-300 bg-white px-4 py-3 pr-20 text-base text-slate-950 shadow-sm transition placeholder:text-slate-400 hover:border-slate-400 focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
        id={id}
        maxLength={128}
        minLength={minLength}
        onChange={(event) => onChange(event.target.value)}
        required
        type={visible ? 'text' : 'password'}
        value={value}
      />
      <button
        aria-controls={id}
        aria-pressed={visible}
        className="absolute inset-y-0 right-0 min-w-16 px-3 text-sm font-bold text-indigo-700 hover:text-indigo-900 focus-visible:outline-2 focus-visible:outline-indigo-600"
        onClick={() => setVisible((current) => !current)}
        type="button"
      >
        {visible ? 'Hide' : 'Show'}
      </button>
    </div>
  );
}
