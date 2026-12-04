import React from 'react';
import { BarChart3, GitBranch, Languages, Layers3, Moon, Sun } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import BrandMark, { BRAND_STAR_PATH } from '@/components/brand/BrandMark';
import { Button } from '@/components/ui/button';
import { useTheme } from '@/contexts/ThemeContext';
import { useLocale } from '@/i18n/hooks/use-locale';
import type { AppLanguage } from '@/i18n/resources';

interface AuthShellProps {
  children: React.ReactNode;
}

// What the product covers, labelled the same way as the navigation.
const BRAND_TOPICS = [
  { label: 'nav:metrics', icon: BarChart3 },
  { label: 'nav:metricLineage', icon: GitBranch },
  { label: 'nav:materialization', icon: Layers3 },
] as const;

/**
 * Frame of the sign-in pages: the brand on the left, the sign-in content on the right.
 * Below the `lg` breakpoint the brand shrinks to a strip on top of the content.
 */
const AuthShell: React.FC<AuthShellProps> = ({ children }) => {
  const { theme, toggleTheme } = useTheme();
  const { language, setLanguage } = useLocale();
  const { t } = useTranslation(['auth', 'layout', 'nav', 'common']);
  const appName = import.meta.env.VITE_APP_TITLE || 'DataMO';

  const controls = (
    <div className="flex items-center gap-1">
      <Button
        variant="ghost"
        size="icon"
        onClick={toggleTheme}
        aria-label={theme === 'dark' ? t('auth:switchToLight') : t('auth:switchToDark')}
      >
        {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
      </Button>
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        <Languages className="h-4 w-4" aria-hidden="true" />
        <span className="sr-only">{t('common:language')}</span>
        <select
          value={language}
          onChange={(event) => void setLanguage(event.target.value as AppLanguage)}
          className="rounded border border-border bg-background px-2 py-1 text-xs text-foreground"
          aria-label={t('common:language')}
        >
          <option value="en">{t('common:english')}</option>
          <option value="zh-CN">{t('common:simplifiedChinese')}</option>
          <option value="zh-TW">{t('common:traditionalChinese')}</option>
        </select>
      </label>
    </div>
  );

  return (
    <div className="min-h-screen bg-background text-foreground lg:grid lg:grid-cols-2">
      <aside className="relative hidden overflow-hidden bg-gradient-to-br from-indigo-700 via-indigo-600 to-purple-600 text-white lg:flex lg:flex-col lg:justify-between lg:p-10">
        <div className="pointer-events-none absolute -right-24 -top-24 h-96 w-96 text-white">
          <svg
            viewBox="0 0 24 24"
            className="h-full w-full opacity-10"
            fill="none"
            stroke="currentColor"
            strokeWidth="0.75"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d={BRAND_STAR_PATH} />
          </svg>
        </div>

        <div className="relative flex items-center gap-3">
          <BrandMark className="h-11 w-11 ring-2 ring-white/25" />
          <div>
            <p className="text-2xl font-bold tracking-tight leading-none">{appName}</p>
            <p className="mt-1 text-sm text-white/75">{t('layout:analyticsPlatform')}</p>
          </div>
        </div>

        <ul className="relative space-y-4">
          {BRAND_TOPICS.map(({ label, icon: Icon }) => (
            <li key={label} className="flex items-center gap-3 text-lg text-white/90">
              <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-white/10">
                <Icon className="h-4 w-4" aria-hidden="true" />
              </span>
              {t(label)}
            </li>
          ))}
        </ul>
      </aside>

      <div className="flex min-h-screen flex-col">
        <div className="flex items-center justify-between gap-3 border-b border-border/60 p-4 lg:hidden">
          <div className="flex items-center gap-3">
            <BrandMark className="h-9 w-9" />
            <span className="text-lg font-bold tracking-tight">{appName}</span>
          </div>
          {controls}
        </div>
        <div className="hidden justify-end p-4 lg:flex">{controls}</div>
        <main className="flex flex-1 items-center justify-center px-6 py-10">
          <div className="w-full max-w-sm motion-safe:animate-fade-in">{children}</div>
        </main>
      </div>
    </div>
  );
};

export default AuthShell;
