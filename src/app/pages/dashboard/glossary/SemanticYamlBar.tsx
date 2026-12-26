import { useRef, useState } from "react";
import { toast } from "sonner";
import { Download, Upload } from "lucide-react";
import { API_BASE_URL } from "../../../config/api";
import { Button } from "../../../components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "../../../components/ui/dialog";
import { Label } from "../../../components/ui/label";

interface SemanticYamlBarProps {
  onImported?: () => void;
}

interface ImportResult {
  term_count: number;
  join_count: number;
  created_terms: number;
  updated_terms: number;
  created_joins: number;
  updated_joins: number;
  sha256_digest: string;
}

export function SemanticYamlBar({ onImported }: SemanticYamlBarProps) {
  const [exporting, setExporting] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [yamlContent, setYamlContent] = useState("");
  const [importing, setImporting] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const token = localStorage.getItem("token") || "";

  const handleExport = async () => {
    setExporting(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/glossary/semantic-yaml`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        toast.error("Failed to export Open Semantic YAML");
        return;
      }
      const text = await res.text();
      const blob = new Blob([text], { type: "text/yaml;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "dataspeak-semantic.yaml";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast.success("Exported Open Semantic YAML (osi_v1)");
    } catch {
      toast.error("Network error exporting semantic YAML");
    } finally {
      setExporting(false);
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setYamlContent(reader.result);
      }
    };
    reader.readAsText(file);
  };

  const handleImport = async () => {
    if (!yamlContent.trim()) {
      toast.error("Paste YAML or upload a .yaml file first.");
      return;
    }
    setImporting(true);
    setResult(null);
    try {
      const res = await fetch(`${API_BASE_URL}/api/glossary/semantic-yaml`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ yaml_content: yamlContent }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Invalid semantic YAML" }));
        toast.error(err?.detail || "Failed to import semantic YAML");
        return;
      }
      const data: ImportResult = await res.json();
      setResult(data);
      toast.success(`Imported ${data.term_count} term(s) and ${data.join_count} join(s)`);
      onImported?.();
    } catch {
      toast.error("Network error importing semantic YAML");
    } finally {
      setImporting(false);
    }
  };

  return (
    <>
      <Button
        variant="outline"
        size="sm"
        className="gap-1.5"
        onClick={handleExport}
        disabled={exporting}
      >
        <Download className="w-3.5 h-3.5" />
        {exporting ? "Exporting…" : "Export YAML"}
      </Button>
      <Button
        variant="outline"
        size="sm"
        className="gap-1.5"
        onClick={() => {
          setResult(null);
          setImportOpen(true);
        }}
      >
        <Upload className="w-3.5 h-3.5" />
        Import YAML
      </Button>

      <Dialog open={importOpen} onOpenChange={setImportOpen}>
        <DialogContent className="sm:max-w-xl">
          <DialogHeader>
            <DialogTitle>Import Open Semantic YAML (osi_v1)</DialogTitle>
            <DialogDescription>
              Safely upsert glossary metrics and approved joins from a portable <code className="font-mono">osi_v1</code> YAML file.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <Label htmlFor="semantic-yaml-input">YAML Content</Label>
              <div>
                <input
                  ref={fileRef}
                  type="file"
                  accept=".yaml,.yml"
                  className="hidden"
                  onChange={handleFileChange}
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="h-7 px-2 text-xs"
                  onClick={() => fileRef.current?.click()}
                >
                  Choose .yaml file
                </Button>
              </div>
            </div>
            <textarea
              id="semantic-yaml-input"
              rows={10}
              value={yamlContent}
              onChange={(e) => setYamlContent(e.target.value)}
              placeholder={'version: "osi_v1"\nsemantic_models: []\nmetrics: []'}
              className="w-full rounded-md border border-border bg-background px-3 py-2 text-xs font-mono text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            />
            {result && (
              <div className="rounded-md border border-primary/30 bg-primary/5 p-3 text-xs space-y-1">
                <div className="font-medium text-foreground">Import Complete</div>
                <div className="font-mono tabular-nums text-muted-foreground">
                  Terms: {result.created_terms} created, {result.updated_terms} updated · Joins: {result.created_joins} created, {result.updated_joins} updated
                </div>
              </div>
            )}
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setImportOpen(false)}>
              Close
            </Button>
            <Button onClick={handleImport} disabled={importing || !yamlContent.trim()}>
              {importing ? "Importing…" : "Import Semantic YAML"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
