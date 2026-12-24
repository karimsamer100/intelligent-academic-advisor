import { useEffect } from 'react';
import { useI18n } from '../i18n/I18nProvider';

/** The browser tab says which page this is, then the name of the site. `on` false leaves it to the page inside. */
export function usePageTitle(title: string | null | undefined, on = true): void {
  const { t } = useI18n();
  const app = t('app.name');
  useEffect(() => {
    if (on) document.title = title && title !== app ? `${title} · ${app}` : app;
  }, [title, app, on]);
}
