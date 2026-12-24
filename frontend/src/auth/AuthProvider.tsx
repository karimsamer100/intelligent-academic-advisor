import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { AUTH_EXPIRED_EVENT, ext, getToken, isApiError, SIGNING_OUT_EVENT, type AuthAccount, type Role, type SignInRequest } from '../api';
import { clearAskDraft } from '../lib/askDraft';
import { clearChatCache } from '../lib/chatCache';
import { clearPendingPlan } from '../lib/planDraft';
import { remembered } from '../lib/remembered';
import { clearReplyDrafts } from '../lib/replyDraft';

// Sign-in returns a bearer token (backend AUTH_MODE=demo). The backend binds the
// student from that token, so the UI never sends a student id.

interface AuthValue {
  account: AuthAccount | null;
  signIn: (req: SignInRequest) => Promise<AuthAccount>;
  signOut: () => Promise<void>;
  refresh: () => void;
  /** Set when the session ended by itself: who was signed in, and on which page. */
  ended: EndedSession | null;
  /** The user signed out themselves: the next person starts on their own home page. */
  signedOut: boolean;
}

export interface EndedSession {
  account_id: string;
  path: string;
}

const AuthContext = createContext<AuthValue | null>(null);

/** What one student wrote must not be there for the next one in this tab. */
function clearPrivateState() {
  clearChatCache();
  clearAskDraft();
  clearReplyDrafts();
  clearPendingPlan();
  remembered.clear();
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [account, setAccount] = useState<AuthAccount | null>(() => ext.getCurrentAccount());
  const [ended, setEnded] = useState<EndedSession | null>(null);
  const [signedOut, setSignedOut] = useState(false);
  const location = useLocation();
  const pathRef = useRef('/');
  pathRef.current = location.pathname + location.search;

  const signIn = useCallback(async (req: SignInRequest) => {
    const signedIn = await ext.signIn(req);
    clearPrivateState();
    setSignedOut(false);
    setAccount(signedIn);
    return signedIn;
  }, []);

  const signOut = useCallback(async () => {
    window.dispatchEvent(new Event(SIGNING_OUT_EVENT));
    setEnded(null);
    setSignedOut(true);
    clearPrivateState();
    await ext.signOut();
    setAccount(null);
  }, []);

  // Re-read the account from the backend (e.g. first_sign_in flips after an import).
  const refresh = useCallback(() => {
    setAccount(ext.getCurrentAccount());
    // A late answer (or a late 401) about an earlier account never changes who is signed in now.
    ext.fetchCurrentAccount().then(
      (fresh) => setAccount((now) => (now?.account_id === fresh.account_id ? fresh : now)),
      (err) => {
        if (!isApiError(err) || err.status !== 401) return;
        // The account is still here but its token is not: nothing would work until a new sign-in.
        if (!getToken() && ext.getCurrentAccount()) window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
        else setAccount(ext.getCurrentAccount());
      },
    );
  }, []);

  // A 401 on any call means the token expired: drop the account so the guards send the user to sign in.
  useEffect(() => {
    const onExpired = () => {
      const last = ext.getCurrentAccount();
      if (last) setEnded({ account_id: last.account_id, path: pathRef.current });
      ext.forgetAccount();
      clearPrivateState();
      setAccount(null);
    };
    window.addEventListener(AUTH_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, onExpired);
  }, []);

  // A stored account from an earlier visit is checked once against the backend.
  useEffect(() => {
    if (ext.getCurrentAccount()) refresh();
  }, [refresh]);

  const value = useMemo(() => ({ account, signIn, signOut, refresh, ended, signedOut }), [account, signIn, signOut, refresh, ended, signedOut]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}

export function homePathFor(account: AuthAccount): string {
  if (account.role === 'advisor') return '/advisor';
  return account.first_sign_in ? '/welcome' : '/';
}

/** Where a sign-in lands: back on the page the session ended on, for the same person only. */
export function landingPath(account: AuthAccount, ended: EndedSession | null, from?: string): string {
  const home = homePathFor(account);
  if (account.role === 'student' && account.first_sign_in) return home;
  const path = ended ? (ended.account_id === account.account_id ? ended.path : undefined) : from;
  if (!path || path === '/sign-in') return home;
  return path.startsWith('/advisor') === (account.role === 'advisor') ? path : home;
}

/** Route guard: signed-in users of the given role only. */
export function RequireRole({ role, children }: { role: Role; children: ReactNode }) {
  const { account, signedOut } = useAuth();
  const location = useLocation();
  if (!account) return <Navigate to="/sign-in" replace state={signedOut ? null : { from: location.pathname + location.search }} />;
  if (account.role !== role) return <Navigate to={homePathFor(account)} replace />;
  return <>{children}</>;
}
