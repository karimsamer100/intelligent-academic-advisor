import { useId, useState, type FormEvent, type ReactNode } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { isApiError, type Role } from '../api';
import { sampleAccounts } from '../data';
import { landingPath, useAuth } from '../auth/AuthProvider';
import { Button, Disclaimer, Icon, LanguageToggle } from '../components/ui';
import { Logo } from '../components/Logo';
import { usePageTitle } from '../hooks/usePageTitle';
import { useI18n } from '../i18n/I18nProvider';

/** Two-column frame shared by sign-in, welcome and import. */
export function AuthFrame({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const points = [
    ['signin.p1.t', 'signin.p1.d'],
    ['signin.p2.t', 'signin.p2.d'],
    ['signin.p3.t', 'signin.p3.d'],
  ] as const;
  return (
    <div className="flex min-h-screen flex-col lg:flex-row">
      <aside className="bg-primary text-white lg:flex lg:w-[44%] lg:flex-col lg:justify-between lg:p-14">
        <div className="flex items-center gap-3 p-4 lg:p-0">
          <span className="lg:hidden"><Logo variant="dark" size={30} cut="#223050" /></span>
          <span className="max-lg:hidden"><Logo variant="dark" size={40} cut="#223050" /></span>
          <span>
            <span className="block font-semibold">{t('app.name')}</span>
            <span className="block text-[12px] text-white/70">{t('app.program')}</span>
          </span>
        </div>
        <div className="hidden lg:block">
          <p className="max-w-md text-[38px] font-semibold leading-[1.15] tracking-tight">{t('signin.pitch')}</p>
          <ol className="mt-10 max-w-md space-y-6">
            {points.map(([title, body], i) => (
              <li key={title} className="flex gap-4">
                <span className="code mt-1 text-pink">0{i + 1}</span>
                <span>
                  <span className="block font-semibold">{t(title)}</span>
                  <span className="block text-white/75">{t(body)}</span>
                </span>
              </li>
            ))}
          </ol>
        </div>
        <p className="hidden border-t border-white/15 pt-5 text-[13px] text-white/70 lg:block">{t('app.disclaimer')}</p>
      </aside>
      <main className="aa-pat flex flex-1 flex-col px-5 py-6 sm:px-10">
        <div className="flex justify-end">
          <LanguageToggle />
        </div>
        <div className="mx-auto flex w-full max-w-[460px] flex-1 flex-col justify-center py-8">{children}</div>
        <Disclaimer className="text-center lg:hidden" />
      </main>
    </div>
  );
}

export function SignInPage() {
  const { t } = useI18n();
  const { account, signIn, ended } = useAuth();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from;
  usePageTitle(t('signin.title'));
  const idField = useId();
  const pwField = useId();
  const [role, setRole] = useState<Role>('student');
  const [accountId, setAccountId] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<'empty' | 'invalid' | 'limited' | 'other' | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (account) return <Navigate to={landingPath(account, ended, from)} replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!accountId.trim() || !password) {
      setError('empty');
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const signedIn = await signIn({ role, account_id: accountId, password });
      navigate(landingPath(signedIn, ended, from), { replace: true });
    } catch (err) {
      setError(isApiError(err) && err.status === 401 ? 'invalid' : isApiError(err) && err.status === 429 ? 'limited' : 'other');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthFrame>
      <h1 className="text-[30px] font-semibold tracking-tight">{t('signin.title')}</h1>
      <p className="mt-1 text-muted">{t('signin.subtitle')}</p>

      {ended && (
        <p role="status" className="mt-5 flex items-center gap-2 rounded-xl border border-review/30 bg-review-soft p-3.5 text-[15px]">
          <Icon name="info" />
          {t('signin.ended')}
        </p>
      )}

      <form onSubmit={submit} noValidate className="mt-7 space-y-5">
        <fieldset>
          <legend className="mb-2 text-sm font-medium">{t('signin.role')}</legend>
          <div className="grid grid-cols-2 gap-2">
            {(['student', 'advisor'] as const).map((r) => (
              <button
                key={r}
                type="button"
                aria-pressed={role === r}
                onClick={() => {
                  if (r !== role) {
                    setAccountId('');
                    setPassword('');
                  }
                  setRole(r);
                  setError(null);
                }}
                className={`flex items-center gap-2 rounded-xl border px-4 py-3 text-start font-medium ${
                  role === r ? 'border-primary bg-surface shadow-[0_0_0_3px_#5A3B6633]' : 'border-line bg-surface text-muted hover:border-primary'
                }`}
              >
                <Icon name={r === 'student' ? 'user' : 'users'} />
                {t(r === 'student' ? 'signin.student' : 'signin.advisor')}
              </button>
            ))}
          </div>
        </fieldset>
        <div>
          <label htmlFor={idField} className="mb-1.5 block text-sm font-medium">
            {t(role === 'student' ? 'signin.studentId' : 'signin.staffId')}
          </label>
          <input
            id={idField}
            dir="ltr"
            autoComplete="username"
            value={accountId}
            onChange={(e) => setAccountId(e.target.value)}
            placeholder={role === 'student' ? t('signin.idHint') : undefined}
            aria-invalid={error === 'empty' && !accountId.trim() ? true : undefined}
            className="field code text-start"
          />
        </div>
        <div>
          <label htmlFor={pwField} className="mb-1.5 block text-sm font-medium">
            {t('signin.password')}
          </label>
          <input
            id={pwField}
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-invalid={error === 'empty' && !password ? true : undefined}
            className="field"
          />
        </div>
        {error && (
          <p role="alert" className="flex items-center gap-2 text-sm text-danger">
            <Icon name="alert" size={16} />
            {t(error === 'empty' ? 'signin.errorEmpty' : error === 'invalid' ? 'signin.errorInvalid' : error === 'limited' ? 'signin.errorLimited' : 'err.generic')}
          </p>
        )}
        <Button type="submit" disabled={submitting} className="w-full">
          {submitting ? t('signin.submitting') : t('signin.submit')}
        </Button>
      </form>

      {/* Demo accounts (fake). Remove with university sign-in. */}
      {sampleAccounts.length > 0 && <section className="mt-8 rounded-xl border border-dashed border-ink/25 p-4" aria-labelledby="samples-h">
        <h2 id="samples-h" className="flex items-center gap-2 text-sm font-semibold"><span aria-hidden="true" className="inline-block h-2 w-2 bg-plum" />{t('signin.samples')}</h2>
        <p className="text-[13px] text-muted">{t('signin.samplesNote')}</p>
        <ul className="mt-2.5 space-y-1.5">
          {sampleAccounts.map((a) => (
            <li key={a.account_id} className="flex items-center justify-between gap-3 text-sm">
              <span className="flex min-w-0 items-center gap-2">
                <span dir="ltr" className="code font-medium">{a.account_id}</span>
                <span className="text-muted">{a.label}</span>
              </span>
              <button
                type="button"
                className="text-[13px] font-medium underline underline-offset-4"
                onClick={() => {
                  setRole(a.role);
                  setAccountId(a.account_id);
                  setPassword(a.password);
                  setError(null);
                }}
              >
                {t('signin.use')}
              </button>
            </li>
          ))}
        </ul>
      </section>}
    </AuthFrame>
  );
}

export function WelcomePage() {
  const { t } = useI18n();
  const { account } = useAuth();
  usePageTitle(t('welcome.cta'));
  const steps = [
    ['welcome.s1.t', 'welcome.s1.d'],
    ['welcome.s2.t', 'welcome.s2.d'],
    ['welcome.s3.t', 'welcome.s3.d'],
  ] as const;
  return (
    <AuthFrame>
      <p className="text-[13px] font-semibold uppercase tracking-wide text-muted">{t('welcome.eyebrow')}</p>
      <h1 className="mt-2 text-[34px] font-semibold tracking-tight">{t('welcome.title', { name: account?.first_name ?? '' })}</h1>
      <p className="mt-2 text-muted">{t('welcome.body')}</p>
      <ol className="card mt-6 divide-y divide-line">
        {steps.map(([title, body], i) => (
          <li key={title} className="flex gap-3 p-4">
            <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${i === 0 ? 'bg-primary text-white' : 'bg-subtle'}`}>
              {i + 1}
            </span>
            <span>
              <span className="block font-semibold">{t(title)}</span>
              <span className="block text-sm text-muted">{t(body)}</span>
            </span>
          </li>
        ))}
      </ol>
      <Link to="/import" className="mt-6 flex items-center justify-center gap-2 rounded-[10px] bg-primary px-4 py-3 font-medium text-white hover:bg-primary-hover">
        {t('welcome.cta')}
        <Icon name="arrow" size={16} className="rtl:-scale-x-100" />
      </Link>
      <p className="mt-4 flex gap-2 text-[13px] text-muted">
        <Icon name="lock" size={15} className="mt-0.5" />
        {t('welcome.privacy')}
      </p>
    </AuthFrame>
  );
}
