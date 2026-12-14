/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { useEffect, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import type {
  AppPreferences,
  Currency,
  DateRangeOption,
  Language,
  NotificationItem,
  PageId,
  ThemeMode,
} from './types';
import { PAGE_META } from './lib/i18n';
import { normalizeBackendApiUrl } from './services/apiClient';
import { setLivePollIntervalSeconds } from './services/liveSync';
import { usePersistedState } from './hooks/useAsyncData';
import { Sidebar } from './components/layout/Sidebar';
import { Header } from './components/layout/Header';
import { OverviewPage } from './pages/OverviewPage';
import { ProductsPage } from './pages/ProductsPage';
import { PriceComparisonPage } from './pages/PriceComparisonPage';
import { CompetitorsPage } from './pages/CompetitorsPage';
import { MarketTrendsPage } from './pages/MarketTrendsPage';
import { CustomerReviewsPage } from './pages/CustomerReviewsPage';
import { SentimentAnalysisPage } from './pages/SentimentAnalysisPage';
import { AiInsightsPage } from './pages/AiInsightsPage';
import { PriceMonitoringPage } from './pages/PriceMonitoringPage';
import { DataSourcesPage } from './pages/DataSourcesPage';
import { DataQualityPage } from './pages/DataQualityPage';
import { ReportsPage } from './pages/ReportsPage';
import { SettingsPage } from './pages/SettingsPage';

export default function App() {
  const prefersReducedMotion = useReducedMotion();

  const [activePage, setActivePage] = useState<PageId>('overview');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [theme, setTheme] = usePersistedState<ThemeMode>('sei_theme', 'dark');
  const [lang, setLang] = usePersistedState<Language>('sei_lang', 'fr');
  const [currency, setCurrency] = usePersistedState<Currency>('sei_currency', 'MAD');
  const [dateRange, setDateRange] = useState<DateRangeOption>('30d');
  const [globalSearch, setGlobalSearch] = useState('');
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);

  const [preferences, setPreferences] = usePersistedState<AppPreferences>('sei_prefs', {
    backendApiUrl: '/api/v1',
    defaultCurrency: 'MAD',
    scrapingIntervalHours: 12,
    refreshIntervalSec: 30,
    emailAlertsEnabled: false,
    autoCsvBom: true,
  });

  useEffect(() => {
    setLivePollIntervalSeconds(preferences.refreshIntervalSec ?? 30);
  }, [preferences.refreshIntervalSec]);

  useEffect(() => {
    const root = document.documentElement;
    if (theme === 'dark') {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
  }, [theme]);

  const normalizedBackendUrl = normalizeBackendApiUrl(preferences.backendApiUrl);

  useEffect(() => {
    if (preferences.backendApiUrl !== normalizedBackendUrl) {
      setPreferences((prev) => ({
        ...prev,
        backendApiUrl: normalizeBackendApiUrl(prev.backendApiUrl),
      }));
    }
  }, [preferences.backendApiUrl, normalizedBackendUrl, setPreferences]);

  const handleMarkAllRead = () => {
    setNotifications((prev) => prev.map((n) => ({ ...n, read: true })));
  };

  const apiBaseUrl = normalizedBackendUrl;

  const renderPage = () => {
    switch (activePage) {
      case 'overview':
        return (
          <OverviewPage
            currency={currency}
            dateRange={dateRange}
            lang={lang}
            apiBaseUrl={apiBaseUrl}
            onNavigate={setActivePage}
          />
        );
      case 'products':
        return (
          <ProductsPage
            currency={currency}
            lang={lang}
            globalSearch={globalSearch}
            apiBaseUrl={apiBaseUrl}
          />
        );
      case 'comparison':
        return (
          <PriceComparisonPage
            currency={currency}
            lang={lang}
            globalSearch={globalSearch}
            apiBaseUrl={apiBaseUrl}
          />
        );
      case 'competitors':
        return (
          <CompetitorsPage
            currency={currency}
            lang={lang}
            apiBaseUrl={apiBaseUrl}
          />
        );
      case 'trends':
        return (
          <MarketTrendsPage
            lang={lang}
            apiBaseUrl={apiBaseUrl}
          />
        );
      case 'reviews':
        return (
          <CustomerReviewsPage
            lang={lang}
            globalSearch={globalSearch}
            apiBaseUrl={apiBaseUrl}
          />
        );
      case 'sentiment':
        return (
          <SentimentAnalysisPage
            lang={lang}
            apiBaseUrl={apiBaseUrl}
          />
        );
      case 'ai-insights':
        return (
          <AiInsightsPage
            currency={currency}
            lang={lang}
            apiBaseUrl={apiBaseUrl}
          />
        );
      case 'monitoring':
        return (
          <PriceMonitoringPage
            currency={currency}
            lang={lang}
            apiBaseUrl={apiBaseUrl}
          />
        );
      case 'sources':
        return (
          <DataSourcesPage
            lang={lang}
            apiBaseUrl={apiBaseUrl}
          />
        );
      case 'quality':
        return (
          <DataQualityPage
            lang={lang}
            apiBaseUrl={apiBaseUrl}
          />
        );
      case 'reports':
        return (
          <ReportsPage
            currency={currency}
            lang={lang}
            apiBaseUrl={apiBaseUrl}
          />
        );
      case 'settings':
        return (
          <SettingsPage
            theme={theme}
            onThemeChange={setTheme}
            lang={lang}
            onLangChange={setLang}
            currency={currency}
            onCurrencyChange={setCurrency}
            preferences={preferences}
            onPreferencesChange={setPreferences}
          />
        );
    }
  };

  return (
    <div className="min-h-screen bg-[var(--bg-app)] text-[var(--text-primary)] transition-colors duration-150">
      <Sidebar
        activePage={activePage}
        onSelectPage={setActivePage}
        lang={lang}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="lg:pl-64 flex flex-col min-h-screen">
        <Header
          activePage={activePage}
          onSelectPage={setActivePage}
          globalSearch={globalSearch}
          onGlobalSearchChange={setGlobalSearch}
          dateRange={dateRange}
          onDateRangeChange={setDateRange}
          lang={lang}
          onLangChange={setLang}
          theme={theme}
          onToggleTheme={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
          notifications={notifications}
          onMarkAllRead={handleMarkAllRead}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
        />

        <main className="flex-1 px-4 sm:px-6 lg:px-8 py-6 max-w-[1440px] w-full mx-auto">
          <div className="mb-6">
            <h2 className="font-display text-2xl font-bold tracking-tight text-[var(--text-primary)]">
              {PAGE_META[activePage][lang].title}
            </h2>
            <p className="text-sm text-[var(--text-secondary)] mt-1">
              {PAGE_META[activePage][lang].subtitle}
            </p>
          </div>

          <AnimatePresence mode="wait">
            <motion.div
              key={activePage}
              initial={prefersReducedMotion ? false : { opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={prefersReducedMotion ? undefined : { opacity: 0, y: -4 }}
              transition={{ duration: 0.16, ease: [0.16, 1, 0.3, 1] }}
            >
              {renderPage()}
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
    </div>
  );
}
