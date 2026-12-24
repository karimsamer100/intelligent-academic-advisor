import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react';
import type { AnswerReceipt, ChatLanguage, GroundingStatus, RenderedVerdict, TurnStatus } from '../api';
import { useI18n } from '../i18n/I18nProvider';
import { answerDir, splitGovernance, verdictChip, uniqueCitations, type CitationRef, type Tone } from '../lib/answer';
import type { Locale } from '../i18n/I18nProvider';
import { charCount } from '../lib/text';
import { Receipt, SourceButtons } from './evidence';
import { Glyph } from './shell';

export const MAX_MESSAGE_CHARS = 2000;

/**
 * The assistant's answer, exactly as the backend returned it. Only the
 * presentation changes: the governance lines after the last blank line are
 * shown smaller, never hidden.
 */
export function AnswerText({ answer, language }: { answer: string; language: ChatLanguage | null | undefined }) {
  const dir = answerDir(language);
  const { body, governance } = splitGovernance(answer);
  const lang = dir === 'rtl' ? 'ar' : dir === 'ltr' ? 'en' : undefined;
  return (
    <div dir={dir} lang={lang} className="text-start">
      <p className="text whitespace-pre-wrap break-words">{body}</p>
      {governance.length > 0 && (
        <p className="mt-3 whitespace-pre-wrap border-t border-line pt-2.5 text-[13px] leading-relaxed text-muted">
          {governance.join('\n')}
        </p>
      )}
    </div>
  );
}

/** Language a message is shown in: the answer's own language when known, else the UI language. */
export function messageLocale(language: ChatLanguage | null | undefined, ui: Locale): Locale {
  if (language === 'ARABIC' || language === 'EGYPTIAN_ARABIC') return 'ar';
  if (language === 'ENGLISH') return 'en';
  return ui;
}

const ICONS = {
  check: 'M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18M8 12.5l2.6 2.5L16 9.5',
  x: 'M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18M9 9l6 6M15 9l-6 6',
  flag: 'M5 21V4M5 4h11l-2 4 2 4H5',
  doc: 'M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h5',
  person: 'M12 4.5a3.5 3.5 0 1 1 0 7a3.5 3.5 0 1 1 0-7M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5',
  record: 'M5 4h14v16H5zM8.5 9h7M8.5 13h7M8.5 17h4',
  retry: 'M4 12a8 8 0 1 0 2.5-5.8M4 4v4h4',
  info: 'M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18M12 11v6M12 7.5v.5',
  up: 'M12 19V5M6 11l6-6 6 6',
  chev: 'M9 6l6 6-6 6',
} as const;

export const TONES: Record<Tone, { fg: string; bg: string; line: string; icon: string; d: string }> = {
  ok: { fg: '#18663F', bg: '#E7F2EC', line: '#B5D6C3', icon: '#1E7A4C', d: ICONS.check },
  danger: { fg: '#A62D24', bg: '#FBEDEB', line: '#E9BDB7', icon: '#C0362C', d: ICONS.x },
  review: { fg: '#7F4A00', bg: '#FBF1E1', line: '#E7CB9D', icon: '#A86200', d: ICONS.flag },
  neutral: { fg: '#353B49', bg: '#ECEEF3', line: '#D2D7E3', icon: '#5A657D', d: ICONS.doc },
};

function AssistantHeader({ locale, extra }: { locale: Locale; extra?: ReactNode }) {
  const { tIn } = useI18n();
  return (
    <header>
      <span aria-hidden="true" className="relative grid shrink-0 place-items-center rounded-[7px] bg-primary text-white" style={{ width: 26, height: 26 }}>
        <Glyph d="M3 9.5 12 5l9 4.5-9 4.5zM7 11.5V16c1.5 1.4 3.2 2 5 2s3.5-.6 5-2v-4.5" size={15} stroke={2.1} />
        <span className="absolute rounded-full border-2 border-canvas bg-plum" style={{ top: -2, insetInlineEnd: -2, width: 8, height: 8 }} />
      </span>
      <span>{tIn(locale, 'app.name')}</span>
      {extra}
    </header>
  );
}

export function UserMessage({ text }: { text: string }) {
  const { t } = useI18n();
  return (
    <div className="o2-u aa-in">
      <p dir="auto">
        <span className="sr-only">{t('chat.you')}: </span>
        {text}
      </p>
    </div>
  );
}

function VerdictChecks({ verdicts, locale }: { verdicts: RenderedVerdict[]; locale: Locale }) {
  const { tIn } = useI18n();
  if (!verdicts.length) return null;
  return (
    <section className="o2-ck" aria-label={tIn(locale, 'chat.checked')}>
      <h3>{tIn(locale, 'chat.checked')}</h3>
      <ul>
        {verdicts.map((v) => {
          const chip = verdictChip(v);
          const tone = TONES[chip.tone];
          const named = Boolean(v.course_name || v.course_code);
          const src = v.requires_human_review || v.kind === 'REQUIRES_HUMAN_REVIEW' ? 'adv' : v.source_basis === 'RAG' ? 'doc' : 'rec';
          return (
            <li key={v.call_id + v.headline}>
              <span className="ic" style={{ color: tone.icon }}>
                <Glyph d={tone.d} size={20} stroke={2} />
              </span>
              <div className="hd">
                <span dir="auto" className="nm">{v.course_name || v.course_code || v.headline}</span>
                {v.course_code && v.course_name && <span className="cd" dir="ltr">{v.course_code}</span>}
                <span className="o2-chip" style={{ color: tone.fg, background: tone.bg, borderColor: tone.line }}>
                  {tIn(locale, chip.key)}
                </span>
              </div>
              {named && <p dir="auto" className="why">{v.headline}</p>}
              {(v.uncertainty ?? []).map((u) => (
                <p key={u} dir="auto" className="why" style={{ color: '#7F4A00' }}>{u}</p>
              ))}
              {!!v.courses_to_pass?.length && (
                <p className="why">{tIn(locale, 'chat.change', { codes: v.courses_to_pass.join(locale === 'ar' ? '، ' : ', ') })}</p>
              )}
              <span className={`o2-src${src === 'adv' ? ' adv' : ''}`}>
                <Glyph d={src === 'rec' ? ICONS.record : src === 'doc' ? ICONS.doc : ICONS.person} size={13} stroke={2} />
                {tIn(locale, `chat.src.${src}`)}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export interface AssistantMessageProps {
  answer: string;
  language: ChatLanguage | null;
  turnStatus?: TurnStatus;
  requiresReview: boolean;
  grounding?: GroundingStatus;
  verdicts?: RenderedVerdict[];
  citations: CitationRef[];
  receipt?: AnswerReceipt | null;
  onRetry?: () => void;
  retryDisabled?: boolean;
  footer?: ReactNode;
}

export function AssistantMessage({
  answer,
  language,
  turnStatus,
  grounding,
  verdicts = [],
  citations,
  receipt,
  onRetry,
  retryDisabled,
  footer,
}: AssistantMessageProps) {
  const { t, tIn, locale: ui } = useI18n();
  const ml = messageLocale(language, ui);
  const failed = turnStatus === 'failed';
  const dir = answerDir(language);
  // Small talk or a question back: nothing in it was checked, so it says so.
  const unchecked = !failed && grounding === 'NO_TRUSTED_FACTS' && verdicts.length === 0;
  return (
    <article className="o2-a aa-in" aria-label={t('chat.assistant')} dir={dir === 'auto' ? undefined : dir} lang={dir === 'auto' ? undefined : ml}>
      <AssistantHeader
        locale={ml}
        extra={unchecked ? <span className="o2-src">{t('chat.noTrusted')}</span> : undefined}
      />
      {failed && (
        <div className="o2-fail" role="alert">
          <p>
            <strong>{t('chat.failTitle')}</strong>
          </p>
          <AnswerText answer={answer} language={language} />
          {onRetry && (
            <button type="button" className="o2-btn2" onClick={onRetry} disabled={retryDisabled}>
              <Glyph d={ICONS.retry} size={16} stroke={2} />
              <span>{t('chat.tryAgain')}</span>
            </button>
          )}
        </div>
      )}
      {!failed && <AnswerText answer={answer} language={language} />}
      {!failed && <VerdictChecks verdicts={verdicts} locale={ml} />}
      {footer}
      {!failed && uniqueCitations(citations).length > 0 && (
        <div className="flex flex-col gap-1.5">
          <p className="k-lab m-0">{tIn(ml, 'chat.sources')}</p>
          <SourceButtons citations={citations} locale={ml} />
        </div>
      )}
      {!failed && <Receipt receipt={receipt} locale={ml} />}
    </article>
  );
}

/** After this long the waiting line says the answer is slow. */
const SLOW_MS = 12_000;

/** One request, no streaming: say what is true (it is working), not made-up steps. */
export function WaitingIndicator({ question }: { question: string }) {
  const { tIn, locale: ui } = useI18n();
  const ml: Locale = /[؀-ۿ]/.test(question) ? 'ar' : /[A-Za-z]/.test(question) ? 'en' : ui;
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), SLOW_MS);
    return () => window.clearTimeout(timer);
  }, []);
  return (
    <div className="o2-a aa-in" dir={ml === 'ar' ? 'rtl' : 'ltr'} lang={ml} role="status" aria-live="polite">
      <AssistantHeader
        locale={ml}
        extra={
          <span aria-hidden="true" className="inline-flex gap-[3px]">
            {[0, 1, 2].map((i) => (
              <span key={i} className="aa-dot rounded-full bg-primary" style={{ width: 5, height: 5 }} />
            ))}
          </span>
        }
      />
      <p className="m-0">{tIn(ml, slow ? 'chat.waiting.slow' : 'chat.waiting.title')}</p>
    </div>
  );
}

/** Shown when the conversation reached its message limit. */
export function FullNotice({ onNewChat }: { onNewChat: () => void }) {
  const { t } = useI18n();
  return (
    <div className="o2-full" role="status">
      <Glyph d={ICONS.info} size={18} stroke={1.8} />
      <p>
        <strong>{t('chat.fullT')}</strong> {t('chat.fullText')}
      </p>
      <button type="button" className="o2-btn" onClick={onNewChat}>
        {t('nav.newChat')}
      </button>
    </div>
  );
}

export function Composer({
  value,
  onChange,
  onSend,
  busy,
  disabled,
  autoFocus,
  followUp = false,
}: {
  value: string;
  onChange: (value: string) => void;
  onSend: (message: string) => void;
  busy: boolean;
  disabled?: boolean;
  autoFocus?: boolean;
  followUp?: boolean;
}) {
  const { t, fmtNumber } = useI18n();
  const id = useId();
  const ref = useRef<HTMLTextAreaElement>(null);
  const trimmed = value.trim();
  const length = charCount(value);
  const tooLong = length > MAX_MESSAGE_CHARS;
  const canSend = !busy && !disabled && trimmed.length > 0 && !tooLong;

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(Math.max(el.scrollHeight, 64), 220)}px`;
  }, [value]);

  useEffect(() => {
    if (autoFocus) ref.current?.focus();
  }, [autoFocus]);

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (canSend) onSend(trimmed);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  };
  const counter = tooLong
    ? t('chat.tooLong', { max: fmtNumber(MAX_MESSAGE_CHARS) })
    : length > MAX_MESSAGE_CHARS * 0.8
      ? t('chat.counter', { n: fmtNumber(length), max: fmtNumber(MAX_MESSAGE_CHARS) })
      : '';

  return (
    <>
      <form onSubmit={submit} className="o2-form aa-field">
        <label htmlFor={id} className="sr-only">
          {t('home.askTitle')}
        </label>
        <textarea
          id={id}
          ref={ref}
          dir="auto"
          rows={2}
          value={value}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder={disabled ? t('chat.fullPh') : followUp ? t('chat.followUp') : t('chat.placeholder')}
          aria-describedby={`${id}-count`}
          aria-invalid={tooLong || undefined}
        />
        <button type="submit" className="o2-send" disabled={!canSend} aria-label={t('chat.send')} style={{ opacity: canSend ? 1 : 0.45 }}>
          <Glyph d={ICONS.up} size={18} stroke={2.2} />
        </button>
      </form>
      <p id={`${id}-count`} className={`mx-auto mt-1 max-w-[1000px] px-1 text-[12px] ${tooLong ? 'font-medium text-danger' : 'text-muted'}`} aria-live="polite">
        {counter}
      </p>
    </>
  );
}
