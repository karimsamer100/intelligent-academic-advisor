import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { ext, type AuthAccount, type Role, type SignInRequest } from '../api';

// TODO(backend): real authentication. Today sign-in only chooses the UI;
// the backend binds the student from DEV_STUDENT_ID.

interface AuthValue {
  account: AuthAccount | null;
  signIn: (req: SignInRequest) => Promise<AuthAccount>;
  signOut: () => Promise<void>;
  refresh: () => void;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [account, setAccount] = useState<AuthAccount | null>(() => ext.getCurrentAccount());

  const signIn = useCallback(async (req: SignInRequest) => {
    const signedIn = await ext.signIn(req);
    setAccount(signedIn);
    return signedIn;
  }, []);

  const signOut = useCallback(async () => {
    await ext.signOut();
    setAccount(null);
  }, []);

  const refresh = useCallback(() => setAccount(ext.getCurrentAccount()), []);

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
