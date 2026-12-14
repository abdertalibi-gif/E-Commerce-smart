/**
 * Synchronisation live des données (indépendante du scheduler de scraping backend).
 *
 * Un poller unique interroge `/live/version` à fréquence configurable (défaut 30 s).
 * Tant que l'empreinte SQL ne change pas, aucune requête lourde n'est relancée.
 * En cas de modification détectée, les hooks `useAsyncData` rechargent silencieusement
 * sans perdre les filtres, la pagination ni l'état de l'interface.
 */

import { useEffect, useState } from 'react';
import { DEFAULT_API_CONFIG, normalizeBackendApiUrl } from './apiClient';

export const LIVE_DATA_EVENT = 'sei:data-changed';
export const LIVE_STATUS_EVENT = 'sei:live-status';

export const DEFAULT_LIVE_POLL_INTERVAL_MS = 30000;
export const LIVE_POLL_INTERVAL_MS = DEFAULT_LIVE_POLL_INTERVAL_MS;

export interface LiveVersionResponse {
  fingerprint: string;
  database: string;
  server_time: string;
  changes: Record<string, unknown>;
}

export interface LiveStatusDetail {
  online: boolean;
  syncing: boolean;
  lastSyncAt: string | null;
  lastChangeAt: string | null;
  pollIntervalMs: number;
  error: string | null;
}

export interface LiveSyncState extends LiveStatusDetail {
  revision: number;
}

let started = false;
let timer: number | null = null;
let inFlight = false;
let online = true;
let syncing = false;
let lastFingerprint: string | null = null;
let lastSyncAt: string | null = null;
let lastChangeAt: string | null = null;
let lastError: string | null = null;
let activePollIntervalMs = DEFAULT_LIVE_POLL_INTERVAL_MS;

function resolvePreferences(): { baseUrl: string; pollMs: number } {
  if (typeof window === 'undefined') {
    return { baseUrl: DEFAULT_API_CONFIG.baseUrl, pollMs: activePollIntervalMs };
  }
  try {
    const raw = window.localStorage.getItem('sei_prefs');
    if (raw) {
      const prefs = JSON.parse(raw) as { backendApiUrl?: string; refreshIntervalSec?: number };
      const baseUrl = prefs.backendApiUrl
        ? normalizeBackendApiUrl(prefs.backendApiUrl)
        : DEFAULT_API_CONFIG.baseUrl;
      const sec = Number(prefs.refreshIntervalSec);
      const pollMs =
        Number.isFinite(sec) && sec >= 10 && sec <= 300
          ? Math.round(sec * 1000)
          : activePollIntervalMs;
      return { baseUrl, pollMs };
    }
  } catch {
    // préférences illisibles
  }
  return { baseUrl: DEFAULT_API_CONFIG.baseUrl, pollMs: activePollIntervalMs };
}

function emitStatus(): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(
    new CustomEvent<LiveStatusDetail>(LIVE_STATUS_EVENT, {
      detail: {
        online,
        syncing,
        lastSyncAt,
        lastChangeAt,
        pollIntervalMs: activePollIntervalMs,
        error: lastError,
      },
    })
  );
}

function emitDataChange(payload: LiveVersionResponse): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent<LiveVersionResponse>(LIVE_DATA_EVENT, { detail: payload }));
}

export async function checkOnce(): Promise<void> {
  if (inFlight || typeof window === 'undefined') return;
  inFlight = true;
  syncing = true;
  emitStatus();

  const { baseUrl, pollMs } = resolvePreferences();
  activePollIntervalMs = pollMs;

  try {
    const response = await fetch(`${baseUrl}/live/version`, {
      headers: { Accept: 'application/json' },
      cache: 'no-store',
    });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const payload = (await response.json()) as LiveVersionResponse;
    lastSyncAt = payload.server_time;
    lastError = null;

    if (lastFingerprint === null) {
      lastFingerprint = payload.fingerprint;
    } else if (payload.fingerprint !== lastFingerprint) {
      lastFingerprint = payload.fingerprint;
      lastChangeAt = payload.server_time;
      emitDataChange(payload);
    }

    if (!online) {
      online = true;
      if (lastChangeAt === null) {
        lastChangeAt = payload.server_time;
      }
      emitDataChange(payload);
    }
  } catch (err) {
    online = false;
    lastError = err instanceof Error ? err.message : 'Erreur de connexion';
  } finally {
    inFlight = false;
    syncing = false;
    emitStatus();
  }
}

function scheduleNext(): void {
  if (typeof window === 'undefined') return;
  if (timer !== null) {
    window.clearTimeout(timer);
  }
  const { pollMs } = resolvePreferences();
  activePollIntervalMs = pollMs;
  timer = window.setTimeout(() => {
    if (document.visibilityState === 'visible') {
      void checkOnce();
    }
    scheduleNext();
  }, activePollIntervalMs);
}

export function setLivePollIntervalSeconds(seconds: number): void {
  const clampedSec = Math.max(10, Math.min(300, Math.round(seconds || 30)));
  activePollIntervalMs = clampedSec * 1000;
  if (started) {
    scheduleNext();
  }
  emitStatus();
}

/** Démarre le poller global une seule fois, quel que soit le nombre de pages. */
export function ensureLiveSyncStarted(): void {
  if (started || typeof window === 'undefined') return;
  started = true;
  activePollIntervalMs = resolvePreferences().pollMs;

  void checkOnce();
  scheduleNext();

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') {
      void checkOnce();
    }
  });

  window.addEventListener('online', () => {
    void checkOnce();
  });
}

export function getLiveSnapshot(): LiveStatusDetail {
  return {
    online,
    syncing,
    lastSyncAt,
    lastChangeAt,
    pollIntervalMs: activePollIntervalMs,
    error: lastError,
  };
}

/** État réactif de la synchronisation (utilisé par l'indicateur LIVE). */
export function useLiveSyncState(): LiveSyncState {
  const [state, setState] = useState<LiveSyncState>(() => ({
    ...getLiveSnapshot(),
    revision: 0,
  }));

  useEffect(() => {
    ensureLiveSyncStarted();

    const handleStatus = (event: Event) => {
      const detail = (event as CustomEvent<LiveStatusDetail>).detail;
      setState((prev) => ({ ...prev, ...detail }));
    };
    const handleData = (event: Event) => {
      const detail = (event as CustomEvent<LiveVersionResponse>).detail;
      setState((prev) => ({
        ...prev,
        online: true,
        error: null,
        lastSyncAt: detail.server_time,
        lastChangeAt: detail.server_time,
        revision: prev.revision + 1,
      }));
    };

    window.addEventListener(LIVE_STATUS_EVENT, handleStatus);
    window.addEventListener(LIVE_DATA_EVENT, handleData);
    return () => {
      window.removeEventListener(LIVE_STATUS_EVENT, handleStatus);
      window.removeEventListener(LIVE_DATA_EVENT, handleData);
    };
  }, []);

  return state;
}

/** Compteur incrémenté à chaque changement de données (dépendance d'effet). */
export function useLiveRevision(): number {
  return useLiveSyncState().revision;
}
