import { useState, type ReactNode } from 'react';
import { ApiError, downloadFile, message } from './api';

export function DownloadButton({ path, filename, className, children, conflictAction }: Readonly<{
  path: string; filename: string; className: string; children: ReactNode; conflictAction?: ReactNode;
}>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ text: string; conflict: boolean } | null>(null);
  const stale = error?.conflict && Boolean(conflictAction);
  async function download() {
    setBusy(true);
    setError(null);
    try { await downloadFile(path, filename); }
    catch (err) { setError({ text: message(err), conflict: err instanceof ApiError && err.status === 409 }); }
    finally { setBusy(false); }
  }
  return <span className="download-control">
    <button type="button" className={className} disabled={busy || stale} onClick={() => void download()} aria-busy={busy}>
      {children}
    </button>
    {error && <span className="download-error" role="alert">{error.text}</span>}
    {stale && conflictAction}
  </span>;
}
