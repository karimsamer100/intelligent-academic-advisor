import { useId, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ext, isApiError, type ImportPreview } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { Alert, Button, Chip, Icon } from '../components/ui';
import { useI18n } from '../i18n/I18nProvider';
import { AuthFrame } from './SignInPage';

const SAMPLE = `Fall 2025
CSE141 Computing Fundamentals 3 cr A-
PHM111 Calculus I 3 cr B
HUM121 Technical Writing 3 cr B+
MEC111 Engineering Drawing 3 cr C+
Spring 2026
CSE121 Structured Programming 3 cr
XYZ999 Unknown Elective 3 cr B`;

// TODO(backend): record import. Preview and save are mock-only today.
export function ImportPage() {
  const { t, fmtNumber } = useI18n();
  const { refresh } = useAuth();
  const navigate = useNavigate();
  const fieldId = useId();
  const [text, setText] = useState('');
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [error, setError] = useState<'nothing' | 'other' | null>(null);
  const [busy, setBusy] = useState<'check' | 'save' | null>(null);

  const check = async () => {
    setBusy('check');
    setError(null);
    try {
      setPreview(await ext.previewImport(text));
    } catch (err) {
      setError(isApiError(err) && err.code === 'IMPORT_NOTHING_FOUND' ? 'nothing' : 'other');
    } finally {
      setBusy(null);
    }
  };

  const save = async () => {
    if (!preview) return;
    setBusy('save');
    try {
      await ext.confirmImport(preview);
      refresh();
      navigate('/', { replace: true, state: { fresh: Date.now() } });
    } catch {
      setError('other');
      setBusy(null);
    }
  };

  return (
    <AuthFrame>
      <h1 className="text-[28px] font-semibold tracking-tight">{t('import.title')}</h1>
      <p className="mt-1 text-muted">{t('import.body')}</p>

      {!preview ? (
        <div className="mt-6 space-y-4">
          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <label htmlFor={fieldId} className="text-sm font-medium">
                {t('import.label')}
              </label>
              <button type="button" onClick={() => setText(SAMPLE)} className="text-[13px] font-medium underline underline-offset-4">
                {t('import.sample')}
              </button>
            </div>
            <textarea
              id={fieldId}
              dir="ltr"
              rows={9}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={t('import.placeholder')}
              className="field code resize-y text-start"
            />
          </div>
          {error && (
            <Alert tone="danger">{t(error === 'nothing' ? 'import.errorNothing' : 'err.generic')}</Alert>
          )}
          <Button className="w-full" onClick={check} disabled={!text.trim() || busy !== null}>
            {busy === 'check' ? t('import.checking') : t('import.check')}
          </Button>
        </div>
      ) : (
        <div className="mt-6 space-y-4">
          <Alert tone={preview.issues_count ? 'review' : 'ok'}>
            {t('import.found', { n: fmtNumber(preview.rows.length), terms: fmtNumber(preview.terms_found) })}{' '}
            {preview.issues_count > 0 && t('import.issues', { n: fmtNumber(preview.issues_count) })}
          </Alert>
          <div className="card max-h-80 overflow-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-subtle">
                <tr>
                  <th scope="col" className="px-3 py-2 text-start font-medium">{t('history.course')}</th>
                  <th scope="col" className="px-3 py-2 text-start font-medium">{t('import.term')}</th>
                  <th scope="col" className="px-3 py-2 text-start font-medium">{t('history.grade')}</th>
                  <th scope="col" className="px-3 py-2 text-start font-medium">{t('history.status')}</th>
                </tr>
              </thead>
              <tbody>
                {preview.rows.map((r) => (
                  <tr key={`${r.line}-${r.code}`} className="border-t border-line">
                    <td className="px-3 py-2">
                      <span className="code font-medium">{r.code}</span>
                      {r.name && <span className="block text-[12px] text-muted">{r.name}</span>}
                    </td>
                    <td className="px-3 py-2 text-muted">{r.term ?? '—'}</td>
                    <td className="px-3 py-2"><span className="code">{r.grade ?? '—'}</span></td>
                    <td className="px-3 py-2">
                      {r.issue ? <Chip tone="review">{t(`import.issue.${r.issue}`)}</Chip> : <Chip tone="ok">{t('import.ok')}</Chip>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {error && <Alert tone="danger">{t('err.generic')}</Alert>}
          <div className="flex flex-wrap gap-2">
            <Button onClick={save} disabled={busy !== null}>
              {busy === 'save' ? t('import.saving') : t('import.save')}
            </Button>
            <Button variant="secondary" onClick={() => setPreview(null)} disabled={busy !== null}>
              {t('import.edit')}
            </Button>
          </div>
        </div>
      )}
      <p className="mt-5 flex gap-2 text-[13px] text-muted">
        <Icon name="lock" size={15} className="mt-0.5" />
        {t('import.privacy')}
      </p>
    </AuthFrame>
  );
}
