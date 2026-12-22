import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { isApiError, type ChatResponse, type GroundingStatus, type SessionTurnItem } from '../../api';
import { getSession, sendChat } from '../../data';
import { AskAdvisorReview } from '../../components/cases';
import { AssistantMessage, Composer, FullNotice, UserMessage, WaitingIndicator } from '../../components/chat';
import { Glyph, LangButton } from '../../components/shell';
import { useStudentData } from '../../components/StudentLayout';
import { Alert, Button, ErrorBlock, Icon, LoadingBlock } from '../../components/ui';
import { Logo } from '../../components/Logo';
import { OverviewHome } from './OverviewHome';
import { useI18n } from '../../i18n/I18nProvider';
import type { MessageKey } from '../../i18n/en';
import { looseCitations } from '../../lib/answer';
import { errorKey } from '../../lib/format';
import { dropChatCache, readChatCache, writeChatCache } from '../../lib/chatCache';
import { newId } from '../../lib/newId';
import { useAuth } from '../../auth/AuthProvider';

/** One exchange on screen: a live reply (full ChatResponse) or a stored history turn. */
type DisplayTurn =
  | { kind: 'live'; key: string; question: string; response: ChatResponse }
  | { kind: 'history'; key: string; turn: SessionTurnItem };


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
  if (code === 'CHAT_IDENTITY_UNAVAILABLE' || code === 'CHAT_NOT_AVAILABLE' || code === 'VALIDATION_ERROR') return { key, tone: 'danger' };
  if (code === 'CHAT_STORAGE_UNAVAILABLE') return { key, tone: 'danger', retry: message };
  return { key, tone: 'danger', retry: message };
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
  const [leaving, setLeaving] = useState(false);
  const [settle, setSettle] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inFlight = useRef(false);
  // A retry of the same text after an error is the same send, so it keeps its id
  // and the server never answers (or stores) it twice.
  const lastSend = useRef<{ message: string; session?: string; id: string } | null>(null);
  const owner = useAuth().account?.account_id;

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
      setSettle(false);
      return;
    }
    const cached = readChatCache<DisplayTurn>(owner, sessionId);
    if (cached) {
      setTitle(cached.title);
      setTurns(cached.turns);
      return;
    }
    let alive = true;
    setLoading(true);
    setTurns([]);
    getSession(sessionId)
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
      try {
        // Home → chat: the home view leaves first, then the conversation settles in.
        if (!sessionId && turns.length === 0) {
          setLeaving(true);
          await new Promise((resolve) => window.setTimeout(resolve, 340));
          setLeaving(false);
          setSettle(true);
        }
        setPending(message);
        setBanner(null);
        setDraft('');
        const again = lastSend.current;
        const id = again && again.message === message && again.session === sessionId ? again.id : newId();
        lastSend.current = { message, session: sessionId, id };
        const response = await sendChat({ message, ...(sessionId ? { session_id: sessionId } : {}), request_id: id });
        if (response.turn_status === 'completed') lastSend.current = null;
        const turn: DisplayTurn = { kind: 'live', key: `l${response.session_id}-${response.turn_index}`, question: message, response };
        setTurns((prev) => {
          const next = [...prev, turn];
          writeChatCache(owner, response.session_id, title || message, next);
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
          if (sessionId) dropChatCache(sessionId);
          reloadSessions();
          navigate('/', { replace: true, state: { restore: message, banner: 'err.CHAT_SESSION_NOT_FOUND' } satisfies LocationState });
          return;
        }
        if (isApiError(err) && err.code === 'CHAT_SESSION_TURN_LIMIT') setLocked(true);
        setDraft(message);
        setBanner(bannerFor(err, message));
      } finally {
        inFlight.current = false;
        setLeaving(false);
        setPending(null);
      }
    },
    [locked, navigate, owner, reloadSessions, sessionId, title, turns.length],
  );

  const busy = pending !== null;
  const showHome = !sessionId && turns.length === 0 && !busy;
  const inChat = !showHome;
  const newChat = () => navigate('/', { state: { fresh: Date.now(), restore: draft } satisfies LocationState });

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {inChat ? (
        <header className="o2-top sticky top-0 z-20">
          <Link to="/" state={{ fresh: Date.now() }} className="o2-ib">
            <span className="o2-flip inline-flex"><Glyph d="M15 6l-6 6 6 6" size={18} stroke={2} /></span>
            <span>{t('nav.overview')}</span>
          </Link>
          <span dir="auto" className="ttl text-start">{title || (turns[0]?.kind === 'live' ? turns[0].question : '')}</span>
          <button type="button" className="o2-ib" style={{ border: '1px solid #D2D7E3' }} onClick={() => navigate('/', { state: { fresh: Date.now() } satisfies LocationState })}>
            <Glyph d="M12 5v14M5 12h14" size={16} stroke={2} />
            <span>{t('nav.newChat')}</span>
          </button>
        </header>
      ) : (
        <div className="lg:hidden">
          <header className="o2-top">
            <Logo variant="light" size={30} />
            <span className="ttl">{t('app.name')}</span>
            <LangButton className="o2-ib" />
          </header>
        </div>
      )}

      <div className={`aa-scroll flex-1${showHome ? ' aa-pat' : ''}`}>
        {showHome && (
          <div className={leaving ? 'aa-leave' : ''}>
            <OverviewHome onAsk={send} busy={busy || leaving} />
          </div>
        )}
        {inChat && (
          <div className="o2-chat px-4 pb-5 pt-[18px] lg:px-8 lg:pb-6 lg:pt-7" role="log" aria-live="polite" aria-label={t('chat.convLabel')}>
            {loading && <LoadingBlock />}
            {loadError != null && <ErrorBlock error={loadError} onRetry={() => setLoadTick((n) => n + 1)} />}
            {turns.map((item) => {
              if (item.kind === 'live') {
                const r = item.response;
                const citations = r.verdicts.flatMap((v) => v.citations);
                return (
                  <div key={item.key} className="contents">
                    <UserMessage text={item.question} />
                    <AssistantMessage
                      answer={r.answer}
                      language={r.language}
                      turnStatus={r.turn_status}
                      requiresReview={r.requires_human_review}
                      grounding={r.grounding_status}
                      verdicts={r.verdicts}
                      citations={citations}
                      receipt={r.receipt}
                      onRetry={() => send(item.question)}
                      retryDisabled={busy || locked}
                      footer={
                        r.turn_status === 'completed' ? (
                          <AskAdvisorReview quiet={!r.requires_human_review} sessionId={r.session_id} turnIndex={r.turn_index} question={item.question} answer={r.answer} language={r.language} verdicts={r.verdicts} citations={citations} />
                        ) : null
                      }
                    />
                  </div>
                );
              }
              const h = item.turn;
              const verdicts = h.verdicts ?? [];
              const language = h.language ?? null;
              const citations = verdicts.length ? verdicts.flatMap((v) => v.citations ?? []) : looseCitations(h.citations);
              return (
                <div key={item.key} className="contents">
                  <UserMessage text={h.user_message} />
                  <AssistantMessage
                    answer={h.assistant_answer}
                    language={language}
                    requiresReview={h.requires_human_review}
                    grounding={(h.grounding_status ?? undefined) as GroundingStatus | undefined}
                    verdicts={verdicts}
                    citations={citations}
                    receipt={h.receipt}
                    footer={
                      sessionId ? (
                        <AskAdvisorReview quiet={!h.requires_human_review} sessionId={sessionId} turnIndex={h.turn_index} question={h.user_message} answer={h.assistant_answer} language={language} verdicts={verdicts} citations={citations} />
                      ) : null
                    }
                  />
                </div>
              );
            })}
            {pending !== null && (
              <div className="contents">
                <UserMessage text={pending} />
                <WaitingIndicator question={pending} />
              </div>
            )}
            {locked && <FullNotice onNewChat={newChat} />}
            <div ref={bottomRef} />
          </div>
        )}
      </div>

      <div className={`o2-dock${showHome ? ' aa-pat' : ''} sticky bottom-[66px] z-10 px-3 pb-2.5 pt-2 lg:bottom-0 lg:px-10 lg:pb-3.5 lg:pt-3${settle && inChat ? ' aa-settle' : ''}`}>
        {banner && !(locked && banner.newChat) && (
          <div className="mx-auto mb-2.5 max-w-[1000px]">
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
                    <Button size="sm" onClick={newChat}>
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
          </div>
        )}
        <Composer value={draft} onChange={setDraft} onSend={send} busy={busy} disabled={locked} autoFocus={!sessionId} followUp={inChat} />
        <p className="o2-guide">{t('app.disclaimer')}</p>
      </div>
    </div>
  );
}
