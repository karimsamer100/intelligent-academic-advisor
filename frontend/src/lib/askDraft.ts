import { newId } from './newId';

/**
 * The unsent question to the advisor, kept while the tab is open.
 *
 * It is stored with the account that wrote it and cleared on sign-out, so the
 * next student using the same tab never sees it.
 */
const KEY = 'aa.askDraft.v2';
const REQUEST_KEY = 'aa.askRequest.v1';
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

/**
 * The ID of one send. The same question and plan keep it, also after a refresh, so
 * trying again after a lost answer never gives the advisor the question twice.
 */
export function askRequestId(owner: string | undefined, content: string): string {
  try {
    const saved = JSON.parse(window.sessionStorage.getItem(REQUEST_KEY) ?? 'null') as { owner?: string; content?: string; id?: string } | null;
    if (saved?.id && saved.owner === owner && saved.content === content) return saved.id;
    const id = newId();
    window.sessionStorage.setItem(REQUEST_KEY, JSON.stringify({ owner, content, id }));
    return id;
  } catch {
    return newId();
  }
}

export function forgetAskRequest(): void {
  try {
    window.sessionStorage.removeItem(REQUEST_KEY);
  } catch {
    /* storage unavailable: nothing was saved */
  }
}

export function clearAskDraft(): void {
  try {
    window.sessionStorage.removeItem(KEY);
    window.sessionStorage.removeItem(OLD_KEY);
    window.sessionStorage.removeItem(REQUEST_KEY);
  } catch {
    /* storage unavailable: nothing was saved */
  }
}
