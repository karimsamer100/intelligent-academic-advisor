/** Mutations. Each wraps one api/ext call. */
import { ApiError, api, ext, type AskAdvisorRequest, type ChatRequest, type CreateReviewCaseRequest } from '../api';

import { dropChatCache } from '../lib/chatCache';
import { isMock } from './mock';

export const sendChat = (body: ChatRequest, signal?: AbortSignal) => api.sendChat(body, signal);
export const deleteSession = async (sessionId: string) => {
  await api.deleteSession(sessionId);
  dropChatCache(sessionId);
};

export const checkPlan = (courseCodes: string[]) => ext.checkPlan(courseCodes);
export const setCurrentCourses = (courseCodes: string[], base: string[]) => ext.setCurrentCourses(courseCodes, base);
export const savePlan = (courseCodes: string[], base: string[], options: { token?: string | null; keepalive?: boolean } = {}) => ext.savePlan(courseCodes, base, options);
export const askAdvisor = (req: AskAdvisorRequest) => ext.askAdvisor(req);
export const createReviewCase = (req: CreateReviewCaseRequest) => ext.createReviewCase(req);
export const previewImport = async (text: string) => {
  // Mock mode only: lets the designed "unreadable" and "other student" states be reached.
  if (isMock) {
    if (/lorem ipsum/i.test(text)) throw new ApiError(422, 'SIS_PASTE_INVALID', 'Paste invalid');
    if (/\b2025-10988\b/.test(text)) throw new ApiError(422, 'SIS_IDENTITY_MISMATCH', 'Identity mismatch');
  }
  return ext.previewImport(text);
};
/** The backend re-parses the same pasted text; the preview itself is never sent back. */
export const confirmImport = (text: string, acceptMissingCourses = false) => ext.confirmImport(text, acceptMissingCourses);

export const replyToCase = (caseId: string, text: string) => ext.replyToCase(caseId, text);
export const setCaseReviewed = (caseId: string, reviewed: boolean) => ext.setCaseReviewed(caseId, reviewed);
export const savePrivateNote = (caseId: string, note: string) => ext.savePrivateNote(caseId, note);
