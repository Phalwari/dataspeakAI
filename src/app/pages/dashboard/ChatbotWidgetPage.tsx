import { useState, useEffect, useMemo } from "react";
import { useOutletContext } from "react-router";
import type { DashboardOutletContext } from "../../components/DashboardLayout";
import { API_BASE_URL } from "../../config/api";
import { ActionPoliciesPanel } from "./ActionPoliciesPanel";
import { EmbedAnalyticsPanel } from "./embed-sdk/EmbedAnalyticsPanel";
import {
  Copy,
  Check,
  RefreshCw,
  Shield,
  ShieldAlert,
  Globe,
  Database,
  Key,
  ExternalLink,
  Plus,
  Trash2,
  AlertTriangle,
  Code2,
  Sliders,
  CheckCircle2,
  Lock,
  FileText,
  MessageSquare,
  PhoneCall,
} from "lucide-react";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { Textarea } from "../../components/ui/textarea";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../../components/ui/tabs";
import { Switch } from "../../components/ui/switch";
import { Badge } from "../../components/ui/badge";
import { Checkbox } from "../../components/ui/checkbox";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../components/ui/select";
import { PageShell } from "../../components/shell/PageShell";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "../../components/ui/dialog";
import { toast } from "sonner";
import { ConfirmActionDialog } from "../../components/ConfirmActionDialog";
import { canManageKeys, getStoredUser } from "../../utils/permissions";
import { fetchVoiceConfigs, placeVoiceTestCall, upsertVoiceConfig } from "./voiceSupport";
import { VoicePicker } from "./VoicePicker";
import { FloatingWidgetPreview, PREVIEW_BRIDGE_SCRIPT } from "./FloatingWidgetPreview";
import { AppearanceEditor } from "./widget-appearance/AppearanceEditor";
import { defaultAppearance, normalizeAppearance, type WidgetAppearance } from "../../../widget/appearance";

interface WidgetKeyData {
  id: number;
  tenant_id: number;
  public_key: string;
  name: string;
  allowed_origins: string[];
  enabled: boolean;
  monthly_message_cap: number;
  allow_sql: boolean;
  allow_connector_tools?: boolean;
  allowed_database_ids: number[];
  previous_key?: string | null;
  previous_key_expires_at?: string | null;
  created_at: string;
  updated_at?: string | null;
  /** The widget keeps its own look (an independent copy) instead of the organization's. */
  uses_own_look?: boolean;
}

/** Which look the Appearance tab edits for the selected widget. */
type LookScope = "org" | "own";

interface OrgLook {
  appearance: WidgetAppearance;
  widgetTitle: string;
  greetingMessage: string;
  maxHistory: number;
}

const DEFAULT_GREETING = "Hi! I'm your AI assistant. Ask me anything about your data.";
const SELECTED_KEY_STORAGE = "ds_selected_widget_key";

function lookSnapshot(scope: LookScope, appearance: WidgetAppearance, title: string, greeting: string, history: number): string {
  return JSON.stringify({ scope, appearance: normalizeAppearance(appearance), title, greeting, history });
}

function apiErrorMessage(body: any, fallback: string): string {
  const detail = body?.detail;
  if (typeof detail === "string") return detail;
  if (detail?.message) return detail.message;
  if (Array.isArray(detail)) return "Some appearance values are not valid.";
  return fallback;
}

interface DatabaseConnection {
  id: number;
  name: string;
  db_type: string;
  database?: string;
  status?: string;
}

export function ChatbotWidgetPage() {
  const outletCtx = useOutletContext<DashboardOutletContext | undefined>();
  const currentUser = outletCtx?.currentUser ?? getStoredUser();
  const userCanManageKeys = canManageKeys(currentUser);
  // Widget look: the editor's working copy (appearance, title, greeting), the saved
  // organization look, and which of the two the selected widget uses.
  const [appearance, setAppearance] = useState<WidgetAppearance>(() => defaultAppearance());
  const [canRemoveBranding, setCanRemoveBranding] = useState(false);
  const [greetingMessage, setGreetingMessage] = useState(DEFAULT_GREETING);
  const [maxHistory, setMaxHistory] = useState(10);
  const [widgetTitle, setWidgetTitle] = useState("AI Assistant");
  const [orgLook, setOrgLook] = useState<OrgLook>(() => ({
    appearance: defaultAppearance(),
    widgetTitle: "AI Assistant",
    greetingMessage: DEFAULT_GREETING,
    maxHistory: 10,
  }));
  const [lookScope, setLookScope] = useState<LookScope>("org");
  const [savedLook, setSavedLook] = useState<string>(() =>
    lookSnapshot("org", defaultAppearance(), "AI Assistant", DEFAULT_GREETING, 10)
  );
  const [confirmUseOrgLook, setConfirmUseOrgLook] = useState(false);
  const [isSwitchingLook, setIsSwitchingLook] = useState(false);
  const [teaserPreviewNonce, setTeaserPreviewNonce] = useState(0);

  // Widget Publishable Keys & Security (the selected widget drives every tab)
  const [widgetKeys, setWidgetKeys] = useState<WidgetKeyData[]>([]);
  const [widgetKey, setWidgetKey] = useState<WidgetKeyData | null>(null);
  const [addWidgetOpen, setAddWidgetOpen] = useState(false);
  const [newWidgetName, setNewWidgetName] = useState("");
  const [newWidgetOrigin, setNewWidgetOrigin] = useState("");
  const [originsList, setOriginsList] = useState<string[]>([]);
  const [newOriginInput, setNewOriginInput] = useState("");
  const [allowSql, setAllowSql] = useState(false);
  const [allowConnectorTools, setAllowConnectorTools] = useState(false);
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  const [webVoiceEnabled, setWebVoiceEnabled] = useState(true);
  const [twilioVoiceEnabled, setTwilioVoiceEnabled] = useState(false);
  const [twilioPhone, setTwilioPhone] = useState("");
  const [forwardingPhone, setForwardingPhone] = useState("");
  const [voiceGreeting, setVoiceGreeting] = useState("");
  const [voiceName, setVoiceName] = useState("en-US-AriaNeural");
  const [testCallNumber, setTestCallNumber] = useState("");
  const [isPlacingTestCall, setIsPlacingTestCall] = useState(false);
  const [isSavingVoice, setIsSavingVoice] = useState(false);
  const [allowedDbIds, setAllowedDbIds] = useState<number[]>([]);
  const [connectedDatabases, setConnectedDatabases] = useState<DatabaseConnection[]>([]);

  // Knowledge & Documents publication state
  const [documents, setDocuments] = useState<any[]>([]);
  const [publishedDocIds, setPublishedDocIds] = useState<number[]>([]);
  const [isLoadingDocs, setIsLoadingDocs] = useState(false);
  const [togglingDocId, setTogglingDocId] = useState<number | null>(null);

  // UI States
  const [isSavingConfig, setIsSavingConfig] = useState(false);
  const [isSavingSecurity, setIsSavingSecurity] = useState(false);
  const [isRotating, setIsRotating] = useState(false);
  const [isRevoking, setIsRevoking] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [confirmKeyAction, setConfirmKeyAction] = useState<"rotate" | "toggle" | "delete" | null>(null);
  const [isCreatingKey, setIsCreatingKey] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [copiedSnippet, setCopiedSnippet] = useState(false);
  const [copiedIframe, setCopiedIframe] = useState(false);
  const [copiedKey, setCopiedKey] = useState(false);
  const [previewReloadKey, setPreviewReloadKey] = useState(0);
  const [activeTab, setActiveTab] = useState("snippet");

  // Short-lived session minted by the dashboard for the sandboxed preview (M9). The preview
  // frame has no allow-same-origin, so it cannot use the public origin-checked handshake.
  // Tagged with its key, so a just-selected widget never loads with the previous key's token.
  const [previewSessionState, setPreviewSession] = useState<{ keyId: number; json: string } | null>(null);
  const previewSession =
    previewSessionState && widgetKey && previewSessionState.keyId === widgetKey.id ? previewSessionState.json : null;
  const [previewError, setPreviewError] = useState<string | null>(null);

  useEffect(() => {
    if (!widgetKey || !widgetKey.enabled) {
      setPreviewSession(null);
      setPreviewError(widgetKey ? "Enable the widget key to preview it." : null);
      return;
    }
    const token = localStorage.getItem("token");
    if (!token) return;
    let active = true;
    setPreviewError(null);
    (async () => {
      try {
        const res = await fetch(`${API_BASE_URL}/api/keys/widget/${widgetKey.id}/preview-session`, {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!active) return;
        if (!res.ok) {
          let detail = "Could not start the preview session.";
          try {
            const body = await res.json();
            if (typeof body?.detail === "string") detail = body.detail;
          } catch {
            // keep the generic message
          }
          setPreviewSession(null);
          setPreviewError(detail);
          return;
        }
        const data = await res.json();
        setPreviewSession({
          keyId: widgetKey.id,
          json: JSON.stringify({
            session_token: data.session_token,
            expires_in: data.expires_in,
            tenant_id: data.tenant_id,
            conversation_id: data.conversation_id,
          }),
        });
      } catch {
        if (active) {
          setPreviewSession(null);
          setPreviewError("Could not reach the server to start the preview.");
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [widgetKey?.id, widgetKey?.enabled, widgetKey?.public_key, previewReloadKey]);

  // Fetch initial data: Config, Widget Key, Databases
  useEffect(() => {
    loadAllData();
  }, [userCanManageKeys]);

  const loadAllData = async () => {
    setIsLoading(true);
    const token = localStorage.getItem("token");
    if (!token) {
      setIsLoading(false);
      return;
    }

    try {
      // 1. Fetch Chatbot Config (the organization look)
      let org = orgLook;
      const configRes = await fetch(`${API_BASE_URL}/api/chatbot-config`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      if (configRes.ok) {
        const cfg = await configRes.json();
        org = {
          appearance: normalizeAppearance(cfg.appearance, cfg.theme_color || "#3b82f6"),
          widgetTitle: cfg.widget_title || "AI Assistant",
          greetingMessage: cfg.greeting_message || DEFAULT_GREETING,
          maxHistory: cfg.max_history ?? 10,
        };
        setOrgLook(org);
        setCanRemoveBranding(Boolean(cfg.can_remove_branding));
        applyWorkingLook("org", org.appearance, org.widgetTitle, org.greetingMessage, org.maxHistory);
      }

      // 2. Fetch Databases for SQL Allowlist
      const dbRes = await fetch(`${API_BASE_URL}/api/databases`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      if (dbRes.ok) {
        const dbs = await dbRes.json();
        setConnectedDatabases(dbs || []);
      }

      // 3. Fetch or Initialize Widget Publishable Key (Admin / Developer only)
      if (!userCanManageKeys) {
        setIsLoading(false);
        return;
      }
      const keysRes = await fetch(`${API_BASE_URL}/api/keys/widget`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      if (keysRes.ok) {
        const keys: WidgetKeyData[] = await keysRes.json();
        if (keys && keys.length > 0) {
          setWidgetKeys(keys);
          let rememberedId: number | null = null;
          try {
            rememberedId = Number(localStorage.getItem(SELECTED_KEY_STORAGE)) || null;
          } catch {
            rememberedId = null;
          }
          const activeKey = keys.find((k) => k.id === rememberedId) ?? keys[0];
          await selectWidgetKey(activeKey, { token, org });
        } else {
          // Auto-create initial publishable widget key with current browser origin
          const currentOrigin = window.location.origin;
          const createRes = await fetch(`${API_BASE_URL}/api/keys/widget`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${token}`
            },
            body: JSON.stringify({
              name: "Default Website Widget",
              allowed_origins: [currentOrigin],
              monthly_message_cap: 2500,
              allow_sql: false,
              allowed_database_ids: []
            })
          });
          if (createRes.ok) {
            const createdKey: WidgetKeyData = await createRes.json();
            setWidgetKeys([createdKey]);
            await selectWidgetKey(createdKey, { token, org });
          }
        }
      }
    } catch (err) {
      console.error("Failed to load chatbot widget configuration:", err);
      toast.error("Could not load chatbot configuration");
    } finally {
      setIsLoading(false);
    }
  };

  /** Put a look into the editor and record it as the saved state. */
  const applyWorkingLook = (
    scope: LookScope,
    nextAppearance: WidgetAppearance,
    title: string,
    greeting: string,
    history: number,
  ) => {
    setLookScope(scope);
    setAppearance(nextAppearance);
    setWidgetTitle(title);
    setGreetingMessage(greeting);
    setMaxHistory(history);
    setSavedLook(lookSnapshot(scope, nextAppearance, title, greeting, history));
  };

  /** Make `key` the widget every tab works on, and load the look it uses. */
  const selectWidgetKey = async (key: WidgetKeyData, opts: { token?: string; org?: OrgLook } = {}) => {
    const token = opts.token || localStorage.getItem("token");
    const org = opts.org ?? orgLook;
    setWidgetKey(key);
    setOriginsList(key.allowed_origins || []);
    setAllowSql(key.allow_sql || false);
    setAllowConnectorTools(Boolean(key.allow_connector_tools));
    setAllowedDbIds(key.allowed_database_ids || []);
    try {
      localStorage.setItem(SELECTED_KEY_STORAGE, String(key.id));
    } catch {
      // Remembering the selection is a convenience only.
    }

    let usedOwn = false;
    if (key.uses_own_look && token) {
      try {
        const res = await fetch(`${API_BASE_URL}/api/keys/widget/${key.id}/appearance`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (res.ok) {
          const look = await res.json();
          applyWorkingLook(
            "own",
            normalizeAppearance(look.appearance),
            look.widget_title || org.widgetTitle,
            look.greeting_message || org.greetingMessage,
            org.maxHistory,
          );
          setCanRemoveBranding(Boolean(look.can_remove_branding));
          usedOwn = true;
        } else {
          toast.error("Could not load this widget's own look; showing the organization look.");
        }
      } catch {
        toast.error("Could not load this widget's own look; showing the organization look.");
      }
    }
    if (!usedOwn) {
      applyWorkingLook("org", org.appearance, org.widgetTitle, org.greetingMessage, org.maxHistory);
    }
    if (token) await loadDocuments(key.id, token);
  };

  // Load all tenant documents and published documents for widget key
  const loadDocuments = async (keyId: number, authToken?: string) => {
    const token = authToken || localStorage.getItem("token");
    if (!token) return;
    setIsLoadingDocs(true);
    try {
      const [docsRes, pubRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/documents`, {
          headers: { Authorization: `Bearer ${token}` }
        }),
        fetch(`${API_BASE_URL}/api/keys/widget/${keyId}/documents`, {
          headers: { Authorization: `Bearer ${token}` }
        })
      ]);

      if (docsRes.ok) {
        const allDocs = await docsRes.json();
        setDocuments(allDocs || []);
      }
      if (pubRes.ok) {
        const pubData = await pubRes.json();
        const pubIds = Array.isArray(pubData)
          ? pubData.map((d: any) => (typeof d === "number" ? d : d.id))
          : (pubData?.published_document_ids || []);
        setPublishedDocIds(pubIds);
      }
    } catch (err) {
      console.error("Failed to load documents for widget:", err);
    } finally {
      setIsLoadingDocs(false);
    }
  };

  useEffect(() => {
    if (!widgetKey?.id) return;
    fetchVoiceConfigs()
      .then((cfgs) => {
        const match = cfgs.find((c) => c.widget_key_id === widgetKey.id);
        if (match) {
          setVoiceEnabled(match.enabled);
          setWebVoiceEnabled(match.web_voice_enabled);
          setTwilioVoiceEnabled(match.twilio_enabled);
          setTwilioPhone(match.twilio_phone_number || "");
          setForwardingPhone(match.forwarding_phone_number || "");
          setVoiceGreeting(match.greeting_text || "");
          setVoiceName(match.voice_name || "en-US-AriaNeural");
        }
      })
      .catch(() => {});
  }, [widgetKey?.id]);

  // Toggle individual document publication
  const handleToggleDocument = async (docId: number) => {
    if (!widgetKey) return;
    const isCurrentlyPublished = publishedDocIds.includes(docId);
    setTogglingDocId(docId);
    const token = localStorage.getItem("token");
    if (!token) {
      setTogglingDocId(null);
      return;
    }

    try {
      if (isCurrentlyPublished) {
        const res = await fetch(`${API_BASE_URL}/api/keys/widget/${widgetKey.id}/documents/${docId}`, {
          method: "DELETE",
          headers: { Authorization: `Bearer ${token}` }
        });
        if (!res.ok) {
          const errData = await res.json().catch(() => null);
          throw new Error(errData?.detail || "Failed to unpublish document");
        }
        setPublishedDocIds((prev) => prev.filter((id) => id !== docId));
        toast.success("Document removed from widget knowledge base");
      } else {
        const res = await fetch(`${API_BASE_URL}/api/keys/widget/${widgetKey.id}/documents`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`
          },
          body: JSON.stringify({ document_ids: [docId] })
        });
        if (!res.ok) {
          const errData = await res.json().catch(() => null);
          throw new Error(errData?.detail || "Failed to publish document");
        }
        setPublishedDocIds((prev) => Array.from(new Set([...prev, docId])));
        toast.success("Document published to widget knowledge base");
      }
    } catch (err: any) {
      toast.error(err.message || "Failed to update document publication status");
    } finally {
      setTogglingDocId(null);
    }
  };

  // Bulk publish all eligible completed documents
  const handlePublishAll = async () => {
    if (!widgetKey || documents.length === 0) return;
    const token = localStorage.getItem("token");
    if (!token) return;

    const unpublished = documents.filter(
      (d) => d.status === "Completed" && !publishedDocIds.includes(d.id)
    );
    if (unpublished.length === 0) {
      toast.info("All eligible completed documents are already published.");
      return;
    }

    setIsLoadingDocs(true);
    try {
      const idsToPublish = unpublished.map((d) => d.id);
      const res = await fetch(`${API_BASE_URL}/api/keys/widget/${widgetKey.id}/documents`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({ document_ids: idsToPublish })
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => null);
        throw new Error(errData?.detail || "Failed to publish documents");
      }
      setPublishedDocIds((prev) => Array.from(new Set([...prev, ...idsToPublish])));
      toast.success(`Published ${idsToPublish.length} document(s) to widget`);
    } catch (err: any) {
      toast.error(err.message || "Failed to publish documents");
    } finally {
      setIsLoadingDocs(false);
    }
  };

  // Bulk unpublish all documents
  const handleUnpublishAll = async () => {
    if (!widgetKey || publishedDocIds.length === 0) return;
    const token = localStorage.getItem("token");
    if (!token) return;

    setIsLoadingDocs(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/keys/widget/${widgetKey.id}/documents`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` }
      });
      if (!res.ok) {
        // Fallback to sequential deletion if needed
        for (const docId of publishedDocIds) {
          await fetch(`${API_BASE_URL}/api/keys/widget/${widgetKey.id}/documents/${docId}`, {
            method: "DELETE",
            headers: { Authorization: `Bearer ${token}` }
          });
        }
      }
      setPublishedDocIds([]);
      toast.success("All documents unpublished from widget");
    } catch (err: any) {
      toast.error(err.message || "Failed to unpublish documents");
    } finally {
      setIsLoadingDocs(false);
    }
  };

  // Save the organization look (every widget without its own look uses it)
  const handleSaveConfig = async () => {
    const token = localStorage.getItem("token");
    if (!token) return;
    setIsSavingConfig(true);
    const appearanceToSave = normalizeAppearance(appearance);

    try {
      const res = await fetch(`${API_BASE_URL}/api/chatbot-config`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({
          theme_color: appearanceToSave.colors.primary,
          position: appearanceToSave.shape.position,
          greeting_message: greetingMessage,
          // The legacy columns follow the behavior block (the server re-syncs them too).
          welcome_delay: appearanceToSave.behavior.teaser.delay_seconds,
          max_history: maxHistory,
          widget_title: widgetTitle,
          sound_enabled: appearanceToSave.behavior.sound,
          appearance: appearanceToSave,
        })
      });

      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(apiErrorMessage(body, "Failed to save widget configuration"));
      }

      const saved = await res.json();
      const nextOrg: OrgLook = {
        appearance: normalizeAppearance(saved.appearance, saved.theme_color),
        widgetTitle: saved.widget_title || "AI Assistant",
        greetingMessage: saved.greeting_message || DEFAULT_GREETING,
        maxHistory: saved.max_history ?? maxHistory,
      };
      setOrgLook(nextOrg);
      applyWorkingLook("org", nextOrg.appearance, nextOrg.widgetTitle, nextOrg.greetingMessage, nextOrg.maxHistory);
      setCanRemoveBranding(Boolean(saved.can_remove_branding));
      toast.success("Widget appearance saved. It is live on your website now.");
    } catch (err) {
      console.error("Save config error:", err);
      toast.error(err instanceof Error ? err.message : "Failed to save widget configuration");
    } finally {
      setIsSavingConfig(false);
    }
  };

  // Save this widget's own look (an independent copy; organization changes no longer reach it)
  const handleSaveOwnLook = async () => {
    if (!widgetKey) return;
    const token = localStorage.getItem("token");
    if (!token) return;
    setIsSavingConfig(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/keys/widget/${widgetKey.id}/appearance`, {
        method: "PUT",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({
          appearance: normalizeAppearance(appearance),
          widget_title: widgetTitle.trim(),
          greeting_message: greetingMessage.trim(),
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(apiErrorMessage(body, "Failed to save this widget's look"));
      }
      const saved = await res.json();
      applyWorkingLook("own", normalizeAppearance(saved.appearance), saved.widget_title, saved.greeting_message, maxHistory);
      setCanRemoveBranding(Boolean(saved.can_remove_branding));
      setWidgetKey((prev) => (prev ? { ...prev, uses_own_look: true } : prev));
      toast.success(`Saved the look for "${widgetKey.name}". It is live on its website now.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save this widget's look");
    } finally {
      setIsSavingConfig(false);
    }
  };

  const handleSaveLook = () => (lookScope === "own" ? handleSaveOwnLook() : handleSaveConfig());

  const handleDiscardLook = () => {
    try {
      const saved = JSON.parse(savedLook);
      setLookScope(saved.scope === "own" ? "own" : "org");
      setAppearance(normalizeAppearance(saved.appearance));
      setWidgetTitle(saved.title);
      setGreetingMessage(saved.greeting);
      setMaxHistory(saved.history);
    } catch {
      // The snapshot is always written by lookSnapshot(); nothing to restore otherwise.
    }
  };

  /** "Its own look": start from the current look; nothing is saved until Save. */
  const chooseOwnLook = () => {
    if (lookScope === "own") return;
    setLookScope("own");
  };

  /** "Organization look": drop an unsaved own look, or confirm removing a saved one. */
  const chooseOrgLook = () => {
    if (lookScope === "org") return;
    if (widgetKey?.uses_own_look) {
      setConfirmUseOrgLook(true);
      return;
    }
    applyWorkingLook("org", orgLook.appearance, orgLook.widgetTitle, orgLook.greetingMessage, orgLook.maxHistory);
  };

  const executeUseOrgLook = async () => {
    if (!widgetKey) return;
    const token = localStorage.getItem("token");
    if (!token) return;
    setIsSwitchingLook(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/keys/widget/${widgetKey.id}/appearance`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(apiErrorMessage(body, "Could not switch this widget to the organization look"));
      }
      setWidgetKey((prev) => (prev ? { ...prev, uses_own_look: false } : prev));
      applyWorkingLook("org", orgLook.appearance, orgLook.widgetTitle, orgLook.greetingMessage, orgLook.maxHistory);
      setConfirmUseOrgLook(false);
      toast.success(`"${widgetKey.name}" now uses the organization look.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not switch this widget to the organization look");
    } finally {
      setIsSwitchingLook(false);
    }
  };

  // Save Security Settings (Origins + SQL Policy)
  const handleSaveSecurity = async () => {
    if (!widgetKey) return;
    setIsSavingSecurity(true);
    const token = localStorage.getItem("token");
    if (!token) return;

    try {
      const res = await fetch(`${API_BASE_URL}/api/keys/widget/${widgetKey.id}`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({
          allowed_origins: originsList,
          allow_sql: allowSql,
          allow_connector_tools: allowConnectorTools,
          allowed_database_ids: allowedDbIds
        })
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => ({}));
        throw new Error(errorData.detail || "Failed to update security rules");
      }

      const updated = await res.json();
      setWidgetKey(updated);
      setOriginsList(updated.allowed_origins || []);
      setAllowSql(updated.allow_sql || false);
      setAllowConnectorTools(updated.allow_connector_tools || false);
      setAllowedDbIds(updated.allowed_database_ids || []);
      toast.success("Security & access rules saved successfully!");
      setPreviewReloadKey((k) => k + 1);
    } catch (err: any) {
      console.error("Save security error:", err);
      toast.error(err.message || "Failed to save security settings");
    } finally {
      setIsSavingSecurity(false);
    }
  };

  // Rotate Key
  const handleRotateKey = () => {
    if (!widgetKey) return;
    setConfirmKeyAction("rotate");
  };

  const executeRotateKey = async () => {
    if (!widgetKey) return;

    setIsRotating(true);
    const token = localStorage.getItem("token");
    if (!token) {
      setIsRotating(false);
      return;
    }

    try {
      const res = await fetch(`${API_BASE_URL}/api/keys/widget/${widgetKey.id}/rotate`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` }
      });

      if (!res.ok) throw new Error("Failed to rotate key");

      const rotData = await res.json();
      setWidgetKey((prev) =>
        prev
          ? {
              ...prev,
              public_key: rotData.new_key,
              previous_key: rotData.previous_key,
              previous_key_expires_at: rotData.previous_key_expires_at
            }
          : null
      );
      toast.success("Widget key rotated! 24-hour grace window active for old key.");
      setPreviewReloadKey((k) => k + 1);
      setConfirmKeyAction(null);
    } catch (err) {
      console.error("Key rotation error:", err);
      toast.error("Failed to rotate key");
    } finally {
      setIsRotating(false);
    }
  };

  // Revoke / Disable or Re-enable Key
  const handleToggleKey = () => {
    if (!widgetKey) return;
    setConfirmKeyAction("toggle");
  };

  const executeToggleKey = async () => {
    if (!widgetKey) return;
    const isCurrentlyEnabled = widgetKey.enabled;
    const actionLabel = isCurrentlyEnabled ? "Revoke / Disable" : "Re-enable";

    setIsRevoking(true);
    const token = localStorage.getItem("token");
    if (!token) {
      setIsRevoking(false);
      return;
    }

    try {
      const url = isCurrentlyEnabled
        ? `${API_BASE_URL}/api/keys/widget/${widgetKey.id}/revoke`
        : `${API_BASE_URL}/api/keys/widget/${widgetKey.id}`;
      const method = "PUT";
      const body = isCurrentlyEnabled ? undefined : JSON.stringify({ enabled: true });

      const res = await fetch(url, {
        method,
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => ({}));
        throw new Error(errorData.detail || `Failed to ${actionLabel.toLowerCase()} key`);
      }

      const updated = await res.json();
      setWidgetKey(updated);
      toast.success(isCurrentlyEnabled ? "Widget key revoked and disabled." : "Widget key re-enabled successfully.");
      setPreviewReloadKey((k) => k + 1);
      setConfirmKeyAction(null);
    } catch (err: any) {
      console.error("Key toggle error:", err);
      toast.error(err.message || `Failed to ${actionLabel.toLowerCase()} key`);
    } finally {
      setIsRevoking(false);
    }
  };

  // Delete Key permanently
  const handleDeleteKey = () => {
    if (!widgetKey) return;
    setConfirmKeyAction("delete");
  };

  const executeDeleteKey = async () => {
    if (!widgetKey) return;

    setIsDeleting(true);
    const token = localStorage.getItem("token");
    if (!token) {
      setIsDeleting(false);
      return;
    }

    try {
      const res = await fetch(`${API_BASE_URL}/api/keys/widget/${widgetKey.id}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` }
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => ({}));
        throw new Error(errorData.detail || "Failed to delete key");
      }

      const deletedId = widgetKey.id;
      const remaining = widgetKeys.filter((k) => k.id !== deletedId);
      setWidgetKeys(remaining);
      setConfirmKeyAction(null);
      if (remaining.length > 0) {
        await selectWidgetKey(remaining[0], { token });
      } else {
        setWidgetKey(null);
        setOriginsList([]);
        setAllowSql(false);
        setAllowedDbIds([]);
        setPublishedDocIds([]);
        applyWorkingLook("org", orgLook.appearance, orgLook.widgetTitle, orgLook.greetingMessage, orgLook.maxHistory);
      }
      toast.success("Widget key deleted successfully.");
      setPreviewReloadKey((k) => k + 1);
    } catch (err: any) {
      console.error("Key deletion error:", err);
      toast.error(err.message || "Failed to delete key");
    } finally {
      setIsDeleting(false);
    }
  };

  // Create New Key (the empty state, or "Add widget" with a name and first website)
  const handleCreateNewKey = async (opts: { name?: string; origin?: string } = {}): Promise<boolean> => {
    const token = localStorage.getItem("token");
    if (!token) return false;
    setIsCreatingKey(true);

    try {
      const res = await fetch(`${API_BASE_URL}/api/keys/widget`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({
          name: opts.name || "Website Widget",
          allowed_origins: [opts.origin || window.location.origin],
          monthly_message_cap: 2500,
          allow_sql: false,
          allowed_database_ids: []
        })
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => ({}));
        throw new Error(apiErrorMessage(errorData, "Failed to create new widget key"));
      }

      const createdKey: WidgetKeyData = await res.json();
      setWidgetKeys((prev) => [...prev.filter((k) => k.id !== createdKey.id), createdKey]);
      await selectWidgetKey(createdKey, { token });
      toast.success(opts.name ? `Widget "${createdKey.name}" created.` : "New publishable widget key generated!");
      setPreviewReloadKey((k) => k + 1);
      return true;
    } catch (err: any) {
      console.error("Key create error:", err);
      toast.error(err.message || "Failed to create widget key");
      return false;
    } finally {
      setIsCreatingKey(false);
    }
  };

  const handleAddWidget = async () => {
    const name = newWidgetName.trim();
    const origin = newWidgetOrigin.trim().replace(/\/+$/, "");
    if (!name) {
      toast.error("Give the widget a name, such as the website it is for.");
      return;
    }
    if (!/^https?:\/\/[^\s/*]+$/.test(origin)) {
      toast.error("Enter the website's origin, such as https://shop.example.com (no path, no wildcards).");
      return;
    }
    if (await handleCreateNewKey({ name, origin })) {
      setAddWidgetOpen(false);
      setNewWidgetName("");
      setNewWidgetOrigin("");
    }
  };

  const handleSwitchWidget = async (id: string) => {
    const next = widgetKeys.find((k) => String(k.id) === id);
    if (!next || next.id === widgetKey?.id) return;
    if (lookDirty) {
      toast.error("Save or discard your appearance changes before switching widgets.");
      return;
    }
    await selectWidgetKey(next);
  };

  // Origin List Management
  const handleAddOrigin = () => {
    const trimmed = newOriginInput.trim();
    if (!trimmed) return;

    if (trimmed === "*") {
      toast.error("Wildcard '*' origins are forbidden for widget security.");
      return;
    }

    if (!trimmed.startsWith("http://") && !trimmed.startsWith("https://")) {
      toast.error("Origin must include scheme (e.g., https://example.com or http://localhost:3000)");
      return;
    }

    const normalized = trimmed.replace(/\/+$/, "");
    if (originsList.includes(normalized)) {
      toast.info("Origin is already in the allowlist.");
      setNewOriginInput("");
      return;
    }

    setOriginsList([...originsList, normalized]);
    setNewOriginInput("");
  };

  const handleAddCurrentOrigin = () => {
    const cur = window.location.origin;
    if (!originsList.includes(cur)) {
      setOriginsList([...originsList, cur]);
      toast.success(`Added ${cur} to allowlist`);
    } else {
      toast.info("Current origin is already in allowlist");
    }
  };

  const handleRemoveOrigin = (index: number) => {
    setOriginsList(originsList.filter((_, i) => i !== index));
  };

  // Toggle Database Selection for SQL
  const handleToggleDb = (dbId: number) => {
    if (allowedDbIds.includes(dbId)) {
      setAllowedDbIds(allowedDbIds.filter((id) => id !== dbId));
    } else {
      setAllowedDbIds([...allowedDbIds, dbId]);
    }
  };

  // Generated Snippets
  const scriptSnippet = useMemo(() => {
    const key = widgetKey ? widgetKey.public_key : "pk_live_your_widget_key";
    return `<!-- DataSpeakAI Standalone Chatbot Widget -->\n<script \n  src="${API_BASE_URL}/widget.js" \n  data-key="${key}" \n  async\n></script>`;
  }, [widgetKey]);

  const iframeSnippet = useMemo(() => {
    const key = widgetKey ? widgetKey.public_key : "pk_live_your_widget_key";
    return `<iframe \n  src="${API_BASE_URL}/embed/${key}" \n  width="400" \n  height="640" \n  style="border:none; border-radius:16px; box-shadow:0 10px 25px rgba(0,0,0,0.15);" \n  allow="clipboard-write"\n></iframe>`;
  }, [widgetKey]);

  const copyScriptSnippet = () => {
    navigator.clipboard.writeText(scriptSnippet);
    setCopiedSnippet(true);
    toast.success("Script tag copied to clipboard!");
    setTimeout(() => setCopiedSnippet(false), 2000);
  };

  const copyIframeSnippet = () => {
    navigator.clipboard.writeText(iframeSnippet);
    setCopiedIframe(true);
    toast.success("Iframe snippet copied to clipboard!");
    setTimeout(() => setCopiedIframe(false), 2000);
  };

  const copyPublicKey = () => {
    if (!widgetKey) return;
    navigator.clipboard.writeText(widgetKey.public_key);
    setCopiedKey(true);
    toast.success("Public key copied!");
    setTimeout(() => setCopiedKey(false), 2000);
  };

  // Go-live status shown on the matching tab; every state comes from the loaded key, origins and documents.
  const setupSteps: { label: string; hint: string; tab: string; state: "done" | "warn" | "todo" }[] = [
    {
      label: "Publishable key",
      tab: "snippet",
      state: widgetKey ? (widgetKey.enabled ? "done" : "warn") : "todo",
      hint: widgetKey ? (widgetKey.enabled ? "Active and ready to embed" : "Disabled: re-enable to go live") : "Generate a key to start",
    },
    {
      label: "Allowed websites",
      tab: "origins",
      state: originsList.length > 0 ? "done" : "warn",
      hint: originsList.length > 0
        ? `${originsList.length} ${originsList.length === 1 ? "origin" : "origins"} allowlisted`
        : "Add the domains that may load the widget",
    },
    {
      label: "Published knowledge",
      tab: "knowledge",
      state: publishedDocIds.length > 0 ? "done" : "todo",
      hint: documents.length > 0
        ? `${publishedDocIds.length} of ${documents.length} documents public`
        : "Upload documents in Knowledge Base",
    },
  ];

  const tabStatus = (tab: string) => {
    // Until the key, origins and documents load, every step would read "not done", so show nothing.
    if (isLoading) return null;
    const step = setupSteps.find((s) => s.tab === tab);
    if (!step) return null;
    return (
      <>
        {step.state === "done" && (
          <span className="flex size-3.5 items-center justify-center rounded-full bg-success/15 text-success" aria-hidden="true">
            <Check className="size-2.5" strokeWidth={3.5} />
          </span>
        )}
        {step.state === "warn" && <span className="size-2 rounded-full bg-warning ring-2 ring-warning/20" aria-hidden="true" />}
        <span className="sr-only">({step.hint})</span>
      </>
    );
  };
  const tabHint = (tab: string) => (isLoading ? undefined : setupSteps.find((s) => s.tab === tab)?.hint);

  const previewAppearance = useMemo(() => normalizeAppearance(appearance), [appearance]);
  // Unsaved: the look, the title and greeting, history, or which look the widget uses.
  const lookDirty = lookSnapshot(lookScope, previewAppearance, widgetTitle, greetingMessage, maxHistory) !== savedLook;
  const widgetsOnOrgLook = widgetKeys.filter((k) => !k.uses_own_look).length;

  // Rotating, revoking or editing the selected key updates it in the widget list too.
  useEffect(() => {
    if (!widgetKey) return;
    setWidgetKeys((prev) => prev.map((k) => (k.id === widgetKey.id ? widgetKey : k)));
  }, [widgetKey]);

  // Sandbox HTML for the Real /widget.js Live Preview
  const sandboxSrcDoc = useMemo(() => {
    const pubKey = widgetKey ? widgetKey.public_key : "";
    const escapeAttr = (value: string) =>
      value.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    const widgetScript = previewSession
      ? `<script src="${API_BASE_URL}/widget.js" data-key="${escapeAttr(pubKey)}" data-api="${API_BASE_URL}" data-preview-session="${escapeAttr(previewSession)}" async></script>`
      : "";
    // Transparent host page: only the widget shows, floating over the dashboard.
    return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Widget Preview</title>
  <style>html, body { margin: 0; background: transparent; overflow: hidden; }</style>
</head>
<body>
  ${widgetScript}
  ${widgetScript ? `<script>${PREVIEW_BRIDGE_SCRIPT}</script>` : ""}
</body>
</html>`;
  }, [widgetKey, previewSession]);

  return (
    <PageShell className="premium-page premium-chatbot-page max-w-7xl pb-28">
      {/* Page Header */}
      <section data-tour-target="widget-header" className="ds-page-header widget-hero relative overflow-hidden rounded-2xl border border-border bg-card px-5 py-4 sm:px-6 sm:py-5">
        <div aria-hidden="true" className="widget-hero-glow" />
        <div className="relative flex flex-col xl:flex-row xl:items-center justify-between gap-5">
        <div className="min-w-0 max-w-2xl">
          <div className="mono flex items-center gap-2 text-xs uppercase tracking-[0.12em] text-primary">
            <MessageSquare className="w-3.5 h-3.5" strokeWidth={1.8} />
            Website chatbot
          </div>
          <div className="flex flex-wrap items-center gap-3 mt-2">
            <h1 className="text-2xl font-semibold tracking-tight text-foreground leading-tight">Standalone Chatbot Widget</h1>
            <Badge variant="outline" className="border-violet/30 text-violet bg-violet/10">
              Phase 2 Enterprise
            </Badge>
          </div>
          <p className="text-sm text-muted-foreground mt-2 leading-relaxed">
            Embed a lightweight (about 15 KB gzipped), non-invasive AI chatbot onto any website with strict origin allowlisting and multi-tenant security.
          </p>
          {userCanManageKeys && !isLoading && widgetKeys.length > 0 && (
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <Label htmlFor="widget-switcher" className="text-xs font-semibold text-muted-foreground">
                Widget
              </Label>
              <Select value={widgetKey ? String(widgetKey.id) : undefined} onValueChange={handleSwitchWidget}>
                <SelectTrigger id="widget-switcher" className="h-9 w-[min(100%,300px)] text-xs" aria-label="Choose the widget to manage">
                  <SelectValue placeholder="Choose a widget" />
                </SelectTrigger>
                <SelectContent>
                  {widgetKeys.map((k) => (
                    <SelectItem key={k.id} value={String(k.id)} className="text-xs">
                      <span className="flex min-w-0 items-center gap-2">
                        <span className="truncate font-medium">{k.name}</span>
                        <span className="truncate text-muted-foreground">
                          {(k.allowed_origins?.[0] || "no website yet").replace(/^https?:\/\//, "")}
                        </span>
                        {k.uses_own_look && (
                          <Badge variant="outline" className="border-violet/30 bg-violet/10 text-[9px] text-violet">
                            Own look
                          </Badge>
                        )}
                      </span>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button
                size="sm"
                variant="outline"
                className="h-9 gap-1.5 text-xs"
                onClick={() => setAddWidgetOpen(true)}
                disabled={isCreatingKey}
              >
                <Plus className="w-3.5 h-3.5" />
                Add widget
              </Button>
            </div>
          )}
        </div>

        {/* Public Key Display & Actions */}
        {!userCanManageKeys ? (
          <Badge variant="outline" className="text-xs bg-muted/60 text-muted-foreground border-border gap-1.5 py-1.5 px-3">
            <Lock className="w-3.5 h-3.5" />
            Read-Only View
          </Badge>
        ) : isLoading ? (
          // Placeholder in the key panel's shape while the key loads, so "Generate Publishable Key" never flashes.
          <div
            role="status"
            aria-label="Loading publishable key"
            className="flex items-center gap-2 bg-background/70 border border-border rounded-[14px] p-2.5 shrink-0"
          >
            <div className="h-6 w-16 rounded-full bg-muted animate-pulse" />
            <div className="flex flex-col items-end gap-1.5 mr-1">
              <div className="h-2.5 w-24 rounded bg-muted animate-pulse" />
              <div className="h-3 w-36 rounded bg-muted animate-pulse" />
            </div>
            <div className="h-8 w-8 rounded-md bg-muted animate-pulse" />
            <div className="h-8 w-20 rounded-md bg-muted animate-pulse" />
            <div className="hidden sm:block h-8 w-32 rounded-md bg-muted animate-pulse" />
            <div className="hidden sm:block h-8 w-20 rounded-md bg-muted animate-pulse" />
          </div>
        ) : widgetKey ? (
          <div className="flex flex-wrap items-center gap-2 bg-background/70 backdrop-blur border border-border rounded-[14px] p-2.5 shrink-0">
            <div className="flex items-center gap-2 mr-1">
              <Badge
                variant="outline"
                className={`gap-1.5 text-xs ${widgetKey.enabled
                  ? "bg-success/10 text-success border-success/30"
                  : "bg-destructive/10 text-destructive border-destructive/30"
                }`}
              >
                <span className={`size-1.5 rounded-full bg-current ${widgetKey.enabled ? "live-dot" : ""}`} aria-hidden="true" />
                {widgetKey.enabled ? "Active" : "Disabled"}
              </Badge>
              <div className="flex flex-col text-right">
                <span className="mono text-xs uppercase text-muted-foreground tracking-[0.12em]">Publishable Key</span>
                <span className="font-mono text-xs font-semibold text-foreground">
                  {widgetKey.public_key.substring(0, 14)}...{widgetKey.public_key.slice(-6)}
                </span>
              </div>
            </div>

            <Button size="sm" variant="ghost" className="h-8 px-2" onClick={copyPublicKey} title="Copy Key">
              {copiedKey ? <Check className="w-3.5 h-3.5 text-success" /> : <Copy className="w-3.5 h-3.5 text-muted-foreground" />}
            </Button>

            <Button
              size="sm"
              variant="outline"
              className="h-8 gap-1.5 text-xs font-medium text-warning border-warning/40 hover:bg-warning/10 hover:text-warning"
              onClick={handleRotateKey}
              disabled={isRotating || isRevoking || isDeleting}
              title="Rotate Key with 24h grace window"
            >
              <RefreshCw className={`w-3 h-3 ${isRotating ? "animate-spin" : ""}`} />
              Rotate
            </Button>

            <Button
              size="sm"
              variant="outline"
              className={`h-8 gap-1.5 text-xs font-medium ${
                widgetKey.enabled
                  ? "text-warning border-warning/40 hover:bg-warning/10 hover:text-warning"
                  : "text-success border-success/40 hover:bg-success/10 hover:text-success"
              }`}
              onClick={handleToggleKey}
              disabled={isRotating || isRevoking || isDeleting}
              title={widgetKey.enabled ? "Revoke & disable key" : "Re-enable key"}
            >
              <ShieldAlert className="w-3 h-3" />
              {widgetKey.enabled ? "Revoke / Disable" : "Re-enable"}
            </Button>

            <Button
              size="sm"
              variant="outline"
              className="h-8 gap-1.5 text-xs font-medium text-destructive border-destructive/40 hover:bg-destructive/10 hover:text-destructive"
              onClick={handleDeleteKey}
              disabled={isRotating || isRevoking || isDeleting}
              title="Delete key permanently"
            >
              <Trash2 className="w-3 h-3" />
              Delete
            </Button>
          </div>
        ) : (
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              className="h-10 gap-1.5 text-sm font-semibold px-4"
              onClick={() => handleCreateNewKey()}
              disabled={isCreatingKey}
            >
              <Plus className="w-3.5 h-3.5" />
              Generate Publishable Key
            </Button>
          </div>
        )}
        </div>

      </section>

      {!userCanManageKeys && (
        <div className="p-4 bg-muted/50 border border-border rounded-[14px] flex items-start gap-3 text-foreground">
          <Lock className="w-5 h-5 text-primary shrink-0 mt-0.5" />
          <div className="text-sm">
            <span className="font-semibold">Read-only view:</span> Tenant Admin or Developer privileges are required to modify widget keys and configuration.
          </div>
        </div>
      )}

      {/* Warning Banner: Allowlist is Empty */}
      {userCanManageKeys && !isLoading && originsList.length === 0 && (
        <div className="p-4 bg-warning/10 border border-warning/30 rounded-[14px] flex items-start gap-3 text-foreground animate-in fade-in">
          <AlertTriangle className="w-5 h-5 text-warning shrink-0 mt-0.5" />
          <div className="flex-1 text-sm">
            <span className="font-bold">Widget Allowlist is Empty! </span>
            Requests from all external websites will be blocked with HTTP 403. Add your production domain or click below to enable the widget.
            <div className="mt-2">
              <Button size="sm" variant="secondary" className="bg-card text-foreground border border-border hover:bg-muted text-xs h-7 gap-1" onClick={handleAddCurrentOrigin}>
                <Plus className="w-3 h-3" /> Add Current Origin ({window.location.origin})
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Grace Window Notice */}
      {widgetKey?.previous_key && (
        <div className="p-3 bg-primary/8 border border-primary/25 rounded-[14px] flex items-center justify-between text-xs text-foreground">
          <div className="flex items-center gap-2">
            <Shield className="w-4 h-4 text-primary shrink-0" />
            <span>
              <strong>Key Rotation Grace Window Active:</strong> Your previous key (<code>{widgetKey.previous_key.substring(0, 12)}...</code>) remains valid until{" "}
              {widgetKey.previous_key_expires_at ? new Date(widgetKey.previous_key_expires_at).toLocaleTimeString() : "24 hours"}.
            </span>
          </div>
        </div>
      )}

      {/* Main Grid: Settings & Live Preview */}
      <div>
        {/* Configuration Tabs */}
        <div className="space-y-6 min-w-0">
          <Tabs value={activeTab} onValueChange={setActiveTab} className="w-full">
            <TabsList className="flex flex-nowrap h-auto gap-0 w-full overflow-x-auto">
              <TabsTrigger value="snippet" className="text-xs gap-1.5 px-1.5 flex-auto" title={tabHint("snippet")}>
                <Code2 className="w-3.5 h-3.5" /> Embed Code {tabStatus("snippet")}
              </TabsTrigger>
              <TabsTrigger value="origins" className="text-xs gap-1.5 px-1.5 flex-auto" title={tabHint("origins")}>
                <Globe className="w-3.5 h-3.5" /> Allowed Origins {tabStatus("origins")}
              </TabsTrigger>
              <TabsTrigger value="security" className="text-xs gap-1.5 px-1.5 flex-auto">
                <Database className="w-3.5 h-3.5" /> Data & SQL
              </TabsTrigger>
              <TabsTrigger value="knowledge" className="text-xs gap-1.5 px-1.5 flex-auto" title={tabHint("knowledge")}>
                <FileText className="w-3.5 h-3.5" /> Knowledge {tabStatus("knowledge")}
              </TabsTrigger>
              <TabsTrigger value="appearance" className="text-xs gap-1.5 px-1.5 flex-auto">
                <Sliders className="w-3.5 h-3.5" /> Appearance
              </TabsTrigger>
              <TabsTrigger value="embed-bi" className="text-xs gap-1.5 px-1.5 flex-auto">
                <Code2 className="w-3.5 h-3.5" /> Embed BI SDK
              </TabsTrigger>
            </TabsList>

            {/* TAB 1: Embed Snippet */}
            <TabsContent value="snippet" className="space-y-4 mt-4">
              <Card>
                <CardHeader className="pb-3">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-base font-semibold">Production Embed Snippet</CardTitle>
                    <Badge variant="outline" className="bg-success/10 text-success border-success/30 text-xs">
                      Shadow DOM IIFE
                    </Badge>
                  </div>
                  <CardDescription className="text-xs">
                    Paste this snippet before the closing <code>&lt;/body&gt;</code> tag on your website. It loads asynchronously and is about 15 KB gzipped.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="relative group">
                    <pre className="code-surface p-4 pr-36 rounded-[12px] text-xs font-mono leading-relaxed whitespace-pre-wrap break-all">
                      <code>{scriptSnippet}</code>
                    </pre>
                    <Button
                      size="sm"
                      variant="secondary"
                      className="absolute top-3 right-3 gap-1.5 text-xs bg-white/10 hover:bg-white/20 text-white border border-white/15"
                      onClick={copyScriptSnippet}
                    >
                      {copiedSnippet ? <Check className="w-3.5 h-3.5 text-[#4BE3A0]" /> : <Copy className="w-3.5 h-3.5" />}
                      {copiedSnippet ? "Copied" : "Copy Snippet"}
                    </Button>
                  </div>

                  {/* Architecture & Security Guarantees */}
                  <div className="grid sm:grid-cols-2 gap-3 pt-2">
                    <div className="p-3.5 bg-muted/40 border border-border rounded-[12px] text-xs space-y-1">
                      <div className="font-semibold text-foreground flex items-center gap-1.5">
                        <Lock className="w-3.5 h-3.5 text-primary" /> Zero Secret Leakage
                      </div>
                      <p className="text-muted-foreground text-xs leading-relaxed">
                        Uses a publishable key (<code>pk_live_</code>). Your database credentials and tenant secret tokens are never exposed.
                      </p>
                    </div>
                    <div className="p-3.5 bg-muted/40 border border-border rounded-[12px] text-xs space-y-1">
                      <div className="font-semibold text-foreground flex items-center gap-1.5">
                        <Shield className="w-3.5 h-3.5 text-success" /> CSS Isolation
                      </div>
                      <p className="text-muted-foreground text-xs leading-relaxed">
                        Mounted inside an open Shadow DOM root with pixel-pinned sizing. Host styles cannot break the widget.
                      </p>
                    </div>
                  </div>

                  {/* Iframe Fallback Section */}
                  <div className="border-t border-border pt-4 space-y-2">
                    <div className="flex items-center justify-between">
                      <Label className="text-xs font-medium text-foreground">Optional Fallback: Full Iframe Embed</Label>
                      <Button size="sm" variant="ghost" className="h-8 text-xs text-primary px-2" onClick={copyIframeSnippet}>
                        {copiedIframe ? "Copied" : "Copy Iframe"}
                      </Button>
                    </div>
                    <pre className="code-surface p-3.5 rounded-[12px] text-xs font-mono leading-relaxed whitespace-pre-wrap break-all">
                      <code>{iframeSnippet}</code>
                    </pre>
                  </div>
                </CardContent>
              </Card>
            </TabsContent>

            {/* TAB 2: Allowed Origins */}
            <TabsContent value="origins" className="space-y-4 mt-4">
              <Card>
                <CardHeader className="pb-3">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-base font-semibold">Origin Allowlist</CardTitle>
                    <Badge variant="outline" className="text-xs">
                      {originsList.length} Allowed
                    </Badge>
                  </div>
                  <CardDescription className="text-xs">
                    Strict CORS & HMAC origin protection. The widget only opens and exchanges tokens for domains listed here.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  {/* Add Origin Input */}
                  {userCanManageKeys && (
                    <>
                      <div className="flex gap-2">
                        <Input
                          placeholder="https://example.com or http://localhost:3000"
                          value={newOriginInput}
                          onChange={(e) => setNewOriginInput(e.target.value)}
                          onKeyDown={(e) => e.key === "Enter" && handleAddOrigin()}
                          className="text-xs"
                        />
                        <Button size="sm" onClick={handleAddOrigin} className="gap-1 shrink-0">
                          <Plus className="w-3.5 h-3.5" /> Add
                        </Button>
                      </div>

                      <div className="flex items-center justify-between">
                        <Button
                          size="sm"
                          variant="secondary"
                          className="text-xs h-7 gap-1 bg-card text-foreground border border-border hover:bg-muted"
                          onClick={handleAddCurrentOrigin}
                        >
                          <Plus className="w-3 h-3" /> Quick Add Current Origin ({window.location.origin})
                        </Button>
                      </div>
                    </>
                  )}

                  {/* Current List */}
                  <div className="border border-border rounded-[12px] divide-y divide-border bg-muted/30 max-h-56 overflow-y-auto">
                    {originsList.length === 0 ? (
                      <div className="p-4 text-center text-xs text-muted-foreground">
                        No origins configured. Widget is currently blocked on all external domains.
                      </div>
                    ) : (
                      originsList.map((origin, idx) => (
                        <div key={idx} className="flex items-center justify-between p-3 text-xs">
                          <div className="flex items-center gap-2">
                            <Globe className="w-3.5 h-3.5 text-primary" />
                            <span className="font-mono font-medium text-foreground">{origin}</span>
                          </div>
                          {userCanManageKeys && (
                            <Button
                              size="sm"
                              variant="ghost"
                              className="h-7 w-7 p-0 text-muted-foreground hover:text-destructive"
                              onClick={() => handleRemoveOrigin(idx)}
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </Button>
                          )}
                        </div>
                      ))
                    )}
                  </div>

                  {userCanManageKeys && (
                    <Button className="w-full" onClick={handleSaveSecurity} disabled={isSavingSecurity}>
                      {isSavingSecurity ? "Saving Allowlist..." : "Save Origin Allowlist"}
                    </Button>
                  )}
                </CardContent>
              </Card>
            </TabsContent>

            {/* TAB 3: Data-Access & SQL Policy */}
            <TabsContent value="security" className="space-y-4 mt-4">
              <Card>
                <CardHeader className="pb-3">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-base font-semibold">Data-Access Security & SQL Policy</CardTitle>
                    <Badge variant={allowSql ? "destructive" : "secondary"} className="text-xs">
                      {allowSql ? "SQL Mode Enabled" : "RAG-Only Mode"}
                    </Badge>
                  </div>
                  <CardDescription className="text-xs">
                    Control whether anonymous visitors are permitted to query connected SQL databases or only uploaded documents.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-5">
                  {/* Allow SQL Switch */}
                  <div className="flex items-center justify-between p-4 bg-muted/40 border border-border rounded-[12px]">
                    <div className="space-y-0.5 pr-4">
                      <Label className="text-sm font-semibold text-foreground">Enable Natural Language SQL Mode</Label>
                      <p className="text-xs text-muted-foreground leading-relaxed">
                        When enabled, visitors can ask questions that trigger natural language queries against selected databases.
                      </p>
                    </div>
                    <Switch checked={allowSql} onCheckedChange={setAllowSql} disabled={!userCanManageKeys} />
                  </div>

                  {/* Allow Connector Support Tools Switch (FE-3) */}
                  <div className="flex items-center justify-between p-4 bg-muted/40 border border-border rounded-[12px]">
                    <div className="space-y-0.5 pr-4">
                      <Label className="text-sm font-semibold text-foreground">Enable Store Support Tools (Shopify)</Label>
                      <p className="text-xs text-muted-foreground leading-relaxed">
                        Allows visitors to check product stock and verify order status using their order number plus email or phone last-4 (3-strike lockout enforced).
                      </p>
                    </div>
                    <Switch checked={allowConnectorTools} onCheckedChange={setAllowConnectorTools} disabled={!userCanManageKeys} />
                  </div>

                  {/* Voice Support Configuration (FE-4) */}
                  <div className="p-4 bg-muted/40 border border-border rounded-[12px] space-y-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <Label className="text-sm font-semibold text-foreground">AI Voice Support (Web &amp; Twilio)</Label>
                        <p className="text-xs text-muted-foreground">
                          Enable the &ldquo;Call Support&rdquo; button in the widget and Twilio PSTN Media Streams.
                        </p>
                      </div>
                      <Switch checked={voiceEnabled} onCheckedChange={setVoiceEnabled} disabled={!userCanManageKeys} />
                    </div>
                    {voiceEnabled && (
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-border">
                        <div className="flex items-center justify-between">
                          <Label className="text-xs">Browser Web Voice</Label>
                          <Switch checked={webVoiceEnabled} onCheckedChange={setWebVoiceEnabled} disabled={!userCanManageKeys} />
                        </div>
                        <div className="flex items-center justify-between">
                          <Label className="text-xs">Twilio Phone Stream</Label>
                          <Switch checked={twilioVoiceEnabled} onCheckedChange={setTwilioVoiceEnabled} disabled={!userCanManageKeys} />
                        </div>
                        <div className="space-y-1">
                          <Label className="text-xs">Twilio Number</Label>
                          <Input
                            value={twilioPhone}
                            onChange={(e) => setTwilioPhone(e.target.value)}
                            placeholder="+15550001111"
                            disabled={!userCanManageKeys}
                          />
                        </div>
                        <div className="space-y-1">
                          <Label className="text-xs">Human Forwarding Number</Label>
                          <Input
                            value={forwardingPhone}
                            onChange={(e) => setForwardingPhone(e.target.value)}
                            placeholder="+15559998888"
                            disabled={!userCanManageKeys}
                          />
                        </div>
                        {twilioVoiceEnabled && (
                          <div className="space-y-1 md:col-span-2">
                            <Label htmlFor="voice-test-call-input" className="text-xs">Test call to your phone</Label>
                            <div className="flex flex-col sm:flex-row gap-2">
                              <Input
                                id="voice-test-call-input"
                                type="tel"
                                inputMode="tel"
                                autoComplete="tel"
                                value={testCallNumber}
                                onChange={(e) => setTestCallNumber(e.target.value)}
                                placeholder="+92 300 1234567"
                                disabled={!userCanManageKeys}
                              />
                              <Button
                                type="button"
                                variant="outline"
                                className="shrink-0"
                                disabled={!userCanManageKeys || isPlacingTestCall || !widgetKey || !testCallNumber.trim()}
                                onClick={async () => {
                                  if (!widgetKey) return;
                                  setIsPlacingTestCall(true);
                                  try {
                                    const call = await placeVoiceTestCall(widgetKey.id, testCallNumber);
                                    toast.success(`Calling ${call.to_masked}. Answer to talk to the AI agent.`);
                                  } catch (err) {
                                    toast.error(err instanceof Error ? err.message : "Could not place the test call");
                                  } finally {
                                    setIsPlacingTestCall(false);
                                  }
                                }}
                              >
                                <PhoneCall className="w-4 h-4 mr-1.5" />
                                {isPlacingTestCall ? "Calling..." : "Call my phone"}
                              </Button>
                            </div>
                            <p className="text-xs text-muted-foreground">
                              Twilio rings this number from your Twilio number and connects you to the AI agent. Save your voice settings first.
                            </p>
                          </div>
                        )}
                        <div className="space-y-1 md:col-span-2">
                          <Label htmlFor="voice-greeting-input" className="text-xs">Voice Greeting</Label>
                          <Input
                            id="voice-greeting-input"
                            value={voiceGreeting}
                            onChange={(e) => setVoiceGreeting(e.target.value)}
                            placeholder="Hello! Thanks for calling support."
                            maxLength={200}
                            disabled={!userCanManageKeys}
                          />
                        </div>
                        <div className="space-y-1 md:col-span-2">
                          <Label className="text-xs">Voice</Label>
                          <VoicePicker
                            value={voiceName || "en-US-AriaNeural"}
                            onChange={setVoiceName}
                            sampleText={voiceGreeting}
                            disabled={!userCanManageKeys}
                          />
                        </div>
                      </div>
                    )}
                    <div className="flex justify-end pt-1">
                      <Button
                        size="sm"
                        disabled={!userCanManageKeys || isSavingVoice || !widgetKey}
                        onClick={async () => {
                          if (!widgetKey) return;
                          setIsSavingVoice(true);
                          try {
                            await upsertVoiceConfig({
                              widget_key_id: widgetKey.id,
                              enabled: voiceEnabled,
                              web_voice_enabled: webVoiceEnabled,
                              twilio_enabled: twilioVoiceEnabled,
                              twilio_phone_number: twilioPhone.trim() || null,
                              forwarding_phone_number: forwardingPhone.trim() || null,
                              greeting_text: voiceGreeting.trim() || null,
                              voice_name: voiceName || "en-US-AriaNeural",
                            });
                            toast.success("Voice settings saved");
                          } catch (err) {
                            toast.error(err instanceof Error ? err.message : "Failed to save voice settings");
                          } finally {
                            setIsSavingVoice(false);
                          }
                        }}
                      >
                        {isSavingVoice ? "Saving..." : "Save Voice Settings"}
                      </Button>
                    </div>
                  </div>

                  {/* Warning / Guardrail Notice */}
                  {allowSql ? (
                    <div className="p-4 bg-warning/10 border border-warning/30 rounded-[12px] space-y-2 text-xs text-foreground">
                      <div className="flex items-center gap-2 font-bold text-warning">
                        <ShieldAlert className="w-4 h-4 text-warning shrink-0" />
                        SQL Security Guardrails Active
                      </div>
                      <p className="leading-relaxed">
                        DataSpeakAI deterministically validates all generated SQL:
                      </p>
                      <ul className="list-disc pl-5 space-y-1 text-muted-foreground text-xs">
                        <li>DDL/DML keywords (DROP, DELETE, UPDATE, INSERT, ALTER) are strictly rejected.</li>
                        <li>Multi-statement and stacked queries (semicolon tricks) are blocked.</li>
                        <li>Queries execute through read-only connections capped at 100 preview rows.</li>
                        <li>Sensitive PII columns (passwords, tokens, SSNs) are automatically masked.</li>
                        <li>Visitors receive synthesized natural language answers, never raw database credentials.</li>
                      </ul>
                    </div>
                  ) : (
                    <div className="p-4 bg-success/10 border border-success/30 rounded-[12px] flex items-center gap-3 text-xs text-foreground">
                      <CheckCircle2 className="w-5 h-5 text-success shrink-0" />
                      <div>
                        <strong>Safe RAG-Only Mode:</strong> Visitors are restricted strictly to indexing and querying your uploaded document knowledge base. Connected databases are completely inaccessible.
                      </div>
                    </div>
                  )}

                  {/* Database Checkboxes (Shown if SQL allowed) */}
                  {allowSql && (
                    <div className="space-y-3 pt-1">
                      <Label className="text-xs font-semibold text-foreground">Permitted Database Connections</Label>
                      {connectedDatabases.length === 0 ? (
                        <p className="text-xs text-muted-foreground italic">
                          No connected databases found. Connect databases in the Databases tab first.
                        </p>
                      ) : (
                        <div className="space-y-2 border border-border rounded-[12px] p-3 bg-muted/30 max-h-48 overflow-y-auto">
                          {connectedDatabases.map((db) => (
                            <div key={db.id} className="flex items-center space-x-2 text-xs">
                              <Checkbox
                                id={`db-${db.id}`}
                                checked={allowedDbIds.includes(db.id)}
                                onCheckedChange={() => handleToggleDb(db.id)}
                              />
                              <Label htmlFor={`db-${db.id}`} className="font-normal cursor-pointer flex items-center gap-2">
                                <span className="font-medium text-foreground">{db.name}</span>
                                <Badge variant="outline" className="text-xs py-0 px-1.5 uppercase font-mono">
                                  {db.db_type}
                                </Badge>
                              </Label>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {userCanManageKeys && (
                    <Button className="w-full" onClick={handleSaveSecurity} disabled={isSavingSecurity}>
                      {isSavingSecurity ? "Saving Security..." : "Save Data-Access Policy"}
                    </Button>
                  )}
                </CardContent>
              </Card>
            </TabsContent>

            {/* TAB 4: Published Knowledge & Document Isolation */}
            <TabsContent value="knowledge" className="space-y-4 mt-4">
              <Card>
                <CardHeader className="pb-3">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-base font-semibold">Published Knowledge Base</CardTitle>
                    <Badge variant="outline" className="text-xs">
                      {publishedDocIds.length} / {documents.length} Published
                    </Badge>
                  </div>
                  <CardDescription className="text-xs">
                    Granular document publication controls. Anonymous visitors can only query documents explicitly enabled here. Private internal documents remain strictly isolated.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  {/* Bulk Action Controls */}
                  {userCanManageKeys && (
                    <div className="flex items-center justify-between gap-2 border-b border-border pb-3">
                      <div className="text-xs text-muted-foreground">
                        Toggle individual documents or bulk publish to this widget key.
                      </div>
                      <div className="flex items-center gap-2">
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 text-xs"
                          onClick={handlePublishAll}
                          disabled={isLoadingDocs || documents.length === 0}
                        >
                          Publish All
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 text-xs text-destructive hover:text-destructive hover:bg-destructive/10"
                          onClick={handleUnpublishAll}
                          disabled={isLoadingDocs || publishedDocIds.length === 0}
                        >
                          Unpublish All
                        </Button>
                      </div>
                    </div>
                  )}

                  {/* Documents List */}
                  {isLoadingDocs ? (
                    <div className="p-8 text-center text-xs text-muted-foreground">
                      Loading documents...
                    </div>
                  ) : documents.length === 0 ? (
                    <div className="p-8 text-center text-xs text-muted-foreground">
                      No documents found in knowledge base. Upload documents in Knowledge Base first.
                    </div>
                  ) : (
                    <div className="border border-border rounded-[12px] divide-y divide-border bg-muted/30 max-h-72 overflow-y-auto">
                      {documents.map((doc) => {
                        const isPublished = publishedDocIds.includes(doc.id);
                        const isReady = doc.status === "Completed";
                        return (
                          <div key={doc.id} className="flex items-center justify-between p-3 text-xs">
                            <div className="flex items-center gap-3 min-w-0 pr-2">
                              <FileText className={`w-4 h-4 shrink-0 ${isPublished ? "text-primary" : "text-muted-foreground"}`} />
                              <div className="min-w-0">
                                <div className="font-medium text-foreground truncate" title={doc.name}>
                                  {doc.name}
                                </div>
                                <div className="flex items-center gap-2 text-xs tabular-nums text-muted-foreground mt-0.5">
                                  <span>{(doc.size / 1024).toFixed(1)} KB</span>
                                  <span>•</span>
                                  <span>{doc.embeddings_count || 0} chunks</span>
                                  <span>•</span>
                                  <Badge
                                    variant="outline"
                                    className={`text-xs py-0 px-1.5 ${
                                      isReady ? "text-success bg-success/10 border-success/30" : "text-warning bg-warning/10 border-warning/30"
                                    }`}
                                  >
                                    {doc.status}
                                  </Badge>
                                </div>
                              </div>
                            </div>

                            <div className="flex items-center gap-3 shrink-0">
                              <Badge
                                variant="outline"
                                className={`text-xs ${
                                  isPublished
                                    ? "bg-primary/10 text-primary border-primary/30"
                                    : "bg-muted text-muted-foreground border-border"
                                }`}
                              >
                                {isPublished ? "Published" : "Private"}
                              </Badge>
                              <Switch
                                checked={isPublished}
                                disabled={!userCanManageKeys || !isReady || togglingDocId === doc.id}
                                onCheckedChange={() => handleToggleDocument(doc.id)}
                              />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}

                  <div className="p-3 bg-primary/8 border border-primary/20 rounded-[12px] text-xs text-foreground flex items-start gap-2">
                    <Shield className="w-3.5 h-3.5 text-primary shrink-0 mt-0.5" />
                    <span>
                      <strong>Strict Knowledge Isolation:</strong> Documents marked as <em>Private</em> will be filtered out before context reaches the LLM. Visitors cannot access internal memos, proprietary files, or unpublished documents.
                    </span>
                  </div>
                </CardContent>
              </Card>
            </TabsContent>

            {/* TAB 5: Appearance & Behavior */}
            <TabsContent value="appearance" className="mt-4">
              {widgetKey && userCanManageKeys && (
                <div
                  className="mb-3 flex flex-col gap-3 rounded-[14px] border border-border bg-card px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
                  role="radiogroup"
                  aria-label={`Which look "${widgetKey.name}" uses`}
                >
                  <div className="min-w-0 text-xs text-muted-foreground">
                    <span className="font-semibold text-foreground">{widgetKey.name}</span> uses{" "}
                    {lookScope === "own"
                      ? "its own look. Changes to the organization look don't reach it."
                      : `the organization look. Editing it changes ${widgetsOnOrgLook} ${widgetsOnOrgLook === 1 ? "widget" : "widgets"}.`}
                  </div>
                  <div className="inline-flex shrink-0 rounded-[10px] border border-border bg-muted/40 p-0.5">
                    {([
                      ["org", "Organization look", chooseOrgLook],
                      ["own", "Its own look", chooseOwnLook],
                    ] as const).map(([value, label, onPick]) => (
                      <button
                        key={value}
                        type="button"
                        role="radio"
                        aria-checked={lookScope === value}
                        onClick={onPick}
                        disabled={isSavingConfig || isSwitchingLook}
                        className={`rounded-[8px] px-3 py-1.5 text-xs font-medium transition-colors ${
                          lookScope === value ? "bg-card text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>
              )}
              <div className="mb-4 flex flex-col gap-3 rounded-[14px] border border-border bg-card px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <p className="flex items-center gap-2 text-sm font-semibold text-foreground">
                    {lookScope === "own" && widgetKey ? `Look for "${widgetKey.name}"` : "Organization look"}
                    {lookDirty && (
                      <Badge variant="outline" className="border-warning/40 bg-warning/10 text-xs text-warning">
                        Unsaved changes
                      </Badge>
                    )}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    Changes show in the floating preview right away. Visitors see them after you save.
                  </p>
                </div>
                {userCanManageKeys && (
                  <div className="flex shrink-0 gap-2">
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={!lookDirty || isSavingConfig}
                      onClick={handleDiscardLook}
                    >
                      Discard
                    </Button>
                    <Button size="sm" onClick={handleSaveLook} disabled={isSavingConfig || (lookScope === "own" && !widgetKey)}>
                      {isSavingConfig ? "Saving…" : lookScope === "own" ? "Save this widget's look" : "Save appearance"}
                    </Button>
                  </div>
                )}
              </div>
              <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
              <AppearanceEditor
                appearance={appearance}
                onChange={setAppearance}
                disabled={!userCanManageKeys}
                canRemoveBranding={canRemoveBranding}
                origins={widgetKey?.allowed_origins ?? []}
                onPreviewTeaser={() => setTeaserPreviewNonce((n) => n + 1)}
              />
              <Card className="h-fit">
                <CardHeader className="pb-3">
                  <CardTitle className="text-base font-semibold">Text</CardTitle>
                  <CardDescription className="text-xs">
                    {lookScope === "own"
                      ? "This widget's header title and greeting."
                      : "The header title and greeting. Proactive greeting, sound and page rules are under Behavior."}
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  {/* Widget Title */}
                  <div className="space-y-2">
                    <Label htmlFor="title" className="text-xs font-semibold">
                      Widget Header Title
                    </Label>
                    <Input
                      id="title"
                      value={widgetTitle}
                      onChange={(e) => setWidgetTitle(e.target.value)}
                      maxLength={80}
                      disabled={!userCanManageKeys}
                      placeholder="AI Data Assistant"
                      className="text-xs"
                    />
                  </div>

                  {/* Greeting Message */}
                  <div className="space-y-2">
                    <Label htmlFor="greeting" className="text-xs font-semibold">
                      Greeting Message
                    </Label>
                    <Textarea
                      id="greeting"
                      value={greetingMessage}
                      onChange={(e) => setGreetingMessage(e.target.value)}
                      maxLength={500}
                      disabled={!userCanManageKeys}
                      rows={3}
                      className="text-xs"
                    />
                  </div>

                  {/* Conversation memory is organization-wide, so it is edited with the organization look. */}
                  {lookScope === "org" && (
                    <div className="space-y-1.5 pt-1">
                      <Label htmlFor="history" className="text-xs font-semibold">
                        Max History Messages
                      </Label>
                      <Input
                        id="history"
                        type="number"
                        min="2"
                        max="50"
                        value={maxHistory}
                        onChange={(e) => setMaxHistory(Math.min(50, Math.max(2, Number(e.target.value) || 2)))}
                        disabled={!userCanManageKeys}
                        className="text-xs"
                      />
                    </div>
                  )}

                  {userCanManageKeys && (
                    <Button className="w-full mt-2" onClick={handleSaveLook} disabled={isSavingConfig}>
                      {isSavingConfig ? "Saving…" : lookScope === "own" ? "Save this widget's look" : "Save appearance"}
                    </Button>
                  )}
                </CardContent>
              </Card>
              </div>
            </TabsContent>

            {/* TAB 6: Embed BI SDK (SI-6.1-A) */}
            <TabsContent value="embed-bi" className="space-y-4 mt-4">
              <EmbedAnalyticsPanel databases={connectedDatabases.map((d) => ({ id: d.id, name: d.name }))} />
            </TabsContent>
          </Tabs>
        </div>

      </div>

      <ActionPoliciesPanel />

      {/* Real Standalone /widget.js Live Preview, floating in the page corner */}
      <FloatingWidgetPreview
        srcDoc={sandboxSrcDoc}
        reloadKey={previewReloadKey}
        error={previewError}
        enabled={Boolean(previewSession)}
        appearance={previewAppearance}
        widgetTitle={widgetTitle}
        greetingMessage={greetingMessage}
        teaserPreviewNonce={teaserPreviewNonce}
      />

      <Dialog open={addWidgetOpen} onOpenChange={(open) => !isCreatingKey && setAddWidgetOpen(open)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Add a widget</DialogTitle>
            <DialogDescription>
              Each widget has its own publishable key, allowed websites and documents. It starts with the organization look; you can give it its own look under Appearance.
            </DialogDescription>
          </DialogHeader>
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              handleAddWidget();
            }}
          >
            <div className="space-y-1.5">
              <Label htmlFor="new-widget-name" className="text-xs font-semibold">Name</Label>
              <Input
                id="new-widget-name"
                value={newWidgetName}
                onChange={(e) => setNewWidgetName(e.target.value)}
                placeholder="Second brand shop"
                maxLength={100}
                className="text-sm"
                autoFocus
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="new-widget-origin" className="text-xs font-semibold">First allowed website</Label>
              <Input
                id="new-widget-origin"
                value={newWidgetOrigin}
                onChange={(e) => setNewWidgetOrigin(e.target.value)}
                placeholder="https://shop.example.com"
                className="font-mono text-sm"
              />
              <p className="text-xs text-muted-foreground">The site's origin only: scheme and host, no path. You can add more later.</p>
            </div>
            <DialogFooter>
              <Button type="button" variant="ghost" onClick={() => setAddWidgetOpen(false)} disabled={isCreatingKey}>
                Cancel
              </Button>
              <Button type="submit" disabled={isCreatingKey}>
                {isCreatingKey ? "Creating…" : "Create widget"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <ConfirmActionDialog
        open={confirmUseOrgLook}
        onOpenChange={(open) => !open && setConfirmUseOrgLook(false)}
        title={`Switch "${widgetKey?.name ?? "this widget"}" back to the organization look?`}
        description="Its own look, title and greeting are deleted, and its website shows the organization look right away. This cannot be undone."
        confirmLabel="Use organization look"
        onConfirm={executeUseOrgLook}
        loading={isSwitchingLook}
        variant="destructive"
      />

      <ConfirmActionDialog
        open={Boolean(confirmKeyAction)}
        onOpenChange={(open) => !open && setConfirmKeyAction(null)}
        title={
          confirmKeyAction === "rotate"
            ? "Rotate publishable widget key?"
            : confirmKeyAction === "toggle"
            ? widgetKey?.enabled
              ? "Revoke and disable this widget key?"
              : "Re-enable this widget key?"
            : "Permanently delete this widget key?"
        }
        description={
          confirmKeyAction === "rotate"
            ? "A new public key will be generated immediately. Your previous key stays valid for a 24-hour grace window while you update host websites."
            : confirmKeyAction === "toggle"
            ? widgetKey?.enabled
              ? "All websites using this key will immediately receive HTTP 403 until re-enabled."
              : "Websites embedding this key will be allowed to initiate widget sessions again."
            : "This cannot be undone. All websites embedding this key will immediately stop functioning."
        }
        confirmLabel={
          confirmKeyAction === "rotate"
            ? "Rotate Key"
            : confirmKeyAction === "toggle"
            ? widgetKey?.enabled
              ? "Revoke Key"
              : "Re-enable Key"
            : "Delete Key"
        }
        variant={confirmKeyAction === "toggle" && !widgetKey?.enabled ? "default" : "destructive"}
        loading={isRotating || isRevoking || isDeleting}
        onConfirm={() => {
          if (confirmKeyAction === "rotate") return executeRotateKey();
          if (confirmKeyAction === "toggle") return executeToggleKey();
          return executeDeleteKey();
        }}
      />
    </PageShell>
  );
}
