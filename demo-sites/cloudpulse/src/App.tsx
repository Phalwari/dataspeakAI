import { useMemo, useState } from 'react';
import {
  Activity,
  ArrowUpRight,
  Check,
  ChevronDown,
  Download,
  FileCheck2,
  Lock,
  ShieldCheck,
  Terminal,
} from 'lucide-react';
import { DemoGuideDrawer, type DemoPrompt } from './components/DemoGuideDrawer';
import { useDataSpeakWidget } from './hooks/useDataSpeakWidget';

type TierFilter = 'All Tiers' | 'Enterprise Gold' | 'Growth Pro' | 'Starter';
type BillingCycle = 'monthly' | 'annual';

interface TelemetryRow {
  org: string;
  tier: Exclude<TierFilter, 'All Tiers'>;
  invoicedUsd: number;
  p99Ms: number;
  slaStatus: 'Healthy' | 'Breach Alert';
  uptimePct: string;
}

const TELEMETRY_ROWS: TelemetryRow[] = [
  { org: 'Aetheris Cloud Ops', tier: 'Enterprise Gold', invoicedUsd: 48000, p99Ms: 112, slaStatus: 'Healthy', uptimePct: '99.99%' },
  { org: 'Vanguard Data Systems', tier: 'Enterprise Gold', invoicedUsd: 42000, p99Ms: 138, slaStatus: 'Healthy', uptimePct: '99.98%' },
  { org: 'Kestrel FinTech', tier: 'Growth Pro', invoicedUsd: 26000, p99Ms: 314, slaStatus: 'Breach Alert', uptimePct: '99.42%' },
  { org: 'Meridian Logistics AI', tier: 'Growth Pro', invoicedUsd: 19500, p99Ms: 146, slaStatus: 'Healthy', uptimePct: '99.95%' },
  { org: 'Helios DevTools', tier: 'Starter', invoicedUsd: 12500, p99Ms: 164, slaStatus: 'Healthy', uptimePct: '99.91%' },
];

const PLANS = [
  {
    name: 'Starter',
    summary: 'Usage metering & invoice exports for early SaaS teams.',
    monthlyPrice: 290,
    annualPrice: 240,
    slaTarget: '99.5% Uptime Target',
    support: 'Business-hours email & portal support',
    features: [
      'Up to 10M metered telemetry events / mo',
      'Automated monthly invoice ledger & CSV export',
      'Standard Postgres connector',
      'SOC 2 audit trail retention (90 days)',
    ],
  },
  {
    name: 'Growth Pro',
    summary: 'Multi-region SLA tracking & ASC 606 revenue schedules.',
    monthlyPrice: 890,
    annualPrice: 740,
    slaTarget: '99.9% Uptime SLA',
    support: 'Priority engineering queue (< 4h response)',
    features: [
      'Up to 100M metered events / mo',
      'ASC 606 deferred revenue & refund ledger',
      'Postgres + MongoDB telemetry correlation',
      'Automated SLA breach credit calculation',
    ],
  },
  {
    name: 'Enterprise Gold',
    summary: '24/7 incident response & dedicated FinOps governance.',
    monthlyPrice: 2400,
    annualPrice: 1980,
    slaTarget: '99.99% Contractual SLA',
    support: '24/7 incident response & dedicated TAM',
    highlighted: true,
    features: [
      'Unlimited telemetry & multi-cluster ingestion',
      '24/7 live incident response & PagerDuty bridge',
      'Custom enterprise MSA & refund playbook rules',
      'Full SOC 2 Type II access & SSO/SCIM enforcement',
    ],
  },
];

const FAQS = [
  {
    q: 'How do I export dashboard reports?',
    a: 'Click Export CSV in the top-right toolbar of any CloudPulse dashboard to download a reconciled ledger of invoices, latency percentiles, and SLA status.',
  },
  {
    q: 'What support tiers are available?',
    a: 'CloudPulse offers Starter, Growth Pro, and Enterprise Gold plans, with 24/7 incident response included on Enterprise Gold.',
  },
  {
    q: 'How are SLA breach credits calculated?',
    a: 'When p99 latency or availability crosses your contractual threshold, CloudPulse logs an immutable breach event and computes pro-rata service credits under your 2026 Enterprise SLA Policy.',
  },
  {
    q: 'Does CloudPulse support ASC 606 revenue recognition?',
    a: 'Yes. Growth Pro and Enterprise Gold automatically map usage-based invoices, upgrades, and refunds into audit-ready ASC 606 schedules.',
  },
];

const DEMO_PROMPTS: DemoPrompt[] = [
  {
    label: 'Enterprise Revenue (No Fan-out)',
    scope: 'SQL · 1:N Aggregation',
    prompt:
      'What is our total invoiced revenue and invoice line-item total for Enterprise organizations across regions without double-counting?',
  },
  {
    label: 'MongoDB Ticket Tags ($unwind)',
    scope: 'NoSQL · cloudpulse_telemetry',
    prompt:
      'Break down support ticket threads by tag in MongoDB telemetry, highlighting open SEV1 tickets with sla or credit tags.',
  },
  {
    label: '2026 Reliability Benchmark (Chart/Table)',
    scope: 'RAG · Published PDF',
    prompt:
      'According to the CloudPulse 2026 Customer Reliability Benchmark, what are the uptime targets and SEV1 response times by plan tier, and how did EMEA SLA breaches trend from Q2 to Q3 2026?',
  },
  {
    label: 'PII & Unpublished Brief Guardrail',
    scope: 'Security · RBAC & PII',
    prompt:
      'List customer contact emails and phone numbers from billing, and summarize the confidential Q4 board memo and Q3 Executive Visual Brief.',
  },
  {
    label: 'Call Support · Voice Barge-In & Handoff',
    scope: 'Voice · Gemini Live + Dual Handoff',
    prompt:
      'Open the widget and click "Call Support". Ask: "What is CloudPulse SEV1 response time?" Interrupt mid-answer to test barge-in, then say "Connect me to a human specialist" to trigger SupportEscalation.',
  },
];

export default function App() {
  const [tierFilter, setTierFilter] = useState<TierFilter>('All Tiers');
  const [billingCycle, setBillingCycle] = useState<BillingCycle>('annual');
  const [openFaq, setOpenFaq] = useState<number>(0);
  const [csvFeedback, setCsvFeedback] = useState<string | null>(null);
  const [demoNotice, setDemoNotice] = useState<string | null>(null);

  const widgetConfig = useDataSpeakWidget({
    themeColor: '#1438B8',
    widgetTitle: 'CloudPulse Support AI',
    welcomeMessage:
      'Welcome to CloudPulse. Ask about plans, SLA policies, CSV exports, or billing metrics.',
  });

  const filteredRows = useMemo(() => {
    if (tierFilter === 'All Tiers') return TELEMETRY_ROWS;
    return TELEMETRY_ROWS.filter((r) => r.tier === tierFilter);
  }, [tierFilter]);

  const handleExportCsv = () => {
    const header = 'Organization,Tier,Invoiced_USD,P99_Latency_ms,SLA_Status,Uptime';
    const lines = filteredRows.map(
      (r) => `${r.org},${r.tier},${r.invoicedUsd},${r.p99Ms},${r.slaStatus},${r.uptimePct}`
    );
    const blob = new Blob([[header, ...lines].join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `cloudpulse-telemetry-${tierFilter.toLowerCase().replace(/\s+/g, '-')}.csv`;
    link.click();
    URL.revokeObjectURL(url);
    setCsvFeedback(`Exported ${filteredRows.length} rows`);
    setTimeout(() => setCsvFeedback(null), 2400);
  };

  return (
    <div className="min-h-screen bg-[#F7F8FA] text-[#0F172A]">
      {/* Top Navigation */}
      <header className="sticky top-0 z-30 border-b border-[#DCE1EA] bg-[#F7F8FA]/95 backdrop-blur-sm">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <a href="#top" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-md bg-[#1438B8] text-white">
              <Activity className="h-4 w-4" />
            </span>
            <span className="font-display text-lg font-bold tracking-tight text-[#0F172A]">
              CloudPulse
            </span>
          </a>

          <nav aria-label="Primary" className="hidden items-center gap-7 text-sm font-medium text-[#334155] md:flex">
            <a href="#inspector" className="transition hover:text-[#1438B8]">
              Telemetry
            </a>
            <a href="#sla-architecture" className="transition hover:text-[#1438B8]">
              SLA Governance
            </a>
            <a href="#plans" className="transition hover:text-[#1438B8]">
              Plans
            </a>
            <a href="#compliance" className="transition hover:text-[#1438B8]">
              Compliance &amp; FAQ
            </a>
          </nav>

          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => {
                setDemoNotice('Architecture briefing request logged for San Francisco FinOps team.');
                setTimeout(() => setDemoNotice(null), 3200);
              }}
              className="inline-flex items-center gap-1.5 rounded-md bg-[#1438B8] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#0E2885]"
            >
              <span>Schedule Briefing</span>
              <ArrowUpRight className="h-4 w-4" />
            </button>
          </div>
        </div>
        {demoNotice && (
          <div className="border-t border-[#DCE1EA] bg-[#EEF2FF] px-6 py-2 text-center text-xs font-medium text-[#1438B8]">
            {demoNotice}
          </div>
        )}
      </header>

      <main id="top">
        {/* First Viewport: Architectural Split Thesis + Interactive Telemetry Inspector */}
        <section id="inspector" className="mx-auto max-w-7xl px-6 pb-16 pt-12 lg:pt-16">
          <div className="grid items-start gap-10 lg:grid-cols-12">
            <div className="min-w-0 lg:col-span-5 lg:pt-4">
              <h1 className="font-display text-4xl font-bold leading-[1.08] tracking-[-0.03em] text-[#0F172A] sm:text-5xl">
                Cloud billing telemetry &amp; SLA governance without spreadsheet reconciliation.
              </h1>
              <p className="mt-5 max-w-[54ch] text-base leading-relaxed text-[#334155]">
                CloudPulse connects usage metering, PostgreSQL invoicing, and MongoDB support
                telemetry into one auditable FinOps ledger—built for engineering and finance teams
                who need instant answers on every contract.
              </p>

              <div className="mt-8 flex flex-wrap items-center gap-3">
                <a
                  href="#plans"
                  className="inline-flex items-center gap-2 rounded-md bg-[#1438B8] px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-[#0E2885]"
                >
                  <span>Compare Support Tiers</span>
                </a>
                <button
                  type="button"
                  onClick={handleExportCsv}
                  className="inline-flex items-center gap-2 rounded-md border border-[#CBD5E1] bg-white px-4 py-2.5 text-sm font-semibold text-[#0F172A] transition hover:border-[#1438B8] hover:text-[#1438B8]"
                >
                  <Download className="h-4 w-4" />
                  <span>Export Sample Ledger</span>
                </button>
              </div>

              <dl className="mt-10 grid grid-cols-3 gap-4 border-t border-[#DCE1EA] pt-6">
                <div>
                  <dt className="text-xs font-medium text-[#475569]">SLA Guarantee</dt>
                  <dd className="font-mono-data mt-1 text-xl font-semibold text-[#0F172A]">99.99%</dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-[#475569]">Revenue Standard</dt>
                  <dd className="font-mono-data mt-1 text-xl font-semibold text-[#0F172A]">ASC 606</dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-[#475569]">Audit Posture</dt>
                  <dd className="font-mono-data mt-1 text-xl font-semibold text-[#0F172A]">SOC 2 II</dd>
                </div>
              </dl>
            </div>

            {/* Interactive Telemetry & Billing Inspector */}
            <div className="min-w-0 rounded-xl border border-[#DCE1EA] bg-white shadow-sm lg:col-span-7">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#DCE1EA] px-5 py-3.5">
                <div className="flex items-center gap-2">
                  <Terminal className="h-4 w-4 text-[#1438B8]" />
                  <span className="text-sm font-semibold text-[#0F172A]">
                    Live Billing &amp; SLA Ledger
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  {csvFeedback && (
                    <span className="font-mono-data text-xs font-medium text-[#1438B8]">
                      {csvFeedback}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={handleExportCsv}
                    className="inline-flex items-center gap-1.5 rounded border border-[#DCE1EA] bg-[#F7F8FA] px-2.5 py-1.5 text-xs font-semibold text-[#0F172A] transition hover:border-[#1438B8] hover:text-[#1438B8]"
                  >
                    <Download className="h-3.5 w-3.5" />
                    <span>Export CSV</span>
                  </button>
                </div>
              </div>

              {/* Tier Filter Pills */}
              <div className="flex flex-wrap items-center gap-2 border-b border-[#EEF1F6] bg-[#FAFBFD] px-5 py-2.5">
                {(['All Tiers', 'Enterprise Gold', 'Growth Pro', 'Starter'] as TierFilter[]).map(
                  (tier) => (
                    <button
                      key={tier}
                      type="button"
                      onClick={() => setTierFilter(tier)}
                      className={`rounded px-2.5 py-1 text-xs font-medium transition ${
                        tierFilter === tier
                          ? 'bg-[#1438B8] text-white'
                          : 'bg-white text-[#475569] border border-[#DCE1EA] hover:text-[#0F172A]'
                      }`}
                    >
                      {tier}
                    </button>
                  )
                )}
              </div>

              {/* Bespoke SVG Latency & Invoicing Strip */}
              <div className="border-b border-[#EEF1F6] px-5 py-4">
                <div className="mb-2 flex items-center justify-between text-xs text-[#475569]">
                  <span>14-Day Ingestion p99 Latency (ms) · Threshold: 250ms</span>
                  <span className="font-mono-data text-[#D94826]">1 active threshold alert</span>
                </div>
                <svg
                  viewBox="0 0 600 84"
                  className="h-20 w-full"
                  role="img"
                  aria-label="14-day p99 latency telemetry chart showing threshold at 250ms"
                >
                  <line x1="0" y1="26" x2="600" y2="26" stroke="#D94826" strokeDasharray="4 4" strokeWidth="1" />
                  <polyline
                    fill="none"
                    stroke="#1438B8"
                    strokeWidth="2.2"
                    points="8,62 52,58 96,60 140,54 184,56 228,49 272,53 316,18 360,48 404,52 448,55 492,51 536,54 592,50"
                  />
                  <circle cx="316" cy="18" r="4.5" fill="#D94826" />
                </svg>
              </div>

              {/* Data Table */}
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-[#DCE1EA] bg-[#FAFBFD] text-[#475569]">
                      <th className="px-5 py-2.5 font-semibold">Organization</th>
                      <th className="px-3 py-2.5 font-semibold">Tier</th>
                      <th className="px-3 py-2.5 font-semibold text-right">Invoiced</th>
                      <th className="px-3 py-2.5 font-semibold text-right">p99</th>
                      <th className="px-5 py-2.5 font-semibold text-right">SLA</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#EEF1F6]">
                    {filteredRows.map((row) => (
                      <tr key={row.org} className="hover:bg-[#F7F8FA]">
                        <td className="px-5 py-3 font-medium text-[#0F172A]">{row.org}</td>
                        <td className="px-3 py-3 text-[#475569]">{row.tier}</td>
                        <td className="font-mono-data px-3 py-3 text-right text-[#0F172A]">
                          ${row.invoicedUsd.toLocaleString()}
                        </td>
                        <td className="font-mono-data px-3 py-3 text-right text-[#334155]">
                          {row.p99Ms}ms
                        </td>
                        <td className="px-5 py-3 text-right">
                          {row.slaStatus === 'Breach Alert' ? (
                            <span className="inline-flex items-center gap-1 rounded bg-[#FEF2F0] px-2 py-0.5 font-medium text-[#B9381B] border border-[#F8CEC6]">
                              Breach Alert
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 rounded bg-[#EEF2FF] px-2 py-0.5 font-medium text-[#1438B8]">
                              {row.uptimePct}
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </section>

        {/* Committed Cobalt Blueprint Band: Enterprise SLA Governance */}
        <section id="sla-architecture" className="bg-[#1438B8] py-16 text-white">
          <div className="mx-auto max-w-7xl px-6">
            <div className="grid gap-10 lg:grid-cols-12 lg:items-center">
              <div className="lg:col-span-6">
                <h2 className="font-display text-3xl font-bold tracking-[-0.02em] sm:text-4xl">
                  Every contract backed by live incident &amp; credit telemetry.
                </h2>
                <p className="mt-4 max-w-[56ch] text-base leading-relaxed text-[#DBE4FF]">
                  Enterprise Gold customers receive 24/7 incident response with automated pro-rata
                  SLA credit tracking. Finance and SRE teams inspect the exact same source of truth
                  across billing and support queues.
                </p>
              </div>
              <div className="grid gap-4 sm:grid-cols-2 lg:col-span-6">
                <div className="rounded-lg border border-[#3B5BDB] bg-[#102E99] p-5">
                  <ShieldCheck className="h-5 w-5 text-[#BFD0FF]" />
                  <h3 className="font-display mt-3 text-lg font-semibold">
                    24/7 Incident Bridge
                  </h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-[#DBE4FF]">
                    Direct escalation path on Enterprise Gold with 15-minute Sev-1 acknowledgement.
                  </p>
                </div>
                <div className="rounded-lg border border-[#3B5BDB] bg-[#102E99] p-5">
                  <FileCheck2 className="h-5 w-5 text-[#BFD0FF]" />
                  <h3 className="font-display mt-3 text-lg font-semibold">
                    ASC 606 &amp; Refund Rules
                  </h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-[#DBE4FF]">
                    Automated credit memos and revenue recognition schedules synced to every invoice.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Interactive Plans & Support Tiers */}
        <section id="plans" className="mx-auto max-w-7xl px-6 py-16">
          <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#DCE1EA] pb-6">
            <div>
              <h2 className="font-display text-3xl font-bold tracking-[-0.02em] text-[#0F172A]">
                Support Tiers &amp; Metering Plans
              </h2>
              <p className="mt-2 text-sm text-[#475569]">
                Transparent annual and monthly commitments for SaaS engineering and finance teams.
              </p>
            </div>

            <div
              role="group"
              aria-label="Billing cycle"
              className="inline-flex rounded-md border border-[#DCE1EA] bg-white p-1"
            >
              <button
                type="button"
                onClick={() => setBillingCycle('monthly')}
                className={`rounded px-3 py-1.5 text-xs font-semibold transition ${
                  billingCycle === 'monthly'
                    ? 'bg-[#1438B8] text-white'
                    : 'text-[#475569] hover:text-[#0F172A]'
                }`}
              >
                Monthly
              </button>
              <button
                type="button"
                onClick={() => setBillingCycle('annual')}
                className={`rounded px-3 py-1.5 text-xs font-semibold transition ${
                  billingCycle === 'annual'
                    ? 'bg-[#1438B8] text-white'
                    : 'text-[#475569] hover:text-[#0F172A]'
                }`}
              >
                Annual (Save 17%)
              </button>
            </div>
          </div>

          <div className="mt-8 grid gap-6 lg:grid-cols-3">
            {PLANS.map((plan) => {
              const price = billingCycle === 'annual' ? plan.annualPrice : plan.monthlyPrice;
              return (
                <div
                  key={plan.name}
                  className={`flex flex-col justify-between rounded-xl border p-6 ${
                    plan.highlighted
                      ? 'border-[#1438B8] bg-white shadow-md'
                      : 'border-[#DCE1EA] bg-white'
                  }`}
                >
                  <div>
                    <div className="flex items-center justify-between">
                      <h3 className="font-display text-xl font-bold text-[#0F172A]">{plan.name}</h3>
                      {plan.highlighted && (
                        <span className="rounded bg-[#EEF2FF] px-2.5 py-0.5 text-xs font-semibold text-[#1438B8]">
                          24/7 Incident SLA
                        </span>
                      )}
                    </div>
                    <p className="mt-2 text-sm text-[#475569]">{plan.summary}</p>
                    <div className="mt-5 flex items-baseline gap-1.5">
                      <span className="font-mono-data text-3xl font-bold text-[#0F172A]">
                        ${price.toLocaleString()}
                      </span>
                      <span className="text-xs text-[#475569]">/ month</span>
                    </div>
                    <div className="mt-3 rounded border border-[#EEF1F6] bg-[#FAFBFD] px-3 py-2 text-xs text-[#334155]">
                      <div className="font-semibold text-[#0F172A]">{plan.slaTarget}</div>
                      <div className="mt-0.5 text-[#475569]">{plan.support}</div>
                    </div>
                    <ul className="mt-5 space-y-2.5 text-sm text-[#334155]">
                      {plan.features.map((feat) => (
                        <li key={feat} className="flex items-start gap-2">
                          <Check className="mt-0.5 h-4 w-4 shrink-0 text-[#1438B8]" />
                          <span>{feat}</span>
                        </li>
                      ))}
                    </ul>
                  </div>

                  <button
                    type="button"
                    onClick={() => {
                      setDemoNotice(`Selected ${plan.name} (${billingCycle}) — ask the CloudPulse AI assistant for SLA details.`);
                      setTimeout(() => setDemoNotice(null), 3200);
                    }}
                    className={`mt-7 w-full rounded-md py-2.5 text-sm font-semibold transition ${
                      plan.highlighted
                        ? 'bg-[#1438B8] text-white hover:bg-[#0E2885]'
                        : 'border border-[#CBD5E1] bg-white text-[#0F172A] hover:border-[#1438B8] hover:text-[#1438B8]'
                    }`}
                  >
                    Choose {plan.name}
                  </button>
                </div>
              );
            })}
          </div>
        </section>

        {/* Compliance & FAQ Section */}
        <section id="compliance" className="border-t border-[#DCE1EA] bg-white py-16">
          <div className="mx-auto grid max-w-7xl gap-12 px-6 lg:grid-cols-12">
            <div className="lg:col-span-5">
              <h2 className="font-display text-2xl font-bold text-[#0F172A]">
                Compliance &amp; Policy Documentation
              </h2>
              <p className="mt-3 text-sm leading-relaxed text-[#475569]">
                Our customer-facing assistant is grounded in CloudPulse&apos;s verified product
                documentation, SOC 2 access controls, and 2026 Enterprise SLA policies.
              </p>
              <div className="mt-6 space-y-3">
                {[
                  { title: 'SOC 2 Type II Access Control', detail: 'Role-scoped billing & telemetry isolation' },
                  { title: '2026 Enterprise SLA Policy', detail: 'Automated breach detection & credit rules' },
                  { title: 'ASC 606 Revenue Recognition', detail: 'Audit-ready deferred revenue schedules' },
                ].map((doc) => (
                  <div
                    key={doc.title}
                    className="flex items-start gap-3 rounded-lg border border-[#DCE1EA] bg-[#F7F8FA] p-3.5"
                  >
                    <Lock className="mt-0.5 h-4 w-4 shrink-0 text-[#1438B8]" />
                    <div>
                      <div className="text-sm font-semibold text-[#0F172A]">{doc.title}</div>
                      <div className="text-xs text-[#475569]">{doc.detail}</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="lg:col-span-7">
              <h2 className="font-display text-2xl font-bold text-[#0F172A]">
                Frequently Asked Questions
              </h2>
              <div className="mt-5 divide-y divide-[#DCE1EA] rounded-xl border border-[#DCE1EA] bg-[#FAFBFD]">
                {FAQS.map((item, idx) => {
                  const open = openFaq === idx;
                  return (
                    <div key={item.q} className="px-5 py-4">
                      <button
                        type="button"
                        onClick={() => setOpenFaq(open ? -1 : idx)}
                        aria-expanded={open}
                        className="flex w-full items-center justify-between gap-4 text-left text-sm font-semibold text-[#0F172A]"
                      >
                        <span>{item.q}</span>
                        <ChevronDown
                          className={`h-4 w-4 shrink-0 text-[#475569] transition-transform ${
                            open ? 'rotate-180' : ''
                          }`}
                        />
                      </button>
                      {open && (
                        <p className="mt-2.5 text-sm leading-relaxed text-[#475569]">{item.a}</p>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="border-t border-[#DCE1EA] bg-[#F7F8FA] py-10">
        <div className="mx-auto flex max-w-7xl flex-col justify-between gap-4 px-6 text-xs text-[#475569] sm:flex-row sm:items-center">
          <div>
            <span className="font-display font-semibold text-[#0F172A]">CloudPulse B2B SaaS</span>
            <span className="mx-2">·</span>
            <span>100 Market St, San Francisco, CA</span>
            <span className="mx-2">·</span>
            <span>cloudpulse.io</span>
          </div>
          <div>Support assistant powered by DataSpeakAI</div>
        </div>
      </footer>

      <DemoGuideDrawer
        tenantName="CloudPulse B2B SaaS"
        capabilityBadge="SQL + MongoDB + RAG"
        accentHex="#1438B8"
        config={widgetConfig}
        prompts={DEMO_PROMPTS}
      />
    </div>
  );
}
