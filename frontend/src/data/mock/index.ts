/**
 * Design-matching sample data for the rule-5 hooks. Only ever read when isMock. Filled in per screen as each phase lands.
 */
import type {
  AdvisorLabel,
  AdvisorRisk,
  DegreeRequirements,
  ImportIdentityCheck,
  PlanAttachment,
  PlanNextTerm,
  ThisTermCourse,
} from '../unavailable';

/** Same rule as src/api/client.ts: mock unless VITE_USE_MOCK is exactly 'false'. */
export const isMock: boolean = String(import.meta.env.VITE_USE_MOCK ?? 'true').toLowerCase() !== 'false';

import { degreeSample } from './degree';
import { planSample } from './plan';

export const mockData: {
  plan?: Record<'en' | 'ar', PlanNextTerm>;
  degree?: Record<'en' | 'ar', DegreeRequirements>;
  risk?: Record<'en' | 'ar', Record<string, AdvisorRisk>>;
  warning?: Record<'en' | 'ar', { reason: string }>;
  thisTerm?: ThisTermCourse[];
  advisor?: Record<'en' | 'ar', AdvisorLabel>;
  attachment?: PlanAttachment;
  identity?: ImportIdentityCheck;
} = {
  degree: degreeSample,
  plan: planSample,
  risk: {
    en: {
      'SYN-R23-WARN-002': { level: 'high', reason: 'GPA under 2.00' },
      'SYN-R23-WARN-003': { level: 'high', reason: 'GPA under 2.00' },
      'SYN-R23-WARN-005': { level: 'medium', reason: 'Down 0.52 since Spring' },
      'SYN-R23-GOOD-004': { level: 'low', reason: '' },
      'SYN-R23-PROGRESS-001': { level: 'low', reason: '' },
    },
    ar: {
      'SYN-R23-WARN-002': { level: 'high', reason: 'معدل أقل من 2.00' },
      'SYN-R23-WARN-003': { level: 'high', reason: 'معدل أقل من 2.00' },
      'SYN-R23-WARN-005': { level: 'medium', reason: 'نزل 0.52 عن الربيع' },
      'SYN-R23-GOOD-004': { level: 'low', reason: '' },
      'SYN-R23-PROGRESS-001': { level: 'low', reason: '' },
    },
  },
  identity: { matches: true },
  advisor: { en: { name: 'Dr. Mona Ramy' }, ar: { name: 'د. منى رامي' } },
  // TODO(backend): real reason text. Design sample for the Overview warning card.
  warning: {
    en: { reason: 'Your GPA is under 2.00. Talk to your advisor before you register next term. A lighter term can help you recover.' },
    ar: { reason: 'معدلك أقل من 2.00. اتكلم مع مرشدك قبل ما تسجّل الترم الجاي. ترم أخف ممكن يساعدك ترجع.' },
  },
};