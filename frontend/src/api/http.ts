import { env } from '../config/env';

interface ValidationIssue {
  msg?: unknown;
}

export class ApiError extends Error {
  readonly status: number;
  readonly payload: unknown;
  readonly retryAfterSeconds: number | null;

  constructor(
    message: string,
    status: number,
    payload: unknown = null,
    retryAfterSeconds: number | null = null,
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.payload = payload;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

const MAX_RETRY_AFTER_SECONDS = 3_600;

export function parseRetryAfter(value: string | null, now = Date.now()): number | null {
  if (!value) {
    return null;
  }

  const trimmed = value.trim();
  let seconds: number;
  if (/^[0-9]+$/.test(trimmed)) {
    seconds = Number(trimmed);
  } else {
    const timestamp = Date.parse(trimmed);
    if (!Number.isFinite(timestamp)) {
      return null;
    }
    seconds = Math.ceil((timestamp - now) / 1_000);
  }

  if (!Number.isSafeInteger(seconds) || seconds <= 0) {
    return null;
  }
  return Math.min(seconds, MAX_RETRY_AFTER_SECONDS);
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

const messageFromPayload = (payload: unknown, fallback: string): string => {
  if (!isRecord(payload)) {
    return fallback;
  }

  if (typeof payload.detail === 'string') {
    return payload.detail;
  }

  if (Array.isArray(payload.detail)) {
    const issue = payload.detail.find(
      (item): item is ValidationIssue => isRecord(item) && typeof item.msg === 'string',
    );
    if (issue && typeof issue.msg === 'string') {
      return issue.msg;
    }
  }

  return fallback;
};

const readPayload = async (response: Response): Promise<unknown> => {
  if (response.status === 204) {
    return null;
  }

  const contentType = response.headers.get('content-type') ?? '';
  if (contentType.includes('application/json')) {
    try {
      return await response.json();
    } catch {
      return null;
    }
  }

  const text = await response.text();
  return text.length > 0 ? text : null;
};

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has('Content-Type') && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json');
  }

  const response = await fetch(`${env.apiBaseUrl}${path}`, {
    ...init,
    cache: 'no-store',
    credentials: 'include',
    headers,
  });
  const payload = await readPayload(response);

  if (!response.ok) {
    throw new ApiError(
      messageFromPayload(payload, `Request failed with status ${response.status}`),
      response.status,
      payload,
      parseRetryAfter(response.headers.get('retry-after')),
    );
  }

  return payload as T;
}

export function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  if (error instanceof TypeError) {
    return 'Unable to reach the server. Check your connection and try again.';
  }
  return error instanceof Error && error.message ? error.message : fallback;
}
