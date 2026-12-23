/**
 * Replies an advisor started and did not send, one per case, while the tab is open.
 * Stored with the account that wrote them and cleared on sign-out.
 */
const KEY = 'aa.replyDrafts.v1';

interface Stored {
  owner: string;
  drafts: Record<string, string>;
}

function read(owner: string): Record<string, string> {
  try {
    const saved = JSON.parse(window.sessionStorage.getItem(KEY) ?? 'null') as Stored | null;
    return saved?.owner === owner && saved.drafts ? saved.drafts : {};
  } catch {
    return {};
  }
}

export function readReplyDraft(owner: string | undefined, caseId: string): string {
  return owner ? (read(owner)[caseId] ?? '') : '';
}

export function writeReplyDraft(owner: string | undefined, caseId: string, text: string): void {
  if (!owner) return;
  const drafts = read(owner);
  if (text) drafts[caseId] = text;
  else delete drafts[caseId];
  try {
    window.sessionStorage.setItem(KEY, JSON.stringify({ owner, drafts } satisfies Stored));
  } catch {
    /* storage unavailable: the text lasts until the page closes */
  }
}

export function clearReplyDrafts(): void {
  try {
    window.sessionStorage.removeItem(KEY);
  } catch {
    /* storage unavailable: nothing was saved */
  }
}
