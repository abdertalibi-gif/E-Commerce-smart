import type { LucideIcon } from 'lucide-react';
import {
  Activity,
  BarChart3,
  BellRing,
  Cpu,
  Database,
  FileSpreadsheet,
  GitCompareArrows,
  LayoutDashboard,
  MessageSquareText,
  PackageSearch,
  Settings,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Users,
  X,
} from 'lucide-react';
import type { Language, PageId } from '../../types';
import { PAGE_META } from '../../lib/i18n';
import { cn } from '../../lib/utils';

interface NavGroup {
  groupLabelFr: string;
  groupLabelEn: string;
  items: { id: PageId; icon: LucideIcon }[];
}

const NAV_GROUPS: NavGroup[] = [
  {
    groupLabelFr: 'Analytique',
    groupLabelEn: 'Analytics',
    items: [
      { id: 'overview', icon: LayoutDashboard },
      { id: 'products', icon: PackageSearch },
      { id: 'comparison', icon: GitCompareArrows },
      { id: 'competitors', icon: Users },
      { id: 'trends', icon: TrendingUp },
    ],
  },
  {
    groupLabelFr: 'NLP & Intelligence',
    groupLabelEn: 'NLP & Intelligence',
    items: [
      { id: 'reviews', icon: MessageSquareText },
      { id: 'sentiment', icon: BarChart3 },
      { id: 'ai-insights', icon: Cpu },
    ],
  },
  {
    groupLabelFr: 'Opérations & Système',
    groupLabelEn: 'Operations & System',
    items: [
      { id: 'monitoring', icon: BellRing },
      { id: 'sources', icon: Database },
      { id: 'quality', icon: ShieldCheck },
      { id: 'reports', icon: FileSpreadsheet },
      { id: 'settings', icon: Settings },
    ],
  },
];

interface SidebarProps {
  activePage: PageId;
  onSelectPage: (page: PageId) => void;
  lang: Language;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export function Sidebar({
  activePage,
  onSelectPage,
  lang,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  const handleSelect = (page: PageId) => {
    onSelectPage(page);
    onCloseMobile();
  };

  const navContent = (
    <div className="flex h-full flex-col bg-[var(--bg-sidebar)] border-r border-[var(--border-subtle)] select-none">
      {/* Brand Lockup */}
      <div className="flex items-center justify-between gap-3 px-5 h-16 border-b border-[var(--border-subtle)] shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="h-8 w-8 rounded-lg bg-[#6366F1] text-white flex items-center justify-center shrink-0">
            <Activity className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="font-display text-sm font-bold tracking-tight text-[var(--text-primary)] truncate">
              Smart E-Commerce
            </div>
            <div className="text-[11px] text-[var(--text-muted)] truncate">
              Intelligence Suite
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Fermer le menu"
          className="lg:hidden inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-secondary)] hover:bg-[var(--bg-muted)]"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Navigation Groups */}
      <nav aria-label="Navigation principale" className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
        {NAV_GROUPS.map((group) => (
          <div key={group.groupLabelEn}>
            <div className="px-3 mb-1.5 text-[11px] font-medium text-[var(--text-muted)]">
              {lang === 'fr' ? group.groupLabelFr : group.groupLabelEn}
            </div>
            <ul className="space-y-0.5">
              {group.items.map(({ id, icon: Icon }) => {
                const isActive = activePage === id;
                const pageMeta = PAGE_META[id] ?? {};
                const label = pageMeta[lang]?.navLabel ?? 'Nav';
                return (
                  <li key={id}>
                    <button
                      type="button"
                      onClick={() => handleSelect(id)}
                      aria-current={isActive ? 'page' : undefined}
                      className={cn(
                        'w-full flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors duration-150 whitespace-nowrap cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6366F1]',
                        isActive
                          ? 'bg-[#6366F1]/12 text-[#6366F1] dark:text-[#818CF8]'
                          : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-muted)]'
                      )}
                    >
                      <Icon
                        className={cn(
                          'h-4 w-4 shrink-0',
                          isActive ? 'text-[#6366F1] dark:text-[#818CF8]' : 'text-[var(--text-muted)]'
                        )}
                      />
                      <span className="truncate">{label}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      {/* Academic Attribution Footer */}
      <div className="px-4 py-3.5 border-t border-[var(--border-subtle)] text-[11px] text-[var(--text-muted)] space-y-0.5 shrink-0">
        <div className="font-medium text-[var(--text-secondary)] flex items-center gap-1.5">
          <Sparkles className="h-3 w-3 text-[#06B6D4] shrink-0" />
          <span className="truncate">Master SDIA · FS Meknès</span>
        </div>
        <div className="truncate">Université Moulay Ismaïl</div>
      </div>
    </div>
  );

  return (
    <>
      {/* Fixed Desktop Sidebar */}
      <aside className="hidden lg:block fixed inset-y-0 left-0 z-30 w-64">
        {navContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="lg:hidden fixed inset-0 z-50 flex">
          <div
            className="fixed inset-0 bg-black/60"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-72 max-w-[85vw] h-full">{navContent}</aside>
        </div>
      )}
    </>
  );
}
