import { type FormEvent, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';

import { ApiError, errorMessage } from '../api/http';
import { useAuth } from '../auth/AuthContext';
import { InlineAlert } from '../components/InlineAlert';
import { PasswordField } from '../components/PasswordField';
import { AuthLayout } from '../layouts/AuthLayout';

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [displayName, setDisplayName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retryAfter, setRetryAfter] = useState(0);

  useEffect(() => {
    if (retryAfter <= 0) {
      return;
    }
    const timer = window.setTimeout(
      () => setRetryAfter((seconds) => Math.max(0, seconds - 1)),
      1_000,
    );
    return () => window.clearTimeout(timer);
  }, [retryAfter]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await register({ displayName: displayName.trim(), email: email.trim(), password });
      navigate('/app', { replace: true });
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to create your account. Please try again.'));
      if (caught instanceof ApiError && caught.status === 429 && caught.retryAfterSeconds) {
        setRetryAfter(caught.retryAfterSeconds);
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthLayout>
      <p className="text-sm font-bold text-indigo-700">Get started</p>
      <h1 className="mt-2 text-3xl font-bold tracking-tight text-slate-950 sm:text-4xl">
        Create your TaskFlow account
      </h1>
      <p className="mt-3 text-base leading-7 text-slate-600">
        Build a focused workspace for the tasks that matter.
      </p>

      <form className="mt-8 space-y-5" onSubmit={(event) => void submit(event)}>
        {error ? <InlineAlert message={error} /> : null}

        <div>
          <label className="mb-2 block text-sm font-bold text-slate-800" htmlFor="display-name">
            Display name
          </label>
          <input
            autoComplete="name"
            className="min-h-12 w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-base text-slate-950 shadow-sm transition placeholder:text-slate-400 hover:border-slate-400 focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
            id="display-name"
            maxLength={100}
            onChange={(event) => setDisplayName(event.target.value)}
            placeholder="Alex Morgan"
            required
            type="text"
            value={displayName}
          />
        </div>

        <div>
          <label className="mb-2 block text-sm font-bold text-slate-800" htmlFor="email">
            Email address
          </label>
          <input
            autoComplete="email"
            className="min-h-12 w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-base text-slate-950 shadow-sm transition placeholder:text-slate-400 hover:border-slate-400 focus:border-indigo-600 focus:outline-none focus:ring-4 focus:ring-indigo-100"
            id="email"
            maxLength={320}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="you@example.com"
            required
            type="email"
            value={email}
          />
        </div>

        <div>
          <label className="mb-2 block text-sm font-bold text-slate-800" htmlFor="password">
            Password
          </label>
          <PasswordField
            autoComplete="new-password"
            describedBy="password-help"
            id="password"
            minLength={15}
            onChange={setPassword}
            value={password}
          />
          <p className="mt-2 text-sm leading-6 text-slate-500" id="password-help">
            Use at least 15 characters. Spaces and Unicode are welcome.
          </p>
        </div>

        <button
          className="flex min-h-12 w-full items-center justify-center rounded-xl bg-indigo-600 px-5 py-3 text-base font-bold text-white shadow-lg shadow-indigo-200 transition hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:opacity-65"
          disabled={submitting || retryAfter > 0}
          type="submit"
        >
          {submitting
            ? 'Creating account…'
            : retryAfter > 0
              ? `Try again in ${retryAfter}s`
              : 'Create account'}
        </button>
      </form>

      <p className="mt-7 text-center text-base text-slate-600">
        Already have an account?{' '}
        <Link className="font-bold text-indigo-700 underline-offset-4 hover:underline" to="/login">
          Sign in
        </Link>
      </p>
    </AuthLayout>
  );
}
