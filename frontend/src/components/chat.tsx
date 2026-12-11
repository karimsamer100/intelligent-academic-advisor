import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react';
import type { ChatLanguage, GroundingStatus, RenderedCitation, RenderedVerdict, TurnStatus } from '../api';
import { useI18n } from '../i18n/I18nProvider';
import { answerDir, kindLabelKey, kindTone, splitGovernance } from '../lib/answer';
import { Button, Chip, CitationList, Icon } from './ui';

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
      <p className="whitespace-pre-wrap break-words leading-relaxed">{body}</p>
      {governance.length > 0 && (
        <p className="mt-3 whitespace-pre-wrap border-t border-line pt-2.5 text-[13px] leading-relaxed text-muted">
          {governance.join('\n')}
        </p>
      )}
    </div>
  );
}

export function UserMessage({ text }: { text: string }) {
  const { t } = useI18n();
  return (
    <div className="flex justify-end">
      <div className="max-w-[85%] rounded-2xl rounded-ee-md bg-primary px-4 py-2.5 text-white">
        <span className="sr-only">{t('chat.you')}: </span>
        <p dir="auto" className="whitespace-pre-wrap break-words text-start">
          {text}
        </p>
      </div>
    </div>
  );
}

function VerdictDetails({ verdicts }: { verdicts: RenderedVerdict[] }) {
  const { t } = useI18n();
  if (!verdicts.length) return null;
  return (
    <details className="group mt-3 rounded-lg border border-line bg-subtle/60">
      <summary className="cursor-pointer list-none px-3 py-2 text-sm font-medium marker:hidden">
        <span className="inline-flex items-center gap-1.5">
          <Icon name="arrow" size={14} className="transition-transform group-open:rotate-90 rtl:-scale-x-100" />
          {t('chat.details')} ({verdicts.length})
        </span>
      </summary>
      <ul className="space-y-3 border-t border-line px-3 py-3">
        {verdicts.map((v) => (
          <li key={v.call_id + v.headline} className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <Chip tone={kindTone(v.kind)}>{t(kindLabelKey(v.kind))}</Chip>
              {v.course_code && <span className="code font-medium">{v.course_code}</span>}
              {v.course_name && (
                <span dir="auto" className="text-sm text-muted">
                  {v.course_name}
                </span>
              )}
            </div>
            <p dir="auto" className="text-start text-sm">
              {v.headline}
            </p>
            {v.uncertainty.length > 0 && (
              <ul dir="auto" className="list-disc ps-5 text-start text-[13px] text-review">
                {v.uncertainty.map((u) => (
                  <li key={u}>{u}</li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}

export interface AssistantMessageProps {
  answer: string;
  language: ChatLanguage | null;
  turnStatus?: TurnStatus;
  requiresReview: boolean;
  grounding?: GroundingStatus;
  verdicts?: RenderedVerdict[];
  citations: Array<Pick<RenderedCitation, 'source_id' | 'page'>>;
  onRetry?: () => void;
  retryDisabled?: boolean;
  footer?: ReactNode;
}

export function AssistantMessage({
  answer,
  language,
  turnStatus,
  requiresReview,
  grounding,
  verdicts = [],
  citations,
  onRetry,
  retryDisabled,
  footer,
}: AssistantMessageProps) {
  const { t } = useI18n();
  const failed = turnStatus === 'failed';
  return (
    <article className="card max-w-full p-4 sm:p-5" aria-label={t('chat.assistant')}>
      <div className="mb-2.5 flex flex-wrap items-center gap-2">
        <span className="text-[13px] font-semibold uppercase tracking-wide text-muted">{t('chat.assistant')}</span>
        {failed && <Chip tone="danger">{t('chat.failed')}</Chip>}
        {!failed && requiresReview && <Chip tone="review">{t('chat.needsReview')}</Chip>}
        {!failed && grounding === 'GROUNDED' && (
          <Chip tone="neutral" icon="check">
            {t('chat.grounded')}
          </Chip>
        )}
        {!failed && (grounding === 'NO_TRUSTED_FACTS' || grounding === 'SAFE_FALLBACK') && (
          <Chip tone="neutral">{t('chat.noTrusted')}</Chip>
        )}
      </div>
      <AnswerText answer={answer} language={language} />
      {failed && onRetry && (
        <div className="mt-3">
          <Button size="sm" variant="secondary" onClick={onRetry} disabled={retryDisabled}>
            <Icon name="refresh" size={16} />
            {t('common.retry')}
          </Button>
        </div>
      )}
      <VerdictDetails verdicts={verdicts} />
      {citations.length > 0 && (
        <div className="mt-3">
          <CitationList citations={citations} />
        </div>
      )}
      {footer}
    </article>
  );
}

const WAIT_STEPS = ['chat.waiting.s1', 'chat.waiting.s2', 'chat.waiting.s3'] as const;

/** No streaming: a calm waiting state while the one request is in flight. */
export function WaitingIndicator() {
  const { t } = useI18n();
  const [step, setStep] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => setStep((s) => Math.min(s + 1, WAIT_STEPS.length - 1)), 1600);
    return () => window.clearInterval(timer);
  }, []);
  return (
    <div className="card p-4 sm:p-5" role="status" aria-live="polite">
      <div className="flex items-center gap-3">
        <span className="flex gap-1" aria-hidden>
          <span className="aa-dot h-2 w-2 rounded-full bg-signal" />
          <span className="aa-dot h-2 w-2 rounded-full bg-signal [animation-delay:.2s]" />
          <span className="aa-dot h-2 w-2 rounded-full bg-signal [animation-delay:.4s]" />
        </span>
        <p className="font-medium">{t('chat.waiting.title')}</p>
      </div>
      <ol className="mt-3 space-y-1.5 ps-1 text-sm">
        {WAIT_STEPS.map((key, i) => (
          <li key={key} className={`flex items-center gap-2 ${i <= step ? 'text-ink' : 'text-muted'}`}>
            {i < step ? <Icon name="check" size={14} className="text-ok" /> : <span className={`h-1.5 w-1.5 rounded-full ${i === step ? 'bg-ink' : 'bg-line'}`} />}
            {t(key)}
          </li>
        ))}
      </ol>
      <p className="mt-2 text-[13px] text-muted">{t('chat.waiting.note')}</p>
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
}: {
  value: string;
  onChange: (value: string) => void;
  onSend: (message: string) => void;
  busy: boolean;
  disabled?: boolean;
  autoFocus?: boolean;
}) {
  const { t, fmtNumber } = useI18n();
  const id = useId();
  const ref = useRef<HTMLTextAreaElement>(null);
  const trimmed = value.trim();
  const tooLong = value.length > MAX_MESSAGE_CHARS;
  const canSend = !busy && !disabled && trimmed.length > 0 && !tooLong;

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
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

  return (
    <form onSubmit={submit} className="card p-2 shadow-sm">
      <label htmlFor={id} className="sr-only">
        {t('chat.label')}
      </label>
      <textarea
        id={id}
        ref={ref}
        dir="auto"
        rows={1}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={onKeyDown}
        placeholder={t('chat.placeholder')}
        aria-describedby={`${id}-count`}
        aria-invalid={tooLong || undefined}
        className="block max-h-56 w-full resize-none bg-transparent px-2.5 py-2 text-start text-[16px] outline-none placeholder:text-muted disabled:text-muted"
      />
      <div className="flex items-center justify-between gap-3 px-1.5 pt-1">
        <span id={`${id}-count`} className={`text-[12px] ${tooLong ? 'font-medium text-danger' : 'text-muted'}`}>
          {tooLong
            ? t('chat.tooLong', { max: fmtNumber(MAX_MESSAGE_CHARS) })
            : value.length > MAX_MESSAGE_CHARS * 0.8
              ? t('chat.counter', { n: fmtNumber(value.length), max: fmtNumber(MAX_MESSAGE_CHARS) })
              : ''}
        </span>
        <Button type="submit" disabled={!canSend} aria-label={t('chat.send')} className="h-10 w-10 !p-0">
          <Icon name="send" className="rtl:-scale-x-100" />
        </Button>
      </div>
    </form>
  );
}
