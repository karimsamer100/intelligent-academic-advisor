import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { AUTH_EXPIRED_EVENT, ext, isApiError, type AuthAccount, type Role, type SignInRequest } from '../api';
import { clearAskDraft } from '../lib/askDraft';
import { clearChatCache } from '../lib/chatCache';

// Sign-in returns a bearer token (backend AUTH_MODE=demo). The backend binds the
// student from that token, so the UI never sends a student id.

interface AuthValue {
  account: AuthAccount | null;
  signIn: (req: SignInRequest) => Promise<AuthAccount>;
  signOut: () => Promise<void>;
  refresh: () => void;
}

const AuthContext = createContext<AuthValue | null>(null);

/** What one student wrote must not be there for the next one in this tab. */
function clearPrivateState() {
  clearChatCache();
  clearAskDraft();
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [account, setAccount] = useState<AuthAccount | null>(() => ext.getCurrentAccount());

  const signIn = useCallback(async (req: SignInRequest) => {
    const signedIn = await ext.signIn(req);
    clearPrivateState();
    setAccount(signedIn);
    return signedIn;
  }, []);

  const signOut = useCallback(async () => {
    await ext.signOut();
    clearPrivateState();
    setAccount(null);
  }, []);

  // Re-read the account from the backend (e.g. first_sign_in flips after an import).
  const refresh = useCallback(() => {
    setAccount(ext.getCurrentAccount());
    ext.fetchCurrentAccount().then(setAccount, (err) => {
      if (isApiError(err) && err.status === 401) setAccount(null);
    });
  }, []);

  // A 401 on any call means the token expired: drop the account so the guards send the user to sign in.
  useEffect(() => {
    const onExpired = () => {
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

  const value = useMemo(() => ({ account, signIn, signOut, refresh }), [account, signIn, signOut, refresh]);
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

/** Route guard: signed-in users of the given role only. */
export function RequireRole({ role, children }: { role: Role; children: ReactNode }) {
  const { account } = useAuth();
  const location = useLocation();
  if (!account) return <Navigate to="/sign-in" replace state={{ from: location.pathname }} />;
  if (account.role !== role) return <Navigate to={homePathFor(account)} replace />;
  return <>{children}</>;
}
