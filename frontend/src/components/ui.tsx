import type { ButtonHTMLAttributes, ReactNode } from 'react';
import type { ReviewCaseStatus } from '../api';
import { useI18n } from '../i18n/I18nProvider';
import { sourceName, uniqueCitations, type Tone } from '../lib/answer';
import { errorKey } from '../lib/format';

// ------------------------------------------------------------------ icons

const PATHS = {
  check: 'M5 12.5l4.5 4.5L19 7.5',
  x: 'M6 6l12 12M18 6L6 18',
  flag: 'M5 21V4m0 0h11l-2 4 2 4H5',
  info: 'M12 8h.01M11 12h1v5h1M12 21a9 9 0 100-18 9 9 0 000 18z',
  alert: 'M12 9v4m0 4h.01M10.3 3.9L2 18a2 2 0 001.7 3h16.6a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z',
  lock: 'M7 11V8a5 5 0 0110 0v3M5 11h14v10H5z',
  send: 'M4 12l16-8-6 16-2.5-6.5z',
  plus: 'M12 5v14M5 12h14',
  trash: 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3',
  menu: 'M4 7h16M4 12h16M4 17h16',
  arrow: 'M5 12h14m-5-5l5 5-5 5',
  globe: 'M12 21a9 9 0 100-18 9 9 0 000 18zM3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z',
  doc: 'M7 3h7l5 5v13H7zM14 3v5h5',
  signout: 'M15 4h4v16h-4M10 8l-4 4 4 4M6 12h11',
  home: 'M4 11l8-7 8 7v9h-5v-6H9v6H4z',
  chart: 'M4 20V10m6 10V4m6 16v-8m4 8H2',
  book: 'M4 5a2 2 0 012-2h13v16H6a2 2 0 00-2 2zM4 5v16',
  user: 'M12 12a4 4 0 100-8 4 4 0 000 8zm-8 9a8 8 0 0116 0',
  users: 'M9 11a4 4 0 100-8 4 4 0 000 8zM2 21a7 7 0 0114 0M16 3.5a4 4 0 010 7.5M22 21a7 7 0 00-4-6.3',
  inbox: 'M3 13l3-9h12l3 9v7H3zM3 13h5l1 3h6l1-3h5',
  refresh: 'M20 11a8 8 0 10-2.3 5.7M20 4v7h-7',
  search: 'M11 18a7 7 0 100-14 7 7 0 000 14zm5-2l5 5',
  dot: 'M12 12m-4 0a4 4 0 108 0 4 4 0 10-8 0',
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 18, className = '', label }: { name: IconName; size?: number; className?: string; label?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill={name === 'dot' ? 'currentColor' : 'none'}
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={`shrink-0 ${className}`}
      aria-hidden={label ? undefined : true}
      role={label ? 'img' : undefined}
      aria-label={label}
    >
      <path d={PATHS[name]} />
    </svg>
  );
}

// ------------------------------------------------------------------ buttons

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger';
const VARIANTS: Record<Variant, string> = {
  primary: 'bg-primary text-white hover:bg-primary-hover disabled:bg-muted/60',
  secondary: 'bg-surface text-ink border border-line hover:border-primary disabled:text-muted',
  ghost: 'text-ink hover:bg-ink/5 disabled:text-muted',
  danger: 'text-danger hover:bg-danger-soft',
};

export function Button({
  variant = 'primary',
  size = 'md',
  className = '',
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: 'sm' | 'md' }) {
  const sizing = size === 'sm' ? 'px-3 py-1.5 text-sm' : 'px-4 py-2.5 text-[15px]';
  return (
    <button
      type="button"
      {...rest}
      className={`inline-flex items-center justify-center gap-2 rounded-[10px] font-medium transition-colors ${sizing} ${VARIANTS[variant]} ${className}`}
    >
      {children}
    </button>
  );
}

// ------------------------------------------------------------------ chips

const TONES: Record<Tone, string> = {
  ok: 'bg-ok-soft text-ok border-ok/25',
  danger: 'bg-danger-soft text-danger border-danger/25',
  review: 'bg-review-soft text-review border-review/30',
  neutral: 'bg-subtle text-ink border-line',
};
const TONE_ICON: Record<Tone, IconName> = { ok: 'check', danger: 'x', review: 'flag', neutral: 'info' };

/** Status is never colour alone: every chip has an icon and a text label. */
export function Chip({ tone, children, icon }: { tone: Tone; children: ReactNode; icon?: IconName }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[13px] font-medium ${TONES[tone]}`}>
      <Icon name={icon ?? TONE_ICON[tone]} size={14} />
      {children}
    </span>
  );
}

/** Advisors see an unopened case as "New"; students see it as "Sent". */
export function CaseStatusChip({ status, audience = 'student' }: { status: ReviewCaseStatus; audience?: 'student' | 'advisor' }) {
  const { t } = useI18n();
  if (status === 'REVIEWED') return <Chip tone="ok">{t('status.REVIEWED')}</Chip>;
  const isNew = status === 'SENT';
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-ink/20 bg-surface px-2.5 py-0.5 text-[13px] font-medium">
      <span className={`h-2 w-2 rounded-full ${isNew ? 'bg-signal' : 'bg-muted'}`} aria-hidden />
      {isNew ? t(audience === 'advisor' ? 'status.NEW' : 'status.SENT') : t('status.IN_REVIEW')}
    </span>
  );
}

// ------------------------------------------------------------------ alerts

export function Alert({
  tone = 'neutral',
  title,
  children,
  actions,
}: {
  tone?: Tone;
  title?: ReactNode;
  children?: ReactNode;
  actions?: ReactNode;
}) {
  const icon: IconName = tone === 'danger' ? 'alert' : tone === 'review' ? 'flag' : tone === 'ok' ? 'check' : 'info';
  return (
    <div role={tone === 'danger' ? 'alert' : 'status'} className={`flex gap-3 rounded-xl border p-3.5 ${TONES[tone]}`}>
      <Icon name={icon} className="mt-0.5" />
      <div className="min-w-0 flex-1 text-ink">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className="text-[15px]">{children}</div>}
        {actions && <div className="mt-2.5 flex flex-wrap gap-2">{actions}</div>}
      </div>
    </div>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 text-muted">
      <span className="flex gap-1" aria-hidden>
        <span className="aa-dot h-1.5 w-1.5 rounded-full bg-current" />
        <span className="aa-dot h-1.5 w-1.5 rounded-full bg-current [animation-delay:.2s]" />
        <span className="aa-dot h-1.5 w-1.5 rounded-full bg-current [animation-delay:.4s]" />
      </span>
      {label && <span className="text-sm">{label}</span>}
    </div>
  );
}

export function LoadingBlock() {
  const { t } = useI18n();
  return (
    <div className="py-10">
      <Spinner label={t('common.loading')} />
    </div>
  );
}

export function ErrorBlock({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { t } = useI18n();
  return (
    <Alert
      tone="danger"
      actions={
        onRetry && (
          <Button size="sm" variant="secondary" onClick={onRetry}>
            <Icon name="refresh" size={16} />
            {t('common.retry')}
          </Button>
        )
      }
    >
      {t(errorKey(error))}
    </Alert>
  );
}

// ------------------------------------------------------------------ misc

export function Logo({ inverted = false }: { inverted?: boolean }) {
  return (
    <span
      aria-hidden
      className={`relative inline-flex h-9 w-9 items-center justify-center rounded-[9px] ${inverted ? 'bg-white' : 'bg-primary'}`}
    >
      <span className={`absolute bottom-[11px] start-[8px] h-[3px] w-[12px] rounded-sm ${inverted ? 'bg-primary' : 'bg-white'}`} />
      <span className="absolute end-[7px] top-[8px] h-[7px] w-[7px] rounded-[2px] bg-signal" />
    </span>
  );
}

export function LanguageToggle({ className = '' }: { className?: string }) {
  const { locale, setLocale } = useI18n();
  return (
    <div role="group" aria-label="Language / اللغة" className={`inline-flex rounded-[10px] border border-line bg-canvas p-1 ${className}`}>
      {(['ar', 'en'] as const).map((l) => (
        <button
          key={l}
          type="button"
          lang={l}
          aria-pressed={locale === l}
          onClick={() => setLocale(l)}
          className={`rounded-md px-3 py-1 text-sm ${locale === l ? 'bg-surface font-semibold shadow-sm' : 'text-muted hover:text-ink'}`}
        >
          {l === 'ar' ? 'العربية' : 'English'}
        </button>
      ))}
    </div>
  );
}

export function Disclaimer({ className = '' }: { className?: string }) {
  const { t } = useI18n();
  return <p className={`text-[13px] text-muted ${className}`}>{t('app.disclaimer')}</p>;
}

export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-[28px] font-semibold leading-tight tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-muted">{subtitle}</p>}
      </div>
      {actions}
    </div>
  );
}

/** Sent → In review → Reviewed, with the current step marked for screen readers too. */
export function ReviewStepper({ status }: { status: ReviewCaseStatus }) {
  const { t } = useI18n();
  const steps: ReviewCaseStatus[] = ['SENT', 'IN_REVIEW', 'REVIEWED'];
  const current = steps.indexOf(status);
  return (
    <ol className="flex items-center gap-2 text-[13px]">
      {steps.map((s, i) => {
        const done = i < current || status === 'REVIEWED';
        const isCurrent = i === current && status !== 'REVIEWED';
        return (
          <li key={s} className="flex items-center gap-2">
            <span
              className={`flex h-5 w-5 items-center justify-center rounded-full border-2 ${
                done ? 'border-primary bg-primary text-white' : isCurrent ? 'border-signal bg-surface' : 'border-line bg-surface'
              }`}
              aria-hidden
            >
              {done && <Icon name="check" size={12} />}
              {isCurrent && <span className="h-2 w-2 rounded-full bg-primary" />}
            </span>
            <span className={done || isCurrent ? 'font-medium text-ink' : 'text-muted'}>
              {t(`status.${s}`)}
              {isCurrent && <span className="sr-only"> {t('common.currentStep')}</span>}
            </span>
            {i < steps.length - 1 && <span className="h-px w-5 bg-line sm:w-8" aria-hidden />}
          </li>
        );
      })}
    </ol>
  );
}

export function CitationList({ citations, label = true }: { citations: Array<{ source_id: string; page?: number | string | null }>; label?: boolean }) {
  const { t, locale } = useI18n();
  const list = uniqueCitations(citations);
  if (!list.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-[13px]">
      {label && <span className="text-muted">{t('chat.sources')}:</span>}
      {list.map((c) => (
        <span key={`${c.source_id}-${c.page}`} className="inline-flex items-center gap-1 rounded-md border border-line bg-subtle px-2 py-0.5">
          <Icon name="doc" size={13} className="text-muted" />
          <span>{sourceName(c.source_id, locale)}</span>
          {c.page !== null && c.page !== undefined && (
            <span className="text-muted">
              {locale === 'ar' ? '، ' : ' · '}
              {t('chat.page', { page: c.page })}
            </span>
          )}
        </span>
      ))}
    </div>
  );
}

export function EmptyState({ icon = 'inbox', title, children, action }: { icon?: IconName; title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="card flex flex-col items-center px-6 py-12 text-center">
      <span className="mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-subtle text-muted">
        <Icon name={icon} />
      </span>
      <p className="font-semibold">{title}</p>
      {children && <p className="mt-1 max-w-md text-muted">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
