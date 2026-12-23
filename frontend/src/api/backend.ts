/** The six backend endpoints from FRONTEND_API_HANDOFF.md, as one interface. */
import { CHAT_TIMEOUT_MS, request } from './client';
import type {
  ChatRequest,
  ChatResponse,
  HealthResponse,
  SessionDetailResponse,
  SessionListResponse,
  StudentSummaryResponse,
} from './types';

export interface BackendApi {
  /** POST /chat. The body is only `message` and optional `session_id` and `request_id`. */
  sendChat(body: ChatRequest, signal?: AbortSignal): Promise<ChatResponse>;
  /** GET /chat/sessions?limit= */
  listSessions(limit?: number): Promise<SessionListResponse>;
  /** GET /chat/sessions/{session_id} */
  getSession(sessionId: string): Promise<SessionDetailResponse>;
  /** DELETE /chat/sessions/{session_id} → 204 */
  deleteSession(sessionId: string): Promise<void>;
  /** GET /student/summary */
  getStudentSummary(): Promise<StudentSummaryResponse>;
  /** GET /health */
  getHealth(): Promise<HealthResponse>;
}

export const realBackend: BackendApi = {
  sendChat(body, signal) {
    // Build the body explicitly so no other field can ever be sent (it would be a 422).
    // `request_id` lets the server answer a repeated send once.
    const payload: ChatRequest = {
      ...(body.session_id ? { session_id: body.session_id } : {}),
      message: body.message,
      ...(body.request_id ? { request_id: body.request_id } : {}),
    };
    return request<ChatResponse>('/chat', { method: 'POST', body: payload, timeoutMs: CHAT_TIMEOUT_MS, signal });
  },
  listSessions(limit = 20) {
    return request<SessionListResponse>(`/chat/sessions?limit=${encodeURIComponent(limit)}`);
  },
  getSession(sessionId) {
    return request<SessionDetailResponse>(`/chat/sessions/${encodeURIComponent(sessionId)}`);
  },
  deleteSession(sessionId) {
    return request<void>(`/chat/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' });
  },
  getStudentSummary() {
    return request<StudentSummaryResponse>('/student/summary');
  },
  getHealth() {
    return request<HealthResponse>('/health', { timeoutMs: 5000 });
  },
};
