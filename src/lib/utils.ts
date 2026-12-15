import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatCurrency(
  value: number,
  displayCurrency: 'MAD' | 'EUR' | 'USD' = 'MAD',
  sourceCurrency?: string | null
): string {
  const actualCurrency = (sourceCurrency?.trim() || displayCurrency || 'MAD').toUpperCase();
  if (actualCurrency === 'MAD') {
    return `${new Intl.NumberFormat('fr-MA', {
      minimumFractionDigits: 0,
      maximumFractionDigits: 2,
    }).format(value)} MAD`;
  }
  try {
    return new Intl.NumberFormat(actualCurrency === 'GBP' ? 'en-GB' : actualCurrency === 'EUR' ? 'fr-FR' : 'en-US', {
      style: 'currency',
      currency: actualCurrency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value);
  } catch {
    return `${value.toFixed(2)} ${actualCurrency}`;
  }
}

const BLOCKED_SOURCE_PATH_MARKERS = [
  '/login',
  '/signin',
  '/sign-in',
  '/register',
  '/customer/account',
  '/checkout',
  '/cart',
];

export function safeExternalUrl(raw?: string | null): string | null {
  if (!raw) return null;
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return null;
    }
    const path = parsed.pathname.toLowerCase();
    if (BLOCKED_SOURCE_PATH_MARKERS.some((marker) => path.includes(marker))) {
      return null;
    }
    return parsed.toString();
  } catch {
    return null;
  }
}

export function formatPercent(value: number, withSign = true): string {
  const sign = withSign && value > 0 ? '+' : '';
  return `${sign}${value.toFixed(1)}%`;
}

/**
 * Les horodatages backend sont timezone-aware en UTC. Le fuseau est donc fixé
 * explicitement afin que l'affichage ne dépende pas de la machine du client.
 * Aucune compensation manuelle d'heure n'est appliquée ici.
 */
export function formatDateShort(isoDate: string, lang: 'fr' | 'en' = 'fr'): string {
  const d = new Date(isoDate);
  if (Number.isNaN(d.getTime())) return '—';
  return `${d.toLocaleDateString(lang === 'fr' ? 'fr-FR' : 'en-US', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  })} UTC`;
}

export function toIsoUtcString(value: unknown): string {
  if (value instanceof Date) {
    if (Number.isNaN(value.getTime())) {
      throw new Error('Invalid Date object');
    }
    return value.toISOString();
  }
  if (typeof value === 'string' && value.trim()) {
    const d = new Date(value);
    if (!Number.isNaN(d.getTime())) {
      return d.toISOString();
    }
  }
  if (typeof value === 'number' && Number.isFinite(value)) {
    return new Date(value).toISOString();
  }
  throw new Error(`Invalid timestamp value: ${value}`);
}

export function exportRowsToCsv(filename: string, headers: string[], rows: (string | number)[][]): void {
  const escape = (cell: string | number) => {
    const str = String(cell ?? '');
    if (str.includes(',') || str.includes('"') || str.includes('\n')) {
      return `"${str.replace(/"/g, '""')}"`;
    }
    return str;
  };
  const csvContent = [headers.map(escape).join(','), ...rows.map((r) => r.map(escape).join(','))].join('\n');
  const blob = new Blob(['\uFEFF' + csvContent], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.setAttribute('href', url);
  link.setAttribute('download', filename);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
