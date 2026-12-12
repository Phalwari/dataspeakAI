import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import {
  AlertTriangle,
  BellRing,
  ChevronDown,
  ChevronsDownUp,
  ChevronsUpDown,
  Download,
  Globe,
  ImagePlus,
  Loader2,
  Lock,
  MessageCircle,
  Palette,
  Plus,
  RotateCcw,
  Shapes,
  Sparkles,
  Trash2,
  Type,
  Undo2,
  Upload,
  Wand2,
  X,
} from "lucide-react";
import { ConfirmActionDialog } from "../../../components/ConfirmActionDialog";
import { toast } from "sonner";
import { API_BASE_URL } from "../../../config/api";
import { Button } from "../../../components/ui/button";
import { Input } from "../../../components/ui/input";
import { Label } from "../../../components/ui/label";
import { Slider } from "../../../components/ui/slider";
import { Switch } from "../../../components/ui/switch";
import { Badge } from "../../../components/ui/badge";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "../../../components/ui/select";
import {
  applyPrimaryOverride,
  contrastWarnings,
  defaultAppearance,
  GOOGLE_FONTS,
  MAX_PAGE_PATHS,
  normalizeAppearance,
  PAGE_PATH_RE,
  readableTextOn,
  resolveImageUrl,
  type WidgetAppearance,
  type WidgetAppearanceColors,
  type WidgetBehavior,
} from "../../../../widget/appearance";
import { APPEARANCE_PRESETS, applyPreset } from "./presets";
import { EXPORT_FILE_NAME, exportAppearance, MAX_IMPORT_BYTES, parseAppearanceFile } from "./appearanceFile";

export interface SiteSyncReport {
  colors_found?: number;
  fonts_found?: string[];
  logo?: string | null;
  ai_used?: boolean;
  notes?: string[];
  source?: string;
}

interface AppearanceEditorProps {
  appearance: WidgetAppearance;
  onChange: (next: WidgetAppearance) => void;
  disabled: boolean;
  canRemoveBranding: boolean;
  origins: string[];
  /** Show the proactive greeting in the live preview now. */
  onPreviewTeaser?: () => void;
}

/** "Expand all" / "Collapse all": every Section follows the latest signal. */
const SectionSignal = createContext<{ open: boolean; n: number }>({ open: false, n: 0 });

const COLOR_ROLES: { key: keyof WidgetAppearanceColors; label: string }[] = [
  { key: "primary", label: "Brand / accent" },
  { key: "header_bg", label: "Header background" },
  { key: "header_text", label: "Header text" },
  { key: "background", label: "Panel background" },
  { key: "bot_bubble", label: "Bot message" },
  { key: "bot_text", label: "Bot text" },
  { key: "user_bubble", label: "Visitor message" },
  { key: "user_text", label: "Visitor text" },
  { key: "input_bg", label: "Input background" },
  { key: "border", label: "Borders" },
  { key: "launcher_bg", label: "Launcher" },
  { key: "launcher_icon", label: "Launcher icon" },
];

const HEX_RE = /^#[0-9a-fA-F]{6}$/;

function authHeader(): Record<string, string> {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function Section({
  icon,
  title,
  hint,
  defaultOpen = false,
  children,
}: {
  icon: ReactNode;
  title: string;
  hint?: string;
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const signal = useContext(SectionSignal);
  useEffect(() => {
    if (signal.n > 0) setOpen(signal.open);
  }, [signal.n, signal.open]);
  return (
    <section className="rounded-[14px] border border-border bg-card">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center gap-3 px-4 py-3 text-left"
      >
        <span className="flex size-8 items-center justify-center rounded-[10px] bg-primary/10 text-primary">{icon}</span>
        <span className="flex-1 min-w-0">
          <span className="block text-sm font-semibold text-foreground">{title}</span>
          {hint && <span className="block text-[11px] text-muted-foreground truncate">{hint}</span>}
        </span>
        <ChevronDown className={`size-4 text-muted-foreground transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && <div className="space-y-4 border-t border-border px-4 py-4">{children}</div>}
    </section>
  );
}

function Segmented<T extends string>({
  value,
  options,
  onChange,
  disabled,
  label,
}: {
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
  disabled: boolean;
  label: string;
}) {
  return (
    <div className="space-y-1.5">
      <Label className="text-xs font-semibold">{label}</Label>
      <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-1 rounded-[10px] bg-muted p-1">
        {options.map((o) => (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={value === o.value}
            disabled={disabled}
            onClick={() => onChange(o.value)}
            className={`flex-1 rounded-[8px] px-2.5 py-1.5 text-xs font-medium transition-colors disabled:opacity-50 ${
              value === o.value ? "bg-card text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"
            }`}
          >
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function RangeField({
  label,
  value,
  min,
  max,
  step = 1,
  unit = "px",
  onChange,
  disabled,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit?: string;
  onChange: (v: number) => void;
  disabled: boolean;
}) {
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <Label className="text-xs font-semibold">{label}</Label>
        <span className="font-mono text-[11px] text-muted-foreground">
          {value}
          {unit}
        </span>
      </div>
      <Slider
        value={[value]}
        min={min}
        max={max}
        step={step}
        disabled={disabled}
        onValueChange={(v) => onChange(v[0])}
        aria-label={label}
      />
    </div>
  );
}

function ColorField({
  label,
  value,
  onChange,
  disabled,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  disabled: boolean;
}) {
  const [draft, setDraft] = useState(value);
  const [lastValue, setLastValue] = useState(value);
  if (value !== lastValue) {
    setLastValue(value);
    setDraft(value);
  }
  return (
    <div className="space-y-1">
      <Label className="text-[11px] font-medium text-muted-foreground">{label}</Label>
      <div className="flex gap-1.5">
        <Input
          type="color"
          value={value}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
          className="h-8 w-10 shrink-0 cursor-pointer p-0.5"
          aria-label={`${label} color`}
        />
        <Input
          value={draft}
          disabled={disabled}
          onChange={(e) => {
            setDraft(e.target.value);
            if (HEX_RE.test(e.target.value)) onChange(e.target.value.toLowerCase());
          }}
          className="h-8 font-mono text-[11px]"
          aria-label={`${label} hex`}
        />
      </div>
    </div>
  );
}

function ImageField({
  label,
  value,
  onChange,
  disabled,
}: {
  label: string;
  value: string | null;
  onChange: (url: string | null) => void;
  disabled: boolean;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [urlDraft, setUrlDraft] = useState("");
  const preview = resolveImageUrl(value, API_BASE_URL);

  const upload = async (file: File) => {
    if (file.size > 1024 * 1024) {
      toast.error("Images must be 1 MB or smaller.");
      return;
    }
    setUploading(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch(`${API_BASE_URL}/api/chatbot-config/assets`, {
        method: "POST",
        headers: authHeader(),
        body: form,
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof body?.detail === "string" ? body.detail : "Upload failed");
      onChange(body.url);
      toast.success("Image uploaded");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const applyUrl = () => {
    const next = normalizeAppearance({ branding: { logo_url: urlDraft } }).branding.logo_url;
    if (!next) {
      toast.error("Use an https:// image URL.");
      return;
    }
    onChange(next);
    setUrlDraft("");
  };

  return (
    <div className="space-y-2">
      <Label className="text-xs font-semibold">{label}</Label>
      <div className="flex items-center gap-3">
        <div className="flex size-12 shrink-0 items-center justify-center overflow-hidden rounded-[12px] border border-border bg-muted">
          {preview ? (
            <img src={preview} alt="" className="size-full object-contain" />
          ) : (
            <ImagePlus className="size-4 text-muted-foreground" />
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <input
            ref={fileRef}
            type="file"
            accept="image/png,image/jpeg,image/webp,image/gif"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) void upload(file);
            }}
          />
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={disabled || uploading}
            onClick={() => fileRef.current?.click()}
          >
            {uploading ? <Loader2 className="size-3.5 animate-spin" /> : <ImagePlus className="size-3.5" />}
            Upload
          </Button>
          {value && (
            <Button type="button" size="sm" variant="ghost" disabled={disabled} onClick={() => onChange(null)}>
              <X className="size-3.5" />
              Remove
            </Button>
          )}
        </div>
      </div>
      <div className="flex gap-2">
        <Input
          value={urlDraft}
          disabled={disabled}
          onChange={(e) => setUrlDraft(e.target.value)}
          placeholder="…or paste an https:// image URL"
          className="h-8 text-xs"
        />
        <Button type="button" size="sm" variant="secondary" disabled={disabled || !urlDraft.trim()} onClick={applyUrl}>
          Use
        </Button>
      </div>
      <p className="text-[11px] text-muted-foreground">PNG, JPEG, WebP or GIF, up to 1 MB.</p>
    </div>
  );
}

export function AppearanceEditor({
  appearance,
  onChange,
  disabled,
  canRemoveBranding,
  origins,
  onPreviewTeaser,
}: AppearanceEditorProps) {
  const a = appearance;
  const [sectionSignal, setSectionSignal] = useState({ open: false, n: 0 });
  const [confirmReset, setConfirmReset] = useState(false);
  const [pathDraft, setPathDraft] = useState("");
  const importRef = useRef<HTMLInputElement>(null);
  const [syncOrigin, setSyncOrigin] = useState<string>(origins[0] ?? "");
  const [syncing, setSyncing] = useState(false);
  const [syncReport, setSyncReport] = useState<SiteSyncReport | null>(null);
  const [beforeSync, setBeforeSync] = useState<WidgetAppearance | null>(null);
  const [siteFontDraft, setSiteFontDraft] = useState(a.typography.font.startsWith("site:") ? a.typography.font.slice(5) : "");

  const effectiveOrigin = origins.includes(syncOrigin) ? syncOrigin : origins[0] ?? "";
  const warnings = contrastWarnings(a);

  // Raw while editing (so text fields keep spaces); the page normalizes on save and the widget on render.
  const set = (patch: (draft: WidgetAppearance) => WidgetAppearance) => onChange(patch(a));
  const setColor = (key: keyof WidgetAppearanceColors, value: string) =>
    set((d) =>
      key === "primary" ? applyPrimaryOverride(d, value) : { ...d, colors: { ...d.colors, [key]: value } }
    );
  const setShape = <K extends keyof WidgetAppearance["shape"]>(key: K, value: WidgetAppearance["shape"][K]) =>
    set((d) => ({ ...d, shape: { ...d.shape, [key]: value } }));
  const setTypography = <K extends keyof WidgetAppearance["typography"]>(key: K, value: WidgetAppearance["typography"][K]) =>
    set((d) => ({ ...d, typography: { ...d.typography, [key]: value } }));
  const setBranding = <K extends keyof WidgetAppearance["branding"]>(key: K, value: WidgetAppearance["branding"][K]) =>
    set((d) => ({ ...d, branding: { ...d.branding, [key]: value } }));
  const setBehavior = <K extends keyof WidgetBehavior>(key: K, value: WidgetBehavior[K]) =>
    set((d) => ({ ...d, behavior: { ...d.behavior, [key]: value } }));
  const setTeaser = <K extends keyof WidgetBehavior["teaser"]>(key: K, value: WidgetBehavior["teaser"][K]) =>
    setBehavior("teaser", { ...a.behavior.teaser, [key]: value });
  const setPageRules = (patch: Partial<WidgetBehavior["page_rules"]>) =>
    setBehavior("page_rules", { ...a.behavior.page_rules, ...patch });

  const addPagePath = () => {
    const path = pathDraft.trim();
    if (!path) return;
    if (!PAGE_PATH_RE.test(path)) {
      toast.error("Start with / and use only letters, digits, - _ . ~ % / and * (for example /checkout*).");
      return;
    }
    if (a.behavior.page_rules.paths.includes(path)) {
      setPathDraft("");
      return;
    }
    if (a.behavior.page_rules.paths.length >= MAX_PAGE_PATHS) {
      toast.error(`Up to ${MAX_PAGE_PATHS} pages.`);
      return;
    }
    setPageRules({ paths: [...a.behavior.page_rules.paths, path] });
    setPathDraft("");
  };

  // Reset the look to the defaults; behavior (teaser, sound, mobile, pages) stays.
  const resetLook = () => {
    onChange({ ...defaultAppearance(a.colors.primary), behavior: a.behavior });
    setConfirmReset(false);
    toast.success("Look reset to the defaults. Save to apply it, or Discard to undo.");
  };

  const exportLook = () => {
    const blob = new Blob([exportAppearance(a)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = EXPORT_FILE_NAME;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  const importLook = async (file: File | undefined) => {
    if (!file) return;
    try {
      if (file.size > MAX_IMPORT_BYTES) throw new Error("That file is too large to be a widget look (64 KB at most).");
      const { appearance: imported, adjusted } = parseAppearanceFile(await file.text(), a.colors.primary);
      // A look from another organization keeps this one's "Powered by" rule.
      onChange({
        ...imported,
        branding: { ...imported.branding, show_branding: canRemoveBranding ? imported.branding.show_branding : true },
      });
      toast.success(
        adjusted
          ? "Imported. Some values were out of range or unknown and were adjusted. Review, then save."
          : "Imported. Review it, then save."
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not import that file.");
    } finally {
      if (importRef.current) importRef.current.value = "";
    }
  };

  const fixContrast = () =>
    set((d) => ({
      ...d,
      colors: {
        ...d.colors,
        header_text: readableTextOn(d.colors.header_bg),
        bot_text: readableTextOn(d.colors.bot_bubble),
        user_text: readableTextOn(d.colors.user_bubble),
        launcher_icon: readableTextOn(d.colors.launcher_bg),
      },
    }));

  const runSync = async () => {
    if (!effectiveOrigin) return;
    setSyncing(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/chatbot-config/sync-from-site`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...authHeader() },
        body: JSON.stringify({ origin: effectiveOrigin }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        const detail = typeof body?.detail === "string" ? body.detail : body?.detail?.message;
        throw new Error(detail || "Could not read that website.");
      }
      const draft = normalizeAppearance(body.appearance);
      setBeforeSync(a);
      // Take the site's look; keep the user's texts, questions and placement.
      onChange(
        normalizeAppearance({
          ...a,
          preset: "site-sync",
          mode: draft.mode,
          colors: draft.colors,
          typography: draft.typography,
          branding: {
            ...a.branding,
            logo_url: draft.branding.logo_url ?? a.branding.logo_url,
            avatar:
              draft.branding.logo_url && a.branding.avatar.kind === "initials"
                ? { ...a.branding.avatar, kind: "logo" }
                : a.branding.avatar,
          },
        })
      );
      if (draft.typography.font.startsWith("site:")) setSiteFontDraft(draft.typography.font.slice(5));
      setSyncReport({ ...(body.report ?? {}), source: effectiveOrigin });
      toast.success("Imported your website's look. Review it, then save.");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not read that website.");
    } finally {
      setSyncing(false);
    }
  };

  const undoSync = () => {
    if (!beforeSync) return;
    onChange(beforeSync);
    setBeforeSync(null);
    setSyncReport(null);
  };

  const fontLabel = (font: string) =>
    font.startsWith("google:") ? font.slice(7) : font.startsWith("site:") ? `${font.slice(5)} (your site)` : font;

  return (
    <SectionSignal.Provider value={sectionSignal}>
    <div className="space-y-3">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center gap-1.5">
        <Button type="button" size="sm" variant="ghost" className="h-8 px-2 text-xs" onClick={() => setSectionSignal((s) => ({ open: true, n: s.n + 1 }))}>
          <ChevronsUpDown className="size-3.5" />
          Expand all
        </Button>
        <Button type="button" size="sm" variant="ghost" className="h-8 px-2 text-xs" onClick={() => setSectionSignal((s) => ({ open: false, n: s.n + 1 }))}>
          <ChevronsDownUp className="size-3.5" />
          Collapse all
        </Button>
        <span className="flex-1" />
        <Button type="button" size="sm" variant="ghost" className="h-8 px-2 text-xs" onClick={exportLook}>
          <Download className="size-3.5" />
          Export
        </Button>
        <Button type="button" size="sm" variant="ghost" className="h-8 px-2 text-xs" disabled={disabled} onClick={() => importRef.current?.click()}>
          <Upload className="size-3.5" />
          Import
        </Button>
        <input
          ref={importRef}
          type="file"
          accept="application/json,.json"
          className="hidden"
          aria-label="Import a widget look file"
          onChange={(e) => importLook(e.target.files?.[0])}
        />
        <Button type="button" size="sm" variant="ghost" className="h-8 px-2 text-xs" disabled={disabled} onClick={() => setConfirmReset(true)}>
          <RotateCcw className="size-3.5" />
          Reset
        </Button>
      </div>

      {/* Sync with website */}
      <Section
        icon={<Wand2 className="size-4" />}
        title="Sync with your website"
        hint="Import brand colors, font and logo from one of your allowed origins"
        defaultOpen
      >
        {origins.length === 0 ? (
          <p className="text-xs text-muted-foreground">
            Add your website under <span className="font-medium text-foreground">Allowed Origins</span> first, then come
            back to import its look.
          </p>
        ) : (
          <>
            <div className="flex flex-col gap-2 sm:flex-row">
              <Select value={effectiveOrigin} onValueChange={setSyncOrigin} disabled={disabled || syncing}>
                <SelectTrigger className="h-9 flex-1 text-xs" aria-label="Website to import from">
                  <SelectValue placeholder="Choose a website" />
                </SelectTrigger>
                <SelectContent>
                  {origins.map((o) => (
                    <SelectItem key={o} value={o} className="text-xs">
                      {o}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button type="button" onClick={runSync} disabled={disabled || syncing || !effectiveOrigin}>
                {syncing ? <Loader2 className="size-4 animate-spin" /> : <Globe className="size-4" />}
                {syncing ? "Reading site…" : "Sync with website"}
              </Button>
            </div>
            <p className="text-[11px] text-muted-foreground">
              We read the page once, pick colors and fonts, and fill this editor. Nothing is saved until you press Save.
            </p>
          </>
        )}
        {syncReport && (
          <div className="rounded-[12px] border border-border bg-muted/50 p-3 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-foreground">Imported from {syncReport.source}</span>
              <Badge variant="secondary" className="gap-1 text-[10px]">
                <Sparkles className="size-3" />
                {syncReport.ai_used ? "AI picked" : "Rules picked"}
              </Badge>
            </div>
            <ul className="mt-2 space-y-0.5 text-muted-foreground">
              <li>{syncReport.colors_found ?? 0} brand colors found</li>
              <li>Fonts: {syncReport.fonts_found?.length ? syncReport.fonts_found.join(", ") : "none detected"}</li>
              <li>Logo: {syncReport.logo ? "found" : "not found"}</li>
              {(syncReport.notes ?? []).map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
            {beforeSync && (
              <Button type="button" size="sm" variant="ghost" className="mt-2 h-7 px-2" onClick={undoSync}>
                <Undo2 className="size-3.5" />
                Undo sync
              </Button>
            )}
          </div>
        )}
      </Section>

      {/* Presets */}
      <Section icon={<Sparkles className="size-4" />} title="Theme presets" hint="Start from a ready-made look, then tweak it">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {APPEARANCE_PRESETS.map((p) => {
            const active = a.preset === p.id;
            const c = p.appearance.colors;
            const dark = p.appearance.mode === "dark";
            return (
              <button
                key={p.id}
                type="button"
                disabled={disabled}
                onClick={() => onChange(applyPreset(a, p))}
                title={p.description}
                aria-pressed={active}
                className={`group rounded-[12px] border p-2 text-left transition-colors disabled:opacity-50 ${
                  active ? "border-primary ring-2 ring-primary/30" : "border-border hover:border-primary/50"
                }`}
              >
                <div
                  className="relative h-14 overflow-hidden border border-black/5"
                  style={{
                    background: dark ? "#0f172a" : c.background,
                    borderRadius: Math.min(p.appearance.shape.panel_radius, 14),
                  }}
                >
                  <div
                    className="h-4"
                    style={{
                      background: p.appearance.shape.header_style === "minimal" ? (dark ? "#0f172a" : c.background) : c.header_bg,
                      borderBottom: p.appearance.shape.header_style === "minimal" ? `1px solid ${c.border}` : undefined,
                    }}
                  />
                  <div
                    className="absolute left-1.5 top-6 h-2.5 w-10"
                    style={{ background: dark ? "#1e293b" : c.bot_bubble, borderRadius: p.appearance.shape.bubble_radius / 3 }}
                  />
                  <div
                    className="absolute right-1.5 top-10 h-2.5 w-8"
                    style={{ background: c.user_bubble, borderRadius: p.appearance.shape.bubble_radius / 3 }}
                  />
                </div>
                <div className="mt-1.5 text-xs font-semibold text-foreground">{p.name}</div>
              </button>
            );
          })}
        </div>
      </Section>

      {/* Colors */}
      <Section icon={<Palette className="size-4" />} title="Colors" hint="Every surface of the widget, plus dark mode">
        <Segmented
          label="Color mode"
          value={a.mode}
          disabled={disabled}
          onChange={(v) => set((d) => ({ ...d, mode: v }))}
          options={[
            { value: "light", label: "Light" },
            { value: "dark", label: "Dark" },
            { value: "auto", label: "Match visitor" },
          ]}
        />
        {a.mode !== "light" && (
          <p className="text-[11px] text-muted-foreground">
            Dark mode keeps your brand, header, visitor and launcher colors and uses dark neutrals for the panel, bot
            messages, input and borders.
          </p>
        )}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {COLOR_ROLES.map((role) => (
            <ColorField
              key={role.key}
              label={role.label}
              value={a.colors[role.key]}
              disabled={disabled}
              onChange={(v) => setColor(role.key, v)}
            />
          ))}
        </div>
        <p className="text-[11px] text-muted-foreground">
          Changing the brand color also updates every other color that matched it.
        </p>
        {warnings.length > 0 && (
          <div className="flex items-start gap-2 rounded-[12px] border border-warning/40 bg-warning/10 p-3 text-xs">
            <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" />
            <div className="flex-1">
              <p className="font-medium text-foreground">Hard to read: {warnings.join(", ")}</p>
              <p className="text-muted-foreground">These pairs are below the WCAG 4.5:1 contrast ratio.</p>
            </div>
            <Button type="button" size="sm" variant="outline" disabled={disabled} onClick={fixContrast}>
              Fix
            </Button>
          </div>
        )}
      </Section>

      {/* Typography */}
      <Section icon={<Type className="size-4" />} title="Typography" hint={`Font: ${fontLabel(a.typography.font)}`}>
        <div className="space-y-1.5">
          <Label className="text-xs font-semibold">Font</Label>
          <Select
            value={a.typography.font.startsWith("site:") ? "site" : a.typography.font}
            disabled={disabled}
            onValueChange={(v) => {
              if (v === "site") {
                const name = siteFontDraft.trim() || "Brand Font";
                setTypography("font", `site:${name}`);
              } else {
                setTypography("font", v);
              }
            }}
          >
            <SelectTrigger className="h-9 text-xs" aria-label="Font">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectGroup>
                <SelectLabel>System</SelectLabel>
                <SelectItem value="system-sans" className="text-xs">System sans-serif</SelectItem>
                <SelectItem value="system-serif" className="text-xs">System serif</SelectItem>
                <SelectItem value="system-mono" className="text-xs">System monospace</SelectItem>
              </SelectGroup>
              <SelectGroup>
                <SelectLabel>Google Fonts</SelectLabel>
                {GOOGLE_FONTS.map((f) => (
                  <SelectItem key={f} value={`google:${f}`} className="text-xs">
                    {f}
                  </SelectItem>
                ))}
              </SelectGroup>
              <SelectGroup>
                <SelectLabel>Your website</SelectLabel>
                <SelectItem value="site" className="text-xs">A font my site already loads…</SelectItem>
              </SelectGroup>
            </SelectContent>
          </Select>
          {a.typography.font.startsWith("google:") && (
            <p className="text-[11px] text-muted-foreground">
              Loaded from Google Fonts on your website when the widget opens.
            </p>
          )}
        </div>
        {a.typography.font.startsWith("site:") && (
          <div className="space-y-1.5">
            <Label className="text-xs font-semibold">Font family name on your site</Label>
            <Input
              value={siteFontDraft}
              disabled={disabled}
              maxLength={40}
              onChange={(e) => {
                const name = e.target.value.replace(/[^A-Za-z0-9 \-]/g, "");
                setSiteFontDraft(name);
                if (name.trim()) setTypography("font", `site:${name.trim()}`);
              }}
              placeholder="e.g. Brandon Grotesque"
              className="h-8 text-xs"
            />
            <p className="text-[11px] text-muted-foreground">
              Nothing is downloaded: the widget uses this font only if your page already loads it.
            </p>
          </div>
        )}
        <RangeField
          label="Text size"
          value={a.typography.base_size}
          min={13}
          max={17}
          disabled={disabled}
          onChange={(v) => setTypography("base_size", v)}
        />
        <RangeField
          label="Title weight"
          value={a.typography.heading_weight}
          min={500}
          max={800}
          step={50}
          unit=""
          disabled={disabled}
          onChange={(v) => setTypography("heading_weight", v)}
        />
      </Section>

      {/* Shape & layout */}
      <Section icon={<Shapes className="size-4" />} title="Shape & layout" hint="Corners, size, launcher and spacing">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Segmented
            label="Position"
            value={a.shape.position}
            disabled={disabled}
            onChange={(v) => setShape("position", v)}
            options={[
              { value: "bottom-left", label: "Bottom left" },
              { value: "bottom-right", label: "Bottom right" },
            ]}
          />
          <Segmented
            label="Header style"
            value={a.shape.header_style}
            disabled={disabled}
            onChange={(v) => setShape("header_style", v)}
            options={[
              { value: "gradient", label: "Gradient" },
              { value: "solid", label: "Solid" },
              { value: "minimal", label: "Minimal" },
            ]}
          />
          <Segmented
            label="Launcher shape"
            value={a.shape.launcher_shape}
            disabled={disabled}
            onChange={(v) => setShape("launcher_shape", v)}
            options={[
              { value: "circle", label: "Circle" },
              { value: "rounded", label: "Rounded" },
              { value: "square", label: "Square" },
              { value: "pill", label: "Pill + label" },
            ]}
          />
          <Segmented
            label="Launcher icon"
            value={a.shape.launcher_icon}
            disabled={disabled}
            onChange={(v) => setShape("launcher_icon", v)}
            options={[
              { value: "chat", label: "Chat" },
              { value: "sparkle", label: "Sparkle" },
              { value: "help", label: "Help" },
              { value: "headset", label: "Headset" },
              { value: "logo", label: "Logo" },
            ]}
          />
          <Segmented
            label="Spacing"
            value={a.shape.density}
            disabled={disabled}
            onChange={(v) => setShape("density", v)}
            options={[
              { value: "compact", label: "Compact" },
              { value: "comfortable", label: "Comfortable" },
            ]}
          />
          <Segmented
            label="Shadow"
            value={a.shape.shadow}
            disabled={disabled}
            onChange={(v) => setShape("shadow", v)}
            options={[
              { value: "none", label: "None" },
              { value: "soft", label: "Soft" },
              { value: "strong", label: "Strong" },
            ]}
          />
          <Segmented
            label="Panel"
            value={a.shape.panel_style}
            disabled={disabled}
            onChange={(v) => setShape("panel_style", v)}
            options={[
              { value: "solid", label: "Solid" },
              { value: "glass", label: "Frosted glass" },
            ]}
          />
        </div>
        {a.shape.launcher_icon === "logo" && !a.branding.logo_url && (
          <p className="text-[11px] text-warning">Add a logo under Branding & content; until then the chat icon shows.</p>
        )}
        {a.shape.launcher_shape === "pill" && (
          <div className="space-y-1.5">
            <Label className="text-xs font-semibold">Launcher label</Label>
            <Input
              value={a.shape.launcher_label}
              maxLength={24}
              disabled={disabled}
              onChange={(e) => setShape("launcher_label", e.target.value)}
              className="h-8 text-xs"
            />
          </div>
        )}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <RangeField label="Panel corners" value={a.shape.panel_radius} min={0} max={28} disabled={disabled} onChange={(v) => setShape("panel_radius", v)} />
          <RangeField label="Message corners" value={a.shape.bubble_radius} min={0} max={24} disabled={disabled} onChange={(v) => setShape("bubble_radius", v)} />
          <RangeField label="Panel width" value={a.shape.panel_width} min={320} max={480} step={8} disabled={disabled} onChange={(v) => setShape("panel_width", v)} />
          <RangeField label="Panel height" value={a.shape.panel_height} min={480} max={720} step={10} disabled={disabled} onChange={(v) => setShape("panel_height", v)} />
          <RangeField label="Launcher size" value={a.shape.launcher_size} min={48} max={72} disabled={disabled} onChange={(v) => setShape("launcher_size", v)} />
          <RangeField label="Distance from side" value={a.shape.offset_x} min={8} max={48} disabled={disabled} onChange={(v) => setShape("offset_x", v)} />
          <RangeField label="Distance from bottom" value={a.shape.offset_y} min={8} max={48} disabled={disabled} onChange={(v) => setShape("offset_y", v)} />
        </div>
        <p className="text-[11px] text-muted-foreground">
          Position and distances apply on your website; in this preview you can drag the widget anywhere.
        </p>
      </Section>

      {/* Branding & content */}
      <Section icon={<ImagePlus className="size-4" />} title="Branding & content" hint="Logo, avatar, texts and starter questions">
        <ImageField
          label="Logo"
          value={a.branding.logo_url}
          disabled={disabled}
          onChange={(url) => setBranding("logo_url", url)}
        />
        <Segmented
          label="Header avatar"
          value={a.branding.avatar.kind}
          disabled={disabled}
          onChange={(v) => setBranding("avatar", { ...a.branding.avatar, kind: v })}
          options={[
            { value: "initials", label: "Initials" },
            { value: "logo", label: "Logo" },
            { value: "image", label: "Custom image" },
          ]}
        />
        {a.branding.avatar.kind === "initials" && (
          <div className="space-y-1.5">
            <Label className="text-xs font-semibold">Initials</Label>
            <Input
              value={a.branding.avatar.initials}
              maxLength={2}
              disabled={disabled}
              onChange={(e) => setBranding("avatar", { ...a.branding.avatar, initials: e.target.value })}
              className="h-8 w-20 text-xs"
            />
          </div>
        )}
        {a.branding.avatar.kind === "image" && (
          <ImageField
            label="Avatar image"
            value={a.branding.avatar.url}
            disabled={disabled}
            onChange={(url) => setBranding("avatar", { ...a.branding.avatar, url })}
          />
        )}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label className="text-xs font-semibold">Header subtitle</Label>
            <Input
              value={a.branding.subtitle}
              maxLength={60}
              disabled={disabled}
              onChange={(e) => setBranding("subtitle", e.target.value)}
              placeholder="Online"
              className="h-8 text-xs"
            />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs font-semibold">Input placeholder</Label>
            <Input
              value={a.branding.input_placeholder}
              maxLength={80}
              disabled={disabled}
              onChange={(e) => setBranding("input_placeholder", e.target.value)}
              className="h-8 text-xs"
            />
          </div>
        </div>
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <Label className="text-xs font-semibold">Starter questions</Label>
            <span className="text-[11px] text-muted-foreground">{a.branding.starter_questions.length}/4</span>
          </div>
          {a.branding.starter_questions.map((q, i) => (
            <div key={i} className="flex gap-2">
              <Input
                value={q}
                maxLength={100}
                disabled={disabled}
                onChange={(e) => {
                  const next = [...a.branding.starter_questions];
                  next[i] = e.target.value;
                  // Keep empty rows while typing; normalize drops them on save.
                  onChange({ ...a, branding: { ...a.branding, starter_questions: next } });
                }}
                className="h-8 text-xs"
                aria-label={`Starter question ${i + 1}`}
              />
              <Button
                type="button"
                size="icon"
                variant="ghost"
                className="size-8"
                disabled={disabled}
                aria-label={`Remove starter question ${i + 1}`}
                onClick={() =>
                  setBranding(
                    "starter_questions",
                    a.branding.starter_questions.filter((_, j) => j !== i)
                  )
                }
              >
                <Trash2 className="size-3.5" />
              </Button>
            </div>
          ))}
          {a.branding.starter_questions.length < 4 && (
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={disabled}
              onClick={() =>
                onChange({
                  ...a,
                  branding: { ...a.branding, starter_questions: [...a.branding.starter_questions, ""] },
                })
              }
            >
              <Plus className="size-3.5" />
              Add question
            </Button>
          )}
          <p className="text-[11px] text-muted-foreground">Shown as tappable chips before the visitor's first message.</p>
        </div>
        <div className="flex items-center justify-between gap-3 rounded-[12px] border border-border p-3">
          <div className="space-y-0.5">
            <Label className="flex items-center gap-1.5 text-xs font-semibold">
              Show "Powered by DataSpeakAI"
              {!canRemoveBranding && <Lock className="size-3 text-muted-foreground" />}
            </Label>
            <p className="text-[11px] text-muted-foreground">
              {canRemoveBranding ? "Hide the footer credit on your website." : "Hiding the footer needs a paid plan."}
            </p>
          </div>
          <Switch
            checked={a.branding.show_branding}
            disabled={disabled || !canRemoveBranding}
            onCheckedChange={(v) => setBranding("show_branding", v)}
            aria-label='Show "Powered by DataSpeakAI"'
          />
        </div>
      </Section>

      {/* Behavior */}
      <Section
        icon={<BellRing className="size-4" />}
        title="Behavior"
        hint={
          [
            a.behavior.teaser.enabled ? `Greeting after ${a.behavior.teaser.delay_seconds}s` : "No proactive greeting",
            a.behavior.sound ? "sound on" : null,
            a.behavior.hide_on_mobile ? "hidden on phones" : null,
            a.behavior.page_rules.mode !== "all" && a.behavior.page_rules.paths.length
              ? `${a.behavior.page_rules.mode === "only" ? "only on" : "hidden on"} ${a.behavior.page_rules.paths.length} page${a.behavior.page_rules.paths.length === 1 ? "" : "s"}`
              : null,
          ]
            .filter(Boolean)
            .join(" · ")
        }
      >
        <div className="space-y-3 rounded-[12px] border border-border p-3">
          <div className="flex items-center justify-between gap-3">
            <div className="space-y-0.5">
              <Label className="flex items-center gap-1.5 text-xs font-semibold">
                <MessageCircle className="size-3.5 text-muted-foreground" />
                Proactive greeting
              </Label>
              <p className="text-[11px] text-muted-foreground">A small message pops up next to the launcher after a delay.</p>
            </div>
            <Switch
              checked={a.behavior.teaser.enabled}
              disabled={disabled}
              onCheckedChange={(v) => setTeaser("enabled", v)}
              aria-label="Proactive greeting"
            />
          </div>
          {a.behavior.teaser.enabled && (
            <>
              <RangeField
                label="Show after"
                value={a.behavior.teaser.delay_seconds}
                min={0}
                max={60}
                unit="s"
                disabled={disabled}
                onChange={(v) => setTeaser("delay_seconds", v)}
              />
              <div className="space-y-1.5">
                <Label className="text-xs font-semibold">Message</Label>
                <Input
                  value={a.behavior.teaser.text}
                  maxLength={140}
                  disabled={disabled}
                  onChange={(e) => setTeaser("text", e.target.value)}
                  placeholder="Leave empty to use the greeting message"
                  className="h-8 text-xs"
                />
              </div>
              <Segmented
                label="How often"
                value={a.behavior.teaser.frequency}
                disabled={disabled}
                onChange={(v) => setTeaser("frequency", v)}
                options={[
                  { value: "session", label: "Once per visit" },
                  { value: "day", label: "Once a day" },
                  { value: "always", label: "Every page load" },
                ]}
              />
            </>
          )}
          {onPreviewTeaser && (
            <Button type="button" size="sm" variant="outline" className="h-8 text-xs" onClick={onPreviewTeaser}>
              Show it in the preview
            </Button>
          )}
        </div>

        <div className="flex items-center justify-between gap-3 rounded-[12px] border border-border p-3">
          <div className="space-y-0.5">
            <Label className="text-xs font-semibold">Notification sound</Label>
            <p className="text-[11px] text-muted-foreground">
              A soft chime when the greeting pops up or an answer arrives while the chat is closed. Browsers only play it after the visitor has clicked on the page.
            </p>
          </div>
          <Switch
            checked={a.behavior.sound}
            disabled={disabled}
            onCheckedChange={(v) => setBehavior("sound", v)}
            aria-label="Notification sound"
          />
        </div>

        <div className="space-y-3 rounded-[12px] border border-border p-3">
          <p className="text-xs font-semibold text-foreground">On phones</p>
          <div className="flex items-center justify-between gap-3">
            <Label className="text-[11px] font-normal text-muted-foreground">Open the chat full screen (otherwise a bottom sheet)</Label>
            <Switch
              checked={a.behavior.mobile_fullscreen}
              disabled={disabled}
              onCheckedChange={(v) => setBehavior("mobile_fullscreen", v)}
              aria-label="Full screen on phones"
            />
          </div>
          <div className="flex items-center justify-between gap-3">
            <Label className="text-[11px] font-normal text-muted-foreground">Hide the widget on phones</Label>
            <Switch
              checked={a.behavior.hide_on_mobile}
              disabled={disabled}
              onCheckedChange={(v) => setBehavior("hide_on_mobile", v)}
              aria-label="Hide on phones"
            />
          </div>
        </div>

        <div className="space-y-3 rounded-[12px] border border-border p-3">
          <Segmented
            label="Pages"
            value={a.behavior.page_rules.mode}
            disabled={disabled}
            onChange={(v) => setPageRules({ mode: v })}
            options={[
              { value: "all", label: "Every page" },
              { value: "only", label: "Only on…" },
              { value: "except", label: "Everywhere except…" },
            ]}
          />
          {a.behavior.page_rules.mode !== "all" && (
            <>
              <div className="flex flex-wrap gap-1.5">
                {a.behavior.page_rules.paths.map((p) => (
                  <Badge key={p} variant="secondary" className="gap-1 font-mono text-[11px]">
                    {p}
                    <button
                      type="button"
                      className="rounded-sm opacity-70 hover:opacity-100 disabled:pointer-events-none"
                      disabled={disabled}
                      aria-label={`Remove ${p}`}
                      onClick={() => setPageRules({ paths: a.behavior.page_rules.paths.filter((x) => x !== p) })}
                    >
                      <X className="size-3" />
                    </button>
                  </Badge>
                ))}
                {a.behavior.page_rules.paths.length === 0 && (
                  <span className="text-[11px] text-muted-foreground">No pages yet: the widget shows everywhere.</span>
                )}
              </div>
              <form
                className="flex gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  addPagePath();
                }}
              >
                <Input
                  value={pathDraft}
                  onChange={(e) => setPathDraft(e.target.value)}
                  disabled={disabled}
                  placeholder="/checkout*"
                  maxLength={200}
                  className="h-8 font-mono text-xs"
                  aria-label="Page path"
                />
                <Button type="submit" size="sm" variant="secondary" disabled={disabled || !pathDraft.trim()}>
                  Add
                </Button>
              </form>
              <p className="text-[11px] text-muted-foreground">
                Paths on your site, like <code>/pricing</code>. Use <code>*</code> for &ldquo;anything&rdquo;: <code>/blog/*</code>, <code>/checkout*</code>. This only hides the widget; it is not a security control.
              </p>
            </>
          )}
        </div>
      </Section>
    </div>

    <ConfirmActionDialog
      open={confirmReset}
      onOpenChange={setConfirmReset}
      title="Reset the look to the defaults?"
      description="Colors, fonts, shape and branding go back to the defaults (keeping your brand color). Behavior settings stay. Nothing is saved until you press Save, and Discard brings back the saved look."
      confirmLabel="Reset look"
      onConfirm={resetLook}
    />
    </SectionSignal.Provider>
  );
}
