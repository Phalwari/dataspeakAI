import { useState, useEffect, useMemo, useRef } from "react";
import { useOutletContext } from "react-router";
import type { DashboardOutletContext } from "../../components/DashboardLayout";
import { API_BASE_URL } from "../../config/api";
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
  FileText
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
import { toast } from "sonner";
import { ConfirmActionDialog } from "../../components/ConfirmActionDialog";
import { canManageKeys, getStoredUser } from "../../utils/permissions";
import { fetchVoiceConfigs, upsertVoiceConfig } from "./voiceSupport";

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
  // Widget Appearance & Behavior Config
  const [themeColor, setThemeColor] = useState("#3b82f6");
  const [greetingMessage, setGreetingMessage] = useState(
    "Hi! I'm your AI assistant. Ask me anything about your data."
  );
  const [position, setPosition] = useState<"bottom-right" | "bottom-left">("bottom-right");
  const [welcomeDelay, setWelcomeDelay] = useState(3);
  const [maxHistory, setMaxHistory] = useState(10);
  const [widgetTitle, setWidgetTitle] = useState("AI Assistant");
  const [soundEnabled, setSoundEnabled] = useState(true);

  // Widget Publishable Key & Security
  const [widgetKey, setWidgetKey] = useState<WidgetKeyData | null>(null);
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

  const previewIframeRef = useRef<HTMLIFrameElement>(null);
  // Short-lived session minted by the dashboard for the sandboxed preview (M9). The preview
  // frame has no allow-same-origin, so it cannot use the public origin-checked handshake.
  const [previewSession, setPreviewSession] = useState<string | null>(null);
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
        setPreviewSession(
          JSON.stringify({
            session_token: data.session_token,
            expires_in: data.expires_in,
            tenant_id: data.tenant_id,
            conversation_id: data.conversation_id,
          })
        );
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
      // 1. Fetch Chatbot Config
      const configRes = await fetch(`${API_BASE_URL}/api/chatbot-config`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      if (configRes.ok) {
        const cfg = await configRes.json();
        setThemeColor(cfg.theme_color || "#3b82f6");
        setGreetingMessage(cfg.greeting_message || "Hi! I'm your AI assistant. Ask me anything about your data.");
        setPosition((cfg.position as any) || "bottom-right");
        setWelcomeDelay(cfg.welcome_delay ?? 3);
        setMaxHistory(cfg.max_history ?? 10);
        setWidgetTitle(cfg.widget_title || "AI Assistant");
        setSoundEnabled(cfg.sound_enabled ?? true);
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
          const activeKey = keys[0];
          setWidgetKey(activeKey);
          setOriginsList(activeKey.allowed_origins || []);
          setAllowSql(activeKey.allow_sql || false);
          setAllowConnectorTools(Boolean(activeKey.allow_connector_tools));
          setAllowedDbIds(activeKey.allowed_database_ids || []);
          await loadDocuments(activeKey.id, token);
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
            setWidgetKey(createdKey);
            setOriginsList(createdKey.allowed_origins || []);
            setAllowSql(createdKey.allow_sql || false);
            setAllowedDbIds(createdKey.allowed_database_ids || []);
            await loadDocuments(createdKey.id, token);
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

  // Save Appearance & Behavior
  const handleSaveConfig = async () => {
    setIsSavingConfig(true);
    const token = localStorage.getItem("token");
    if (!token) return;

    try {
      const res = await fetch(`${API_BASE_URL}/api/chatbot-config`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({
          theme_color: themeColor,
          greeting_message: greetingMessage,
          position,
          welcome_delay: welcomeDelay,
          max_history: maxHistory,
          widget_title: widgetTitle,
          sound_enabled: soundEnabled
        })
      });

      if (!res.ok) throw new Error("Failed to save appearance");

      toast.success("Widget configuration updated!");
      // Reload preview to show new config
      setPreviewReloadKey((k) => k + 1);
    } catch (err) {
      console.error("Save config error:", err);
      toast.error("Failed to save widget configuration");
    } finally {
      setIsSavingConfig(false);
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

      setWidgetKey(null);
      setOriginsList([]);
      setAllowSql(false);
      setAllowedDbIds([]);
      setConfirmKeyAction(null);
      setPublishedDocIds([]);
      toast.success("Widget key deleted successfully.");
      setPreviewReloadKey((k) => k + 1);
    } catch (err: any) {
      console.error("Key deletion error:", err);
      toast.error(err.message || "Failed to delete key");
    } finally {
      setIsDeleting(false);
    }
  };

  // Create New Key
  const handleCreateNewKey = async () => {
    setIsCreatingKey(true);
    const token = localStorage.getItem("token");
    if (!token) return;

    try {
      const currentOrigin = window.location.origin;
      const res = await fetch(`${API_BASE_URL}/api/keys/widget`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`
        },
        body: JSON.stringify({
          name: "Website Widget",
          allowed_origins: [currentOrigin],
          monthly_message_cap: 2500,
          allow_sql: false,
          allowed_database_ids: []
        })
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => ({}));
        throw new Error(errorData.detail || "Failed to create new widget key");
      }

      const createdKey = await res.json();
      setWidgetKey(createdKey);
      setOriginsList(createdKey.allowed_origins || []);
      setAllowSql(createdKey.allow_sql || false);
      setAllowedDbIds(createdKey.allowed_database_ids || []);
      await loadDocuments(createdKey.id, token);
      toast.success("New publishable widget key generated!");
      setPreviewReloadKey((k) => k + 1);
    } catch (err: any) {
      console.error("Key create error:", err);
      toast.error(err.message || "Failed to create widget key");
    } finally {
      setIsCreatingKey(false);
    }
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

  // Sandbox HTML for the Real /widget.js Live Preview
  const sandboxSrcDoc = useMemo(() => {
    const pubKey = widgetKey ? widgetKey.public_key : "";
    const escapeAttr = (value: string) =>
      value.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    const widgetScript = previewSession
      ? `<script src="${API_BASE_URL}/widget.js" data-key="${escapeAttr(pubKey)}" data-api="${API_BASE_URL}" data-preview-session="${escapeAttr(previewSession)}" async></script>`
      : "";
    return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Host Website Preview</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 24px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      background: linear-gradient(135deg, #f8fafc 0%, #edf2f7 100%);
      color: #334155;
      min-height: 100vh;
      overflow-x: hidden;
    }
    .preview-card {
      background: #ffffff;
      border: 1px solid #e2e8f0;
      border-radius: 12px;
      padding: 24px;
      box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05);
      max-width: 420px;
    }
    .tag {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      padding: 4px 10px;
      border-radius: 9999px;
      background: #e0f2fe;
      color: #0369a1;
      margin-bottom: 14px;
    }
    h2 {
      margin: 0 0 10px 0;
      font-size: 18px;
      font-weight: 700;
      color: #0f172a;
    }
    p {
      margin: 0 0 18px 0;
      font-size: 13px;
      line-height: 1.6;
      color: #64748b;
    }
    .bar {
      height: 8px;
      border-radius: 4px;
      background: #f1f5f9;
      margin-bottom: 8px;
    }
  </style>
</head>
<body>
  <div class="preview-card">
    <div class="tag">● Simulated Host Website</div>
    <h2>Customer Portal Preview</h2>
    <p>This frame simulates your live website. The button in the corner is rendered directly by the standalone <code>widget.js</code> bundle inside an open Shadow DOM root.</p>
    <div class="bar" style="width: 90%;"></div>
    <div class="bar" style="width: 75%;"></div>
    <div class="bar" style="width: 50%;"></div>
  </div>

  <!-- Real Standalone Chatbot Script -->
  ${widgetScript}
</body>
</html>`;
  }, [widgetKey, previewSession]);

  return (
    <div className="premium-page premium-chatbot-page space-y-6 max-w-7xl mx-auto pb-12">
      {/* Page Header */}
      <div className="premium-page-header flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-border pb-5">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-foreground">Standalone Chatbot Widget</h1>
            <Badge variant="outline" className="border-primary/30 text-primary bg-primary/10">
              Phase 2 Enterprise
            </Badge>
          </div>
          <p className="text-sm text-muted-foreground mt-1">
            Embed a lightweight (about 15 KB gzipped), non-invasive AI chatbot onto any website with strict origin allowlisting and multi-tenant security.
          </p>
        </div>

        {/* Public Key Display & Actions */}
        {!userCanManageKeys ? (
          <Badge variant="outline" className="text-xs bg-muted/60 text-muted-foreground border-border gap-1.5 py-1.5 px-3">
            <Lock className="w-3.5 h-3.5" />
            Read-Only View
          </Badge>
        ) : widgetKey ? (
          <div className="flex flex-wrap items-center gap-2 bg-muted/50 border border-border rounded-xl p-2.5 shadow-sm">
            <div className="flex items-center gap-2 mr-1">
              <Badge
                variant="outline"
                className={widgetKey.enabled
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200 text-[10px]"
                  : "bg-rose-50 text-rose-700 border-rose-200 text-[10px]"
                }
              >
                {widgetKey.enabled ? "Active" : "Disabled"}
              </Badge>
              <div className="flex flex-col text-right">
                <span className="text-[10px] uppercase font-bold text-muted-foreground tracking-wider">Publishable Key</span>
                <span className="font-mono text-xs font-semibold text-foreground">
                  {widgetKey.public_key.substring(0, 14)}...{widgetKey.public_key.slice(-6)}
                </span>
              </div>
            </div>

            <Button size="sm" variant="ghost" className="h-8 px-2" onClick={copyPublicKey} title="Copy Key">
              {copiedKey ? <Check className="w-3.5 h-3.5 text-green-600" /> : <Copy className="w-3.5 h-3.5 text-muted-foreground" />}
            </Button>

            <Button
              size="sm"
              variant="outline"
              className="h-8 gap-1.5 text-xs font-medium text-amber-700 border-amber-300 hover:bg-amber-50"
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
                  ? "text-orange-700 border-orange-300 hover:bg-orange-50"
                  : "text-emerald-700 border-emerald-300 hover:bg-emerald-50"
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
              className="h-8 gap-1.5 text-xs font-medium text-rose-700 border-rose-300 hover:bg-rose-50"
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
              className="h-9 gap-1.5 text-xs font-medium bg-blue-600 hover:bg-blue-700 text-white shadow-sm"
              onClick={handleCreateNewKey}
              disabled={isCreatingKey}
            >
              <Plus className="w-3.5 h-3.5" />
              Generate Publishable Key
            </Button>
          </div>
        )}
      </div>

      {!userCanManageKeys && (
        <div className="p-4 bg-muted/50 border border-border rounded-xl flex items-start gap-3 text-foreground">
          <Lock className="w-5 h-5 text-primary shrink-0 mt-0.5" />
          <div className="text-sm">
            <span className="font-semibold">Read-only view:</span> Tenant Admin or Developer privileges are required to modify widget keys and configuration.
          </div>
        </div>
      )}

      {/* Warning Banner: Allowlist is Empty */}
      {userCanManageKeys && originsList.length === 0 && (
        <div className="p-4 bg-amber-500/10 border border-amber-500/30 rounded-xl flex items-start gap-3 text-foreground animate-in fade-in">
          <AlertTriangle className="w-5 h-5 text-amber-500 shrink-0 mt-0.5" />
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
        <div className="p-3 bg-blue-50 border border-blue-200 rounded-xl flex items-center justify-between text-xs text-blue-900">
          <div className="flex items-center gap-2">
            <Shield className="w-4 h-4 text-blue-600 shrink-0" />
            <span>
              <strong>Key Rotation Grace Window Active:</strong> Your previous key (<code>{widgetKey.previous_key.substring(0, 12)}...</code>) remains valid until{" "}
              {widgetKey.previous_key_expires_at ? new Date(widgetKey.previous_key_expires_at).toLocaleTimeString() : "24 hours"}.
            </span>
          </div>
        </div>
      )}

      {/* Main Grid: Settings & Live Preview */}
      <div className="grid lg:grid-cols-12 gap-8 items-start">
        {/* Left Side: Configuration Tabs (7 cols) */}
        <div className="lg:col-span-7 space-y-6">
          <Tabs defaultValue="snippet" className="w-full">
            <TabsList className="flex flex-wrap h-auto gap-1 sm:grid sm:grid-cols-5 w-full">
              <TabsTrigger value="snippet" className="text-xs gap-1.5">
                <Code2 className="w-3.5 h-3.5" /> Embed Code
              </TabsTrigger>
              <TabsTrigger value="origins" className="text-xs gap-1.5">
                <Globe className="w-3.5 h-3.5" /> Allowed Origins
              </TabsTrigger>
              <TabsTrigger value="security" className="text-xs gap-1.5">
                <Database className="w-3.5 h-3.5" /> Data & SQL
              </TabsTrigger>
              <TabsTrigger value="knowledge" className="text-xs gap-1.5">
                <FileText className="w-3.5 h-3.5" /> Knowledge
              </TabsTrigger>
              <TabsTrigger value="appearance" className="text-xs gap-1.5">
                <Sliders className="w-3.5 h-3.5" /> Appearance
              </TabsTrigger>
            </TabsList>

            {/* TAB 1: Embed Snippet */}
            <TabsContent value="snippet" className="space-y-4 mt-4">
              <Card>
                <CardHeader className="pb-3">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-base font-semibold">Production Embed Snippet</CardTitle>
                    <Badge variant="outline" className="bg-emerald-50 text-emerald-700 border-emerald-200 text-[10px]">
                      Shadow DOM IIFE
                    </Badge>
                  </div>
                  <CardDescription className="text-xs">
                    Paste this snippet before the closing <code>&lt;/body&gt;</code> tag on your website. It loads asynchronously and is about 15 KB gzipped.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="relative group">
                    <pre className="bg-slate-950 text-slate-100 p-4 rounded-xl text-xs font-mono overflow-x-auto border border-slate-800 shadow-inner">
                      <code>{scriptSnippet}</code>
                    </pre>
                    <Button
                      size="sm"
                      variant="secondary"
                      className="absolute top-3 right-3 gap-1.5 text-xs bg-white/10 hover:bg-white/20 text-white border border-white/10"
                      onClick={copyScriptSnippet}
                    >
                      {copiedSnippet ? <Check className="w-3.5 h-3.5 text-green-400" /> : <Copy className="w-3.5 h-3.5" />}
                      {copiedSnippet ? "Copied" : "Copy Snippet"}
                    </Button>
                  </div>

                  {/* Architecture & Security Guarantees */}
                  <div className="grid grid-cols-2 gap-3 pt-2">
                    <div className="p-3 bg-muted/40 border border-border rounded-lg text-xs space-y-1">
                      <div className="font-semibold text-foreground flex items-center gap-1.5">
                        <Lock className="w-3.5 h-3.5 text-blue-500" /> Zero Secret Leakage
                      </div>
                      <p className="text-muted-foreground text-[11px] leading-relaxed">
                        Uses a publishable key (<code>pk_live_</code>). Your database credentials and tenant secret tokens are never exposed.
                      </p>
                    </div>
                    <div className="p-3 bg-muted/40 border border-border rounded-lg text-xs space-y-1">
                      <div className="font-semibold text-foreground flex items-center gap-1.5">
                        <Shield className="w-3.5 h-3.5 text-emerald-500" /> CSS Isolation
                      </div>
                      <p className="text-muted-foreground text-[11px] leading-relaxed">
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
                    <pre className="bg-slate-900 text-slate-200 p-3 rounded-lg text-[11px] font-mono overflow-x-auto border border-slate-800">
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
                  <div className="border border-border rounded-xl divide-y divide-border bg-muted/30 max-h-56 overflow-y-auto">
                    {originsList.length === 0 ? (
                      <div className="p-4 text-center text-xs text-muted-foreground">
                        No origins configured. Widget is currently blocked on all external domains.
                      </div>
                    ) : (
                      originsList.map((origin, idx) => (
                        <div key={idx} className="flex items-center justify-between p-3 text-xs">
                          <div className="flex items-center gap-2">
                            <Globe className="w-3.5 h-3.5 text-blue-500" />
                            <span className="font-mono font-medium text-foreground">{origin}</span>
                          </div>
                          {userCanManageKeys && (
                            <Button
                              size="sm"
                              variant="ghost"
                              className="h-7 w-7 p-0 text-muted-foreground hover:text-red-600"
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
                  <div className="flex items-center justify-between p-4 bg-muted/40 border border-border rounded-xl">
                    <div className="space-y-0.5 pr-4">
                      <Label className="text-sm font-semibold text-foreground">Enable Natural Language SQL Mode</Label>
                      <p className="text-xs text-muted-foreground leading-relaxed">
                        When enabled, visitors can ask questions that trigger natural language queries against selected databases.
                      </p>
                    </div>
                    <Switch checked={allowSql} onCheckedChange={setAllowSql} disabled={!userCanManageKeys} />
                  </div>

                  {/* Allow Connector Support Tools Switch (FE-3) */}
                  <div className="flex items-center justify-between p-4 bg-muted/40 border border-border rounded-xl">
                    <div className="space-y-0.5 pr-4">
                      <Label className="text-sm font-semibold text-foreground">Enable Store Support Tools (Shopify)</Label>
                      <p className="text-xs text-muted-foreground leading-relaxed">
                        Allows visitors to check product stock and verify order status using their order number plus email or phone last-4 (3-strike lockout enforced).
                      </p>
                    </div>
                    <Switch checked={allowConnectorTools} onCheckedChange={setAllowConnectorTools} disabled={!userCanManageKeys} />
                  </div>

                  {/* Voice Support Configuration (FE-4) */}
                  <div className="p-4 bg-muted/40 border border-border rounded-xl space-y-3">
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
                        <div className="space-y-1 md:col-span-2">
                          <Label className="text-xs">Voice Greeting</Label>
                          <Input
                            value={voiceGreeting}
                            onChange={(e) => setVoiceGreeting(e.target.value)}
                            placeholder="Hello! Thanks for calling support."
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
                    <div className="p-4 bg-amber-50 border border-amber-300 rounded-xl space-y-2 text-xs text-amber-900">
                      <div className="flex items-center gap-2 font-bold text-amber-800">
                        <ShieldAlert className="w-4 h-4 text-amber-600 shrink-0" />
                        SQL Security Guardrails Active
                      </div>
                      <p className="leading-relaxed">
                        DataSpeakAI deterministically validates all generated SQL:
                      </p>
                      <ul className="list-disc pl-5 space-y-1 text-amber-800/90 text-[11px]">
                        <li>DDL/DML keywords (DROP, DELETE, UPDATE, INSERT, ALTER) are strictly rejected.</li>
                        <li>Multi-statement and stacked queries (semicolon tricks) are blocked.</li>
                        <li>Queries execute through read-only connections capped at 100 preview rows.</li>
                        <li>Sensitive PII columns (passwords, tokens, SSNs) are automatically masked.</li>
                        <li>Visitors receive synthesized natural language answers, never raw database credentials.</li>
                      </ul>
                    </div>
                  ) : (
                    <div className="p-4 bg-emerald-50 border border-emerald-200 rounded-xl flex items-center gap-3 text-xs text-emerald-900">
                      <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0" />
                      <div>
                        <strong>Safe RAG-Only Mode:</strong> Visitors are restricted strictly to indexing and querying your uploaded document knowledge base. Connected databases are completely inaccessible.
                      </div>
                    </div>
                  )}

                  {/* Database Checkboxes (Shown if SQL allowed) */}
                  {allowSql && (
                    <div className="space-y-3 pt-1">
                      <Label className="text-xs font-semibold text-slate-800">Permitted Database Connections</Label>
                      {connectedDatabases.length === 0 ? (
                        <p className="text-xs text-slate-400 italic">
                          No connected databases found. Connect databases in the Databases tab first.
                        </p>
                      ) : (
                        <div className="space-y-2 border rounded-xl p-3 bg-slate-50/50 max-h-48 overflow-y-auto">
                          {connectedDatabases.map((db) => (
                            <div key={db.id} className="flex items-center space-x-2 text-xs">
                              <Checkbox
                                id={`db-${db.id}`}
                                checked={allowedDbIds.includes(db.id)}
                                onCheckedChange={() => handleToggleDb(db.id)}
                              />
                              <Label htmlFor={`db-${db.id}`} className="font-normal cursor-pointer flex items-center gap-2">
                                <span className="font-medium text-slate-800">{db.name}</span>
                                <Badge variant="outline" className="text-[10px] py-0 px-1.5 uppercase font-mono">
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
                          className="h-7 text-xs text-rose-600 hover:text-rose-700 hover:bg-rose-500/10"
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
                    <div className="p-8 text-center text-xs text-slate-400">
                      Loading documents...
                    </div>
                  ) : documents.length === 0 ? (
                    <div className="p-8 text-center text-xs text-slate-400">
                      No documents found in knowledge base. Upload documents in Knowledge Base first.
                    </div>
                  ) : (
                    <div className="border rounded-xl divide-y bg-slate-50/50 max-h-72 overflow-y-auto">
                      {documents.map((doc) => {
                        const isPublished = publishedDocIds.includes(doc.id);
                        const isReady = doc.status === "Completed";
                        return (
                          <div key={doc.id} className="flex items-center justify-between p-3 text-xs">
                            <div className="flex items-center gap-3 min-w-0 pr-2">
                              <FileText className={`w-4 h-4 shrink-0 ${isPublished ? "text-blue-500" : "text-slate-400"}`} />
                              <div className="min-w-0">
                                <div className="font-medium text-slate-800 truncate" title={doc.name}>
                                  {doc.name}
                                </div>
                                <div className="flex items-center gap-2 text-[11px] text-slate-500 mt-0.5">
                                  <span>{(doc.size / 1024).toFixed(1)} KB</span>
                                  <span>•</span>
                                  <span>{doc.embeddings_count || 0} chunks</span>
                                  <span>•</span>
                                  <Badge
                                    variant="outline"
                                    className={`text-[9px] py-0 px-1 ${
                                      isReady ? "text-emerald-700 bg-emerald-50 border-emerald-200" : "text-amber-700 bg-amber-50 border-amber-200"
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
                                className={`text-[10px] ${
                                  isPublished
                                    ? "bg-blue-50 text-blue-700 border-blue-200"
                                    : "bg-slate-100 text-slate-500 border-slate-200"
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

                  <div className="p-3 bg-blue-50/60 border border-blue-100 rounded-lg text-[11px] text-blue-800 flex items-start gap-2">
                    <Shield className="w-3.5 h-3.5 text-blue-600 shrink-0 mt-0.5" />
                    <span>
                      <strong>Strict Knowledge Isolation:</strong> Documents marked as <em>Private</em> will be filtered out before context reaches the LLM. Visitors cannot access internal memos, proprietary files, or unpublished documents.
                    </span>
                  </div>
                </CardContent>
              </Card>
            </TabsContent>

            {/* TAB 5: Appearance & Behavior */}
            <TabsContent value="appearance" className="space-y-4 mt-4">
              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="text-base font-semibold">Branding & Interaction</CardTitle>
                  <CardDescription className="text-xs">
                    Customize your chatbot's launcher color, greeting, position, and conversation behavior.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  {/* Theme Color */}
                  <div className="space-y-2">
                    <Label htmlFor="theme-color" className="text-xs font-semibold">
                      Theme Color
                    </Label>
                    <div className="flex gap-2">
                      <Input
                        id="theme-color"
                        type="color"
                        value={themeColor}
                        onChange={(e) => setThemeColor(e.target.value)}
                        disabled={!userCanManageKeys}
                        className="w-14 h-9 p-1 cursor-pointer"
                      />
                      <Input
                        value={themeColor}
                        onChange={(e) => setThemeColor(e.target.value)}
                        disabled={!userCanManageKeys}
                        className="font-mono text-xs flex-1"
                      />
                    </div>
                  </div>

                  {/* Position */}
                  <div className="space-y-2">
                    <Label className="text-xs font-semibold">Widget Position</Label>
                    <div className="grid grid-cols-2 gap-2">
                      <Button
                        type="button"
                        variant={position === "bottom-right" ? "default" : "outline"}
                        size="sm"
                        disabled={!userCanManageKeys}
                        onClick={() => setPosition("bottom-right")}
                        className="text-xs"
                      >
                        Bottom Right
                      </Button>
                      <Button
                        type="button"
                        variant={position === "bottom-left" ? "default" : "outline"}
                        size="sm"
                        disabled={!userCanManageKeys}
                        onClick={() => setPosition("bottom-left")}
                        className="text-xs"
                      >
                        Bottom Left
                      </Button>
                    </div>
                  </div>

                  {/* Widget Title */}
                  <div className="space-y-2">
                    <Label htmlFor="title" className="text-xs font-semibold">
                      Widget Header Title
                    </Label>
                    <Input
                      id="title"
                      value={widgetTitle}
                      onChange={(e) => setWidgetTitle(e.target.value)}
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
                      disabled={!userCanManageKeys}
                      rows={3}
                      className="text-xs"
                    />
                  </div>

                  {/* Behavior options */}
                  <div className="grid grid-cols-2 gap-3 pt-2">
                    <div className="space-y-1.5">
                      <Label htmlFor="delay" className="text-xs font-semibold">
                        Welcome Delay (s)
                      </Label>
                      <Input
                        id="delay"
                        type="number"
                        min="0"
                        max="30"
                        value={welcomeDelay}
                        onChange={(e) => setWelcomeDelay(Number(e.target.value))}
                        disabled={!userCanManageKeys}
                        className="text-xs"
                      />
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="history" className="text-xs font-semibold">
                        Max History Messages
                      </Label>
                      <Input
                        id="history"
                        type="number"
                        min="2"
                        max="50"
                        value={maxHistory}
                        onChange={(e) => setMaxHistory(Number(e.target.value))}
                        disabled={!userCanManageKeys}
                        className="text-xs"
                      />
                    </div>
                  </div>

                  <div className="flex items-center justify-between pt-2">
                    <div className="space-y-0.5">
                      <Label className="text-xs font-semibold">Sound Notifications</Label>
                      <p className="text-[11px] text-slate-500">Play chime when responses complete</p>
                    </div>
                    <Switch checked={soundEnabled} onCheckedChange={setSoundEnabled} disabled={!userCanManageKeys} />
                  </div>

                  {userCanManageKeys && (
                    <Button className="w-full mt-2" onClick={handleSaveConfig} disabled={isSavingConfig}>
                      {isSavingConfig ? "Saving Configuration..." : "Save Appearance & Branding"}
                    </Button>
                  )}
                </CardContent>
              </Card>
            </TabsContent>
          </Tabs>
        </div>

        {/* Right Side: Real Standalone /widget.js Live Preview (5 cols) */}
        <div className="lg:col-span-5 sticky top-6 space-y-3">
          <Card className="overflow-hidden shadow-lg border-border">
            <CardHeader className="bg-muted/50 border-b border-border py-3 px-4 flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-xs font-bold uppercase tracking-wider text-foreground">
                  Live Sandbox Preview
                </CardTitle>
                <p className="text-[10px] text-muted-foreground mt-0.5">Powered by real /widget.js bundle</p>
              </div>
              <Button
                size="sm"
                variant="outline"
                className="h-7 text-xs gap-1.5 px-2 bg-card text-foreground hover:bg-muted"
                onClick={() => setPreviewReloadKey((k) => k + 1)}
              >
                <RefreshCw className="w-3 h-3 text-muted-foreground" />
                Reload
              </Button>
            </CardHeader>
            <CardContent className="p-0">
              <div className="w-full h-[620px] bg-slate-100 relative">
                <iframe
                  ref={previewIframeRef}
                  key={previewReloadKey}
                  srcDoc={sandboxSrcDoc}
                  title="DataSpeakAI Standalone Chatbot Widget Preview"
                  className="w-full h-full border-none"
                  // No allow-same-origin: combined with allow-scripts it would let the frame
                  // escape its sandbox. The frame therefore has an opaque origin ("Origin: null"),
                  // so it uses a dashboard-minted preview session instead of the public
                  // origin-checked /api/widget/session handshake.
                  sandbox="allow-scripts allow-forms allow-popups"
                />
                {previewError && (
                  <div className="absolute inset-x-4 top-4 rounded-md border border-border bg-card px-3 py-2 text-xs text-muted-foreground shadow-sm">
                    Preview unavailable: {previewError}
                  </div>
                )}
              </div>
            </CardContent>
          </Card>
        </div>
      </div>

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
    </div>
  );
}
