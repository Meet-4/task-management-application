import type { ReactNode } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';

import { useAuth } from './auth/AuthContext';
import { Brand } from './components/Brand';
import { ForgotPasswordPage } from './pages/ForgotPasswordPage';
import { LoginPage } from './pages/LoginPage';
import { RegisterPage } from './pages/RegisterPage';
import { ResetPasswordPage } from './pages/ResetPasswordPage';
import { SecuritySettingsPage } from './pages/SecuritySettingsPage';
import { SharedTasksPage } from './pages/SharedTasksPage';
import { TaskCalendarPage } from './pages/TaskCalendarPage';
import { TaskDashboardPage } from './pages/TaskDashboardPage';
import { TaskStatsPage } from './pages/TaskStatsPage';

function SessionBoundary({ children }: { children: ReactNode }) {
  const { retrySession, status } = useAuth();

  if (status === 'loading') {
    return (
      <main className="grid min-h-svh place-items-center bg-slate-950 px-6 text-white">
        <div className="text-center" role="status" aria-live="polite">
          <span className="mx-auto block size-9 animate-spin rounded-full border-2 border-white/20 border-t-white" />
          <p className="mt-5 text-base font-medium">Restoring your workspace…</p>
        </div>
      </main>
    );
  }

  if (status === 'error') {
    return (
      <main className="grid min-h-svh place-items-center bg-slate-100 px-5 py-12">
        <section className="w-full max-w-md rounded-3xl border border-slate-200 bg-white p-8 text-center shadow-xl shadow-slate-200/70">
          <Brand className="justify-center" />
          <p className="mt-8 text-xs font-bold uppercase tracking-[0.18em] text-rose-600">
            Connection interrupted
          </p>
          <h1 className="mt-3 text-2xl font-bold tracking-tight text-slate-950">
            We could not restore your session.
          </h1>
          <p className="mt-3 text-base leading-7 text-slate-600">
            Check that the API is running, then try again. Your credentials have not been stored in
            this browser.
          </p>
          <button
            className="mt-7 min-h-12 w-full rounded-xl bg-indigo-600 px-5 py-3 text-base font-bold text-white shadow-lg shadow-indigo-200 transition hover:bg-indigo-700 focus-visible:outline-2 focus-visible:outline-indigo-600"
            onClick={() => void retrySession()}
            type="button"
          >
            Try again
          </button>
        </section>
      </main>
    );
  }

  return children;
}

function PublicOnly({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  return user ? <Navigate replace to="/app" /> : children;
}

function Protected({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const location = useLocation();

  return user ? children : <Navigate replace state={{ from: location.pathname }} to="/login" />;
}

function HomeRedirect() {
  const { user } = useAuth();
  return <Navigate replace to={user ? '/app' : '/login'} />;
}

export function App() {
  return (
    <SessionBoundary>
      <Routes>
        <Route path="/" element={<HomeRedirect />} />
        <Route
          path="/login"
          element={
            <PublicOnly>
              <LoginPage />
            </PublicOnly>
          }
        />
        <Route
          path="/register"
          element={
            <PublicOnly>
              <RegisterPage />
            </PublicOnly>
          }
        />
        <Route
          path="/forgot-password"
          element={
            <PublicOnly>
              <ForgotPasswordPage />
            </PublicOnly>
          }
        />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route
          path="/app"
          element={
            <Protected>
              <TaskDashboardPage />
            </Protected>
          }
        />
        <Route
          path="/shared"
          element={
            <Protected>
              <SharedTasksPage />
            </Protected>
          }
        />
        <Route
          path="/calendar"
          element={
            <Protected>
              <TaskCalendarPage />
            </Protected>
          }
        />
        <Route
          path="/stats"
          element={
            <Protected>
              <TaskStatsPage />
            </Protected>
          }
        />
        <Route
          path="/settings/security"
          element={
            <Protected>
              <SecuritySettingsPage />
            </Protected>
          }
        />
        <Route path="*" element={<Navigate replace to="/" />} />
      </Routes>
    </SessionBoundary>
  );
}
