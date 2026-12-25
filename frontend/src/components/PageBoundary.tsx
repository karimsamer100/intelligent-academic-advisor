import { Component, type ReactNode } from 'react';
import { useI18n } from '../i18n/I18nProvider';
import { EmptyCard, SCREEN_ICONS } from './screen';

function PageError() {
  const { t } = useI18n();
  return (
    <div className="p-6">
      <EmptyCard
        alert
        glyph={SCREEN_ICONS.warn}
        title={t('page.errorTitle')}
        text={t('page.errorText')}
        cta={t('page.reload')}
        onClick={() => window.location.reload()}
      />
    </div>
  );
}

/** A page that fails to draw leaves the menu in place; moving to another page clears it. */
export class PageBoundary extends Component<{ page: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidUpdate(before: { page: string }) {
    if (this.state.failed && before.page !== this.props.page) this.setState({ failed: false });
  }

  render() {
    return this.state.failed ? <PageError /> : this.props.children;
  }
}
