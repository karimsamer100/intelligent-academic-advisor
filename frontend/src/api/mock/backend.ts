/**
 * Mock implementation of the six real endpoints. Same types, same error
 * codes, same rules (turn limit, one request per session, 422 on bad input).
 *
 * Test triggers (mock mode only): put one of these in a message to see a state.
 *   #fail     turn_status "failed"            #busy   409 CHAT_SESSION_BUSY
 *   #limit    409 CHAT_SESSION_TURN_LIMIT     #503    503 CHAT_STORAGE_UNAVAILABLE
 *   #403      403 CHAT_IDENTITY_UNAVAILABLE   #timeout  client timeout
 */
import { ApiError } from '../client';
import type { BackendApi } from '../backend';
import type {
  ChatLanguage,
  ChatRequest,
  ChatResponse,
  HealthResponse,
  SessionDetailResponse,
  SessionListResponse,
  StudentSummaryResponse,
} from '../types';
import { CANNED } from './data';
import { currentMockStudent, delay, mockState, sessionsOfCurrentStudent } from './state';

const MAX_MESSAGE_CHARS = 2000;
const TURN_LIMIT = 50;
const ARABIC = /[؀-ۿ]/;
const COURSE_CODE = /\b[A-Z]{2,6}\s?\d{3}\b/g;

function detectLanguage(text: string): ChatLanguage {
  if (!ARABIC.test(text)) return 'ENGLISH';
  const latinWords = text.replace(COURSE_CODE, '').match(/[A-Za-z]{3,}/g) ?? [];
  return latinWords.length >= 2 ? 'MIXED' : 'EGYPTIAN_ARABIC';
}

function pickAnswer(message: string) {
  const lang = detectLanguage(message);
  const ar = lang !== 'ENGLISH';
  const codes = message.toUpperCase().match(COURSE_CODE) ?? [];
  const lower = message.toLowerCase();
  if (message.includes('#fail')) return ar ? CANNED.failedAr : CANNED.failedEn;
  if (ar && /رسمي|ملزم|معتمد/.test(message)) return CANNED.officialAr;
  if (codes.length >= 2) return CANNED.basketAr;
  if (codes.some((c) => c.replace(' ', '') === 'CSE341')) return CANNED.eligibilityAr;
  if (codes.length === 1 && ar) return CANNED.eligibilityOkAr;
  if (ar && /تدريب/.test(message)) return CANNED.trainingAr;
  if (!ar && /(regulation|bylaw|official|graduat)/.test(lower)) return CANNED.documentsEn;
  if (!ar && /(audit|credit|progress|left|remaining)/.test(lower)) return CANNED.auditEn;
  if (ar && /(ساعات|متبقي|تخرج)/.test(message)) return CANNED.basketAr;
  return ar ? CANNED.fallbackAr : CANNED.fallbackEn;
}

function title(message: string): string {
  const flat = message.replace(/\s+/g, ' ').trim();
  return flat.length > 60 ? `${flat.slice(0, 57)}…` : flat;
}

export const mockBackend: BackendApi = {
  async sendChat(body: ChatRequest, signal?: AbortSignal): Promise<ChatResponse> {
    const message = typeof body.message === 'string' ? body.message.trim() : '';
    const extra = Object.keys(body).filter((k) => !['message', 'session_id', 'request_id'].includes(k));
    if (!message || message.length > MAX_MESSAGE_CHARS || extra.length) {
      await delay(150, signal);
      throw new ApiError(422, 'VALIDATION_ERROR', 'Request validation failed', [
        { loc: ['body', extra[0] ?? 'message'], message: extra.length ? 'Extra inputs are not permitted' : `message must be 1–${MAX_MESSAGE_CHARS} characters`, type: 'value_error' },
      ]);
    }
    if (message.includes('#403')) throw new ApiError(403, 'CHAT_IDENTITY_UNAVAILABLE', 'Chat is unavailable: no backend-bound student identity is configured.');
    if (message.includes('#503')) {
      await delay(400, signal);
      throw new ApiError(503, 'CHAT_STORAGE_UNAVAILABLE', 'Chat history storage is currently unavailable. Please try again later.');
    }

    const sessions = sessionsOfCurrentStudent();
    let session: SessionDetailResponse | undefined;
    if (body.session_id) {
      session = sessions.find((s) => s.session_id === body.session_id);
      if (!session) throw new ApiError(404, 'CHAT_SESSION_NOT_FOUND', 'Chat session not found or expired. Start a new session.');
    }
    const key = session?.session_id ?? '';
    if (message.includes('#busy') || (key && mockState.busy.has(key))) {
      throw new ApiError(409, 'CHAT_SESSION_BUSY', 'A message is already being processed for this session.');
    }
    if (message.includes('#limit') || (session && session.turns.length >= TURN_LIMIT)) {
      throw new ApiError(409, 'CHAT_SESSION_TURN_LIMIT', 'This chat session reached its turn limit. Start a new session.');
    }

    if (key) mockState.busy.add(key);
    try {
      if (message.includes('#timeout')) {
        await delay(2500, signal);
        throw new ApiError(0, 'TIMEOUT', 'No response after 60 s');
      }
      const answer = pickAnswer(message);
      const isDocs = answer.verdicts.some((v) => v.source_tool === 'search_official_documents');
      await delay((isDocs ? 2400 : 1300) + Math.random() * 900, signal);

      const now = new Date().toISOString();
      if (!session) {
        session = { session_id: crypto.randomUUID(), title: title(message), created_at: now, updated_at: now, turns: [] };
        sessions.unshift(session);
      }
      const turnIndex = session.turns.length + 1;
      session.turns.push({
        turn_index: turnIndex,
        user_message: message,
        assistant_answer: answer.answer,
        created_at: now,
        requires_human_review: answer.requires_human_review,
        authoritative: false,
        response_mode: 'composed',
        composition_status: answer.turn_status === 'failed' ? null : 'COMPOSED',
        tools_used: answer.verdicts.map((v) => v.source_tool),
        citations: answer.verdicts.flatMap((v) => v.citations.map((c) => ({ source_id: c.source_id, page: c.page ?? null }))),
        provenance_attached: answer.verdicts.length > 0,
      });
      session.updated_at = now;
      const response = { ...answer, session_id: session.session_id, turn_index: turnIndex };
      mockState.responses.set(`${session.session_id}:${turnIndex}`, structuredClone(response));
      return structuredClone(response);
    } finally {
      if (key) mockState.busy.delete(key);
    }
  },

  async listSessions(limit = 20): Promise<SessionListResponse> {
    await delay(250);
    const sessions = [...sessionsOfCurrentStudent()]
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
      .slice(0, limit)
      .map((s) => ({
        session_id: s.session_id,
        title: s.title,
        turn_count: s.turns.length,
        created_at: s.created_at,
        updated_at: s.updated_at,
        last_message_preview: s.turns.at(-1)?.user_message ?? '',
      }));
    return { sessions };
  },

  async getSession(sessionId: string): Promise<SessionDetailResponse> {
    await delay(300);
    const session = sessionsOfCurrentStudent().find((s) => s.session_id === sessionId);
    if (!session) throw new ApiError(404, 'CHAT_SESSION_NOT_FOUND', 'Chat session not found or expired. Start a new session.');
    return structuredClone(session);
  },

  async deleteSession(sessionId: string): Promise<void> {
    await delay(200);
    const list = sessionsOfCurrentStudent();
    const index = list.findIndex((s) => s.session_id === sessionId);
    if (index < 0) throw new ApiError(404, 'CHAT_SESSION_NOT_FOUND', 'Chat session not found or expired. Start a new session.');
    list.splice(index, 1);
  },

  async getStudentSummary(): Promise<StudentSummaryResponse> {
    await delay(200);
    return structuredClone(currentMockStudent().summary);
  },

  async getHealth(): Promise<HealthResponse> {
    await delay(100);
    return { status: 'ok', service: 'intelligent-academic-advisor (mock)', version: 'mock', environment: 'mock' };
  },
};
