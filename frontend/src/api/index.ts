/**
 * The only module components import for data.
 *
 * `api.*` are the real backend endpoints: served by the network, or by the mock
 * when VITE_USE_MOCK=true. `ext.*` is data the backend does not have yet: always
 * mock for now, each one marked TODO(backend). Components never know which mode is on.
 */
import { realBackend, type BackendApi } from './backend';
import { USE_MOCK } from './client';
import { mockBackend } from './mock/backend';
import { SAMPLE_ACCOUNTS } from './mock/data';
import * as mockExtensions from './mock/extensions';

export const api: BackendApi = USE_MOCK ? mockBackend : realBackend;

export const ext = {
  // TODO(backend): authentication and roles (the backend binds DEV_STUDENT_ID today).
  signIn: mockExtensions.signIn,
  signOut: mockExtensions.signOut,
  /** Test accounts listed on the sign-in screen. Remove with real auth. */
  sampleAccounts: SAMPLE_ACCOUNTS,
  getCurrentAccount: mockExtensions.getCurrentAccount,
  // TODO(backend): display name, level, GPA, standing, field training.
  getProfileExtras: mockExtensions.getProfileExtras,
  // TODO(backend): course history with grades.
  getCourseHistory: mockExtensions.getCourseHistory,
  // TODO(backend): import of the pasted university record.
  previewImport: mockExtensions.previewImport,
  confirmImport: mockExtensions.confirmImport,
  // TODO(backend): advisor review cases (student side).
  createReviewCase: mockExtensions.createReviewCase,
  listMyReviewCases: mockExtensions.listMyReviewCases,
  // TODO(backend): advisor workspace.
  listAdvisorCases: mockExtensions.listAdvisorCases,
  getAdvisorCase: mockExtensions.getAdvisorCase,
  setCaseReviewed: mockExtensions.setCaseReviewed,
  replyToCase: mockExtensions.replyToCase,
  savePrivateNote: mockExtensions.savePrivateNote,
  listAdvisorStudents: mockExtensions.listAdvisorStudents,
  getAdvisorStudent: mockExtensions.getAdvisorStudent,
};

export { ApiError, isApiError } from './client';
export type * from './types';
export type * from './extensions';
