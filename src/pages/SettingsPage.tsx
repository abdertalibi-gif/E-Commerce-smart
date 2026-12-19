import { useEffect, useState } from 'react';
import { Activity, Check, Save } from 'lucide-react';
import type { AppPreferences, Currency, Language, ThemeMode } from '../types';
import { normalizeBackendApiUrl } from '../services/apiClient';
import { intelligenceService } from '../services/intelligenceService';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input, Select } from '../components/ui/input';
import { SegmentedTabs, Switch } from '../components/ui/controls';

interface SettingsPageProps {
  theme: ThemeMode;
  onThemeChange: (t: ThemeMode) => void;
  lang: Language;
  onLangChange: (l: Language) => void;
  currency: Currency;
  onCurrencyChange: (c: Currency) => void;
  preferences: AppPreferences;
  onPreferencesChange: (next: AppPreferences) => void;
}

export function SettingsPage({
  theme,
  onThemeChange,
  lang,
  onLangChange,
  currency,
  onCurrencyChange,
  preferences,
  onPreferencesChange,
}: SettingsPageProps) {
  const [apiUrlDraft, setApiUrlDraft] = useState(normalizeBackendApiUrl(preferences.backendApiUrl));
  const [intervalDraft, setIntervalDraft] = useState(String(preferences.scrapingIntervalHours));
  const [refreshSecDraft, setRefreshSecDraft] = useState(String(preferences.refreshIntervalSec ?? 30));
  const [savedNotice, setSavedNotice] = useState(false);
  const [healthStatus, setHealthStatus] = useState<{
    ok: boolean;
    message: string;
  } | null>(null);
  const [testingHealth, setTestingHealth] = useState(false);

  useEffect(() => {
    setApiUrlDraft(normalizeBackendApiUrl(preferences.backendApiUrl));
  }, [preferences.backendApiUrl]);

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    const normalized = normalizeBackendApiUrl(apiUrlDraft);
    setApiUrlDraft(normalized);
    onPreferencesChange({
      ...preferences,
      backendApiUrl: normalized,
      scrapingIntervalHours: Math.max(1, Number(intervalDraft) || 12),
      refreshIntervalSec: Math.max(10, Math.min(300, Number(refreshSecDraft) || 30)),
    });
    setSavedNotice(true);
    setTimeout(() => setSavedNotice(false), 2500);
  };

  const handleTestHealth = async () => {
    setTestingHealth(true);
    setHealthStatus(null);
    try {
      const targetUrl = apiUrlDraft.trim() || '/api/v1';
      const res = await intelligenceService.checkBackendHealth(targetUrl);
      const dbLabel = res.database.connected
        ? res.database.provider === 'neon'
          ? 'Neon PostgreSQL'
          : `${res.database.dialect}${res.database.database ? ` (${res.database.database})` : ''}`
        : 'non vérifiée';
      setHealthStatus({
        ok: res.database.connected && (res.database.dialect === 'postgresql' || res.database.dialect === 'memory'),
        message: `${res.status.toUpperCase()} · DB: ${dbLabel} · Scheduler: ${
          res.scheduler_running ? 'ON' : 'OFF'
        }`,
      });
    } catch (err) {
      setHealthStatus({
        ok: false,
        message: err instanceof Error ? err.message : 'Backend inaccessible',
      });
    } finally {
      setTestingHealth(false);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <Card>
        <CardHeader>
          <CardTitle>
            {lang === 'fr' ? 'Apparence & Localisation' : 'Appearance & Localization'}
          </CardTitle>
          <CardDescription>
            {lang === 'fr'
              ? 'Personnalisez le thème visuel, la langue de l’interface et la devise de conversion.'
              : 'Customize visual theme, interface language, and currency conversion.'}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-[var(--border-subtle)]">
            <div>
              <div className="text-sm font-medium text-[var(--text-primary)]">
                {lang === 'fr' ? 'Thème d’affichage' : 'Display theme'}
              </div>
              <div className="text-xs text-[var(--text-secondary)]">
                {lang === 'fr'
                  ? 'Mode sombre analytique par défaut ou mode clair'
                  : 'Analytical dark mode by default or crisp light mode'}
              </div>
            </div>
            <SegmentedTabs
              value={theme}
              onChange={onThemeChange}
              options={[
                { value: 'dark', label: lang === 'fr' ? 'Sombre' : 'Dark' },
                { value: 'light', label: lang === 'fr' ? 'Clair' : 'Light' },
              ]}
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-[var(--border-subtle)]">
            <div>
              <div className="text-sm font-medium text-[var(--text-primary)]">
                {lang === 'fr' ? 'Langue de l’interface' : 'Interface language'}
              </div>
              <div className="text-xs text-[var(--text-secondary)]">
                Français / English
              </div>
            </div>
            <SegmentedTabs
              value={lang}
              onChange={onLangChange}
              options={[
                { value: 'fr', label: 'Français' },
                { value: 'en', label: 'English' },
              ]}
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="text-sm font-medium text-[var(--text-primary)]">
                {lang === 'fr' ? 'Devise principale' : 'Display currency'}
              </div>
              <div className="text-xs text-[var(--text-secondary)]">
                {lang === 'fr'
                  ? 'Les données LIVE conservent leur devise d’origine vérifiée sans conversion arbitraire'
                  : 'LIVE records preserve their verified source currency without arbitrary FX conversion'}
              </div>
            </div>
            <Select
              aria-label="Devise"
              value={currency}
              onChange={(e) => onCurrencyChange(e.target.value as Currency)}
            >
              <option value="MAD">MAD (Dirham marocain)</option>
              <option value="EUR">EUR (Euro €)</option>
              <option value="USD">USD (Dollar $)</option>
            </Select>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>
            {lang === 'fr'
              ? 'Configuration Backend & Neon PostgreSQL'
              : 'Backend & Neon PostgreSQL Configuration'}
          </CardTitle>
          <CardDescription>
            {lang === 'fr'
              ? 'Paramètres de connexion à l’API Python, aux collecteurs et aux modèles ML.'
              : 'Connection settings for the Python API, collectors, and ML pipeline.'}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSave} className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-[var(--text-secondary)]">
                  {lang === 'fr' ? 'URL API Backend (VITE_API_BASE_URL)' : 'Backend API URL'}
                </label>
                <Input
                  value={apiUrlDraft}
                  onChange={(e) => setApiUrlDraft(e.target.value)}
                  placeholder="/api/v1"
                />
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-[var(--text-secondary)]">
                  {lang === 'fr' ? 'Actualisation auto Dashboard (secondes)' : 'Dashboard auto-refresh (seconds)'}
                </label>
                <Input
                  type="number"
                  min={10}
                  max={300}
                  value={refreshSecDraft}
                  onChange={(e) => setRefreshSecDraft(e.target.value)}
                />
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-[var(--text-secondary)]">
                  {lang === 'fr' ? 'Fréquence de collecte cible (heures)' : 'Target scrape interval (hours)'}
                </label>
                <Input
                  type="number"
                  min={1}
                  max={168}
                  value={intervalDraft}
                  onChange={(e) => setIntervalDraft(e.target.value)}
                />
              </div>
            </div>

            <div className="flex items-center justify-between pt-2">
              <span className="text-xs text-[var(--text-secondary)]">
                {lang === 'fr'
                  ? 'Activer le préfixe UTF-8 BOM sur les exports CSV Excel'
                  : 'Include UTF-8 BOM header in CSV exports'}
              </span>
              <Switch
                checked={preferences.autoCsvBom}
                onCheckedChange={(checked) =>
                  onPreferencesChange({ ...preferences, autoCsvBom: checked })
                }
                label="UTF-8 BOM"
              />
            </div>

            <div className="pt-3 flex flex-wrap items-center gap-3">
              <Button type="submit" variant="primary" size="md">
                <Save className="h-4 w-4" />
                {lang === 'fr' ? 'Enregistrer les préférences' : 'Save preferences'}
              </Button>
              <Button
                type="button"
                variant="outline"
                size="md"
                onClick={handleTestHealth}
                disabled={testingHealth}
              >
                <Activity className="h-4 w-4" />
                {testingHealth
                  ? lang === 'fr'
                    ? 'Test en cours…'
                    : 'Testing…'
                  : lang === 'fr'
                    ? 'Tester connexion (/health)'
                    : 'Test connection (/health)'}
              </Button>
              {savedNotice && (
                <span className="inline-flex items-center gap-1 text-xs font-medium text-[#10B981]">
                  <Check className="h-4 w-4" />
                  {lang === 'fr' ? 'Préférences sauvegardées' : 'Preferences saved'}
                </span>
              )}
            </div>

            {healthStatus && (
              <div
                className={`rounded-lg px-3 py-2 text-xs font-mono border ${
                  healthStatus.ok
                    ? 'bg-[#10B981]/10 border-[#10B981]/30 text-[#10B981]'
                    : 'bg-[#EF4444]/10 border-[#EF4444]/30 text-[#EF4444]'
                }`}
              >
                {healthStatus.message}
              </div>
            )}
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
