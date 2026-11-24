import { type FormEvent, useState } from 'react';
import { Link } from 'react-router-dom';

import { forgotPassword } from '../api/auth';
import { errorMessage } from '../api/http';
import { InlineAlert } from '../components/InlineAlert';
import { InlineNotice } from '../components/InlineNotice';
import { AuthLayout } from '../layouts/AuthLayout';

const GENERIC_SUCCESS =
  'If an account matches that email, password reset instructions are on the way.';

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await forgotPassword({ email: email.trim() });
      setSubmitted(true);
    } catch (caught) {
      setError(errorMessage(caught, 'Unable to request a password reset. Please try again.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthLayout>
      <p className="text-sm font-bold text-indigo-700">Account recovery</p>
      <h1 className="mt-2 text-3xl font-bold tracking-tight text-slate-950 sm:text-4xl">
        Reset your password
      </h1>
      <p className="mt-3 text-base leading-7 text-slate-600">
        Enter your account email. For privacy, the response is the same whether an account exists or
        not.
      </p>

      {submitted ? (
        <div className="mt-8 space-y-6">
          <InlineNotice message={GENERIC_SUCCESS} tone="success" />
          <Link
            className="flex min-h-12 w-full items-center justify-center rounded-xl bg-indigo-600 px-5 py-3 text-base font-bold text-white shadow-lg shadow-indigo-200 transition hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600"
            to="/login"
          >
            Return to sign in
          </Link>
        </div>
      ) : (
        <form className="mt-8 space-y-5" onSubmit={(event) => void submit(event)}>
          {error ? <InlineAlert message={error} /> : null}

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

          <button
            className="flex min-h-12 w-full items-center justify-center rounded-xl bg-indigo-600 px-5 py-3 text-base font-bold text-white shadow-lg shadow-indigo-200 transition hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:opacity-65"
            disabled={submitting}
            type="submit"
          >
            {submitting ? 'Sending instructions…' : 'Send reset instructions'}
          </button>
        </form>
      )}

      {!submitted ? (
        <p className="mt-7 text-center text-base text-slate-600">
          Remembered your password?{' '}
          <Link
            className="font-bold text-indigo-700 underline-offset-4 hover:underline"
            to="/login"
          >
            Sign in
          </Link>
        </p>
      ) : null}
    </AuthLayout>
  );
}
