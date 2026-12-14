import { Navigate } from 'react-router-dom';
import { useIsDesktop } from '../../components/shell';
import { ConversationList } from '../../components/StudentLayout';
import { useI18n } from '../../i18n/I18nProvider';

/** Phone-only list of past conversations (the desktop sidebar already has it). */
export function ConversationsPage() {
  const { t } = useI18n();
  const desktop = useIsDesktop();
  if (desktop) return <Navigate to="/" replace />;
  return (
    <div className="mx-auto w-full max-w-[960px] px-4 pb-7 pt-[18px]">
      <section className="k-card overflow-hidden" aria-label={t('nav.conversations')}>
        <ConversationList light />
      </section>
    </div>
  );
}
