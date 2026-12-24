import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { DATA_GOVERNANCE_TABS, PageHeader, PageShell, PageSubNav } from "../../components/shell/PageShell";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/card";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { API_BASE_URL } from "../../config/api";

interface RlsPolicy {
  id: number;
  database_id: number;
  table_name: string;
  column_name: string;
  attribute_key: string;
  operator: string;
  enabled: boolean;
}

interface ClsPolicy {
  id: number;
  database_id: number;
  table_name: string;
  column_name: string;
  action: string;
  enabled: boolean;
}

export function RlsClsPoliciesPanel() {
  const [rlsPolicies, setRlsPolicies] = useState<RlsPolicy[]>([]);
  const [clsPolicies, setClsPolicies] = useState<ClsPolicy[]>([]);
  const [healthcarePhi, setHealthcarePhi] = useState(false);
  const [fintechPack, setFintechPack] = useState(false);
  const [previewSql, setPreviewSql] = useState("SELECT * FROM invoices");
  const [previewDbId, setPreviewDbId] = useState("1");
  const [previewRole, setPreviewRole] = useState("Analyst");
  const [previewResult, setPreviewResult] = useState<string>("");

  const authHeaders = () => {
    const token = localStorage.getItem("token") || "";
    return {
      "Content-Type": "application/json",
      Authorization: token ? `Bearer ${token}` : "",
    };
  };

  useEffect(() => {
    const load = async () => {
      try {
        const [rlsRes, clsRes, piiRes] = await Promise.all([
          fetch(`${API_BASE_URL}/api/governance/rls-policies`, { headers: authHeaders() }),
          fetch(`${API_BASE_URL}/api/governance/cls-policies`, { headers: authHeaders() }),
          fetch(`${API_BASE_URL}/api/governance/pii-redaction-rules`, { headers: authHeaders() }),
        ]);
        if (rlsRes.ok) setRlsPolicies(await rlsRes.json());
        if (clsRes.ok) setClsPolicies(await clsRes.json());
        if (piiRes.ok) {
          const rules = await piiRes.json();
          setHealthcarePhi(Boolean(rules.healthcare_phi));
          setFintechPack(Boolean(rules.fintech));
        }
      } catch {
        // Leave defaults when offline
      }
    };
    load();
  }, []);

  const savePiiRules = async (nextPhi: boolean, nextFintech: boolean) => {
    const prevPhi = healthcarePhi;
    const prevFintech = fintechPack;
    setHealthcarePhi(nextPhi);
    setFintechPack(nextFintech);
    try {
      const res = await fetch(`${API_BASE_URL}/api/governance/pii-redaction-rules`, {
        method: "PUT",
        headers: authHeaders(),
        body: JSON.stringify({ healthcare_phi: nextPhi, fintech: nextFintech }),
      });
      if (!res.ok) {
        setHealthcarePhi(prevPhi);
        setFintechPack(prevFintech);
      }
    } catch {
      setHealthcarePhi(prevPhi);
      setFintechPack(prevFintech);
    }
  };

  const runPreview = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/governance/policies/preview`, {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({
          database_id: Number(previewDbId) || 1,
          sql: previewSql,
          subject_role: previewRole,
        }),
      });
      if (!res.ok) {
        setPreviewResult(`ERROR: HTTP ${res.status}`);
        return;
      }
      const data = await res.json();
      setPreviewResult(data.allowed ? data.rewritten_sql || "" : `BLOCKED: ${data.error}`);
    } catch {
      setPreviewResult("ERROR: Network request failed");
    }
  };

  return (
    <PageShell>
      <PageHeader
        title="RLS / CLS Policies"
        subtitle="Manage row-level security predicates, column restrictions, regulated PHI/Fintech masking packs, and dry-run AST previews."
        icon={<ShieldCheck className="w-5 h-5" />}
        subNav={<PageSubNav items={DATA_GOVERNANCE_TABS} label="Data Governance navigation" />}
      />

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Row-Level Security Policies</CardTitle>
            <CardDescription>{rlsPolicies.length} active rule(s)</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs text-muted-foreground">
            {rlsPolicies.length === 0 ? (
              <p>No row access policies configured yet.</p>
            ) : (
              rlsPolicies.map((p) => (
                <div key={p.id} className="rounded-lg border border-border p-2.5 flex justify-between">
                  <span className="font-mono text-foreground">{p.table_name}.{p.column_name}</span>
                  <span>{p.operator} {p.attribute_key}</span>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Column-Level Security Policies</CardTitle>
            <CardDescription>{clsPolicies.length} active rule(s)</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs text-muted-foreground">
            {clsPolicies.length === 0 ? (
              <p>No column access policies configured yet.</p>
            ) : (
              clsPolicies.map((p) => (
                <div key={p.id} className="rounded-lg border border-border p-2.5 flex justify-between">
                  <span className="font-mono text-foreground">{p.table_name}.{p.column_name}</span>
                  <span className="uppercase">{p.action}</span>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Regulated Redaction Packs</CardTitle>
          <CardDescription>Opt-in per tenant via SecurityPolicy.pii_redaction_rules before any LLM egress.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-6">
          <label className="flex items-center gap-2 text-sm cursor-pointer">
            <input
              type="checkbox"
              checked={healthcarePhi}
              onChange={(e) => savePiiRules(e.target.checked, fintechPack)}
            />
            <span>Healthcare PHI Pack (MRN, NPI, DEA, DOB, Patient ID)</span>
          </label>
          <label className="flex items-center gap-2 text-sm cursor-pointer">
            <input
              type="checkbox"
              checked={fintechPack}
              onChange={(e) => savePiiRules(healthcarePhi, e.target.checked)}
            />
            <span>Fintech Pack (IBAN, ABA Routing, Account Tokens)</span>
          </label>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Dry-Run SQL Policy Preview</CardTitle>
          <CardDescription>Test AST predicate injection and column blocking without touching live data.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="space-y-1">
              <Label htmlFor="gov-db-id">Database ID</Label>
              <Input id="gov-db-id" value={previewDbId} onChange={(e) => setPreviewDbId(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="gov-role">Subject Role</Label>
              <Input id="gov-role" value={previewRole} onChange={(e) => setPreviewRole(e.target.value)} />
            </div>
            <div className="flex items-end">
              <Button type="button" onClick={runPreview}>Preview Rewrite</Button>
            </div>
          </div>
          <div className="space-y-1">
            <Label htmlFor="gov-sql">SQL Query</Label>
            <Input id="gov-sql" value={previewSql} onChange={(e) => setPreviewSql(e.target.value)} />
          </div>
          {previewResult && (
            <pre className="rounded-lg border border-border bg-muted/50 p-3 text-xs font-mono whitespace-pre-wrap">
              {previewResult}
            </pre>
          )}
        </CardContent>
      </Card>
    </PageShell>
  );
}

export default RlsClsPoliciesPanel;
