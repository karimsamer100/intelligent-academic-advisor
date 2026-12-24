import type { ChatLanguage, RenderedCitation, RenderedVerdictKind } from '../api';
import type { MessageKey } from '../i18n/en';

/**
 * Text direction of an assistant answer, from the backend `language` field.
 * History turns have no language: `auto` lets the browser pick from the text.
 */
export function answerDir(language: ChatLanguage | null | undefined): 'rtl' | 'ltr' | 'auto' {
  switch (language) {
    case 'EGYPTIAN_ARABIC':
    case 'ARABIC':
      return 'rtl';
    case 'ENGLISH':
      return 'ltr';
    default:
      return 'auto';
  }
}

/**
 * Splits an answer into its body and the 1–3 governance lines after the last
 * blank line, only to style them smaller. Nothing is removed or changed:
 * body + "\n\n" + governance.join("\n") is the original text.
 */
export function splitGovernance(answer: string): { body: string; governance: string[] } {
  const cut = answer.lastIndexOf('\n\n');
  if (cut <= 0) return { body: answer, governance: [] };
  const tail = answer.slice(cut + 2);
  const lines = tail.split('\n');
  if (!tail.trim() || lines.length > 3) return { body: answer, governance: [] };
  return { body: answer.slice(0, cut), governance: lines };
}

export type Tone = 'ok' | 'danger' | 'review' | 'neutral';

/** Presentation only: which colour family a verdict kind uses (always paired with an icon and a label). */
export function kindTone(kind: RenderedVerdictKind): Tone {
  switch (kind) {
    case 'ELIGIBLE':
    case 'REQUIREMENTS_SATISFIED':
    case 'BASKET_VALID':
      return 'ok';
    case 'INELIGIBLE':
    case 'REQUIREMENTS_NOT_SATISFIED':
    case 'BASKET_INVALID':
      return 'danger';
    case 'REQUIRES_HUMAN_REVIEW':
    case 'CONDITIONAL':
    case 'INDETERMINATE':
      return 'review';
    default:
      return 'neutral';
  }
}

export function kindLabelKey(kind: RenderedVerdictKind): MessageKey {
  return `kind.${kind}` as MessageKey;
}

/** Label and colour of one checked item. A course already passed is not a refusal. */
export function verdictChip(v: { kind: RenderedVerdictKind; academic_status?: string | null }): { key: MessageKey; tone: Tone } {
  if (v.kind === 'INELIGIBLE' && v.academic_status === 'ALREADY_COMPLETED') return { key: 'kind.PASSED', tone: 'ok' };
  if (v.kind === 'INELIGIBLE' && v.academic_status === 'CURRENTLY_REGISTERED') return { key: 'kind.TAKING', tone: 'neutral' };
  return { key: kindLabelKey(v.kind), tone: kindTone(v.kind) };
}

/** "SRC-BYLAW_2023_PDF" → "Bylaw 2023". Unknown ids are shown as they are. */
export function sourceName(sourceId: string, locale: 'en' | 'ar'): string {
  const bylaw = sourceId.match(/BYLAW[_-]?(\d{4})/i);
  if (bylaw) return locale === 'ar' ? `لائحة ${bylaw[1]}` : `Bylaw ${bylaw[1]}`;
  return sourceId.replace(/^SRC-/, '').replace(/_(PDF|DOCX?)$/i, '').replace(/_/g, ' ');
}

export type CitationRef = Pick<RenderedCitation, 'source_id' | 'page' | 'rule_id' | 'chunk_id'>;

/** Distinct (source, page) pairs, in order, each with every rule or chunk cited there. */
export function uniqueCitations(citations: CitationRef[]) {
  const out = new Map<string, { source_id: string; page: number | string | null; refs: Array<{ rule_id?: string; chunk_id?: string }> }>();
  for (const c of citations) {
    if (!c || typeof c.source_id !== 'string') continue;
    const page = c.page ?? null;
    const key = `${c.source_id}|${page ?? ''}`;
    const item = out.get(key) ?? { source_id: c.source_id, page, refs: [] };
    out.set(key, item);
    const ref = c.chunk_id ? { chunk_id: c.chunk_id } : c.rule_id ? { rule_id: c.rule_id } : null;
    if (ref && !item.refs.some((r) => r.rule_id === (ref as { rule_id?: string }).rule_id && r.chunk_id === (ref as { chunk_id?: string }).chunk_id)) item.refs.push(ref);
  }
  return [...out.values()];
}

/** History turns carry citations as loose objects; keep only well-formed ones. */
export function looseCitations(items: Array<Record<string, unknown>>): CitationRef[] {
  const text = (v: unknown) => (typeof v === 'string' ? v : null);
  return items
    .filter((c) => typeof c.source_id === 'string')
    .map((c) => ({
      source_id: c.source_id as string,
      page: typeof c.page === 'number' || typeof c.page === 'string' ? c.page : null,
      rule_id: text(c.rule_id),
      chunk_id: text(c.chunk_id),
    }));
}
