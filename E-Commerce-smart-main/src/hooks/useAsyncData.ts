import { useCallback, useEffect, useRef, useState } from 'react';
import { LIVE_DATA_EVENT, ensureLiveSyncStarted } from '../services/liveSync';

export interface AsyncState<T> {
  data: T | null;
  loading: boolean;
  refreshing: boolean;
  error: string | null;
  reload: () => void;
}

export function useAsyncData<T>(fetcher: () => Promise<T>, deps: unknown[] = []): AsyncState<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [trigger, setTrigger] = useState<number>(0);
  const hasDataRef = useRef<boolean>(false);

  const reload = useCallback(() => {
    setError(null);
    setTrigger((prev) => prev + 1);
  }, []);

  // Recharge automatiquement les données dès que le backend signale un changement.
  useEffect(() => {
    ensureLiveSyncStarted();
    const handleLiveData = () => reload();
    window.addEventListener(LIVE_DATA_EVENT, handleLiveData);
    return () => window.removeEventListener(LIVE_DATA_EVENT, handleLiveData);
  }, [reload]);

  useEffect(() => {
    let active = true;
    // Préserver les données/filtres existants lors des rafraîchissements automatiques
    if (hasDataRef.current) {
      setRefreshing(true);
    } else {
      setLoading(true);
    }
    setError(null);

    fetcher()
      .then((res) => {
        if (!active) return;
        hasDataRef.current = true;
        setData(res);
        setLoading(false);
        setRefreshing(false);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Erreur inattendue');
        setLoading(false);
        setRefreshing(false);
      });

    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, trigger]);

  return { data, loading, refreshing, error, reload };
}

export function usePersistedState<T>(key: string, initialValue: T) {
  const [state, setState] = useState<T>(() => {
    try {
      const saved = window.localStorage.getItem(key);
      return saved ? (JSON.parse(saved) as T) : initialValue;
    } catch {
      return initialValue;
    }
  });

  useEffect(() => {
    try {
      window.localStorage.setItem(key, JSON.stringify(state));
    } catch {
      // ignore storage quota errors
    }
  }, [key, state]);

  return [state, setState] as const;
}
