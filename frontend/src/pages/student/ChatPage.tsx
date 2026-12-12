import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { api, isApiError, type ChatResponse, type SessionTurnItem } from '../../api';
import { AskAdvisorReview } from '../../components/cases';
import { AssistantMessage, Composer, UserMessage, WaitingIndicator } from '../../components/chat';
import { useStudentData } from '../../components/StudentLayout';
import { Alert, Button, Disclaimer, ErrorBlock, Icon, LoadingBlock } from '../../components/ui';
import { StandingLabel } from '../../components/cases';
import { useI18n } from '../../i18n/I18nProvider';
import type { MessageKey } from '../../i18n/en';
import { looseCitations } from '../../lib/answer';
import { errorKey, num, regulationYear } from '../../lib/format';

/** One exchange on screen: a live reply (full ChatResponse) or a stored history turn. */
type DisplayTurn =
  | { kind: 'live'; key: string; question: string; response: ChatResponse }
  | { kind: 'history'; key: string; turn: SessionTurnItem };

/**
 * Live replies carry `language` and `verdicts`, history turns do not. This cache
 * keeps the live data when a new chat moves from "/" to "/c/:id".
 */
const liveCache = new Map<string, { title: string; turns: DisplayTurn[] }>();

interface Banner {
  key: MessageKey;
  tone: 'danger' | 'review' | 'neutral';
  retry?: string;
  newChat?: boolean;
}

interface LocationState {
  fresh?: number;
  ask?: string;
  restore?: string;
  banner?: MessageKey;
}

function bannerFor(error: unknown, message: string): Banner {
  const key = errorKey(error);
  const code = isApiError(error) ? error.code : '';
  if (code === 'CHAT_SESSION_TURN_LIMIT') return { key, tone: 'review', newChat: true };
  if (code === 'CHAT_SESSION_BUSY') return { key, tone: 'review' };
  if (code === 'CHAT_IDENTITY_UNAVAILABLE' || code === 'VALIDATION_ERROR') return { key, tone: 'danger' };
  if (code === 'CHAT_STORAGE_UNAVAILABLE') return { key, tone: 'danger', retry: message };
  return { key, tone: 'danger', retry: message };
}

function EmptyHome({ onAsk, busy }: { onAsk: (q: string) => void; busy: boolean }) {
  const { t, fmtNumber } = useI18n();
  const { summary, summaryError, reloadSummary, extras } = useStudentData();
  const suggestions: MessageKey[] = ['home.s1', 'home.s2', 'home.s3', 'home.s4'];
  return (
    <div className="space-y-6">
      <h1 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[32px]">
        {extras ? t('home.greeting', { name: extras.first_name }) : t('home.greetingNoName')}
      </h1>
      {summaryError ? (
        <ErrorBlock error={summaryError} onRetry={reloadSummary} />
      ) : (
        summary && (
          <section className="card p-4" aria-labelledby="snap-h">
            <h2 id="snap-h" className="mb-3 text-[13px] font-semibold uppercase tracking-wide text-muted">
              {t('home.snapshot')}
            </h2>
            <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
              <div>
                <dt className="text-muted">{t('home.regulation')}</dt>
                <dd className="text-lg font-semibold">{regulationYear(summary.regulation)}</dd>
              </div>
              <div>
                <dt className="text-muted">{t('home.credits')}</dt>
                <dd className="text-lg font-semibold">
                  {t('home.creditsValue', { done: num(summary.credits.completed, fmtNumber), total: num(summary.credits.required, fmtNumber) })}
                </dd>
              </div>
              <div>
                <dt className="text-muted">{t('home.gpa')}</dt>
                <dd className="text-lg font-semibold">{num(extras?.gpa, (v) => fmtNumber(v, 2))}</dd>
              </div>
              <div>
                <dt className="text-muted">{t('home.standing')}</dt>
                <dd className="text-lg font-semibold">
                  <StandingLabel standing={extras?.academic_standing ?? null} />
                </dd>
              </div>
            </dl>
            {summary.current_courses.length > 0 && (
              <p className="mt-3 text-sm text-muted">
                {t('home.inProgress')}:{' '}
                {summary.current_courses.map((c, i) => (
                  <span key={c}>
                    {i > 0 && ' · '}
                    <span className="code text-ink">{c}</span>
                  </span>
                ))}
              </p>
            )}
            <p dir="auto" className="mt-3 border-t border-line pt-2.5 text-[12px] text-muted text-start">{summary.notice}</p>
          </section>
        )
      )}
      <section aria-labelledby="sugg-h">
        <h2 id="sugg-h" className="mb-2 text-sm font-medium text-muted">
          {t('home.suggestions')}
        </h2>
        <ul className="grid gap-2 sm:grid-cols-2">
          {suggestions.map((key) => (
            <li key={key}>
              <button
                type="button"
                disabled={busy}
                onClick={() => onAsk(t(key))}
                dir="auto"
                className="card h-full w-full px-4 py-3 text-start text-[15px] hover:border-primary disabled:opacity-60"
              >
                {t(key)}
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

export function ChatPage() {
  const { t } = useI18n();
  const { sessionId } = useParams();
  const location = useLocation();
  const navState = (location.state ?? {}) as LocationState;
  const navigate = useNavigate();
  const { reloadSessions } = useStudentData();

  const [title, setTitle] = useState('');
  const [turns, setTurns] = useState<DisplayTurn[]>([]);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const [pending, setPending] = useState<string | null>(null);
  const [banner, setBanner] = useState<Banner | null>(null);
  const [locked, setLocked] = useState(false);
  const [draft, setDraft] = useState('');
  const [loadTick, setLoadTick] = useState(0);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inFlight = useRef(false);

  // Open a conversation (or reset for a new one).
  useEffect(() => {
    setBanner(navState.banner ? { key: navState.banner, tone: 'review' } : null);
    setLocked(false);
    setLoadError(null);
    if (navState.restore) setDraft(navState.restore);
    else if (navState.ask) setDraft(navState.ask);
    else if (!sessionId) setDraft('');

    if (!sessionId) {
      setTitle('');
      setTurns([]);
      return;
    }
    const cached = liveCache.get(sessionId);
    if (cached) {
      setTitle(cached.title);
      setTurns(cached.turns);
      return;
    }
    let alive = true;
    setLoading(true);
    setTurns([]);
    api
      .getSession(sessionId)
      .then((detail) => {
        if (!alive) return;
        setTitle(detail.title);
        setTurns(detail.turns.map((turn) => ({ kind: 'history', key: `h${turn.turn_index}`, turn })));
      })
      .catch((err: unknown) => {
        if (!alive) return;
        if (isApiError(err) && err.code === 'CHAT_SESSION_NOT_FOUND') {
          reloadSessions();
          navigate('/', { replace: true, state: { banner: 'err.CHAT_SESSION_NOT_FOUND' } satisfies LocationState });
          return;
        }
        setLoadError(err);
      })
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
    // navState.fresh changes when "New conversation" is clicked on "/".
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, navState.fresh, loadTick]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [turns.length, pending]);

  const send = useCallback(
    async (message: string) => {
      // One request at a time per conversation.
      if (inFlight.current || locked) return;
      inFlight.current = true;
      setPending(message);
      setBanner(null);
      setDraft('');
      try {
        const response = await api.sendChat(sessionId ? { session_id: sessionId, message } : { message });
        const turn: DisplayTurn = { kind: 'live', key: `l${response.session_id}-${response.turn_index}`, question: message, response };
        setTurns((prev) => {
          const next = [...prev, turn];
          liveCache.set(response.session_id, { title: title || message, turns: next });
          return next;
        });
        if (!sessionId) {
          setTitle(message);
          navigate(`/c/${response.session_id}`, { replace: true });
        }
        reloadSessions();
      } catch (err) {
        if (isApiError(err) && err.code === 'CHAT_SESSION_NOT_FOUND') {
          // Expired or deleted: drop the session id and start a new chat with the same message ready.
          if (sessionId) liveCache.delete(sessionId);
          reloadSessions();
          navigate('/', { replace: true, state: { restore: message, banner: 'err.CHAT_SESSION_NOT_FOUND' } satisfies LocationState });
          return;
        }
        if (isApiError(err) && err.code === 'CHAT_SESSION_TURN_LIMIT') setLocked(true);
        setDraft(message);
        setBanner(bannerFor(err, message));
      } finally {
        inFlight.current = false;
        setPending(null);
      }
    },
    [locked, navigate, reloadSessions, sessionId, title],
  );

  const busy = pending !== null;
  const showEmpty = !sessionId && turns.length === 0 && !busy;

  return (
    <div className="flex min-h-full flex-1 flex-col">
      <div className="mx-auto w-full max-w-3xl flex-1 px-4 pb-4 pt-6 sm:px-6 sm:pt-10">
        {sessionId && title && (
          <h1 dir="auto" className="mb-5 truncate text-start text-lg font-semibold">
            {title}
          </h1>
        )}
        {showEmpty && <EmptyHome onAsk={send} busy={busy} />}
        {loading && <LoadingBlock />}
        {loadError != null && <ErrorBlock error={loadError} onRetry={() => setLoadTick((n) => n + 1)} />}

        <div className="space-y-5" aria-live="polite">
          {turns.map((item) => {
            if (item.kind === 'live') {
              const r = item.response;
              const citations = r.verdicts.flatMap((v) => v.citations);
              return (
                <div key={item.key} className="space-y-3">
                  <UserMessage text={item.question} />
                  <AssistantMessage
                    answer={r.answer}
                    language={r.language}
                    turnStatus={r.turn_status}
                    requiresReview={r.requires_human_review}
                    grounding={r.grounding_status}
                    verdicts={r.verdicts}
                    citations={citations}
                    onRetry={() => send(item.question)}
                    retryDisabled={busy || locked}
                    footer={
                      r.turn_status === 'completed' && r.requires_human_review ? (
                        <AskAdvisorReview question={item.question} answer={r.answer} language={r.language} verdicts={r.verdicts} citations={citations} />
                      ) : null
                    }
                  />
                </div>
              );
            }
            const h = item.turn;
            const citations = looseCitations(h.citations);
            return (
              <div key={item.key} className="space-y-3">
                <UserMessage text={h.user_message} />
                <AssistantMessage
                  answer={h.assistant_answer}
                  language={null}
                  requiresReview={h.requires_human_review}
                  citations={citations}
                  footer={
                    h.requires_human_review ? (
                      <AskAdvisorReview question={h.user_message} answer={h.assistant_answer} language={null} citations={citations} />
                    ) : null
                  }
                />
              </div>
            );
          })}
          {pending !== null && (
            <div className="space-y-3">
              <UserMessage text={pending} />
              <WaitingIndicator />
            </div>
          )}
        </div>
        <div ref={bottomRef} />
      </div>

      <div className="sticky bottom-0 z-10 bg-gradient-to-t from-canvas via-canvas to-canvas/0 pt-4">
        <div className="mx-auto w-full max-w-3xl space-y-2.5 px-4 pb-4 sm:px-6">
          {banner && (
            <Alert
              tone={banner.tone}
              actions={
                <>
                  {banner.retry && (
                    <Button size="sm" variant="secondary" disabled={busy} onClick={() => send(banner.retry!)}>
                      <Icon name="refresh" size={16} />
                      {t('common.retry')}
                    </Button>
                  )}
                  {banner.newChat && (
                    <Button size="sm" onClick={() => navigate('/', { state: { fresh: Date.now(), restore: draft } satisfies LocationState })}>
                      <Icon name="plus" size={16} />
                      {t('err.newChat')}
                    </Button>
                  )}
                  <Button size="sm" variant="ghost" onClick={() => setBanner(null)}>
                    {t('err.dismiss')}
                  </Button>
                </>
              }
            >
              {t(banner.key)}
            </Alert>
          )}
          <Composer value={draft} onChange={setDraft} onSend={send} busy={busy} disabled={locked} autoFocus={!sessionId} />
          <Disclaimer className="text-center" />
        </div>
      </div>
    </div>
  );
}
