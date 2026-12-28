/** @jsxImportSource preact */
import { useEffect, useState } from 'preact/hooks';
import { askEmbedQuestion, readShowBrandingClaim, type EmbedAskResponse } from './client';

export interface AskBarProps {
  apiBase: string;
  sessionToken: string;
  placeholder?: string;
}

export function AskBar({
  apiBase,
  sessionToken,
  placeholder = 'Ask a question about your data…',
}: AskBarProps) {
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<EmbedAskResponse | null>(null);
  const [showBranding, setShowBranding] = useState<boolean | null>(() => readShowBrandingClaim(sessionToken));

  useEffect(() => {
    setShowBranding(readShowBrandingClaim(sessionToken));
  }, [sessionToken]);

  const onSubmit = async (e: { preventDefault: () => void }) => {
    e.preventDefault();
    const q = question.trim();
    if (!q || !apiBase || !sessionToken) return;
    setLoading(true);
    setError(null);
    try {
      const data = await askEmbedQuestion(apiBase, sessionToken, q);
      setResult(data);
      if (typeof data.show_branding === 'boolean') {
        setShowBranding(data.show_branding);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Query failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="ds-root">
      <div className="ds-header">
        <h3 className="ds-title">Ask Your Data</h3>
        <span className="ds-badge">Read-Only</span>
      </div>
      <form className="ds-form" onSubmit={onSubmit}>
        <input
          className="ds-input"
          type="text"
          value={question}
          placeholder={placeholder}
          onInput={(e) => setQuestion((e.target as HTMLInputElement).value)}
          disabled={loading || !sessionToken}
          aria-label="Ask a data question"
        />
        <button className="ds-btn" type="submit" disabled={loading || !sessionToken || !question.trim()}>
          {loading ? 'Running…' : 'Ask'}
        </button>
      </form>
      {error && <div className="ds-error">{error}</div>}
      {result && (
        <div className="ds-answer">
          <div>{result.answer}</div>
          {result.columns?.length > 0 && result.rows?.length > 0 && (
            <div className="ds-table-wrap">
              <table className="ds-table">
                <thead>
                  <tr>
                    {result.columns.map((col) => (
                      <th key={col}>{col}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {result.rows.slice(0, 10).map((row, idx) => (
                    <tr key={idx}>
                      {result.columns.map((col) => (
                        <td key={col}>{String(row[col] ?? '')}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
      {showBranding === true && (
        <div className="ds-footer">
          Powered by{' '}
          <a
            href="https://www.dataspeak.live/?utm_source=embed_bi&utm_medium=powered_by"
            target="_blank"
            rel="noopener noreferrer"
          >
            DataSpeakAI
          </a>
        </div>
      )}
    </div>
  );
}
