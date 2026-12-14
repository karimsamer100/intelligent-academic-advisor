const BODY = { light: '#5A3B66', dark: '#D6C7DD', mono: 'currentColor' } as const;
const RAYS = { light: '#D6C7DD', dark: '#FFFFFF', mono: 'currentColor' } as const;
const CUT = { light: '#FFFFFF', dark: '#162139', mono: '#FFFFFF' } as const;

/**
 * The "Path" mark. The winding path is a cut drawn in the background colour,
 * so `cut` must match whatever sits behind the logo.
 */
export function Logo({ variant = 'light', size = 30, cut }: { variant?: 'light' | 'dark' | 'mono'; size?: number; cut?: string }) {
  return (
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width={size} height={size} aria-hidden="true" focusable="false" className="shrink-0">
      <path fill={BODY[variant]} d="M21.5 61L25.4 18L32 4L38.6 18L42.5 61Z" />
      <path fill="none" stroke={cut ?? CUT[variant]} strokeWidth="3.2" strokeLinecap="round" d="M32 61C25.5 53 38.5 46.5 31.5 39.5C27.6 35.6 35.4 31 32 24" />
      <path fill="none" stroke={RAYS[variant]} strokeWidth="2.8" strokeLinecap="round" d="M38.5 7.5L46.5 2.5M40.8 13.2L50.5 12.6M25.5 7.5L17.5 2.5M23.2 13.2L13.5 12.6" />
    </svg>
  );
}
