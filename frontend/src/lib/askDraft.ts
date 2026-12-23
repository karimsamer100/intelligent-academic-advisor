/**
 * The unsent question to the advisor, kept while the tab is open.
 *
 * It is stored with the account that wrote it and cleared on sign-out, so the
 * next student using the same tab never sees it.
 */
const KEY = 'aa.askDraft.v2';
const OLD_KEY = 'aa.askDraft.v1'; // had no owner

export function readAskDraft(owner: string | undefined): string {
  if (!owner) return '';
  try {
    const saved = JSON.parse(window.sessionStorage.getItem(KEY) ?? 'null') as { owner?: string; text?: string } | null;
    return saved?.owner === owner && typeof saved.text === 'string' ? saved.text : '';
  } catch {
    return '';
  }
}

export function writeAskDraft(owner: string | undefined, text: string): void {
  if (!owner) return;
  try {
    window.sessionStorage.setItem(KEY, JSON.stringify({ owner, text }));
  } catch {
    /* storage unavailable: the text lasts until the page closes */
  }
}

export function clearAskDraft(): void {
  try {
    window.sessionStorage.removeItem(KEY);
    window.sessionStorage.removeItem(OLD_KEY);
  } catch {
    /* storage unavailable: nothing was saved */
  }
}
