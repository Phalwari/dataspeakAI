import { useEffect, useId, useState } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "../../../components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "../../../components/ui/dialog";
import { Input } from "../../../components/ui/input";
import { Label } from "../../../components/ui/label";
import { Textarea } from "../../../components/ui/textarea";
import {
  ACTION_LABELS,
  MAX_REASON_LENGTH,
  MIN_REASON_LENGTH,
  buildAdminActionRequest,
  parseLimit,
  type AdminActionRequest,
  type PlatformAdminAction,
  type TenantLimits,
} from "../adminConsole";

const DESCRIPTIONS: Partial<Record<PlatformAdminAction, string>> = {
  "tenant.suspend":
    "Every user, API key, widget session, and scheduled job for this tenant is blocked immediately with 403 TENANT_SUSPENDED.",
  "tenant.reactivate": "Restores access for this tenant's users, keys, widgets, and scheduled jobs.",
  "tenant.quota_override":
    "Sets operator limits for this tenant. Query and database limits are enforced immediately (429 / 403); voice minutes are recorded for future use. Leave a field blank to clear that limit.",
  "tenant.revoke_keys":
    "Revokes every API key and disables every widget key for this tenant. The tenant must issue new keys afterwards.",
  "tenant.rebuild_index": "Re-embeds every document for this tenant and invalidates its cached answers.",
};

const DESTRUCTIVE: PlatformAdminAction[] = ["tenant.suspend", "tenant.revoke_keys"];

const QUOTA_FIELDS = [
  { key: "monthly_query_limit", label: "Monthly query limit" },
  { key: "max_databases", label: "Max databases" },
  { key: "monthly_voice_minutes_limit", label: "Monthly voice minutes" },
] as const;

type QuotaDraft = Record<(typeof QUOTA_FIELDS)[number]["key"], string>;

export interface TenantActionDialogProps {
  open: boolean;
  action: PlatformAdminAction | null;
  tenant: { id: number; company: string } | null;
  currentLimits?: TenantLimits | null;
  submitting: boolean;
  onOpenChange: (open: boolean) => void;
  onSubmit: (request: AdminActionRequest, action: PlatformAdminAction) => void | Promise<void>;
}

function toDraft(limits?: TenantLimits | null): QuotaDraft {
  const str = (v: number | null | undefined) => (v === null || v === undefined ? "" : String(v));
  return {
    monthly_query_limit: str(limits?.monthly_query_limit),
    max_databases: str(limits?.max_databases),
    monthly_voice_minutes_limit: str(limits?.monthly_voice_minutes_limit),
  };
}

export function TenantActionDialog({
  open,
  action,
  tenant,
  currentLimits,
  submitting,
  onOpenChange,
  onSubmit,
}: TenantActionDialogProps) {
  const reasonId = useId();
  const confirmId = useId();
  const [reason, setReason] = useState("");
  const [confirmName, setConfirmName] = useState("");
  const [quota, setQuota] = useState<QuotaDraft>(toDraft(currentLimits));

  useEffect(() => {
    if (open) {
      setReason("");
      setConfirmName("");
      setQuota(toDraft(currentLimits));
    }
  }, [open, action, tenant?.id, currentLimits]);

  if (!action || !tenant) return null;

  const isDestructive = DESTRUCTIVE.includes(action);
  const confirmMatched = !isDestructive || confirmName.trim() === tenant.company.trim();

  const quotaInput =
    action === "tenant.quota_override"
      ? {
          monthly_query_limit: parseLimit(quota.monthly_query_limit),
          max_databases: parseLimit(quota.max_databases),
          monthly_voice_minutes_limit: parseLimit(quota.monthly_voice_minutes_limit),
        }
      : undefined;
  const request = buildAdminActionRequest(action, tenant.id, reason, quotaInput);
  const reasonTooShort = reason.trim().length > 0 && reason.trim().length < MIN_REASON_LENGTH;

  return (
    <Dialog open={open} onOpenChange={(next) => !submitting && onOpenChange(next)}>
      <DialogContent>
        <form
          className="grid gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (request && !submitting) void onSubmit(request, action);
          }}
        >
          <DialogHeader>
            <DialogTitle>
              {ACTION_LABELS[action]}: {tenant.company}
            </DialogTitle>
            <DialogDescription>{DESCRIPTIONS[action]}</DialogDescription>
          </DialogHeader>

          {action === "tenant.quota_override" && (
            <div className="grid gap-3 sm:grid-cols-3">
              {QUOTA_FIELDS.map((f) => {
                const invalid = Number.isNaN(parseLimit(quota[f.key]));
                return (
                  <div key={f.key} className="grid gap-1.5">
                    <Label htmlFor={`${reasonId}-${f.key}`}>{f.label}</Label>
                    <Input
                      id={`${reasonId}-${f.key}`}
                      inputMode="numeric"
                      placeholder="No limit"
                      value={quota[f.key]}
                      aria-invalid={invalid || undefined}
                      onChange={(e) => setQuota((q) => ({ ...q, [f.key]: e.target.value }))}
                    />
                  </div>
                );
              })}
            </div>
          )}

          <div className="grid gap-1.5">
            <Label htmlFor={reasonId}>Operator reason (required)</Label>
            <Textarea
              id={reasonId}
              value={reason}
              maxLength={MAX_REASON_LENGTH}
              placeholder="e.g. Abuse investigation, ticket #1234"
              aria-invalid={reasonTooShort || undefined}
              onChange={(e) => setReason(e.target.value)}
            />
            <p className="text-xs text-muted-foreground">
              Recorded in the platform audit log with your account. Minimum {MIN_REASON_LENGTH} characters.
            </p>
          </div>

          {isDestructive && (
            <div className="grid gap-1.5">
              <Label htmlFor={confirmId}>
                Type <span className="font-semibold text-foreground">{tenant.company}</span> to confirm
              </Label>
              <Input
                id={confirmId}
                value={confirmName}
                placeholder={tenant.company}
                autoComplete="off"
                onChange={(e) => setConfirmName(e.target.value)}
              />
            </div>
          )}

          <DialogFooter>
            <Button type="button" variant="outline" disabled={submitting} onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant={isDestructive ? "destructive" : "default"}
              disabled={!request || !confirmMatched || submitting}
            >
              {submitting && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              Confirm {ACTION_LABELS[action].toLowerCase()}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
