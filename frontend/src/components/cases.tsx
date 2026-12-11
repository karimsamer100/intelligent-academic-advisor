import { useId, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ext,
  type CaseStudentSnapshot,
  type ChatLanguage,
  type RenderedCitation,
  type RenderedVerdict,
  type ReviewCase,
} from '../api';
import { useI18n } from '../i18n/I18nProvider';
import { kindLabelKey, kindTone, uniqueCitations } from '../lib/answer';
import { num, regulationYear } from '../lib/format';
import { AnswerText } from './chat';
import { Button, Chip, CitationList, Icon, ReviewStepper } from './ui';
import { useStudentData } from './StudentLayout';

export function StandingLabel({ standing }: { standing: CaseStudentSnapshot['academic_standing'] }) {
  const { t } = useI18n();
  if (!standing) return <span>—</span>;
  if (standing === 'WARNING' || standing === 'PROBATION')
    return (
      <span className="inline-flex items-center gap-1 font-medium text-danger">
        <Icon name="alert" size={15} />
        {t(`standing.${standing}`)}
      </span>
    );
  return <span>{t(`standing.${standing}`)}</span>;
}

/**
 * The short summary an advisor receives for one flagged reply: the issue,
 * academic context, the reason for review, the assistant's result and sources.
 * Never the conversation.
 */
export function CaseSummaryCard({ kase, showContext = true }: { kase: ReviewCase; showContext?: boolean }) {
  const { t, fmtNumber } = useI18n();
  const s = kase.student;
  const reasons = kase.review_reasons.length ? kase.review_reasons : null;
  return (
    <section className="card overflow-hidden" aria-label={t('case.summary')}>
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-subtle px-5 py-3">
        <h3 className="font-semibold">
          {t('case.summary')} {kase.case_id && <span className="code ms-1 text-muted">{kase.case_id}</span>}
        </h3>
        <span className="text-sm text-muted">
          {s.display_name} · <span className="code">{s.university_id}</span>
        </span>
      </header>
      <div className="space-y-5 p-5">
        <div>
          <h4 className="mb-1 text-[13px] font-semibold uppercase tracking-wide text-muted">{t('case.issue')}</h4>
          <p dir="auto" className="whitespace-pre-wrap text-start font-semibold">
            {kase.issue}
          </p>
        </div>

        {showContext && (
          <div>
            <h4 className="mb-2 text-[13px] font-semibold uppercase tracking-wide text-muted">{t('case.context')}</h4>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm sm:grid-cols-4">
              <div>
                <dt className="text-muted">{t('case.regulation')}</dt>
                <dd className="font-medium">{regulationYear(s.regulation)}</dd>
              </div>
              <div>
                <dt className="text-muted">{t('case.level')}</dt>
                <dd className="font-medium">{s.level ?? '—'}</dd>
              </div>
              <div>
                <dt className="text-muted">{t('case.gpa')}</dt>
                <dd className={`font-medium ${s.academic_standing === 'WARNING' ? 'text-danger' : ''}`}>{num(s.gpa, (v) => fmtNumber(v, 2))}</dd>
              </div>
              <div>
                <dt className="text-muted">{t('case.standing')}</dt>
                <dd className="font-medium">
                  <StandingLabel standing={s.academic_standing} />
                </dd>
              </div>
              <div className="col-span-2 sm:col-span-4">
                <dt className="text-muted">{t('case.credits')}</dt>
                <dd className="font-medium">
                  {t('case.creditsValue', {
                    done: num(s.credits_completed, fmtNumber),
                    total: num(s.credits_required, fmtNumber),
                    inProgress: num(s.credits_in_progress, fmtNumber),
                  })}
                </dd>
              </div>
            </dl>
          </div>
        )}

        <div className="rounded-xl border border-review/30 bg-review-soft p-3.5">
          <h4 className="mb-1 flex items-center gap-1.5 font-semibold text-review">
            <Icon name="flag" size={16} />
            {t('case.reason')}
          </h4>
          {reasons ? (
            <ul dir="auto" className="list-disc space-y-0.5 ps-5 text-start text-sm">
              {reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          ) : (
            <p className="text-sm">{t('case.reasonDefault')}</p>
          )}
        </div>

        {kase.results.length > 0 && (
          <div>
            <h4 className="mb-2 text-[13px] font-semibold uppercase tracking-wide text-muted">{t('case.result')}</h4>
            <ul className="space-y-2">
              {kase.results.map((r) => (
                <li key={r.headline} className="flex flex-wrap items-start gap-2 text-sm">
                  <Chip tone={kindTone(r.kind)}>{t(kindLabelKey(r.kind))}</Chip>
                  <span dir="auto" className="min-w-0 flex-1 text-start">
                    {r.headline}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}

        <details className="group rounded-xl border border-line">
          <summary className="cursor-pointer px-3.5 py-2.5 text-sm font-medium">{t('case.answer')}</summary>
          <div className="max-h-72 overflow-y-auto border-t border-line px-3.5 py-3 text-sm">
            <AnswerText answer={kase.assistant_answer} language={kase.answer_language} />
          </div>
        </details>

        {kase.citations.length > 0 && <CitationList citations={kase.citations} />}

        {kase.student_note && (
          <div className="border-s-4 border-signal ps-3">
            <h4 className="text-sm font-semibold">{t('case.noteFrom', { name: s.first_name })}</h4>
            <p dir="auto" className="whitespace-pre-wrap text-start text-sm">
              {kase.student_note}
            </p>
          </div>
        )}
      </div>
    </section>
  );
}

const ADVISOR_NAME = 'Dr. Nadia Fahmy'; // TODO(backend): the student's assigned advisor.

/**
 * "Ask my advisor to review" on a reply marked requires_human_review.
 * Shows a live preview of the case summary, then the sent state.
 */
export function AskAdvisorReview({
  question,
  answer,
  language,
  verdicts = [],
  citations,
}: {
  question: string;
  answer: string;
  language: ChatLanguage | null;
  verdicts?: RenderedVerdict[];
  citations: Array<Pick<RenderedCitation, 'source_id' | 'page'>>;
}) {
  const { t, fmtDate } = useI18n();
  const { summary, extras } = useStudentData();
  const noteId = useId();
  const [stage, setStage] = useState<'idle' | 'preview' | 'sending' | 'sent'>('idle');
  const [note, setNote] = useState('');
  const [error, setError] = useState(false);
  const [sent, setSent] = useState<ReviewCase | null>(null);

  const draft: ReviewCase = {
    case_id: '',
    status: 'SENT',
    created_at: new Date().toISOString(),
    opened_at: null,
    reviewed_at: null,
    student: {
      student_id: summary?.student_id ?? '',
      university_id: extras?.university_id ?? '—',
      display_name: extras?.display_name ?? '—',
      first_name: extras?.first_name ?? '',
      regulation: summary?.regulation ?? null,
      program: summary?.program ?? null,
      level: extras?.level ?? null,
      gpa: extras?.gpa ?? null,
      academic_standing: extras?.academic_standing ?? null,
      credits_completed: summary?.credits.completed ?? null,
      credits_required: summary?.credits.required ?? null,
      credits_in_progress: extras?.credits_in_progress ?? null,
    },
    issue: question,
    review_reasons: [...new Set(verdicts.flatMap((v) => v.uncertainty))],
    assistant_answer: answer,
    answer_language: language,
    results: verdicts.map((v) => ({ kind: v.kind, headline: v.headline })),
    citations: uniqueCitations(citations) as RenderedCitation[],
    student_note: note.trim() || null,
    advisor_reply: null,
  };

  const send = async () => {
    setStage('sending');
    setError(false);
    try {
      const created = await ext.createReviewCase({
        issue: draft.issue,
        assistant_answer: draft.assistant_answer,
        answer_language: draft.answer_language,
        review_reasons: draft.review_reasons,
        results: draft.results,
        citations: draft.citations,
        student_note: draft.student_note,
      });
      setSent(created);
      setStage('sent');
    } catch {
      setError(true);
      setStage('preview');
    }
  };

  if (stage === 'idle')
    return (
      <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-4">
        <Button onClick={() => setStage('preview')}>
          <Icon name="flag" size={16} />
          {t('review.ask')}
        </Button>
        <span className="text-[13px] text-muted">{t('review.askHint')}</span>
      </div>
    );

  if (stage === 'sent' && sent)
    return (
      <div className="mt-4 space-y-3 rounded-xl border border-line bg-subtle p-4" role="status">
        <p className="flex items-center gap-2 font-semibold">
          <Icon name="check" className="text-ok" />
          {t('review.sentTitle', { advisor: ADVISOR_NAME })}
        </p>
        <p className="text-sm text-muted">{t('review.sentMeta', { id: sent.case_id, when: fmtDate(sent.created_at, true) })}</p>
        <ReviewStepper status={sent.status} />
        <Link to="/profile" className="inline-flex items-center gap-1 text-sm font-medium underline underline-offset-4">
          {t('review.track')}
          <Icon name="arrow" size={14} className="rtl:-scale-x-100" />
        </Link>
      </div>
    );

  return (
    <div className="mt-4 space-y-4 border-t border-line pt-4">
      <div>
        <h3 className="font-semibold">{t('review.previewTitle', { advisor: ADVISOR_NAME })}</h3>
        <p className="mt-1 flex items-center gap-1.5 text-sm text-muted">
          <Icon name="lock" size={15} />
          {t('review.lock')}
        </p>
      </div>
      <CaseSummaryCard kase={draft} />
      <div>
        <label htmlFor={noteId} className="mb-1.5 block text-sm font-medium">
          {t('review.note')}
        </label>
        <textarea
          id={noteId}
          dir="auto"
          rows={3}
          maxLength={600}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder={t('review.notePlaceholder')}
          className="field resize-y text-start"
        />
      </div>
      {error && <p role="alert" className="text-sm text-danger">{t('review.error')}</p>}
      <div className="flex flex-wrap gap-2">
        <Button onClick={send} disabled={stage === 'sending'}>
          {stage === 'sending' ? t('review.sending') : t('review.send')}
        </Button>
        <Button variant="secondary" onClick={() => setStage('idle')} disabled={stage === 'sending'}>
          {t('review.notNow')}
        </Button>
      </div>
    </div>
  );
}
