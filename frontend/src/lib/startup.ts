/** Retry only callers that explicitly opt in (reads and credential checks). */
type Failure = {code?: string; response?: {status?: number; headers?: Record<string, unknown>}; config?: {url?: string; headers?: Record<string, unknown>}};

export class ServerUnavailableError extends Error {
  constructor() {super('The server is temporarily unavailable. Please try again shortly.');}
}

export function statusOf(error: unknown): number | undefined {
  return (error as Failure | null)?.response?.status;
}

export function shouldInvalidateSession(error: unknown, currentToken: string | null): boolean {
  const failure = error as Failure | null;
  const headers = failure?.config?.headers;
  const sent = headers?.Authorization ?? headers?.authorization;
  return Boolean(currentToken && statusOf(error) === 401 && sent === `Bearer ${currentToken}`
    && !/\/auth\/(?:login|signup|google)(?:[/?]|$)/.test(failure?.config?.url ?? ''));
}

export async function retryStartup<T>(request: (remainingMs: number) => Promise<T>, options: {
  onWait?: () => void; budgetMs?: number; now?: () => number; sleep?: (ms: number) => Promise<void>;
} = {}): Promise<T> {
  const now = options.now ?? Date.now;
  const sleep = options.sleep ?? (ms => new Promise(resolve => setTimeout(resolve, ms)));
  const deadline = now() + (options.budgetMs ?? 90000);
  for (let attempt = 0; attempt < 12; attempt++) {
    const remaining = deadline - now();
    if (remaining <= 0) throw new ServerUnavailableError();
    try {return await request(remaining);} catch (error) {
      const failure = error as Failure | null;
      const transient = [429, 502, 503, 504].includes(statusOf(error) ?? 0)
        || ['ERR_NETWORK', 'ECONNABORTED', 'ETIMEDOUT'].includes(failure?.code ?? '');
      if (!transient) throw error; // No retry for invalid credentials, cancellation or validation.
      if (attempt === 11) throw new ServerUnavailableError();
      let delay = Math.min(2000 * (attempt + 1), 10000);
      const retryAfter = failure?.response?.headers?.['retry-after'];
      if (retryAfter !== undefined) {
        const seconds = Number(retryAfter);
        const requested = Number.isFinite(seconds) ? seconds * 1000 : Date.parse(String(retryAfter)) - now();
        if (Number.isFinite(requested)) delay = Math.max(delay, requested);
      }
      if (delay >= deadline - now()) throw new ServerUnavailableError();
      options.onWait?.();
      await sleep(delay);
    }
  }
  throw new ServerUnavailableError();
}
