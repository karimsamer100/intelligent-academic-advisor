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
import { usePageTitle } from '../../hooks/usePageTitle';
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
  if (code === 'TIMEOUT') return { key: 'err.CHAT_TIMEOUT', tone: 'danger', retry: message };
  if (code === 'CHAT_SESSION_TURN_LIMIT') return { key, tone: 'review', newChat: true };
  if (code === 'CHAT_SESSION_BUSY') return { key, tone: 'review' };
  if (code === 'CHAT_IDENTITY_UNAVAILABLE' || code === 'CHAT_NOT_AVAILABLE' || code === 'VALIDATION_ERROR') return { key, tone: 'danger' };
  if (code === 'CHAT_STORAGE_UNAVAILABLE') return { key, tone: 'danger', retry: message };
  return { key, tone: 'danger', retry: message };
}

/** The browser's place in its history: it changes at the click, before the next page is drawn. */
const historyPlace = () => `${window.location.pathname} ${(window.history.state as { key?: string } | null)?.key ?? ''}`;

/** A reply arrived for a conversation whose page had been closed. */
const CHAT_UPDATED = 'aa:chat-updated';

/**
 * One `Conversation` per conversation, so nothing of one (a message on its way, a
 * draft, an error) is ever shown in another. A new conversation keeps its page when
 * its first answer gives it an address: "/" and then "/c/:id" are the same one.
 */
export function ChatPage() {
  const { sessionId } = useParams();
  const { fresh } = (useLocation().state ?? {}) as LocationState;
  const identity = useRef({ n: 0, key: '', session: '', arrived: false });
  const id = identity.current;
  let key: string;
  if (sessionId) {
    if (id.session === sessionId) id.arrived = true;
    key = id.session === sessionId ? id.key : `c-${sessionId}`;
  } else {
    if (id.arrived) {
      // Back on "/" after the last new conversation moved to its address: a new one starts.
      id.n += 1;
      id.arrived = false;
    }
    key = `new-${fresh ?? 0}-${id.n}`;
  }
  const adopt = (session: string) => {
    identity.current = { n: identity.current.n, key, session, arrived: false };
  };
  return <Conversation key={key} sessionId={sessionId} onAdopt={adopt} />;
}

function Conversation({ sessionId, onAdopt }: { sessionId: string | undefined; onAdopt: (session: string) => void }) {
  const { t } = useI18n();
  const navState = (useLocation().state ?? {}) as LocationState;
  const navigate = useNavigate();
  const { reloadSessions } = useStudentData();
  const owner = useAuth().account?.account_id;
  const [cached] = useState(() => (sessionId ? readChatCache<DisplayTurn>(owner, sessionId) : undefined));

  const [title, setTitle] = useState(cached?.title ?? '');
  const [turns, setTurns] = useState<DisplayTurn[]>(cached?.turns ?? []);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [loading, setLoading] = useState(!!sessionId && !cached);
  const [pending, setPending] = useState<string | null>(null);
  const [banner, setBanner] = useState<Banner | null>(navState.banner ? { key: navState.banner, tone: 'review' } : null);
  const [locked, setLocked] = useState(false);
  const [draft, setDraft] = useState(navState.restore ?? navState.ask ?? '');
  const [leaving, setLeaving] = useState(false);
  const [settle, setSettle] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inFlight = useRef(false);
  // A retry of the same text after an error is the same send, so it keeps its id
  // and the server never answers (or stores) it twice.
  const lastSend = useRef<{ message: string; session?: string; id: string } | null>(null);
  const open = useRef(true);
  usePageTitle(title || t(sessionId ? 'chat.convLabel' : 'nav.overview'));

  useEffect(() => {
    open.current = true;
    return () => {
      open.current = false;
    };
  }, []);

  const load = useCallback(
    async (session: string) => {
      setLoadError(null);
      try {
        const detail = await getSession(session);
        if (!open.current || inFlight.current) return;
        setTitle(detail.title);
        setTurns(detail.turns.map((turn) => ({ kind: 'history', key: `h${turn.turn_index}`, turn })));
      } catch (err) {
        if (!open.current) return;
        if (isApiError(err) && err.code === 'CHAT_SESSION_NOT_FOUND') {
          reloadSessions();
          navigate('/', { replace: true, state: { banner: 'err.CHAT_SESSION_GONE' } satisfies LocationState });
          return;
        }
        setLoadError(err);
      } finally {
        if (open.current) setLoading(false);
      }
    },
    [navigate, reloadSessions],
  );

  useEffect(() => {
    if (sessionId && !cached) void load(sessionId);
    // Only once per conversation: a new one that gets its address already has its turns.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!sessionId) return;
    const onUpdated = (e: Event) => {
      if ((e as CustomEvent<string>).detail === sessionId && !inFlight.current) void load(sessionId);
    };
    window.addEventListener(CHAT_UPDATED, onUpdated);
    return () => window.removeEventListener(CHAT_UPDATED, onUpdated);
  }, [sessionId, load]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'end' });
  }, [turns.length, pending]);

  const send = useCallback(
    async (message: string) => {
      // One request at a time per conversation.
      if (inFlight.current || locked) return;
      inFlight.current = true;
      const place = historyPlace();
      /** True once the student is on another page. A page on its way out gets the time to close. */
      const left = async () => {
        for (let i = 0; i < 10 && open.current && historyPlace() !== place; i += 1) await new Promise((resolve) => window.setTimeout(resolve, 50));
        return !open.current;
      };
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
        reloadSessions();
        if (await left()) {
          // The student is somewhere else by now: leave them there. The answer is in the
          // conversation list, and in the conversation itself if they opened it again.
          dropChatCache(response.session_id);
          window.dispatchEvent(new CustomEvent(CHAT_UPDATED, { detail: response.session_id }));
          return;
        }
        if (response.turn_status === 'completed') lastSend.current = null;
        const turn: DisplayTurn = { kind: 'live', key: `l${response.session_id}-${response.turn_index}-${id}`, question: message, response };
        // Trying a failed question again replaces the failed answer.
        const last = turns.at(-1);
        const kept = last?.kind === 'live' && last.response.turn_status === 'failed' && last.question === message ? turns.slice(0, -1) : turns;
        const next = [...kept, turn];
        setTurns(next);
        writeChatCache(owner, response.session_id, title || message, next);
        if (!sessionId) {
          setTitle(message);
          onAdopt(response.session_id);
          navigate(`/c/${response.session_id}`, { replace: true });
        }
      } catch (err) {
        if (await left()) return;
        if (isApiError(err) && err.code === 'CHAT_SESSION_NOT_FOUND') {
          // Expired or deleted: drop the session id and start a new chat with the same message ready.
          if (sessionId) dropChatCache(sessionId);
          reloadSessions();
          navigate('/', { replace: true, state: { restore: message, banner: 'err.CHAT_SESSION_NOT_FOUND' } satisfies LocationState });
          return;
        }
        if (isApiError(err) && err.code === 'REQUEST_ID_REUSED') lastSend.current = null;
        if (isApiError(err) && err.code === 'CHAT_SESSION_TURN_LIMIT') setLocked(true);
        setDraft((typed) => typed || message);
        setBanner(bannerFor(err, message));
      } finally {
        inFlight.current = false;
        if (open.current) {
          setLeaving(false);
          setPending(null);
        }
      }
    },
    [locked, navigate, onAdopt, owner, reloadSessions, sessionId, title, turns],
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
            {loadError != null && <ErrorBlock error={loadError} onRetry={() => { setLoading(true); if (sessionId) void load(sessionId); }} />}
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
