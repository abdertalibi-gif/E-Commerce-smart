/**
 * Synchronisation live des données.
 *
 * Un poller unique interroge `/live/version` toutes les 5 secondes. Le backend
 * calcule une empreinte des tables réellement modifiées (produits, prix, avis,
 * jobs de scraping, résultats ML). Dès que l'empreinte change, un événement
 * global est émis : tous les hooks `useAsyncData` rechargent alors leurs
 * données automatiquement, sans action ni rechargement de page.
 */

import { useEffect, useState } from 'react';
import { DEFAULT_API_CONFIG, normalizeBackendApiUrl } from './apiClient';

export const LIVE_DATA_EVENT = 'sei:data-changed';
export const LIVE_STATUS_EVENT = 'sei:live-status';

export const LIVE_POLL_INTERVAL_MS = 5000;

export interface LiveVersionResponse {
  fingerprint: string;
  database: string;
  server_time: string;
  changes: Record<string, unknown>;
}

export interface LiveStatusDetail {
  online: boolean;
  lastChangeAt: string | null;
}

export interface LiveSyncState {
  online: boolean;
  lastChangeAt: string | null;
  revision: number;
}

let started = false;
let timer: number | null = null;
let inFlight = false;
let online = true;
let lastFingerprint: string | null = null;
let lastChangeAt: string | null = null;

function resolveLiveBaseUrl(): string {
  if (typeof window === 'undefined') return DEFAULT_API_CONFIG.baseUrl;
  try {
    const raw = window.localStorage.getItem('sei_prefs');
    if (raw) {
      const prefs = JSON.parse(raw) as { backendApiUrl?: string };
      if (prefs.backendApiUrl) {
        return normalizeBackendApiUrl(prefs.backendApiUrl);
      }
    }
  } catch {
    // préférences illisibles : on garde l'URL par défaut
  }
  return DEFAULT_API_CONFIG.baseUrl;
}

function emitStatus(): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(
    new CustomEvent<LiveStatusDetail>(LIVE_STATUS_EVENT, {
      detail: { online, lastChangeAt },
    })
  );
}

function emitDataChange(payload: LiveVersionResponse): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent<LiveVersionResponse>(LIVE_DATA_EVENT, { detail: payload }));
}

async function checkOnce(): Promise<void> {
  if (inFlight || typeof window === 'undefined') return;
  inFlight = true;
  try {
    const response = await fetch(`${resolveLiveBaseUrl()}/live/version`, {
      headers: { Accept: 'application/json' },
      cache: 'no-store',
    });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const payload = (await response.json()) as LiveVersionResponse;

    if (lastFingerprint === null) {
      // Premier appel : on mémorise l'état courant comme référence.
      lastFingerprint = payload.fingerprint;
    } else if (payload.fingerprint !== lastFingerprint) {
      lastFingerprint = payload.fingerprint;
      lastChangeAt = payload.server_time;
      emitDataChange(payload);
    }

    if (!online) {
      // Retour en ligne : on resynchronise immédiatement l'interface.
      online = true;
      if (lastChangeAt === null) {
        lastChangeAt = payload.server_time;
      }
      emitDataChange(payload);
    }
    emitStatus();
  } catch {
    if (online) {
      online = false;
      emitStatus();
    }
  } finally {
    inFlight = false;
  }
}

function scheduleNext(): void {
  if (typeof window === 'undefined') return;
  if (timer !== null) {
    window.clearTimeout(timer);
  }
  timer = window.setTimeout(() => {
    if (document.visibilityState === 'visible') {
      void checkOnce();
    }
    scheduleNext();
  }, LIVE_POLL_INTERVAL_MS);
}

/** Démarre le poller global une seule fois, quel que soit le nombre de pages. */
export function ensureLiveSyncStarted(): void {
  if (started || typeof window === 'undefined') return;
  started = true;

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

export function getLiveSnapshot(): { online: boolean; lastChangeAt: string | null } {
  return { online, lastChangeAt };
}

/** État réactif de la synchronisation (utilisé par l'indicateur LIVE). */
export function useLiveSyncState(): LiveSyncState {
  const [state, setState] = useState<LiveSyncState>(() => ({
    online: getLiveSnapshot().online,
    lastChangeAt: getLiveSnapshot().lastChangeAt,
    revision: 0,
  }));

  useEffect(() => {
    ensureLiveSyncStarted();

    const handleStatus = (event: Event) => {
      const detail = (event as CustomEvent<LiveStatusDetail>).detail;
      setState((prev) => ({ ...prev, online: detail.online, lastChangeAt: detail.lastChangeAt }));
    };
    const handleData = (event: Event) => {
      const detail = (event as CustomEvent<LiveVersionResponse>).detail;
      setState((prev) => ({
        ...prev,
        online: true,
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
