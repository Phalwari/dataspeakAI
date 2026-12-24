import { useState } from "react";
import { ShieldCheck, ShieldAlert } from "lucide-react";
import { Badge } from "../../../components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "../../../components/ui/dialog";

export interface DocumentAclMeta {
  id: number;
  name: string;
  external_source_id?: string | null;
  external_version?: string | null;
  acl_principals_json?: string[] | null;
}

export function DocumentAclBadge({ doc }: { doc: DocumentAclMeta }) {
  const [open, setOpen] = useState(false);
  const isSynced = Boolean(doc.external_source_id && doc.external_source_id.trim());
  const principals = Array.isArray(doc.acl_principals_json)
    ? doc.acl_principals_json
    : null;

  let label = "Tenant All";
  let failClosed = false;
  if (isSynced) {
    if (!principals || principals.length === 0) {
      label = "Fail-Closed (0)";
      failClosed = true;
    } else if (principals.length === 1 && principals[0] === "tenant:all") {
      label = "Tenant All";
    } else {
      label = `${principals.length} ACL${principals.length === 1 ? "" : "s"}`;
    }
  } else if (principals !== null) {
    label = principals.length === 0 ? "Fail-Closed (0)" : `${principals.length} ACL${principals.length === 1 ? "" : "s"}`;
    failClosed = principals.length === 0;
  }

  const effectivePrincipals = isSynced
    ? principals || []
    : principals !== null
      ? principals
      : ["tenant:all", "widget:public"];

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="inline-flex items-center"
        title="Inspect effective ACL principals"
      >
        <Badge
          variant="outline"
          className={`shrink-0 gap-1 text-xs py-0 px-1.5 cursor-pointer ${
            failClosed
              ? "bg-red-500/10 text-red-600 border-red-500/30"
              : isSynced
                ? "bg-blue-500/10 text-blue-600 border-blue-500/30"
                : "bg-emerald-500/10 text-emerald-700 border-emerald-500/30"
          }`}
        >
          {failClosed ? (
            <ShieldAlert className="w-3 h-3" />
          ) : (
            <ShieldCheck className="w-3 h-3" />
          )}
          {label}
        </Badge>
      </button>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Source ACL Inspector</DialogTitle>
            <DialogDescription className="truncate">{doc.name}</DialogDescription>
          </DialogHeader>
          <div className="space-y-3 text-sm">
            {isSynced ? (
              <div className="rounded-md bg-muted/50 p-2.5 text-xs space-y-1">
                <div>
                  <span className="font-medium">External Source ID:</span>{" "}
                  <span className="font-mono">{doc.external_source_id}</span>
                </div>
                {doc.external_version && (
                  <div>
                    <span className="font-medium">Version:</span>{" "}
                    <span className="font-mono">{doc.external_version}</span>
                  </div>
                )}
              </div>
            ) : (
              <p className="text-xs text-muted-foreground">
                Manually uploaded document (not linked to an external live source).
              </p>
            )}
            <div className="space-y-1.5">
              <p className="text-xs font-medium text-foreground">Effective Canonical Principals</p>
              {effectivePrincipals.length === 0 ? (
                <p className="text-xs text-red-600">
                  Fail-closed: zero principals authorized. This synced document is hidden from all callers.
                </p>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {effectivePrincipals.map((p) => (
                    <Badge key={p} variant="secondary" className="font-mono text-xs">
                      {p}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
