import { useState, useEffect } from "react";
import { API_BASE_URL } from "../../config/api";
import { canManageKeys, canManageSources, getStoredUser } from "../../utils/permissions";
import { Link, useOutletContext } from "react-router";
import type { DashboardOutletContext } from "../../components/DashboardLayout";
import { toast } from "sonner";
import {
  FileText,
  Search,
  MoreVertical,
  Trash2,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  Clock,
  Plus,
  Eye,
  Info,
  Sparkles,
  Bot,
  Filter,
  ChevronDown,
} from "lucide-react";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { Input } from "../../components/ui/input";
import { Label } from "../../components/ui/label";
import { Switch } from "../../components/ui/switch";
import { Checkbox } from "../../components/ui/checkbox";
import { Progress } from "../../components/ui/progress";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../../components/ui/table";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { Badge } from "../../components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "../../components/ui/dialog";
import { ScrollArea } from "../../components/ui/scroll-area";
import { ConfirmActionDialog } from "../../components/ConfirmActionDialog";

const DOCUMENT_POLL_INTERVAL_MS = 5000;
const IN_PROGRESS_STATUSES = new Set(["processing", "pending", "queued", "uploading"]);

/** True while a document is still being ingested (status compared case-insensitively). */
export function isDocumentInProgress(doc: { status?: unknown } | null | undefined): boolean {
  return IN_PROGRESS_STATUSES.has(String(doc?.status ?? "").trim().toLowerCase());
}

export function hasDocumentsInProgress(docs: Array<{ status?: unknown }> | null | undefined): boolean {
  return Array.isArray(docs) && docs.some(isDocumentInProgress);
}

export function KnowledgeBasePage() {
  const outletCtx = useOutletContext<DashboardOutletContext | undefined>();
  const currentUser = outletCtx?.currentUser ?? getStoredUser();
  const userCanManageSources = canManageSources(currentUser);
  const [searchQuery, setSearchQuery] = useState("");
  const [documents, setDocuments] = useState<any[]>([]);
  const [publishedDocIds, setPublishedDocIds] = useState<number[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  
  const [selectedDocument, setSelectedDocument] = useState<any>(null);
  const [documentChunks, setDocumentChunks] = useState<any[]>([]);
  const [isChunksLoading, setIsChunksLoading] = useState(false);
  
  const [selectedStatsDocument, setSelectedStatsDocument] = useState<any>(null);

  const [testQuery, setTestQuery] = useState("");
  const [testResults, setTestResults] = useState<any[]>([]);
  const [testAnswer, setTestAnswer] = useState<string | null>(null);
  const [isTestQueryOpen, setIsTestQueryOpen] = useState(false);
  const [isTestingQuery, setIsTestingQuery] = useState(false);

  // Filter state for Test AI Query Dialog
  const [selectedDocIds, setSelectedDocIds] = useState<number[]>([]);
  const [selectedContentTypes, setSelectedContentTypes] = useState<string[]>(["text", "table", "image"]);
  const [minPage, setMinPage] = useState<string>("");
  const [maxPage, setMaxPage] = useState<string>("");
  const [searchMode, setSearchMode] = useState<"hybrid" | "semantic">("hybrid");
  const [docToDelete, setDocToDelete] = useState<any>(null);
  const [isDeletingDoc, setIsDeletingDoc] = useState(false);

  const handleTestQuery = async () => {
    if (!testQuery.trim()) return;
    setIsTestingQuery(true);
    setTestResults([]);
    setTestAnswer(null);
    const token = localStorage.getItem("token");
    try {
      const pageMinNum = minPage !== "" ? parseInt(minPage) : null;
      const pageMaxNum = maxPage !== "" ? parseInt(maxPage) : null;
      const pageRange = (pageMinNum !== null && pageMaxNum !== null) ? [pageMinNum, pageMaxNum] : null;

      const payload: any = {
        query: testQuery,
        document_ids: selectedDocIds.length > 0 ? selectedDocIds : null,
        content_types: selectedContentTypes.length > 0 ? selectedContentTypes : null,
        page_range: pageRange,
        search_mode: searchMode,
      };

      const response = await fetch(`${API_BASE_URL}/api/documents/search`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify(payload)
      });
      if (response.ok) {
        const data = await response.json();
        setTestResults(data.results || []);
        setTestAnswer(data.answer || null);
      } else {
        const errData = await response.json().catch(() => ({}));
        toast.error(errData.detail || "Search query failed");
      }
    } catch (error) {
      console.error("Failed to execute test query:", error);
      toast.error("Search query failed");
    } finally {
      setIsTestingQuery(false);
    }
  };

  const fetchDocuments = async () => {
    const token = localStorage.getItem("token");
    if (!token) return;

    try {
      const response = await fetch(`${API_BASE_URL}/api/documents`, {
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (response.ok) {
        const data = await response.json();
        setDocuments(data);
      }
    } catch (error) {
      console.error("Failed to fetch documents:", error);
    } finally {
      setIsLoading(false);
    }
  };

  // Published status against the active widget key (Admin / Developer only).
  // Loaded once per visit; it does not change while documents are processing.
  const fetchPublishedDocuments = async () => {
    const token = localStorage.getItem("token");
    if (!token || !canManageKeys(currentUser)) return;
    try {
      const keysRes = await fetch(`${API_BASE_URL}/api/keys/widget`, {
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (!keysRes.ok) return;
      const keys = await keysRes.json();
      if (!keys || keys.length === 0) return;
      const pubRes = await fetch(`${API_BASE_URL}/api/keys/widget/${keys[0].id}/documents`, {
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (pubRes.ok) {
        const pubData = await pubRes.json();
        const ids = Array.isArray(pubData)
          ? pubData.map((d: any) => (typeof d === "number" ? d : d.id))
          : (pubData?.published_document_ids || []);
        setPublishedDocIds(ids);
      }
    } catch (error) {
      console.error("Failed to fetch published documents:", error);
    }
  };

  useEffect(() => {
    fetchDocuments();
  }, []);

  const userCanManageKeys = canManageKeys(currentUser);
  useEffect(() => {
    if (userCanManageKeys) fetchPublishedDocuments();
  }, [userCanManageKeys]);

  // M5: poll only while some document is still being ingested.
  const anyInProgress = hasDocumentsInProgress(documents);
  useEffect(() => {
    if (!anyInProgress) return;
    const interval = setInterval(fetchDocuments, DOCUMENT_POLL_INTERVAL_MS);
    return () => clearInterval(interval);
  }, [anyInProgress]);

  const handleDelete = async () => {
    if (!docToDelete) return;
    const token = localStorage.getItem("token");
    if (!token) return;

    setIsDeletingDoc(true);
    try {
      const response = await fetch(`${API_BASE_URL}/api/documents/${docToDelete.id}`, {
        method: "DELETE",
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (response.ok) {
        toast.success("Document deleted successfully");
        setDocToDelete(null);
        fetchDocuments();
      } else {
        toast.error("Failed to delete document");
      }
    } catch (error) {
      console.error("Failed to delete document:", error);
      toast.error("Failed to delete document");
    } finally {
      setIsDeletingDoc(false);
    }
  };

  const handleReindex = async (docId: number) => {
    const token = localStorage.getItem("token");
    if (!token) return;

    try {
      const response = await fetch(`${API_BASE_URL}/api/documents/${docId}/reindex`, {
        method: "POST",
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (response.ok) {
        toast.success("Document re-indexing triggered");
        fetchDocuments();
      } else {
        toast.error("Failed to re-index document");
      }
    } catch (error) {
      console.error("Failed to re-index document:", error);
      toast.error("Failed to re-index document");
    }
  };

  const handleRetryIngestion = async (id: number) => {
    const token = localStorage.getItem("token");
    if (!token) return;

    try {
      const response = await fetch(`${API_BASE_URL}/api/documents/${id}/retry`, {
        method: "POST",
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (response.ok) {
        toast.success("Ingestion retry initiated");
        fetchDocuments();
      } else {
        const err = await response.json().catch(() => ({}));
        toast.error(err.detail || "Failed to retry ingestion");
      }
    } catch (error) {
      console.error("Failed to retry ingestion:", error);
      toast.error("Failed to retry ingestion");
    }
  };

  const fetchDocumentChunks = async (document: any) => {
    setSelectedDocument(document);
    setDocumentChunks([]);
    setIsChunksLoading(true);
    
    const token = localStorage.getItem("token");
    if (!token) return;

    try {
      const response = await fetch(`${API_BASE_URL}/api/documents/${document.id}/chunks`, {
        headers: { "Authorization": `Bearer ${token}` }
      });
      if (response.ok) {
        const data = await response.json();
        setDocumentChunks(data.chunks);
      }
    } catch (error) {
      console.error("Failed to fetch chunks:", error);
    } finally {
      setIsChunksLoading(false);
    }
  };

  const getStatusIcon = (status: string) => {
    switch (status) {
      case "Completed":
        return <CheckCircle2 className="w-4 h-4 text-green-500" />;
      case "Processing":
        return <Clock className="w-4 h-4 text-yellow-500 animate-spin" />;
      case "Failed":
        return <AlertCircle className="w-4 h-4 text-red-500" />;
      default:
        return null;
    }
  };

  const getStatusBadge = (status: string) => {
    const variants: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
      Completed: "default",
      Processing: "secondary",
      Failed: "destructive",
    };
    return (
      <Badge variant={variants[status] || "outline"} className="gap-1">
        {getStatusIcon(status)}
        {status}
      </Badge>
    );
  };

  const renderStatusCell = (doc: any) => {
    if (isDocumentInProgress(doc)) {
      const percent = Math.round((doc.progress || 0) * 100);
      const step = doc.progress_step || "processing";
      return (
        <div className="flex flex-col gap-1 min-w-[130px]">
          <div className="flex items-center justify-between text-xs">
            <span className="capitalize text-yellow-700 font-medium">{step}</span>
            <span className="text-xs font-semibold text-yellow-700">{percent}%</span>
          </div>
          <Progress value={percent} className="h-2 bg-yellow-100 [&>[data-slot=progress-indicator]]:bg-yellow-500 flex-1" />
        </div>
      );
    }
    return getStatusBadge(doc.status);
  };

  const filteredDocuments = documents.filter(doc =>
    doc.name.toLowerCase().includes(searchQuery.toLowerCase())
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold">Knowledge Base</h1>
        <p className="text-muted-foreground mt-1">
          Upload and manage documents for AI-powered semantic search
        </p>
      </div>

      {/* Overview Cards */}
      <div className="grid md:grid-cols-4 gap-4">
        <Card>
          <CardContent className="p-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm text-muted-foreground mb-1">Total Documents</p>
                <p className="text-2xl font-bold">{documents.length}</p>
              </div>
              <div className="w-12 h-12 rounded-lg bg-blue-100 flex items-center justify-center">
                <FileText className="w-6 h-6 text-blue-600" />
              </div>
            </div>
            <p className="text-xs text-green-600 mt-2">total files</p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm text-muted-foreground mb-1">Total Embeddings</p>
                <p className="text-2xl font-bold">
                  {documents.reduce((acc, curr) => acc + (curr.embeddings_count || 0), 0).toLocaleString()}
                </p>
              </div>
              <div className="w-12 h-12 rounded-lg bg-purple-100 flex items-center justify-center">
                <Search className="w-6 h-6 text-purple-600" />
              </div>
            </div>
            <p className="text-xs text-muted-foreground mt-2">Vector database</p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm text-muted-foreground mb-1">Storage Used</p>
                <p className="text-2xl font-bold">
                  {(documents.reduce((acc, curr) => acc + (curr.size || 0), 0) / 1024 / 1024).toFixed(2)} MB
                </p>
              </div>
              <div className="w-12 h-12 rounded-lg bg-green-100 flex items-center justify-center">
                <FileText className="w-6 h-6 text-green-600" />
              </div>
            </div>
            <p className="text-xs text-muted-foreground mt-2">of 5 GB limit</p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-6">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm text-muted-foreground mb-1">Indexing Status</p>
                <p className="text-2xl font-bold">
                  {documents.filter(d => d.status === "Completed").length} / {documents.length}
                </p>
              </div>
              <div className="w-12 h-12 rounded-lg bg-yellow-100 flex items-center justify-center">
                <RefreshCw className="w-6 h-6 text-yellow-600" />
              </div>
            </div>
            <p className="text-xs text-muted-foreground mt-2">
              {documents.filter(d => d.status === "Processing").length} processing
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Documents Table */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle>Documents</CardTitle>
            <div className="flex items-center gap-3">
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
                <Input
                  placeholder="Search documents..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="pl-9 w-64"
                />
              </div>
              <Button variant="outline" className="gap-2" onClick={() => setIsTestQueryOpen(true)}>
                <Search className="w-4 h-4" />
                Test AI Query
              </Button>
              {userCanManageSources && (
                <Link to="/dashboard/upload-documents">
                  <Button className="gap-2">
                    <Plus className="w-4 h-4" />
                    Upload Documents
                  </Button>
                </Link>
              )}
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>File Name</TableHead>
                <TableHead>Type</TableHead>
                <TableHead>Upload Date</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Size</TableHead>
                <TableHead className="hidden xl:table-cell">Embeddings</TableHead>
                <TableHead className="w-12"></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filteredDocuments.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={7} className="text-center py-10 text-muted-foreground">
                    {searchQuery.trim()
                      ? `No documents match "${searchQuery}".`
                      : "No documents uploaded yet. Upload a PDF or text file to build your knowledge base."}
                  </TableCell>
                </TableRow>
              ) : (
                filteredDocuments.map((doc) => (
                <TableRow key={doc.id}>
                  {/* w-full + max-w-0: the name column takes the space left over and
                      truncates, so the table fits its card instead of scrolling sideways. */}
                  <TableCell className="font-medium w-full max-w-0">
                    <div className="min-w-0">
                      <div className="flex min-w-0 items-center gap-2">
                        <FileText className="w-4 h-4 text-muted-foreground shrink-0" />
                        <span className="min-w-0 truncate" title={doc.name}>{doc.name}</span>
                        {publishedDocIds.includes(doc.id) ? (
                          <Badge variant="outline" className="shrink-0 text-[10px] py-0 px-1.5 bg-primary/10 text-primary border-primary/30">
                            Widget Published
                          </Badge>
                        ) : (
                          <Badge variant="outline" className="shrink-0 text-[10px] py-0 px-1.5 bg-muted text-muted-foreground border-border">
                            Private
                          </Badge>
                        )}
                      </div>
                      {doc.status === "Failed" && doc.error_message && (
                        <p className="text-xs text-red-500 font-normal mt-0.5 truncate" title={doc.error_message}>
                          Error: {doc.error_message}
                        </p>
                      )}
                    </div>
                  </TableCell>
                  <TableCell>
                    <Badge variant="outline">{doc.file_type}</Badge>
                  </TableCell>
                  <TableCell className="text-muted-foreground">
                    {new Date(doc.created_at).toLocaleDateString()}
                  </TableCell>
                  <TableCell>{renderStatusCell(doc)}</TableCell>
                  <TableCell className="text-muted-foreground">
                    {(doc.size / 1024).toFixed(1)} KB
                  </TableCell>
                  <TableCell className="hidden xl:table-cell text-muted-foreground">
                    {(doc.embeddings_count || 0).toLocaleString()}
                  </TableCell>
                  <TableCell>
                    <div className="flex items-center justify-end gap-2">
                      {userCanManageSources && doc.status === "Failed" && (
                        <Button 
                          variant="outline" 
                          size="sm" 
                          className="text-amber-600 border-amber-200 hover:bg-amber-50 h-8 gap-1 text-xs"
                          onClick={() => handleRetryIngestion(doc.id)}
                          title="Retry Ingestion"
                        >
                          <RefreshCw className="w-3.5 h-3.5" />
                          Retry
                        </Button>
                      )}
                      {userCanManageSources && (
                        <Button 
                          variant="ghost" 
                          size="icon" 
                          className="text-red-500 hover:text-red-600 hover:bg-red-500/10"
                          onClick={() => setDocToDelete(doc)}
                          aria-label={`Delete ${doc.name}`}
                          title="Delete Document"
                        >
                          <Trash2 className="w-4 h-4" />
                        </Button>
                      )}
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button variant="ghost" size="icon" aria-label={`Actions for ${doc.name}`}>
                            <MoreVertical className="w-4 h-4" />
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end">
                          <DropdownMenuItem onClick={() => fetchDocumentChunks(doc)}>
                            <Eye className="w-4 h-4 mr-2" />
                            View Embeddings
                          </DropdownMenuItem>
                          <DropdownMenuItem onClick={() => setSelectedStatsDocument(doc)}>
                            <Info className="w-4 h-4 mr-2" />
                            View Details
                          </DropdownMenuItem>
                          {userCanManageSources && doc.status === "Failed" && (
                            <DropdownMenuItem onClick={() => handleRetryIngestion(doc.id)}>
                              <RefreshCw className="w-4 h-4 mr-2 text-amber-600" />
                              Retry Ingestion
                            </DropdownMenuItem>
                          )}
                          {userCanManageSources && (
                            <DropdownMenuItem onClick={() => handleReindex(doc.id)}>
                              <RefreshCw className="w-4 h-4 mr-2" />
                              Re-index
                            </DropdownMenuItem>
                          )}
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </div>
                  </TableCell>
                </TableRow>
              ))
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {/* View Embeddings Dialog */}
      <Dialog open={!!selectedDocument} onOpenChange={(open) => !open && setSelectedDocument(null)}>
        <DialogContent className="max-w-3xl">
          <DialogHeader>
            <DialogTitle>Document Embeddings</DialogTitle>
            <DialogDescription>
              Viewing the semantic chunks extracted from {selectedDocument?.name}
            </DialogDescription>
          </DialogHeader>
          
          <div className="mt-4">
            {isChunksLoading ? (
              <div className="flex items-center justify-center p-8">
                <RefreshCw className="w-6 h-6 text-blue-600 animate-spin" />
              </div>
            ) : documentChunks.length === 0 ? (
              <div className="text-center p-8 text-muted-foreground">
                No embeddings found. This document may still be processing or failed to vectorize.
              </div>
            ) : (
              <ScrollArea className="h-[400px] rounded-md border p-4">
                <div className="space-y-4">
                  {documentChunks.map((chunk, index) => (
                    <div key={chunk.id} className="p-4 bg-muted/40 rounded-lg border border-border">
                      <div className="flex items-center justify-between mb-2">
                        <Badge variant="secondary">Chunk {index + 1}</Badge>
                        <span className="text-xs text-muted-foreground font-mono" title={chunk.id}>
                          {chunk.id.toString().substring(0, 8)}...
                        </span>
                      </div>
                      <p className="text-sm text-foreground whitespace-pre-wrap">
                        {chunk.content}
                      </p>
                    </div>
                  ))}
                </div>
              </ScrollArea>
            )}
          </div>
        </DialogContent>
      </Dialog>

      {/* Test AI Query Dialog */}
      <Dialog open={isTestQueryOpen} onOpenChange={setIsTestQueryOpen}>
        <DialogContent className="max-w-3xl max-h-[85vh] overflow-y-auto bg-card text-card-foreground border-border">
          <DialogHeader>
            <DialogTitle>Test AI Knowledge Base</DialogTitle>
            <DialogDescription>
              Ask a question to see how the AI retrieves relevant chunks from your documents.
            </DialogDescription>
          </DialogHeader>
          
          <div className="mt-4 space-y-4">
            {/* Search Filter Panel */}
            <div className="bg-muted/40 border border-border rounded-lg p-4 space-y-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-foreground uppercase tracking-wider flex items-center gap-1.5">
                  <Filter className="w-3.5 h-3.5 text-muted-foreground" /> Search Filters
                </span>
                <div className="flex items-center gap-2">
                  <Label htmlFor="search-mode-switch" className="text-xs text-muted-foreground cursor-pointer font-medium">
                    {searchMode === "hybrid" ? "Hybrid (BM25 + FAISS)" : "Semantic Only (FAISS)"}
                  </Label>
                  <Switch
                    id="search-mode-switch"
                    checked={searchMode === "hybrid"}
                    onCheckedChange={(checked) => setSearchMode(checked ? "hybrid" : "semantic")}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-1 border-t border-border">
                {/* Document Multi-select */}
                <div className="space-y-1.5">
                  <Label className="text-xs font-medium text-foreground">Filter Documents</Label>
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <Button variant="outline" size="sm" className="w-full justify-between text-xs bg-card">
                        <span className="truncate">
                          {selectedDocIds.length === 0
                            ? "All Documents"
                            : `${selectedDocIds.length} Document(s)`}
                        </span>
                        <ChevronDown className="w-3.5 h-3.5 ml-1 flex-shrink-0 text-muted-foreground" />
                      </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="start" className="w-64 max-h-56 overflow-y-auto p-2">
                      <div className="text-xs font-semibold text-muted-foreground mb-2 px-1">Select Documents</div>
                      {documents.length === 0 ? (
                        <div className="text-xs text-muted-foreground p-2">No documents uploaded</div>
                      ) : (
                        documents.map((doc) => (
                          <label
                            key={doc.id}
                            className="flex items-center gap-2 p-1.5 text-xs hover:bg-muted/60 rounded cursor-pointer"
                          >
                            <Checkbox
                              checked={selectedDocIds.includes(doc.id)}
                              onCheckedChange={(checked) => {
                                if (checked) {
                                  setSelectedDocIds(prev => [...prev, doc.id]);
                                } else {
                                  setSelectedDocIds(prev => prev.filter(id => id !== doc.id));
                                }
                              }}
                            />
                            <span className="truncate font-medium text-foreground">{doc.name}</span>
                          </label>
                        ))
                      )}
                    </DropdownMenuContent>
                  </DropdownMenu>
                </div>

                {/* Content Type Toggles */}
                <div className="space-y-1.5 min-w-0">
                  <Label className="text-xs font-medium text-foreground">Content Types</Label>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 pt-1">
                    <label className="flex items-center gap-1.5 text-xs text-foreground cursor-pointer">
                      <Checkbox
                        checked={selectedContentTypes.includes("text")}
                        onCheckedChange={(checked) => {
                          if (checked) setSelectedContentTypes(prev => [...prev, "text"]);
                          else setSelectedContentTypes(prev => prev.filter(t => t !== "text"));
                        }}
                      />
                      📄 Text
                    </label>
                    <label className="flex items-center gap-1.5 text-xs text-foreground cursor-pointer">
                      <Checkbox
                        checked={selectedContentTypes.includes("table")}
                        onCheckedChange={(checked) => {
                          if (checked) setSelectedContentTypes(prev => [...prev, "table"]);
                          else setSelectedContentTypes(prev => prev.filter(t => t !== "table"));
                        }}
                      />
                      📊 Table
                    </label>
                    <label className="flex items-center gap-1.5 text-xs text-foreground cursor-pointer">
                      <Checkbox
                        checked={selectedContentTypes.includes("image")}
                        onCheckedChange={(checked) => {
                          if (checked) setSelectedContentTypes(prev => [...prev, "image"]);
                          else setSelectedContentTypes(prev => prev.filter(t => t !== "image"));
                        }}
                      />
                      🖼️ Image
                    </label>
                  </div>
                </div>

                {/* Page Range */}
                <div className="space-y-1.5 min-w-0">
                  <Label className="text-xs font-medium text-foreground">Page Range</Label>
                  <div className="flex items-center gap-2">
                    <Input
                      type="number"
                      placeholder="Min"
                      value={minPage}
                      onChange={(e) => setMinPage(e.target.value)}
                      className="h-8 text-xs bg-card"
                      min={1}
                    />
                    <span className="text-xs text-muted-foreground">-</span>
                    <Input
                      type="number"
                      placeholder="Max"
                      value={maxPage}
                      onChange={(e) => setMaxPage(e.target.value)}
                      className="h-8 text-xs bg-card"
                      min={1}
                    />
                  </div>
                </div>
              </div>
            </div>

            {/* Query Input */}
            <div className="flex gap-2">
              <Input
                placeholder="E.g., What is the main objective of the project?"
                value={testQuery}
                onChange={(e) => setTestQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && handleTestQuery()}
              />
              <Button onClick={handleTestQuery} disabled={isTestingQuery || !testQuery.trim()}>
                {isTestingQuery ? <RefreshCw className="w-4 h-4 animate-spin" /> : "Search"}
              </Button>
            </div>

            <div className="mt-4 space-y-4">
              {isTestingQuery ? (
                <div className="flex items-center justify-center p-8">
                  <RefreshCw className="w-6 h-6 text-blue-600 animate-spin" />
                </div>
              ) : (
                <>
                  {testAnswer && (
                    <Card className="border-primary/30 bg-primary/10 shadow-sm">
                      <CardHeader className="pb-2 pt-4 px-5">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <Sparkles className="w-5 h-5 text-primary" />
                            <CardTitle className="text-base font-semibold text-foreground">
                              AI Synthesized Answer
                            </CardTitle>
                          </div>
                          <Badge variant="outline" className="bg-primary/15 text-primary border-primary/30 text-xs font-medium gap-1">
                            <Bot className="w-3.5 h-3.5" />
                            AI Grounded Synthesis
                          </Badge>
                        </div>
                      </CardHeader>
                      <CardContent className="px-5 pb-4">
                        <p className="text-sm text-foreground leading-relaxed whitespace-pre-wrap">
                          {testAnswer}
                        </p>
                      </CardContent>
                    </Card>
                  )}

                  {testResults.length > 0 ? (
                    <div>
                      <h4 className="text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-2">
                        Source Document Chunks ({testResults.length} matches via {searchMode === "hybrid" ? "Hybrid Search" : "Semantic Search"})
                      </h4>
                      <ScrollArea className="h-[260px] rounded-md border p-4">
                        <div className="space-y-4">
                          {testResults.map((result, index) => (
                            <div key={index} className="p-4 bg-muted/40 rounded-lg border border-border">
                              <div className="flex items-center justify-between mb-2 flex-wrap gap-2">
                                <div className="flex items-center gap-2 flex-wrap">
                                  <Badge variant="default" className="bg-blue-600 text-white">Match #{index + 1}</Badge>
                                  <Badge variant="outline" className="capitalize text-xs">
                                    {result.metadata?.content_type || "text"}
                                  </Badge>
                                  <span className="text-xs text-muted-foreground flex items-center gap-1 font-medium">
                                    <FileText className="w-3 h-3" />
                                    {result.metadata?.source || "Unknown Document"}
                                    {result.metadata?.page_number ? ` (p. ${result.metadata.page_number})` : ""}
                                  </span>
                                </div>
                                <span className="text-xs font-mono bg-card text-foreground px-2 py-1 rounded border border-border">
                                  Score: {result.score ? result.score.toFixed(4) : "N/A"}
                                </span>
                              </div>
                              <p className="text-sm text-foreground whitespace-pre-wrap mt-3 pl-2 border-l-2 border-primary/40">
                                {result.content}
                              </p>
                            </div>
                          ))}
                        </div>
                      </ScrollArea>
                    </div>
                  ) : testQuery && !isTestingQuery && !testAnswer ? (
                    <div className="text-center p-8 text-muted-foreground border rounded-md">
                      No matching results found. Try asking something else or adjusting your filters.
                    </div>
                  ) : null}
                </>
              )}
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* View Details Dialog */}
      <Dialog open={!!selectedStatsDocument} onOpenChange={(open) => !open && setSelectedStatsDocument(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Document Details</DialogTitle>
            <DialogDescription>
              Detailed statistics and metadata for {selectedStatsDocument?.name}
            </DialogDescription>
          </DialogHeader>
          
          <div className="mt-4 space-y-4">
            <div className="grid grid-cols-2 gap-4">
              <div className="p-4 bg-muted/40 rounded-lg border border-border">
                <p className="text-sm text-muted-foreground mb-1">File Type</p>
                <p className="font-medium">{selectedStatsDocument?.file_type}</p>
              </div>
              <div className="p-4 bg-muted/40 rounded-lg border border-border">
                <p className="text-sm text-muted-foreground mb-1">File Size</p>
                <p className="font-medium">
                  {selectedStatsDocument ? (selectedStatsDocument.size / 1024).toFixed(2) : 0} KB
                </p>
              </div>
              <div className="p-4 bg-muted/40 rounded-lg border border-border">
                <p className="text-sm text-muted-foreground mb-1">Total Pages</p>
                <p className="font-medium">{selectedStatsDocument?.total_pages || 0}</p>
              </div>
              <div className="p-4 bg-muted/40 rounded-lg border border-border">
                <p className="text-sm text-muted-foreground mb-1">Visual Vision Pages</p>
                <p className="font-medium">{selectedStatsDocument?.visual_pages || 0}</p>
              </div>
              <div className="p-4 bg-muted/40 rounded-lg border border-border">
                <p className="text-sm text-muted-foreground mb-1">Total Tables</p>
                <p className="font-medium">{selectedStatsDocument?.table_count || 0}</p>
              </div>
              <div className="p-4 bg-muted/40 rounded-lg border border-border">
                <p className="text-sm text-muted-foreground mb-1">Total Images</p>
                <p className="font-medium">{selectedStatsDocument?.image_count || 0}</p>
              </div>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      <ConfirmActionDialog
        open={Boolean(docToDelete)}
        onOpenChange={(open) => !open && setDocToDelete(null)}
        title={`Delete document "${docToDelete?.name || ""}"?`}
        description="This permanently removes the document and its indexed FAISS vector embeddings from your knowledge base. This action cannot be undone."
        confirmLabel="Delete Document"
        loading={isDeletingDoc}
        onConfirm={handleDelete}
      />

    </div>
  );
}
