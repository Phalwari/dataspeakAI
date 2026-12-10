import { ChevronLeft, ChevronRight, Loader2, ScrollText } from "lucide-react";
import { Badge } from "../../../components/ui/badge";
import { Button } from "../../../components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../../components/ui/table";
import { ACTION_LABELS, type AuditLogPage, type PlatformAdminAction } from "../adminConsole";

interface AuditLogTableProps {
  page: AuditLogPage | null;
  loading: boolean;
  tenantNames: Record<number, string>;
  onPageChange: (offset: number) => void;
}

function summarizeMetadata(meta: Record<string, unknown> | null): string {
  if (!meta) return "";
  return Object.entries(meta)
    .filter(([, v]) => v !== null && typeof v !== "object")
    .map(([k, v]) => `${k.replace(/_/g, " ")}: ${String(v)}`)
    .join(" · ");
}

export function AuditLogTable({ page, loading, tenantNames, onPageChange }: AuditLogTableProps) {
  if (loading && !page) {
    return (
      <div className="flex items-center justify-center gap-2 py-12 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" /> Loading audit log…
      </div>
    );
  }
  if (!page || page.items.length === 0) {
    return (
      <div className="py-12 text-center text-muted-foreground">
        <ScrollText className="mx-auto mb-2 h-8 w-8" aria-hidden="true" />
        <p className="text-sm font-medium text-foreground">No audit entries</p>
        <p className="text-xs">Superadmin actions appear here once they are performed.</p>
      </div>
    );
  }

  const start = page.offset + 1;
  const end = page.offset + page.items.length;
  return (
    <div className="space-y-3">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>When</TableHead>
            <TableHead>Operator</TableHead>
            <TableHead>Action</TableHead>
            <TableHead>Tenant</TableHead>
            <TableHead>Reason</TableHead>
            <TableHead>Details</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {page.items.map((item) => (
            <TableRow key={item.id}>
              <TableCell className="whitespace-nowrap text-xs text-muted-foreground">
                {item.created_at ? new Date(item.created_at).toLocaleString() : "—"}
              </TableCell>
              <TableCell className="text-sm text-foreground">{item.actor_email ?? "—"}</TableCell>
              <TableCell>
                <Badge variant="secondary" className="text-xs">
                  {ACTION_LABELS[item.action as PlatformAdminAction] ?? item.action}
                </Badge>
              </TableCell>
              <TableCell className="text-sm text-foreground">
                {item.target_tenant_id != null
                  ? tenantNames[item.target_tenant_id] ?? `#${item.target_tenant_id}`
                  : "Platform Team"}
              </TableCell>
              <TableCell className="max-w-[260px] text-sm text-foreground">{item.reason}</TableCell>
              <TableCell className="max-w-[240px] text-xs text-muted-foreground">{summarizeMetadata(item.metadata_json)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>
          {start}–{end} of {page.total}
        </span>
        <div className="flex gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={loading || page.offset === 0}
            onClick={() => onPageChange(Math.max(0, page.offset - page.limit))}
          >
            <ChevronLeft className="h-4 w-4" /> Previous
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={loading || end >= page.total}
            onClick={() => onPageChange(page.offset + page.limit)}
          >
            Next <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </div>
  );
}
