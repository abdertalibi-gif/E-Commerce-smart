/**
 * Client HTTP modulaire connecté au backend Python (/api/v1).
 * Utilise par défaut le proxy Vite `/api/v1` (ou VITE_API_BASE_URL si défini).
 */

export interface ApiClientConfig {
  baseUrl: string;
  timeoutMs: number;
}

export const DEFAULT_API_CONFIG: ApiClientConfig = {
  baseUrl: import.meta.env.VITE_API_URL || import.meta.env.VITE_API_BASE_URL || '/api/v1',
  timeoutMs: 10000,
};

export class BackendConnectionError extends Error {
  status?: number;
  activeJobId?: number | null;
  constructor(message: string, status?: number, activeJobId?: number | null) {
    super(message);
    this.name = 'BackendConnectionError';
    this.status = status;
    this.activeJobId = activeJobId;
  }
}

export function normalizeBackendApiUrl(rawUrl?: string): string {
  const trimmed = (rawUrl || '').trim();
  if (!trimmed) return DEFAULT_API_CONFIG.baseUrl;

  if (/^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?(\/api\/v1)?\/?$/i.test(trimmed)) {
    return '/api/v1';
  }

  if (typeof window !== 'undefined') {
    const pageHost = window.location.hostname;
    const isRemotePage = pageHost !== 'localhost' && pageHost !== '127.0.0.1';
    if (isRemotePage && /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?(\/.*)?$/i.test(trimmed)) {
      return '/api/v1';
    }
  }

  return trimmed.replace(/\/+$/, '');
}

export async function apiRequest<T>(
  endpoint: string,
  options?: RequestInit,
  baseUrl: string = DEFAULT_API_CONFIG.baseUrl,
  timeoutMs: number = DEFAULT_API_CONFIG.timeoutMs
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const cleanBase = normalizeBackendApiUrl(baseUrl);
  const cleanEndpoint = endpoint.startsWith('/') ? endpoint : `/${endpoint}`;

  try {
    const response = await fetch(`${cleanBase}${cleanEndpoint}`, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...(options?.headers ?? {}),
      },
      signal: controller.signal,
    });

    if (!response.ok) {
      let detail = response.statusText;
      let activeJobId: number | null | undefined;
      try {
        const body = (await response.json()) as { detail?: string; active_job_id?: number | null };
        if (body?.detail) detail = body.detail;
        if (body?.active_job_id !== undefined) activeJobId = body.active_job_id;
      } catch {
        // ignore non-JSON error body
      }
      throw new BackendConnectionError(`HTTP ${response.status} — ${detail}`, response.status, activeJobId);
    }

    return (await response.json()) as T;
  } catch (err: unknown) {
    if (err instanceof BackendConnectionError) throw err;
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new BackendConnectionError(
        `Délai d'attente dépassé lors de la connexion au backend (${cleanBase}).`
      );
    }
    throw new BackendConnectionError(
      `Backend inaccessible sur ${cleanBase}. Vérifiez que le serveur est démarré.`
    );
  } finally {
    clearTimeout(timer);
  }
}

export async function apiBlobRequest(
  endpoint: string,
  options?: RequestInit,
  baseUrl: string = DEFAULT_API_CONFIG.baseUrl,
  timeoutMs: number = 60000
): Promise<{ blob: Blob; filename?: string }> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const cleanBase = normalizeBackendApiUrl(baseUrl);
  const cleanEndpoint = endpoint.startsWith('/') ? endpoint : `/${endpoint}`;

  try {
    const response = await fetch(`${cleanBase}${cleanEndpoint}`, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...(options?.headers ?? {}),
      },
      signal: controller.signal,
    });

    if (!response.ok) {
      let detail = response.statusText;
      try {
        const body = (await response.json()) as { detail?: string };
        if (body?.detail) detail = body.detail;
      } catch {
        // ignore non-JSON error body
      }
      throw new BackendConnectionError(`HTTP ${response.status} — ${detail}`);
    }

    const disposition = response.headers.get('content-disposition');
    let filename: string | undefined;
    if (disposition && disposition.includes('filename=')) {
      const match = disposition.match(/filename="?([^"]+)"?/);
      if (match && match[1]) filename = match[1];
    }

    const blob = await response.blob();
    return { blob, filename };
  } catch (err: unknown) {
    if (err instanceof BackendConnectionError) throw err;
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new BackendConnectionError(
        `Délai d'attente dépassé lors de la génération du rapport (${cleanBase}).`
      );
    }
    throw new BackendConnectionError(
      `Erreur de téléchargement du rapport (${cleanBase}).`
    );
  } finally {
    clearTimeout(timer);
  }
}
