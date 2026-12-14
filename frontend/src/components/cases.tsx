import { useNavigate } from 'react-router-dom';
import { type ChatLanguage, type RenderedCitation, type RenderedVerdict } from '../api';
import { useI18n } from '../i18n/I18nProvider';
import { messageLocale } from './chat';
import { Icon } from './ui';

/** What the chat hands to the "Ask my advisor" screen through router state. */
export interface AskAdvisorState {
  /** Which stored answer to flag: the server copies the case from this turn. */
  session_id: string;
  turn_index: number;
  question: string;
  answer: string;
  language: ChatLanguage | null;
  verdicts: RenderedVerdict[];
  citations: Array<Pick<RenderedCitation, 'source_id' | 'page'>>;
}

/**
 * The "needs a person" banner under an answer (or, with `quiet`, a small link
 * under any other answer). Both open the one send path: /cases/new.
 */
export function AskAdvisorReview({
  sessionId,
  turnIndex,
  question,
  answer,
  language,
  verdicts = [],
  citations,
  quiet = false,
}: {
  quiet?: boolean;
  sessionId: string;
  turnIndex: number;
  question: string;
  answer: string;
  language: ChatLanguage | null;
  verdicts?: RenderedVerdict[];
  citations: Array<Pick<RenderedCitation, 'source_id' | 'page'>>;
}) {
  const { tIn, locale } = useI18n();
  const navigate = useNavigate();
  const ml = messageLocale(language, locale);
  const state: AskAdvisorState = { session_id: sessionId, turn_index: turnIndex, question, answer, language, verdicts, citations };
  if (quiet)
    // Any answer can go to the advisor; only the ones that need a person get the banner.
    return (
      <div className="o2-askq" dir={ml === 'ar' ? 'rtl' : 'ltr'} lang={ml}>
        <button type="button" className="o2-link" onClick={() => navigate('/cases/new', { state })}>
          <Icon name="flag" size={15} />
          <span>{tIn(ml, 'chat.askAny')}</span>
        </button>
      </div>
    );
  return (
    <div className="o2-rev">
      <span style={{ color: '#A86200', display: 'inline-flex' }}>
        <Icon name="flag" size={18} />
      </span>
      <p dir={ml === 'ar' ? 'rtl' : 'ltr'} lang={ml}>{tIn(ml, 'chat.revText')}</p>
      <button type="button" className="o2-btn" onClick={() => navigate('/cases/new', { state })}>
        {tIn(ml, 'chat.revCta')}
      </button>
    </div>
  );
}
