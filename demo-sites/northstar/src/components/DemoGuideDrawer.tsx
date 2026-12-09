import { useEffect, useState } from 'react';
import { Check, Copy, Database, FlaskConical, X } from 'lucide-react';
import type { WidgetRuntimeConfig } from '../hooks/useDataSpeakWidget';

export interface DemoPrompt {
  label: string;
  scope: string;
  prompt: string;
}

interface DemoGuideDrawerProps {
  tenantName: string;
  capabilityBadge: string;
  accentHex: string;
  config: WidgetRuntimeConfig;
  prompts: DemoPrompt[];
}

export function DemoGuideDrawer({
  tenantName,
  capabilityBadge,
  accentHex,
  config,
  prompts,
}: DemoGuideDrawerProps) {
  const [isOpen, setIsOpen] = useState<boolean>(() => {
    const params = new URLSearchParams(window.location.search);
    return params.get('demo') === '1';
  });
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.altKey && e.key.toLowerCase() === 'd') {
        e.preventDefault();
        setIsOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const handleCopy = async (text: string, idx: number) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedIdx(idx);
      setTimeout(() => setCopiedIdx((cur) => (cur === idx ? null : cur)), 1800);
    } catch {
      // Clipboard blocked in non-HTTPS context
    }
  };

  if (!isOpen) {
    return (
      <button
        type="button"
        onClick={() => setIsOpen(true)}
        aria-label="Open DataSpeakAI Demo Guide (Alt+D)"
        className="fixed bottom-5 left-5 z-40 inline-flex items-center gap-2 rounded-full border border-slate-300 bg-white/95 px-3.5 py-2 text-xs font-semibold text-slate-800 shadow-md transition hover:border-slate-400 hover:bg-white"
      >
        <FlaskConical className="h-3.5 w-3.5" style={{ color: accentHex }} />
        <span>Demo Guide</span>
        <kbd className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-500">
          Alt+D
        </kbd>
      </button>
    );
  }

  return (
    <aside
      aria-label="DataSpeakAI Demo Guide"
      className="fixed bottom-5 left-5 z-40 w-[min(410px,calc(100vw-2.5rem))] rounded-xl border border-slate-300 bg-white shadow-2xl"
    >
      <div
        className="flex items-center justify-between rounded-t-xl px-4 py-3 text-white"
        style={{ backgroundColor: accentHex }}
      >
        <div className="flex items-center gap-2">
          <FlaskConical className="h-4 w-4 shrink-0" />
          <div className="text-sm font-semibold leading-tight">{tenantName} · Demo Guide</div>
        </div>
        <button
          type="button"
          onClick={() => setIsOpen(false)}
          aria-label="Close Demo Guide"
          className="rounded p-1 text-white/80 transition hover:bg-white/15 hover:text-white"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="space-y-3 p-4 text-xs text-slate-700">
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
          <span className="inline-flex items-center gap-1.5 font-semibold text-slate-800">
            <Database className="h-3.5 w-3.5" style={{ color: accentHex }} />
            {capabilityBadge}
          </span>
          <code className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[11px] text-slate-700">
            {config.publicKey}
          </code>
        </div>

        <div className="text-[11px] text-slate-500">
          API: <span className="font-sku text-slate-700">{config.apiBase}</span>
        </div>

        <div className="rounded-md border border-emerald-200 bg-emerald-50/70 px-2.5 py-1.5 text-[11px] text-emerald-900">
          Voice &amp; Shopify: Click <strong>Call Support</strong> or use chat to run dual-factor <code>lookup_order</code> &amp; stock checks.
        </div>

        <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
          {prompts.map((item, idx) => (
            <div
              key={item.label}
              className="rounded-lg border border-slate-200 bg-white p-2.5 transition hover:border-slate-300"
            >
              <div className="mb-1 flex items-center justify-between gap-2">
                <span className="font-semibold text-slate-900">{item.label}</span>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
                  {item.scope}
                </span>
              </div>
              <p className="mb-2 text-[11px] leading-relaxed text-slate-600">{item.prompt}</p>
              <button
                type="button"
                onClick={() => handleCopy(item.prompt, idx)}
                className="inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-medium text-slate-700 transition hover:bg-slate-100"
              >
                {copiedIdx === idx ? (
                  <>
                    <Check className="h-3 w-3 text-emerald-600" />
                    <span className="text-emerald-700">Copied</span>
                  </>
                ) : (
                  <>
                    <Copy className="h-3 w-3" />
                    <span>Copy prompt</span>
                  </>
                )}
              </button>
            </div>
          ))}
        </div>
      </div>
    </aside>
  );
}
