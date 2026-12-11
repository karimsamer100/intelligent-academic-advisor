import { Link, Navigate, Route, Routes } from 'react-router-dom';
import { homePathFor, RequireRole, useAuth } from './auth/AuthProvider';
import { AdvisorLayout } from './components/AdvisorLayout';
import { StudentLayout } from './components/StudentLayout';
import { useI18n } from './i18n/I18nProvider';
import { AdvisorCasePage } from './pages/advisor/AdvisorCasePage';
import { AdvisorCasesPage, AdvisorHomePage, AdvisorStudentPage, AdvisorStudentsPage } from './pages/advisor/AdvisorPages';
import { ImportPage } from './pages/ImportPage';
import { SignInPage, WelcomePage } from './pages/SignInPage';
import { ChatPage } from './pages/student/ChatPage';
import { HistoryPage } from './pages/student/HistoryPage';
import { ProfilePage } from './pages/student/ProfilePage';
import { ProgressPage } from './pages/student/ProgressPage';

function NotFound() {
  const { t } = useI18n();
  const { account } = useAuth();
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 p-6 text-center">
      <h1 className="text-2xl font-semibold">{t('notfound.title')}</h1>
      <Link to={account ? homePathFor(account) : '/sign-in'} className="underline underline-offset-4">
        {t('notfound.back')}
      </Link>
    </div>
  );
}

export function App() {
  return (
    <Routes>
      <Route path="/sign-in" element={<SignInPage />} />
      <Route path="/welcome" element={<RequireRole role="student"><WelcomePage /></RequireRole>} />
      <Route path="/import" element={<RequireRole role="student"><ImportPage /></RequireRole>} />

      <Route element={<RequireRole role="student"><StudentLayout /></RequireRole>}>
        <Route index element={<ChatPage />} />
        <Route path="c/:sessionId" element={<ChatPage />} />
        <Route path="progress" element={<ProgressPage />} />
        <Route path="history" element={<HistoryPage />} />
        <Route path="profile" element={<ProfilePage />} />
      </Route>

      <Route path="/advisor" element={<RequireRole role="advisor"><AdvisorLayout /></RequireRole>}>
        <Route index element={<AdvisorHomePage />} />
        <Route path="students" element={<AdvisorStudentsPage />} />
        <Route path="students/:studentId" element={<AdvisorStudentPage />} />
        <Route path="cases" element={<AdvisorCasesPage />} />
        <Route path="cases/:caseId" element={<AdvisorCasePage />} />
      </Route>

      <Route path="/home" element={<Navigate to="/" replace />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
