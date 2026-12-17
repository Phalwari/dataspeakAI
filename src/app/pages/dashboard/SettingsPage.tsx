import { useState, useEffect, useRef } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { toast } from "sonner";
import { ConfirmActionDialog } from "../../components/ConfirmActionDialog";
import {
  AlertCircle,
  AlertTriangle,
  BarChart3,
  Bell,
  Building2,
  Camera,
  CheckCircle2,
  ChevronRight,
  Copy,
  CreditCard,
  Globe,
  IdCard,
  KeyRound,
  Link2,
  Loader2,
  LogOut,
  Mail,
  Megaphone,
  Pencil,
  Phone,
  ShieldCheck,
  Sparkles,
  Trash2,
  UserPlus,
  UserRound,
  Users,
  type LucideIcon,
} from "lucide-react";
import { API_BASE_URL } from "../../config/api";
import { Button } from "../../components/ui/button";
import { PageHeader, PageShell } from "../../components/shell/PageShell";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { Switch } from "../../components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../components/ui/tabs";
import { Avatar, AvatarFallback, AvatarImage } from "../../components/ui/avatar";
import { cn } from "../../components/ui/utils";
import {
  CANONICAL_TENANT_ROLES,
  formatRoleName,
  getRoleDescription,
} from "../../utils/permissions";
import { passwordStrength } from "../../utils/passwordStrength";

// Roles an Admin can assign; keep in sync with TENANT_ASSIGNABLE_ROLES in backend/schemas.py.
export const TENANT_INVITE_ROLES = CANONICAL_TENANT_ROLES;

/** Remove is hidden on your own row and on the last remaining Admin. */
export function canRemoveMember(
  member: { id?: number | string; email?: string; role?: string },
  members: Array<{ role?: string }>,
  me: { id?: number | string | null; email?: string | null },
): boolean {
  const isSelf = (me.id != null && member.id != null && String(member.id) === String(me.id))
    || (!!me.email && !!member.email && member.email.toLowerCase() === me.email.toLowerCase());
  if (isSelf) return false;
  const adminCount = members.filter((m) => String(m.role || "").toLowerCase() === "admin").length;
  if (String(member.role || "").toLowerCase() === "admin" && adminCount <= 1) return false;
  return true;
}

/** Workspace changes (details, invites, removals) are for Admin and Owner; the backend enforces the same rule. */
export function canManageWorkspaceRole(role: string | null | undefined): boolean {
  const r = String(role || "").trim().toLowerCase();
  return r === "admin" || r === "owner";
}

const SETTINGS_NAV: Array<{ label: string; items: Array<{ value: string; label: string; icon: LucideIcon }> }> = [
  {
    label: "Account",
    items: [
      { value: "profile", label: "My Account", icon: UserRound },
      { value: "security", label: "Password & Security", icon: KeyRound },
      { value: "notifications", label: "Notifications", icon: Bell },
    ],
  },
  {
    label: "Workspace",
    items: [
      { value: "company", label: "Workspace", icon: Building2 },
      { value: "team", label: "Team", icon: Users },
      { value: "ai", label: "AI & Privacy", icon: Sparkles },
      { value: "billing", label: "Billing", icon: CreditCard },
    ],
  },
];

type NotificationKey = "emailNotifications" | "queryAlerts" | "usageAlerts" | "weeklyReports" | "productUpdates";

const NOTIFICATION_OPTIONS: Array<{ key: NotificationKey; label: string; description: string; icon: LucideIcon }> = [
  { key: "emailNotifications", label: "Email Notifications", description: "Updates about your account by email.", icon: Mail },
  { key: "queryAlerts", label: "Query Alerts", description: "Tell me when a question fails.", icon: AlertTriangle },
  { key: "usageAlerts", label: "Usage Alerts", description: "Warn me when we get close to our limits.", icon: BarChart3 },
  { key: "weeklyReports", label: "Weekly Reports", description: "A weekly summary of activity in the workspace.", icon: Sparkles },
  { key: "productUpdates", label: "Product Updates", description: "News about new features and improvements.", icon: Megaphone },
];

type NoticeMessage = { type: "success" | "error" | ""; text: string };

function Notice({ message }: { message: NoticeMessage }) {
  if (!message.text) return null;
  const ok = message.type === "success";
  return (
    <div className={cn("settings-notice", ok ? "settings-notice-success" : "settings-notice-error")} role={ok ? "status" : "alert"}>
      {ok ? <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden /> : <AlertCircle className="h-4 w-4 shrink-0" aria-hidden />}
      <span>{message.text}</span>
    </div>
  );
}

function SectionHeading({ title, description }: { title: string; description: string }) {
  return (
    <div className="settings-heading">
      <h2 className="text-lg font-semibold text-foreground">{title}</h2>
      <p className="text-sm text-muted-foreground">{description}</p>
    </div>
  );
}

function SettingRow({
  icon: Icon,
  title,
  description,
  action,
  children,
  tone,
}: {
  icon: LucideIcon;
  title: string;
  description?: string;
  action?: React.ReactNode;
  children?: React.ReactNode;
  tone?: "danger";
}) {
  return (
    <section className="settings-row">
      <div className="settings-row-head">
        <span className={cn("settings-row-icon", tone === "danger" && "settings-row-icon-danger")}>
          <Icon aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="text-[15px] font-semibold text-foreground">{title}</h3>
          {description && <p className="mt-0.5 text-sm text-muted-foreground">{description}</p>}
        </div>
        {action && <div className="settings-row-action">{action}</div>}
      </div>
      {children && <div className="settings-row-body">{children}</div>}
    </section>
  );
}

function DetailItem({ icon: Icon, label, value, empty }: { icon: LucideIcon; label: string; value: string; empty: string }) {
  return (
    <div className="settings-detail">
      <dt>
        <Icon aria-hidden />
        {label}
      </dt>
      <dd className={value ? "" : "is-empty"}>{value || empty}</dd>
    </div>
  );
}

export function SettingsPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const validTabs = ["profile", "company", "team", "billing", "notifications", "security", "ai"];
  const tabParam = searchParams.get("tab") || "profile";
  const activeTab = validTabs.includes(tabParam) ? tabParam : "profile";

  const [memberToRemove, setMemberToRemove] = useState<any>(null);
  const [isRemovingMember, setIsRemovingMember] = useState(false);

  const [notifPrefs, setNotifPrefs] = useState(() => {
    try {
      const saved = localStorage.getItem("dataspeak_notification_prefs");
      if (saved) return JSON.parse(saved);
    } catch {}
    return {
      emailNotifications: true,
      queryAlerts: true,
      usageAlerts: true,
      weeklyReports: false,
      productUpdates: true,
    };
  });

  // User Profile State
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [currentUser, setCurrentUserIdentity] = useState<{ id: number | string | null; email: string | null }>({ id: null, email: null });
  const [phone, setPhone] = useState("");
  const [avatarUrl, setAvatarUrl] = useState("");
  const [userRole, setUserRole] = useState("");
  const canManageWorkspace = canManageWorkspaceRole(userRole);
  const [isEditingProfile, setIsEditingProfile] = useState(false);
  const [savedProfile, setSavedProfile] = useState({
    firstName: "",
    lastName: "",
    email: "",
    phone: ""
  });
  const [profileSaving, setProfileSaving] = useState(false);
  const [avatarUploading, setAvatarUploading] = useState(false);
  const [profileMessage, setProfileMessage] = useState<{ type: "success" | "error" | ""; text: string }>({ type: "", text: "" });

  const [tenantName, setTenantName] = useState("");
  const [website, setWebsite] = useState("");
  const [industry, setIndustry] = useState("");
  const [address, setAddress] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [companyMessage, setCompanyMessage] = useState<NoticeMessage>({ type: "", text: "" });
  
  const [members, setMembers] = useState<any[]>([]);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("Viewer");
  const [inviteLink, setInviteLink] = useState("");
  const [inviteEmailSent, setInviteEmailSent] = useState<boolean | null>(null);
  const [isInviting, setIsInviting] = useState(false);
  
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [passwordLoading, setPasswordLoading] = useState(false);
  const [passwordMessage, setPasswordMessage] = useState<NoticeMessage>({ type: "", text: "" });
  
  const [databases, setDatabases] = useState<any[]>([]);
  const [selectedDatabases, setSelectedDatabases] = useState<number[]>([]);

  useEffect(() => {
    const fetchInitialData = async () => {
      const token = localStorage.getItem("token");
      if (!token) return;

      try {
        // Fetch Current User Profile
        const userRes = await fetch(`${API_BASE_URL}/api/auth/me`, {
          headers: {
            Authorization: `Bearer ${token}`
          }
        });
        if (userRes.ok) {
          const userData = await userRes.json();
          const userEmail = userData.email || "";
          const userPhone = userData.phone || "";
          setEmail(userEmail);
          setCurrentUserIdentity({ id: userData.id ?? null, email: userEmail || null });
          setUserRole(userData.role || "");
          setPhone(userPhone);
          setAvatarUrl(userData.avatar_url || "");
          
          let fn = "";
          let ln = "";
          const fullName = (userData.full_name || "").trim();
          if (fullName) {
            const parts = fullName.split(" ");
            fn = parts[0] || "";
            ln = parts.slice(1).join(" ") || "";
          }
          setFirstName(fn);
          setLastName(ln);

          setSavedProfile({
            firstName: fn,
            lastName: ln,
            email: userEmail,
            phone: userPhone
          });
        } else {
          toast.error("Failed to load user profile");
        }

        // Fetch Tenant Info
        const response = await fetch(`${API_BASE_URL}/api/tenant/current`, {
          headers: {
            "Authorization": `Bearer ${token}`
          }
        });
        if (response.ok) {
          const data = await response.json();
          setTenantName(data.name || "");
          setWebsite(data.website || "");
          setIndustry(data.industry || "");
          setAddress(data.address || "");
        }

        // Fetch Tenant Members
        const membersResponse = await fetch(`${API_BASE_URL}/api/tenant/members`, {
          headers: {
            "Authorization": `Bearer ${token}`
          }
        });
        if (membersResponse.ok) {
          const membersData = await membersResponse.json();
          setMembers(membersData);
        }

        // Fetch Databases
        const dbsResponse = await fetch(`${API_BASE_URL}/api/databases`, {
          headers: {
            "Authorization": `Bearer ${token}`
          }
        });
        if (dbsResponse.ok) {
          const dbsData = await dbsResponse.json();
          setDatabases(dbsData);
        }
      } catch (error) {
        console.error("Failed to fetch initial settings data:", error);
        toast.error("Failed to load workspace settings");
      }
    };
    fetchInitialData();
  }, []);

  const handleSaveProfile = async () => {
    const token = localStorage.getItem("token");
    if (!token) {
      setProfileMessage({ type: "error", text: "Your session has ended. Please sign in again." });
      return;
    }
    setProfileSaving(true);
    setProfileMessage({ type: "", text: "" });

    const fullName = `${firstName.trim()} ${lastName.trim()}`.trim();
    if (!fullName) {
      setProfileMessage({ type: "error", text: "Please enter your name." });
      setProfileSaving(false);
      return;
    }

    if (!email.trim()) {
      setProfileMessage({ type: "error", text: "Please enter a valid email address." });
      setProfileSaving(false);
      return;
    }

    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/me`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({
          full_name: fullName,
          email: email.trim(),
          phone: phone.trim()
        })
      });

      if (res.ok) {
        const updated = await res.json();
        setProfileMessage({ type: "success", text: "Profile information updated successfully!" });
        setSavedProfile({
          firstName,
          lastName,
          email: updated.email || email,
          phone: updated.phone || phone
        });
        setIsEditingProfile(false); // Close edit mode so Edit button returns
        window.dispatchEvent(new Event("profileUpdated"));
      } else {
        const err = await res.json();
        setProfileMessage({ type: "error", text: err.detail || "Failed to update profile." });
      }
    } catch (err) {
      console.error("Profile update error:", err);
      setProfileMessage({ type: "error", text: "An error occurred while saving profile." });
    } finally {
      setProfileSaving(false);
    }
  };

  const handleCancelEdit = () => {
    setFirstName(savedProfile.firstName);
    setLastName(savedProfile.lastName);
    setEmail(savedProfile.email);
    setPhone(savedProfile.phone);
    setIsEditingProfile(false);
    setProfileMessage({ type: "", text: "" });
  };

  const handleAvatarFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    // 5MB Limit Validation (Industry standard)
    const MAX_SIZE_MB = 5;
    const MAX_SIZE_BYTES = MAX_SIZE_MB * 1024 * 1024;
    if (file.size > MAX_SIZE_BYTES) {
      setProfileMessage({
        type: "error",
        text: `File size (${(file.size / (1024 * 1024)).toFixed(1)}MB) exceeds maximum ${MAX_SIZE_MB}MB limit. Please upload an image under 5MB.`
      });
      if (fileInputRef.current) fileInputRef.current.value = "";
      return;
    }

    const validTypes = ["image/jpeg", "image/png", "image/webp", "image/gif"];
    if (!validTypes.includes(file.type)) {
      setProfileMessage({
        type: "error",
        text: "Unsupported image format. Please upload JPG, PNG, WEBP, or GIF."
      });
      if (fileInputRef.current) fileInputRef.current.value = "";
      return;
    }

    setAvatarUploading(true);
    setProfileMessage({ type: "", text: "" });
    const token = localStorage.getItem("token");

    const formData = new FormData();
    formData.append("file", file);

    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/upload-avatar`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`
        },
        body: formData
      });

      if (res.ok) {
        const data = await res.json();
        setAvatarUrl(data.avatar_url);
        setProfileMessage({ type: "success", text: "Profile picture uploaded successfully!" });
        window.dispatchEvent(new Event("profileUpdated"));
      } else {
        const err = await res.json();
        setProfileMessage({ type: "error", text: err.detail || "Failed to upload avatar." });
      }
    } catch (err) {
      console.error("Avatar upload error:", err);
      setProfileMessage({ type: "error", text: "Failed to upload profile picture." });
    } finally {
      setAvatarUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleRemoveAvatar = async () => {
    if (!confirm("Are you sure you want to remove your profile picture?")) return;
    const token = localStorage.getItem("token");
    setAvatarUploading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/avatar`, {
        method: "DELETE",
        headers: {
          Authorization: `Bearer ${token}`
        }
      });
      if (res.ok) {
        setAvatarUrl("");
        setProfileMessage({ type: "success", text: "Profile picture removed successfully." });
        window.dispatchEvent(new Event("profileUpdated"));
      } else {
        const err = await res.json().catch(() => ({}));
        setProfileMessage({ type: "error", text: err.detail || "Could not remove the profile picture." });
      }
    } catch (err) {
      console.error("Avatar delete error:", err);
      setProfileMessage({ type: "error", text: "Could not remove the profile picture." });
    } finally {
      setAvatarUploading(false);
    }
  };

  const getInitials = () => {
    if (firstName && lastName) return `${firstName[0]}${lastName[0]}`.toUpperCase();
    if (firstName) return firstName.slice(0, 2).toUpperCase();
    if (email) return email.slice(0, 2).toUpperCase();
    return "U";
  };

  const getFullAvatarSrc = (url: string) => {
    if (!url) return "";
    if (url.startsWith("http://") || url.startsWith("https://")) return url;
    return `${API_BASE_URL}${url}`;
  };

  const handleSaveCompany = async () => {
    const token = localStorage.getItem("token");
    if (!token) {
      setCompanyMessage({ type: "error", text: "Your session has ended. Please sign in again." });
      return;
    }
    setIsLoading(true);
    setCompanyMessage({ type: "", text: "" });

    try {
      const response = await fetch(`${API_BASE_URL}/api/tenant/current`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify({
          website,
          industry,
          address
        })
      });

      if (response.ok) {
        setCompanyMessage({ type: "success", text: "Company details saved." });
        toast.success("Company details saved");
      } else {
        const err = await response.json().catch(() => ({}));
        const detail = typeof err.detail === "string" ? err.detail : "Could not save the company details.";
        setCompanyMessage({ type: "error", text: detail });
        toast.error(detail);
      }
    } catch (error) {
      console.error("Failed to save tenant:", error);
      setCompanyMessage({ type: "error", text: "Could not reach the server. Please try again." });
      toast.error("Could not save the company details");
    } finally {
      setIsLoading(false);
    }
  };

  const handleInviteMember = async () => {
    if (!inviteEmail) return;
    const token = localStorage.getItem("token");
    if (!token) {
      toast.error("Your session has ended. Please sign in again.");
      return;
    }
    setIsInviting(true);
    setInviteLink("");
    setInviteEmailSent(null);

    try {
      const response = await fetch(`${API_BASE_URL}/api/tenant/invite`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify({ 
          email: inviteEmail, 
          role: inviteRole,
          database_ids: selectedDatabases
        })
      });

      if (response.ok) {
        const data = await response.json();
        setInviteLink(data.invite_link);
        setInviteEmailSent(Boolean(data.email_sent));
        setInviteEmail("");
        toast.success("Invite link created");
      } else {
        const err = await response.json().catch(() => ({}));
        toast.error(typeof err.detail === "string" ? err.detail : "Could not create the invite.");
      }
    } catch (error) {
      console.error("Failed to invite member:", error);
      toast.error("Could not reach the server. Please try again.");
    } finally {
      setIsInviting(false);
    }
  };

  const handleRemoveMember = async () => {
    if (!memberToRemove) return;
    const token = localStorage.getItem("token");
    if (!token) return;

    setIsRemovingMember(true);
    try {
      const response = await fetch(`${API_BASE_URL}/api/tenant/members/${memberToRemove.id}`, {
        method: "DELETE",
        headers: {
          "Authorization": `Bearer ${token}`
        }
      });

      if (response.ok) {
        toast.success(`Removed ${memberToRemove.full_name || memberToRemove.email} from team`);
        setMembers(members.filter(m => m.id !== memberToRemove.id));
        setMemberToRemove(null);
      } else {
        const errorData = await response.json().catch(() => ({}));
        toast.error(errorData.detail || "Failed to remove member");
      }
    } catch (error) {
      console.error("Failed to remove member:", error);
      toast.error("An error occurred while removing the member");
    } finally {
      setIsRemovingMember(false);
    }
  };

  const handleSaveNotifications = () => {
    try {
      localStorage.setItem("dataspeak_notification_prefs", JSON.stringify(notifPrefs));
      toast.success("Notification preferences saved");
    } catch {
      toast.error("Could not save preferences locally");
    }
  };

  const handleLogout = () => {
    localStorage.removeItem("token");
    navigate("/login");
  };

  const handleChangePassword = async () => {
    if (!currentPassword || !newPassword || !confirmPassword) {
      setPasswordMessage({ type: "error", text: "Please fill in all fields" });
      return;
    }

    if (newPassword !== confirmPassword) {
      setPasswordMessage({ type: "error", text: "New passwords do not match" });
      return;
    }

    setPasswordLoading(true);
    setPasswordMessage({ type: "", text: "" });
    const token = localStorage.getItem("token");

    try {
      const response = await fetch(`${API_BASE_URL}/api/auth/change-password`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword
        })
      });

      if (response.ok) {
        const data = await response.json().catch(() => null);
        if (data && typeof data.access_token === "string") {
          localStorage.setItem("token", data.access_token);
        }
        setPasswordMessage({ type: "success", text: "Password updated successfully!" });
        toast.success("Password updated successfully!");
        setCurrentPassword("");
        setNewPassword("");
        setConfirmPassword("");
      } else {
        const errorData = await response.json();
        const detail = errorData.detail || "Failed to update password";
        setPasswordMessage({ type: "error", text: detail });
        toast.error(detail);
      }
    } catch (error) {
      console.error("Password update error:", error);
      setPasswordMessage({ type: "error", text: "An unexpected error occurred" });
      toast.error("An unexpected error occurred while updating password");
    } finally {
      setPasswordLoading(false);
    }
  };

  const openTab = (tab: string) => setSearchParams({ tab }, { replace: true });
  const displayName = `${savedProfile.firstName} ${savedProfile.lastName}`.trim();
  const strength = passwordStrength(newPassword);
  const passwordsMismatch = Boolean(confirmPassword) && newPassword !== confirmPassword;

  const copyInviteLink = async () => {
    try {
      await navigator.clipboard.writeText(inviteLink);
      toast.success("Invite link copied");
    } catch {
      toast.error("Could not copy. Select the link and copy it.");
    }
  };

  return (
    <PageShell className="settings-page">
      <PageHeader
        title="Settings"
        subtitle="Your account, your workspace and your team in one place."
      />

      <Tabs value={activeTab} onValueChange={openTab} orientation="vertical" className="settings-layout">
        <TabsList className="settings-nav" aria-label="Settings sections">
          {SETTINGS_NAV.map((group) => (
            <div key={group.label} className="settings-nav-group" role="presentation">
              <p className="settings-nav-label" aria-hidden>
                {group.label}
              </p>
              {group.items.map(({ value, label, icon: Icon }) => (
                <TabsTrigger key={value} value={value} className="settings-nav-item">
                  <Icon aria-hidden />
                  <span>{label}</span>
                </TabsTrigger>
              ))}
            </div>
          ))}
        </TabsList>

        <div className="min-w-0">
          {/* My Account */}
          <TabsContent value="profile" className="settings-panel">
            <SectionHeading title="My Account" description="How you appear to your team, and how you sign in." />
            <Notice message={profileMessage} />

            <section className="settings-row settings-identity">
              <div className="relative shrink-0">
                <Avatar className="settings-avatar">
                  <AvatarImage src={getFullAvatarSrc(avatarUrl)} alt={displayName || "Profile"} />
                  <AvatarFallback className="settings-avatar-fallback">{getInitials()}</AvatarFallback>
                </Avatar>
                {avatarUploading && (
                  <div className="absolute inset-0 grid place-items-center rounded-full bg-black/50">
                    <Loader2 className="h-6 w-6 animate-spin text-white" />
                  </div>
                )}
                <button
                  type="button"
                  className="settings-avatar-edit"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={avatarUploading}
                  aria-label="Change profile photo"
                  title="Change profile photo"
                >
                  <Camera className="h-3.5 w-3.5" aria-hidden />
                </button>
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="truncate text-lg font-semibold text-foreground">{displayName || "Add your name"}</h2>
                  {userRole && <span className="settings-chip">{formatRoleName(userRole)}</span>}
                </div>
                <p className="truncate text-sm text-muted-foreground">{savedProfile.email || email}</p>
                <p className="mt-1 text-xs text-muted-foreground">Photo: JPG, PNG, WEBP or GIF, up to 5 MB.</p>
              </div>
              <div className="settings-row-action">
                <input
                  type="file"
                  ref={fileInputRef}
                  onChange={handleAvatarFileSelected}
                  accept="image/png,image/jpeg,image/jpg,image/webp,image/gif"
                  className="hidden"
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={avatarUploading}
                  className="gap-2"
                >
                  <Camera className="h-4 w-4" />
                  {avatarUploading ? "Uploading..." : avatarUrl ? "Change photo" : "Upload photo"}
                </Button>
                {avatarUrl && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={handleRemoveAvatar}
                    disabled={avatarUploading}
                    className="gap-1.5 text-destructive hover:text-destructive"
                  >
                    <Trash2 className="h-4 w-4" />
                    Remove
                  </Button>
                )}
              </div>
            </section>

            <SettingRow
              icon={IdCard}
              title="Profile details"
              description="Your name, email and phone as your team sees them."
              action={
                !isEditingProfile && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setIsEditingProfile(true);
                      setProfileMessage({ type: "", text: "" });
                    }}
                    className="gap-1.5"
                  >
                    <Pencil className="h-3.5 w-3.5" />
                    Edit
                  </Button>
                )
              }
            >
              {isEditingProfile ? (
                <form
                  className="space-y-4"
                  onSubmit={(e) => {
                    e.preventDefault();
                    handleSaveProfile();
                  }}
                >
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                    <div className="space-y-2">
                      <Label htmlFor="firstName">First name</Label>
                      <Input id="firstName" value={firstName} onChange={(e) => setFirstName(e.target.value)} placeholder="e.g. Sara" autoComplete="given-name" />
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="lastName">Last name</Label>
                      <Input id="lastName" value={lastName} onChange={(e) => setLastName(e.target.value)} placeholder="e.g. Khan" autoComplete="family-name" />
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="email">Email address</Label>
                      <Input id="email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" autoComplete="email" />
                      <p className="text-xs text-muted-foreground">You sign in with this email.</p>
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="phone">Phone number</Label>
                      <Input id="phone" type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+92 300 1234567" autoComplete="tel" />
                      <p className="text-xs text-muted-foreground">Optional.</p>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    <Button type="submit" disabled={profileSaving} className="gap-2">
                      {profileSaving && <Loader2 className="h-4 w-4 animate-spin" />}
                      {profileSaving ? "Saving..." : "Save changes"}
                    </Button>
                    <Button type="button" variant="outline" onClick={handleCancelEdit} disabled={profileSaving}>
                      Cancel
                    </Button>
                  </div>
                </form>
              ) : (
                <dl className="settings-details">
                  <DetailItem icon={UserRound} label="Name" value={displayName} empty="Not set" />
                  <DetailItem icon={Mail} label="Email" value={savedProfile.email} empty="Not set" />
                  <DetailItem icon={Phone} label="Phone" value={savedProfile.phone} empty="Not added" />
                  <DetailItem icon={ShieldCheck} label="Role" value={userRole ? formatRoleName(userRole) : ""} empty="Member" />
                </dl>
              )}
            </SettingRow>

            <SettingRow
              icon={KeyRound}
              title="Password"
              description="Change the password you sign in with."
              action={
                <Button type="button" variant="outline" size="sm" onClick={() => openTab("security")}>
                  Change password
                </Button>
              }
            />

            <SettingRow
              icon={LogOut}
              tone="danger"
              title="Sign out"
              description="Sign out of DataSpeakAI on this device."
              action={
                <Button type="button" variant="outline" size="sm" onClick={handleLogout} className="gap-2 text-destructive hover:text-destructive">
                  <LogOut className="h-4 w-4" />
                  Sign out
                </Button>
              }
            />
          </TabsContent>

          {/* Password & Security */}
          <TabsContent value="security" className="settings-panel">
            <SectionHeading title="Password & Security" description="Keep your account safe." />
            <SettingRow icon={KeyRound} title="Change password" description="Changing it signs you out on your other devices.">
              <form
                className="max-w-md space-y-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  handleChangePassword();
                }}
              >
                <Notice message={passwordMessage as NoticeMessage} />
                <div className="space-y-2">
                  <Label htmlFor="currentPassword">Current password</Label>
                  <Input id="currentPassword" type="password" value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} autoComplete="current-password" />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="newPassword">New password</Label>
                  <Input
                    id="newPassword"
                    type="password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    autoComplete="new-password"
                    aria-describedby="newPasswordStrength"
                  />
                  <div id="newPasswordStrength" aria-live="polite">
                    {strength.level > 0 && (
                      <div className="space-y-1">
                        <div className="settings-strength" data-level={strength.level} aria-hidden>
                          {[1, 2, 3, 4].map((i) => (
                            <span key={i} className={i <= strength.level ? "is-on" : ""} />
                          ))}
                        </div>
                        <p className="text-xs text-muted-foreground">
                          <span className="font-medium text-foreground">{strength.label}</span>
                          {strength.hint ? ` · ${strength.hint}` : ""}
                        </p>
                      </div>
                    )}
                  </div>
                </div>
                <div className="space-y-2">
                  <Label htmlFor="confirmPassword">Confirm new password</Label>
                  <Input
                    id="confirmPassword"
                    type="password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    autoComplete="new-password"
                    aria-invalid={passwordsMismatch || undefined}
                  />
                  {passwordsMismatch && <p className="text-xs text-destructive">The passwords don't match yet.</p>}
                </div>
                <Button type="submit" disabled={passwordLoading} className="gap-2">
                  {passwordLoading && <Loader2 className="h-4 w-4 animate-spin" />}
                  {passwordLoading ? "Updating..." : "Update password"}
                </Button>
              </form>
            </SettingRow>
          </TabsContent>

          {/* Notifications */}
          <TabsContent value="notifications" className="settings-panel">
            <SectionHeading title="Notifications" description="Saved in this browser, for this device." />
            <section className="settings-row settings-list">
              {NOTIFICATION_OPTIONS.map(({ key, label, description, icon: Icon }) => (
                <div key={key} className="settings-list-item">
                  <span className="settings-row-icon settings-row-icon-sm">
                    <Icon aria-hidden />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="font-medium text-foreground">{label}</p>
                    <p className="text-sm text-muted-foreground">{description}</p>
                  </div>
                  <Switch
                    aria-label={label}
                    checked={Boolean(notifPrefs[key])}
                    onCheckedChange={(checked) => setNotifPrefs((p: any) => ({ ...p, [key]: checked }))}
                  />
                </div>
              ))}
            </section>
            <div>
              <Button onClick={handleSaveNotifications}>Save preferences</Button>
            </div>
          </TabsContent>

          {/* Workspace */}
          <TabsContent value="company" className="settings-panel">
            <SectionHeading title="Workspace" description="Details about your organization." />
            <SettingRow
              icon={Building2}
              title="Workspace name"
              description="Shown across DataSpeakAI. It can't be changed after sign-up."
              action={<span className="settings-chip">{tenantName || "—"}</span>}
            />
            <SettingRow
              icon={Globe}
              title="Company details"
              description={canManageWorkspace ? "Website, industry and address." : "Only workspace admins can change these."}
            >
              <form
                className="space-y-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  handleSaveCompany();
                }}
              >
                <Notice message={companyMessage} />
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div className="space-y-2">
                    <Label htmlFor="website">Website</Label>
                    <Input id="website" value={website} onChange={(e) => setWebsite(e.target.value)} placeholder="https://acme.com" disabled={!canManageWorkspace} />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="industry">Industry</Label>
                    <Input id="industry" value={industry} onChange={(e) => setIndustry(e.target.value)} placeholder="Retail" disabled={!canManageWorkspace} />
                  </div>
                  <div className="space-y-2 sm:col-span-2">
                    <Label htmlFor="address">Address</Label>
                    <Input id="address" value={address} onChange={(e) => setAddress(e.target.value)} placeholder="Office 4, Blue Area, Islamabad" disabled={!canManageWorkspace} />
                  </div>
                </div>
                {canManageWorkspace && (
                  <Button type="submit" disabled={isLoading} className="gap-2">
                    {isLoading && <Loader2 className="h-4 w-4 animate-spin" />}
                    {isLoading ? "Saving..." : "Save changes"}
                  </Button>
                )}
              </form>
            </SettingRow>
          </TabsContent>

          {/* Team */}
          <TabsContent value="team" className="settings-panel">
            <SectionHeading title="Team" description={`${members.length} ${members.length === 1 ? "member" : "members"} in this workspace.`} />
            <section className="settings-row settings-list" aria-label="Team members">
              {members.length === 0 && <p className="text-sm text-muted-foreground">No members to show yet.</p>}
              {members.map((member) => {
                const isYou =
                  (currentUser.id != null && String(member.id) === String(currentUser.id)) ||
                  (!!currentUser.email && String(member.email || "").toLowerCase() === currentUser.email.toLowerCase());
                return (
                  <div key={member.id} className="settings-list-item">
                    <Avatar className="h-10 w-10">
                      <AvatarFallback className="settings-avatar-fallback text-sm">
                        {(member.full_name || member.email || "U").charAt(0).toUpperCase()}
                      </AvatarFallback>
                    </Avatar>
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium text-foreground">
                        {member.full_name || "Unnamed member"}
                        {isYou && <span className="ml-2 text-xs font-normal text-muted-foreground">(you)</span>}
                      </p>
                      <p className="truncate text-sm text-muted-foreground">{member.email}</p>
                    </div>
                    <span className="settings-chip" title={getRoleDescription(member.role)}>
                      {formatRoleName(member.role)}
                    </span>
                    {canManageWorkspace && canRemoveMember(member, members, currentUser) && (
                      <Button variant="ghost" size="sm" onClick={() => setMemberToRemove(member)} className="text-destructive hover:text-destructive">
                        Remove
                      </Button>
                    )}
                  </div>
                );
              })}
            </section>

            {canManageWorkspace ? (
              <SettingRow icon={UserPlus} title="Invite a member" description="Create a sign-up link for a colleague and choose what they can reach.">
                <form
                  className="space-y-4"
                  onSubmit={(e) => {
                    e.preventDefault();
                    handleInviteMember();
                  }}
                >
                  <div className="flex flex-col gap-4 sm:flex-row sm:items-end">
                    <div className="flex-1 space-y-2">
                      <Label htmlFor="inviteEmail">Email address</Label>
                      <Input id="inviteEmail" type="email" placeholder="colleague@company.com" value={inviteEmail} onChange={(e) => setInviteEmail(e.target.value)} />
                    </div>
                    <div className="w-full space-y-2 sm:w-44">
                      <Label htmlFor="inviteRole">Role</Label>
                      <select
                        id="inviteRole"
                        value={inviteRole}
                        onChange={(e) => setInviteRole(e.target.value)}
                        title={getRoleDescription(inviteRole)}
                        className="settings-select"
                      >
                        {TENANT_INVITE_ROLES.map((role) => (
                          <option key={role} value={role}>
                            {formatRoleName(role)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <Button type="submit" disabled={isInviting || !inviteEmail} className="gap-2">
                      {isInviting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Link2 className="h-4 w-4" />}
                      {isInviting ? "Creating..." : "Create invite link"}
                    </Button>
                  </div>
                  <p className="text-xs text-muted-foreground" data-testid="invite-role-description">
                    <span className="font-medium text-foreground">{formatRoleName(inviteRole)}:</span>{" "}
                    {getRoleDescription(inviteRole)}
                  </p>

                  <fieldset className="space-y-2">
                    <legend className="text-sm font-medium text-foreground">Databases they can use</legend>
                    <p className="text-xs text-muted-foreground">Leave all unticked and they won't see any database.</p>
                    <div className="settings-checks">
                      {databases.length === 0 && <p className="col-span-full text-sm italic text-muted-foreground">No databases connected yet.</p>}
                      {databases.map((db) => (
                        <label key={db.id} htmlFor={`db-${db.id}`} className="settings-check">
                          <input
                            type="checkbox"
                            id={`db-${db.id}`}
                            checked={selectedDatabases.includes(db.id)}
                            onChange={(e) =>
                              setSelectedDatabases(e.target.checked ? [...selectedDatabases, db.id] : selectedDatabases.filter((id) => id !== db.id))
                            }
                          />
                          <span className="truncate">{db.name}</span>
                        </label>
                      ))}
                    </div>
                  </fieldset>

                  {inviteLink && (
                    <div className="settings-invite" role="status">
                      <p className="text-sm font-medium text-foreground">
                        {inviteEmailSent ? "Invitation email sent. You can also share this link:" : "Invite link ready. Share it with your colleague:"}
                      </p>
                      <div className="mt-2 flex flex-col gap-2 sm:flex-row sm:items-center">
                        <code className="settings-invite-link">{inviteLink}</code>
                        <Button type="button" variant="outline" size="sm" onClick={copyInviteLink} className="shrink-0 gap-2">
                          <Copy className="h-4 w-4" />
                          Copy link
                        </Button>
                      </div>
                    </div>
                  )}
                </form>
              </SettingRow>
            ) : (
              <SettingRow icon={UserPlus} title="Invite a member" description="Ask a workspace admin to invite new members." />
            )}
          </TabsContent>

          {/* AI & Privacy */}
          <TabsContent value="ai" className="settings-panel">
            <SectionHeading title="AI & Privacy" description="Which AI keys answer your questions, and how your data is handled." />
            <SettingRow
              icon={Sparkles}
              title="AI keys and privacy"
              description="Choose DataSpeakAI's keys or your own, manage keys, strict privacy mode and AI usage."
              action={
                <Button type="button" variant="outline" size="sm" onClick={() => navigate("/dashboard/ai-credentials")} className="gap-1.5">
                  Open AI Credentials
                  <ChevronRight className="h-4 w-4" />
                </Button>
              }
            />
          </TabsContent>

          {/* Billing */}
          <TabsContent value="billing" className="settings-panel">
            <SectionHeading title="Billing" description="Your plan and what you use." />
            <SettingRow
              icon={CreditCard}
              title="Subscription & billing"
              description="Plan changes, payment methods and invoices are handled by your workspace administrator."
              action={
                <Button type="button" variant="outline" size="sm" onClick={() => navigate("/dashboard/usage")} className="gap-1.5">
                  View usage
                  <ChevronRight className="h-4 w-4" />
                </Button>
              }
            />
          </TabsContent>
        </div>
      </Tabs>

      <ConfirmActionDialog
        open={Boolean(memberToRemove)}
        onOpenChange={(open) => !open && setMemberToRemove(null)}
        title={`Remove ${memberToRemove?.full_name || memberToRemove?.email || "team member"}?`}
        description="They will immediately lose access to this tenant's databases, documents, and analytics."
        confirmLabel="Remove Member"
        loading={isRemovingMember}
        onConfirm={handleRemoveMember}
      />
    </PageShell>
  );
}
