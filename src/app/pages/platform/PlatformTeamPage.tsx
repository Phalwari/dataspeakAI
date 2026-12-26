import { useCallback, useEffect, useState } from "react";
import {
  Check,
  Copy,
  KeyRound,
  Loader2,
  LogOut,
  Plus,
  RefreshCw,
  Shield,
  UserCheck,
  UserX,
  Users,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { API_BASE_URL } from "../../config/api";
import { usePlatformContext } from "../../components/PlatformLayout";
import {
  CANONICAL_PLATFORM_ROLES,
  formatRoleName,
  getRoleDescription,
  isPlatformSuperadmin,
} from "../../utils/permissions";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Card, CardContent } from "../../components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "../../components/ui/dialog";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/table";
import { Textarea } from "../../components/ui/textarea";
import {
  MAX_REASON_LENGTH,
  MIN_REASON_LENGTH,
  apiErrorMessage,
  isWritesDisabledError,
  type PlatformTeamCreateResponse,
  type PlatformTeamMember,
} from "../admin/adminConsole";

function authHeaders(): HeadersInit {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

type TeamMutationModal =
  | { kind: "change-role"; member: PlatformTeamMember; nextRole: "superadmin" | "support" }
  | { kind: "toggle-active"; member: PlatformTeamMember; nextActive: boolean }
  | { kind: "reset-password"; member: PlatformTeamMember }
  | { kind: "revoke-sessions"; member: PlatformTeamMember };

interface TempPasswordBanner {
  email: string;
  password: string;
  label: string;
}

function formatDate(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-US", { dateStyle: "medium" });
}

export function PlatformTeamPage() {
  const { platformUser } = usePlatformContext();
  const canSuperadmin = isPlatformSuperadmin(platformUser);

  const [members, setMembers] = useState<PlatformTeamMember[]>([]);
  const [loading, setLoading] = useState(true);
  const [writesEnabled, setWritesEnabled] = useState(true);
  const [banner, setBanner] = useState<TempPasswordBanner | null>(null);
  const [copied, setCopied] = useState(false);

  // Add Member Modal state
  const [addOpen, setAddOpen] = useState(false);
  const [addEmail, setAddEmail] = useState("");
  const [addFullName, setAddFullName] = useState("");
  const [addRole, setAddRole] = useState<"superadmin" | "support">("support");
  const [addReason, setAddReason] = useState("");
  const [addSubmitting, setAddSubmitting] = useState(false);

  // Row Mutation Modal state
  const [mutation, setMutation] = useState<TeamMutationModal | null>(null);
  const [mutationReason, setMutationReason] = useState("");
  const [mutationConfirmEmail, setMutationConfirmEmail] = useState("");
  const [mutationSubmitting, setMutationSubmitting] = useState(false);

  const loadTeam = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/team`, { headers: authHeaders() });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        toast.error(apiErrorMessage(body, "Failed to load platform team"));
        return;
      }
      setMembers(Array.isArray(body) ? (body as PlatformTeamMember[]) : []);
    } catch {
      toast.error("Network error while loading platform team");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTeam();
  }, [loadTeam]);

  const handleCopyPassword = async (password: string) => {
    try {
      await navigator.clipboard?.writeText(password);
      setCopied(true);
      toast.success("Temporary password copied to clipboard");
      setTimeout(() => setCopied(false), 2000);
    } catch {
      toast.error("Could not copy to clipboard");
    }
  };

  const resetAddForm = () => {
    setAddEmail("");
    setAddFullName("");
    setAddRole("support");
    setAddReason("");
  };

  const handleAddMember = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanReason = addReason.trim();
    if (!addEmail.trim() || !addFullName.trim() || cleanReason.length < MIN_REASON_LENGTH) {
      return;
    }
    setAddSubmitting(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/admin/team`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders(),
        },
        body: JSON.stringify({
          email: addEmail.trim(),
          full_name: addFullName.trim(),
          platform_role: addRole,
          reason: cleanReason,
        }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        if (isWritesDisabledError(body)) {
          setWritesEnabled(false);
        }
        toast.error(apiErrorMessage(body, "Failed to create team member"));
        return;
      }
      const created = body as PlatformTeamCreateResponse;
      if (created.temporary_password) {
        setBanner({
          email: created.member.email,
          password: created.temporary_password,
          label: "One-time temporary password for new operator",
        });
        setCopied(false);
      }
      toast.success(`Added ${created.member.email} as ${created.member.platform_role}`);
      setAddOpen(false);
      resetAddForm();
      await loadTeam();
    } catch {
      toast.error("Network error while creating team member");
    } finally {
      setAddSubmitting(false);
    }
  };

  const handleConfirmMutation = async () => {
    if (!mutation) return;
    const cleanReason = mutationReason.trim();
    if (cleanReason.length < MIN_REASON_LENGTH) return;

    setMutationSubmitting(true);
    try {
      let res: Response;
      if (mutation.kind === "revoke-sessions") {
        res = await fetch(`${API_BASE_URL}/api/admin/team/${mutation.member.id}/revoke-sessions`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...authHeaders(),
          },
          body: JSON.stringify({ reason: cleanReason }),
        });
      } else if (mutation.kind === "reset-password") {
        res = await fetch(`${API_BASE_URL}/api/admin/team/${mutation.member.id}/reset-password`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...authHeaders(),
          },
          body: JSON.stringify({ reason: cleanReason }),
        });
      } else {
        const payload =
          mutation.kind === "change-role"
            ? { platform_role: mutation.nextRole, reason: cleanReason }
            : { is_active: mutation.nextActive, reason: cleanReason };
        res = await fetch(`${API_BASE_URL}/api/admin/team/${mutation.member.id}`, {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
            ...authHeaders(),
          },
          body: JSON.stringify(payload),
        });
      }

      const body = await res.json().catch(() => null);
      if (!res.ok) {
        if (isWritesDisabledError(body)) {
          setWritesEnabled(false);
        }
        toast.error(apiErrorMessage(body, "Failed to update team member"));
        return;
      }

      if (mutation.kind === "revoke-sessions") {
        toast.success(`All active sessions revoked for ${mutation.member.email}`);
      } else if (mutation.kind === "reset-password") {
        const pw = (body as { temporary_password?: string } | null)?.temporary_password;
        if (pw) {
          setBanner({
            email: mutation.member.email,
            password: pw,
            label: "One-time temporary password (password reset)",
          });
          setCopied(false);
        }
        toast.success(`Password reset for ${mutation.member.email}`);
      } else if (mutation.kind === "change-role") {
        toast.success(`Updated role for ${mutation.member.email} to ${mutation.nextRole}`);
      } else {
        toast.success(
          mutation.nextActive
            ? `Reactivated ${mutation.member.email}`
            : `Deactivated ${mutation.member.email}`
        );
      }

      setMutation(null);
      setMutationReason("");
      setMutationConfirmEmail("");
      await loadTeam();
    } catch {
      toast.error("Network error while updating team member");
    } finally {
      setMutationSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">Platform Team</h1>
          <p className="text-sm text-muted-foreground">
            {canSuperadmin
              ? "Manage DataSpeakAI platform operators, role tiers, and emergency credential resets."
              : "Read-only roster of DataSpeakAI platform operators. Superadmin role required for changes."}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={loadTeam} disabled={loading} className="gap-1.5">
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </Button>
          {canSuperadmin && (
            <Button
              size="sm"
              onClick={() => {
                resetAddForm();
                setAddOpen(true);
              }}
              disabled={!writesEnabled}
              className="gap-1.5"
            >
              <Plus className="h-4 w-4" />
              Add Team Member
            </Button>
          )}
        </div>
      </div>

      {!writesEnabled && (
        <div className="rounded-lg border border-destructive/40 bg-destructive/10 px-4 py-3 text-sm text-destructive">
          Superadmin write operations are currently disabled in this environment (SUPERADMIN_WRITES_DISABLED).
        </div>
      )}

      {banner && (
        <div
          role="status"
          className="rounded-xl border border-primary/40 bg-accent/60 p-4 flex flex-wrap items-center justify-between gap-3"
        >
          <div className="space-y-1">
            <p className="text-xs font-semibold uppercase tracking-wide text-accent-foreground">
              {banner.label} — {banner.email}
            </p>
            <div className="flex items-center gap-2">
              <code className="rounded bg-card px-2.5 py-1 text-sm font-mono font-semibold text-foreground border border-border">
                {banner.password}
              </code>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => handleCopyPassword(banner.password)}
                className="gap-1.5"
              >
                {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? "Copied" : "Copy"}
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">
              This password is shown once. Share it securely with the operator and instruct them to change it after signing in.
            </p>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label="Dismiss password banner"
            onClick={() => setBanner(null)}
          >
            <X className="h-4 w-4" />
          </Button>
        </div>
      )}

      <Card className="border-border bg-card">
        <CardContent className="p-0">
          {loading ? (
            <div className="flex items-center justify-center py-12 text-muted-foreground gap-2 text-sm">
              <Loader2 className="h-4 w-4 animate-spin" />
              Loading platform team...
            </div>
          ) : members.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-12 text-center text-muted-foreground gap-2">
              <Users className="h-8 w-8 opacity-60" />
              <p className="text-sm">No platform operators found.</p>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Operator</TableHead>
                  <TableHead>Role</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Joined</TableHead>
                  {canSuperadmin && <TableHead className="text-right">Actions</TableHead>}
                </TableRow>
              </TableHeader>
              <TableBody>
                {members.map((member) => {
                  const isSelf = member.id === platformUser.id;
                  const nextRole = member.platform_role === "superadmin" ? "support" : "superadmin";
                  return (
                    <TableRow key={member.id}>
                      <TableCell>
                        <div className="font-medium text-foreground">
                          {member.full_name || "Unnamed Operator"}
                          {isSelf && (
                            <span className="ml-2 text-xs text-muted-foreground">(You)</span>
                          )}
                        </div>
                        <div className="text-xs text-muted-foreground">{member.email}</div>
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant={member.platform_role === "superadmin" ? "default" : "secondary"}
                          className="gap-1"
                          title={getRoleDescription(member.platform_role)}
                        >
                          <Shield className="h-3 w-3" />
                          {formatRoleName(member.platform_role)}
                        </Badge>
                      </TableCell>
                      <TableCell>
                        <Badge variant={member.is_active ? "outline" : "destructive"}>
                          {member.is_active ? "Active" : "Deactivated"}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-sm text-muted-foreground">
                        {formatDate(member.created_at)}
                      </TableCell>
                      {canSuperadmin && (
                        <TableCell className="text-right">
                          <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              disabled={!writesEnabled}
                              onClick={() => {
                                setMutationReason("");
                                setMutation({ kind: "change-role", member, nextRole });
                              }}
                            >
                              Change role
                            </Button>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              disabled={!writesEnabled}
                              onClick={() => {
                                setMutationReason("");
                                setMutation({ kind: "reset-password", member });
                              }}
                              className="gap-1"
                            >
                              <KeyRound className="h-3.5 w-3.5" />
                              Reset password
                            </Button>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              disabled={!writesEnabled}
                              onClick={() => {
                                setMutationReason("");
                                setMutationConfirmEmail("");
                                setMutation({ kind: "revoke-sessions", member });
                              }}
                              className="gap-1"
                            >
                              <LogOut className="h-3.5 w-3.5" />
                              Force logout
                            </Button>
                            <Button
                              type="button"
                              variant={member.is_active ? "destructive" : "outline"}
                              size="sm"
                              disabled={!writesEnabled || (isSelf && member.is_active)}
                              onClick={() => {
                                setMutationReason("");
                                setMutationConfirmEmail("");
                                setMutation({
                                  kind: "toggle-active",
                                  member,
                                  nextActive: !member.is_active,
                                });
                              }}
                              className="gap-1"
                            >
                              {member.is_active ? (
                                <>
                                  <UserX className="h-3.5 w-3.5" />
                                  Deactivate
                                </>
                              ) : (
                                <>
                                  <UserCheck className="h-3.5 w-3.5" />
                                  Reactivate
                                </>
                              )}
                            </Button>
                          </div>
                        </TableCell>
                      )}
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Add Team Member Modal */}
      <Dialog open={addOpen} onOpenChange={(open) => !addSubmitting && setAddOpen(open)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Add Team Member</DialogTitle>
            <DialogDescription>
              Provision a new platform operator with a generated one-time temporary password.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleAddMember} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="add-member-email">Email</Label>
              <Input
                id="add-member-email"
                type="email"
                required
                value={addEmail}
                onChange={(e) => setAddEmail(e.target.value)}
                placeholder="operator@dataspeak.ai"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="add-member-name">Full name</Label>
              <Input
                id="add-member-name"
                required
                value={addFullName}
                onChange={(e) => setAddFullName(e.target.value)}
                placeholder="Alex Operator"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="add-member-role">Role</Label>
              <select
                id="add-member-role"
                value={addRole}
                onChange={(e) => setAddRole(e.target.value as "superadmin" | "support")}
                title={getRoleDescription(addRole)}
                className="w-full h-9 rounded-md border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                {CANONICAL_PLATFORM_ROLES.map((role) => (
                  <option key={role} value={role}>
                    {formatRoleName(role)}
                  </option>
                ))}
              </select>
              <p className="text-xs text-muted-foreground" data-testid="platform-add-role-description">
                {getRoleDescription(addRole)}
              </p>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="add-member-reason">Reason</Label>
              <Textarea
                id="add-member-reason"
                required
                minLength={MIN_REASON_LENGTH}
                maxLength={MAX_REASON_LENGTH}
                value={addReason}
                onChange={(e) => setAddReason(e.target.value)}
                placeholder="Why is this operator being added? (min 3 chars)"
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setAddOpen(false)}
                disabled={addSubmitting}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={
                  addSubmitting ||
                  !addEmail.trim() ||
                  !addFullName.trim() ||
                  addReason.trim().length < MIN_REASON_LENGTH
                }
              >
                {addSubmitting ? (
                  <>
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    Creating...
                  </>
                ) : (
                  "Create member"
                )}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Row Mutation Confirmation Modal */}
      <Dialog
        open={mutation !== null}
        onOpenChange={(open) => {
          if (!open && !mutationSubmitting) {
            setMutation(null);
            setMutationReason("");
            setMutationConfirmEmail("");
          }
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              {mutation?.kind === "change-role" && "Change operator role"}
              {mutation?.kind === "reset-password" && "Reset operator password"}
              {mutation?.kind === "revoke-sessions" && "Force logout operator"}
              {mutation?.kind === "toggle-active" &&
                (mutation.nextActive ? "Reactivate operator" : "Deactivate operator")}
            </DialogTitle>
            <DialogDescription>
              {mutation?.kind === "change-role" &&
                `Update ${mutation.member.email} from ${mutation.member.platform_role} to ${mutation.nextRole}. Existing sessions will be invalidated.`}
              {mutation?.kind === "reset-password" &&
                `Generate a new one-time temporary password for ${mutation.member.email} and invalidate all existing sessions.`}
              {mutation?.kind === "revoke-sessions" &&
                `Immediately invalidate every active session token for ${mutation.member.email}. They will need to sign in again.`}
              {mutation?.kind === "toggle-active" &&
                (mutation.nextActive
                  ? `Restore platform console access for ${mutation.member.email}.`
                  : `Immediately revoke platform console access and invalidate all sessions for ${mutation.member.email}.`)}
            </DialogDescription>
          </DialogHeader>

          {mutation?.kind === "change-role" && (
            <div className="space-y-1.5">
              <Label htmlFor="mutation-next-role">New role</Label>
              <select
                id="mutation-next-role"
                value={mutation.nextRole}
                onChange={(e) =>
                  setMutation({
                    ...mutation,
                    nextRole: e.target.value as "superadmin" | "support",
                  })
                }
                title={getRoleDescription(mutation.nextRole)}
                className="w-full h-9 rounded-md border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                {CANONICAL_PLATFORM_ROLES.map((role) => (
                  <option key={role} value={role}>
                    {formatRoleName(role)}
                  </option>
                ))}
              </select>
              <p className="text-xs text-muted-foreground" data-testid="platform-change-role-description">
                {getRoleDescription(mutation.nextRole)}
              </p>
            </div>
          )}

          <div className="space-y-1.5">
            <Label htmlFor="mutation-reason">Reason</Label>
            <Textarea
              id="mutation-reason"
              required
              minLength={MIN_REASON_LENGTH}
              maxLength={MAX_REASON_LENGTH}
              value={mutationReason}
              onChange={(e) => setMutationReason(e.target.value)}
              placeholder="Audit reason (min 3 characters)"
            />
          </div>

          {mutation &&
            ((mutation.kind === "toggle-active" && !mutation.nextActive) ||
              (mutation.kind === "change-role" &&
                mutation.member.platform_role === "superadmin" &&
                mutation.nextRole === "support")) && (
              <div className="space-y-1.5">
                <Label htmlFor="mutation-confirm-email">
                  Type <span className="font-semibold text-foreground">{mutation.member.email}</span> to confirm
                </Label>
                <Input
                  id="mutation-confirm-email"
                  value={mutationConfirmEmail}
                  autoComplete="off"
                  placeholder={mutation.member.email}
                  onChange={(e) => setMutationConfirmEmail(e.target.value)}
                />
              </div>
            )}

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setMutation(null);
                setMutationReason("");
                setMutationConfirmEmail("");
              }}
              disabled={mutationSubmitting}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant={
                mutation?.kind === "toggle-active" && !mutation.nextActive ? "destructive" : "default"
              }
              disabled={
                mutationSubmitting ||
                mutationReason.trim().length < MIN_REASON_LENGTH ||
                (!!mutation &&
                  ((mutation.kind === "toggle-active" && !mutation.nextActive) ||
                    (mutation.kind === "change-role" &&
                      mutation.member.platform_role === "superadmin" &&
                      mutation.nextRole === "support")) &&
                  mutationConfirmEmail.trim().toLowerCase() !== mutation.member.email.toLowerCase())
              }
              onClick={handleConfirmMutation}
            >
              {mutationSubmitting ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Applying...
                </>
              ) : (
                "Confirm"
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
