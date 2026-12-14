import { useEffect, useRef, useState } from 'react';
import {
  Bell,
  Calendar,
  CheckCheck,
  Globe,
  Menu,
  Moon,
  Radio,
  Search,
  Settings,
  Sun,
} from 'lucide-react';
import type {
  DateRangeOption,
  Language,
  NotificationItem,
  PageId,
  ThemeMode,
} from '../../types';
import { getUiCopy, PAGE_META } from '../../lib/i18n';
import { cn } from '../../lib/utils';
import { LIVE_POLL_INTERVAL_MS, useLiveSyncState } from '../../services/liveSync';

interface HeaderProps {
  activePage: PageId;
  onSelectPage: (page: PageId) => void;
  globalSearch: string;
  onGlobalSearchChange: (val: string) => void;
  dateRange: DateRangeOption;
  onDateRangeChange: (val: DateRangeOption) => void;
  lang: Language;
  onLangChange: (lang: Language) => void;
  theme: ThemeMode;
  onToggleTheme: () => void;
  notifications: NotificationItem[];
  onMarkAllRead: () => void;
  onOpenMobileMenu: () => void;
}

export function Header({
  activePage,
  onSelectPage,
  globalSearch,
  onGlobalSearchChange,
  dateRange,
  onDateRangeChange,
  lang,
  onLangChange,
  theme,
  onToggleTheme,
  notifications,
  onMarkAllRead,
  onOpenMobileMenu,
}: HeaderProps) {
  const copy = getUiCopy(lang);
  const unreadCount = notifications.filter((n) => !n.read).length;
  const live = useLiveSyncState();
  const [liveFlash, setLiveFlash] = useState(false);

  useEffect(() => {
    if (!live.lastChangeAt) return;
    setLiveFlash(true);
    const timeout = window.setTimeout(() => setLiveFlash(false), 1200);
    return () => window.clearTimeout(timeout);
  }, [live.lastChangeAt]);

  const pollSec = Math.round((live.pollIntervalMs || LIVE_POLL_INTERVAL_MS) / 1000);
  const liveTitle = live.online
    ? `Synchronisation automatique toutes les ${pollSec} s${
        live.lastSyncAt
          ? ` · dernière synchro ${new Date(live.lastSyncAt).toLocaleTimeString('fr-FR', { timeZone: 'UTC' })} UTC`
          : ''
      }${
        live.lastChangeAt
          ? ` · dernier changement ${new Date(live.lastChangeAt).toLocaleTimeString('fr-FR', { timeZone: 'UTC' })} UTC`
          : ''
      }`
    : `Backend indisponible${live.error ? ` (${live.error})` : ''} — nouvelles tentatives automatiques`;

  const [notifOpen, setNotifOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);

  const notifRef = useRef<HTMLDivElement>(null);
  const profileRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (notifRef.current && !notifRef.current.contains(e.target as Node)) {
        setNotifOpen(false);
      }
      if (profileRef.current && !profileRef.current.contains(e.target as Node)) {
        setProfileOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (activePage !== 'products' && activePage !== 'comparison' && activePage !== 'reviews') {
      onSelectPage('products');
    }
  };

  return (
    <header className="sticky top-0 z-20 h-16 bg-[var(--bg-sidebar)]/95 backdrop-blur-sm border-b border-[var(--border-subtle)] px-4 sm:px-6 flex items-center justify-between gap-4">
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Ouvrir le menu"
          className="lg:hidden inline-flex h-9 w-9 items-center justify-center rounded-lg border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-muted)] shrink-0 cursor-pointer"
        >
          <Menu className="h-4 w-4" />
        </button>
        <div className="min-w-0 hidden xl:block">
          <h1 className="font-display text-sm font-semibold text-[var(--text-primary)] truncate">
            {PAGE_META[activePage][lang].title}
          </h1>
          <p className="text-xs text-[var(--text-muted)] truncate max-w-xs">
            {copy.academicTag}
          </p>
        </div>
      </div>

      <form onSubmit={handleSearchSubmit} className="flex-1 max-w-md min-w-0">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[var(--text-muted)]" />
          <input
            type="search"
            value={globalSearch}
            onChange={(e) => onGlobalSearchChange(e.target.value)}
            placeholder={copy.searchPlaceholder}
            aria-label={copy.searchPlaceholder}
            className="w-full h-9 pl-9 pr-3 rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6366F1]"
          />
        </div>
      </form>

      <div className="flex items-center gap-2 shrink-0">
        {/* LIVE Production Indicator (no DEMO toggle) */}
        <div
          aria-label={live.online ? 'Données synchronisées automatiquement' : 'Backend indisponible'}
          title={liveTitle}
          className={cn(
            'inline-flex items-center gap-1.5 h-9 px-2.5 rounded-lg border text-[11px] font-mono font-semibold shrink-0 whitespace-nowrap transition-all',
            live.online
              ? 'bg-[#10B981]/10 border-[#10B981]/30 text-[#10B981]'
              : 'bg-red-500/10 border-red-500/30 text-red-500',
            liveFlash && 'ring-2 ring-[#10B981]/50'
          )}
        >
          <Radio className={cn('h-3.5 w-3.5', live.online && 'animate-pulse')} />
          <span>{live.online ? 'LIVE' : 'OFF'}</span>
          <span className="hidden xl:inline text-[10px] font-normal opacity-80">auto 5s</span>
        </div>

        <div className="hidden sm:flex items-center gap-1.5 h-9 px-2.5 rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)]">
          <Calendar className="h-3.5 w-3.5 text-[var(--text-muted)] shrink-0" />
          <select
            aria-label={copy.periodLabel}
            value={dateRange}
            onChange={(e) => onDateRangeChange(e.target.value as DateRangeOption)}
            className="bg-transparent text-xs font-medium text-[var(--text-primary)] focus:outline-none cursor-pointer"
          >
            <option value="7d">{copy.periodMap['7d']}</option>
            <option value="30d">{copy.periodMap['30d']}</option>
            <option value="90d">{copy.periodMap['90d']}</option>
            <option value="12m">{copy.periodMap['12m']}</option>
          </select>
        </div>

        <button
          type="button"
          onClick={() => onLangChange(lang === 'fr' ? 'en' : 'fr')}
          title={lang === 'fr' ? 'Switch to English' : 'Passer en Français'}
          className="inline-flex h-9 items-center gap-1.5 px-2.5 rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-muted)] transition-colors cursor-pointer shrink-0"
        >
          <Globe className="h-3.5 w-3.5 text-[var(--text-muted)]" />
          <span className="uppercase">{lang}</span>
        </button>

        <button
          type="button"
          onClick={onToggleTheme}
          aria-label={theme === 'dark' ? copy.themeLight : copy.themeDark}
          title={theme === 'dark' ? copy.themeLight : copy.themeDark}
          className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-muted)] transition-colors cursor-pointer shrink-0"
        >
          {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </button>

        <div className="relative" ref={notifRef}>
          <button
            type="button"
            onClick={() => {
              setNotifOpen((prev) => !prev);
              setProfileOpen(false);
            }}
            aria-label={copy.notifications}
            className="relative inline-flex h-9 w-9 items-center justify-center rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-muted)] transition-colors cursor-pointer shrink-0"
          >
            <Bell className="h-4 w-4" />
            {unreadCount > 0 && (
              <span className="absolute -top-1 -right-1 h-4 min-w-4 px-1 rounded-full bg-[#6366F1] text-[10px] font-mono font-semibold text-white flex items-center justify-center">
                {unreadCount}
              </span>
            )}
          </button>

          {notifOpen && (
            <div className="absolute right-0 mt-2 w-80 rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] shadow-xl z-50 overflow-hidden">
              <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--border-subtle)]">
                <span className="font-display text-xs font-semibold text-[var(--text-primary)]">
                  {copy.notifications}
                </span>
                {unreadCount > 0 && (
                  <button
                    type="button"
                    onClick={onMarkAllRead}
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-[#6366F1] hover:underline cursor-pointer"
                  >
                    <CheckCheck className="h-3 w-3" />
                    {copy.markAllRead}
                  </button>
                )}
              </div>
              <div className="max-h-72 overflow-y-auto divide-y divide-[var(--border-subtle)]">
                {notifications.length === 0 ? (
                  <div className="px-4 py-6 text-center text-xs text-[var(--text-secondary)]">
                    {copy.noNotifications}
                  </div>
                ) : (
                  notifications.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        onSelectPage(item.targetPage);
                        setNotifOpen(false);
                      }}
                      className={cn(
                        'w-full text-left px-4 py-3 hover:bg-[var(--bg-muted)] transition-colors cursor-pointer',
                        !item.read && 'bg-[#6366F1]/5'
                      )}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-[var(--text-primary)] truncate">
                          {item.title}
                        </span>
                        <span className="text-[11px] text-[var(--text-muted)] shrink-0">
                          {item.timestamp}
                        </span>
                      </div>
                      <p className="text-xs text-[var(--text-secondary)] mt-1 leading-snug">
                        {item.description}
                      </p>
                    </button>
                  ))
                )}
              </div>
            </div>
          )}
        </div>

        <div className="relative" ref={profileRef}>
          <button
            type="button"
            onClick={() => {
              setProfileOpen((prev) => !prev);
              setNotifOpen(false);
            }}
            aria-label="Profil utilisateur"
            className="flex items-center gap-2 h-9 pl-1.5 pr-2.5 rounded-lg bg-[var(--bg-app)] border border-[var(--border-subtle)] hover:bg-[var(--bg-muted)] transition-colors cursor-pointer shrink-0"
          >
            <div className="h-6 w-6 rounded-md bg-[#6366F1]/15 text-[#6366F1] font-mono text-[10px] font-bold flex items-center justify-center">
              SD
            </div>
            <span className="hidden md:inline text-xs font-medium text-[var(--text-primary)] whitespace-nowrap">
              Équipe SDIA
            </span>
          </button>

          {profileOpen && (
            <div className="absolute right-0 mt-2 w-64 rounded-xl bg-[var(--bg-card)] border border-[var(--border-subtle)] shadow-xl z-50 p-3 space-y-2.5">
              <div className="flex items-center gap-3 pb-2.5 border-b border-[var(--border-subtle)]">
                <div className="h-10 w-10 rounded-lg bg-[#6366F1]/15 text-[#6366F1] font-mono text-sm font-bold flex items-center justify-center shrink-0">
                  SD
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-[var(--text-primary)] truncate">
                    Équipe Master SDIA
                  </div>
                  <div className="text-[11px] text-[var(--text-secondary)] truncate">
                    FS Meknès · UMI
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => {
                  onSelectPage('settings');
                  setProfileOpen(false);
                }}
                className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-muted)] transition-colors cursor-pointer"
              >
                <Settings className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                {PAGE_META.settings[lang].title}
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
