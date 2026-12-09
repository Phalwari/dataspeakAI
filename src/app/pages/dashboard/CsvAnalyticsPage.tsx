import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import { motion } from 'motion/react';
import {
  FileSpreadsheet, Sparkles, Brain, BarChart2, Upload as UploadIcon, Trash2, Loader2, Search,
  AlertTriangle, ArrowLeft, RefreshCw, Gauge, LineChart, Lightbulb, Clock, Rows3, Database, ChevronRight
} from 'lucide-react';
import { API_BASE_URL } from '../../config/api';
import { toast } from 'sonner';
import { useAnalytics } from '../../context/AnalyticsContext';
import DataSpeakDashboard from '../../components/templates/ECommerceTemplate';
import { ConfirmActionDialog } from '../../components/ConfirmActionDialog';
import { Button } from '../../components/ui/button';
import { Input } from '../../components/ui/input';
import { Skeleton } from '../../components/ui/skeleton';
import { datasetLoadErrorMessage } from './csvAnalytics';

const API_URL = `${API_BASE_URL}/api`;
const ACCEPTED_EXTENSIONS = ['csv', 'xlsx', 'xls'];

const pageVariants = {
  initial: { opacity: 0, y: 12 },
  animate: { opacity: 1, y: 0, transition: { duration: 0.3 } },
};

export function formatDatasetSize(fileSize: string | number | null | undefined): string {
  if (fileSize == null || fileSize === '') {
    return 'Auto Size';
  }
  if (typeof fileSize === 'number') {
    return Number.isFinite(fileSize) && fileSize > 0
      ? `${Math.max(1, Math.round(fileSize / 1024))} KB`
      : 'Auto Size';
  }
  const trimmed = String(fileSize).trim();
  if (!trimmed) {
    return 'Auto Size';
  }
  if (/^\d+(\.\d+)?$/.test(trimmed)) {
    const numeric = Number(trimmed);
    return Number.isFinite(numeric) && numeric > 0
      ? `${Math.max(1, Math.round(numeric / 1024))} KB`
      : 'Auto Size';
  }
  return trimmed;
}

/** "2026-12-09T21:44:50" -> "9 Dec 2026"; anything unparseable is returned trimmed. */
export function formatDatasetDate(value: string | null | undefined): string {
  if (!value) return '';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value).split('T')[0];
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}

/** Rows · columns · size · date, skipping parts the server did not send. */
export function datasetMetaLine(ds: any): string {
  const parts: string[] = [];
  if (Number(ds?.row_count) > 0) parts.push(`${Number(ds.row_count).toLocaleString()} rows`);
  if (Array.isArray(ds?.columns) && ds.columns.length) parts.push(`${ds.columns.length} columns`);
  const size = formatDatasetSize(ds?.file_size);
  if (size !== 'Auto Size') parts.push(size);
  const date = formatDatasetDate(ds?.created_at);
  if (date) parts.push(date);
  return parts.join(' · ');
}

function fileTypeOf(ds: any): string {
  const fromName = String(ds?.name || '').split('.').pop()?.toLowerCase() || '';
  const t = String(ds?.file_type || fromName).toLowerCase();
  return t === 'xls' || t === 'xlsx' ? 'XLSX' : 'CSV';
}

const PIPELINE_STEPS = [
  { icon: FileSpreadsheet, label: 'Read and clean the rows' },
  { icon: Gauge, label: 'Profile every column' },
  { icon: Brain, label: 'Train and compare prediction models' },
  { icon: LineChart, label: 'Pick key metrics and charts' },
  { icon: Lightbulb, label: 'Write AI insights' },
];

const OUTPUTS = [
  { icon: Gauge, title: 'Key metrics', text: 'Averages and totals for the columns that matter' },
  { icon: BarChart2, title: 'Charts', text: 'Chosen for the shape of your data' },
  { icon: Brain, title: 'Prediction model', text: 'Best model, its score and top drivers' },
  { icon: Sparkles, title: 'AI insights', text: 'Plain-language findings and next steps' },
];

type LoadError = { status: number | null; message: string; dataset: { id: any; name: string } };

export function CsvAnalyticsPage() {
  const token = localStorage.getItem('token') || localStorage.getItem('access_token') || '';
  const {
    selectedDatasetId, setSelectedDatasetId,
    rawData, setRawData,
    mlData, setMlData,
    filename, setFilename,
    resetAnalytics
  } = useAnalytics();

  const [datasets, setDatasets] = useState<any[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [query, setQuery] = useState('');

  // Workflow & Upload states
  const [loading, setLoading] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [loadError, setLoadError] = useState<LoadError | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [isDragging, setIsDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  const fetchDatasets = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/files/datasets`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      if (res.ok) {
        const data = await res.json();
        setDatasets(Array.isArray(data) ? data : []);
      } else {
        toast.error('Could not load your datasets.');
      }
    } catch (e) {
      console.error(e);
      toast.error('Could not reach the server to load datasets.');
    } finally {
      setListLoading(false);
    }
  }, [token]);

  useEffect(() => {
    fetchDatasets();
  }, [fetchDatasets]);

  useEffect(() => () => abortRef.current?.abort(), []);

  // Elapsed-time counter while an analysis runs.
  useEffect(() => {
    if (!loading) return undefined;
    setElapsed(0);
    const started = Date.now();
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [loading]);

  const handleSelectDataset = async (ds: any, forceRefresh = false) => {
    // If same dataset is already loaded in context and no forced refresh, display instantly
    if (!forceRefresh && selectedDatasetId === ds.id && mlData) {
      return;
    }

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoadError(null);
    if (selectedDatasetId !== ds.id) {
      // Never show the previous dataset's analysis under a new name.
      setMlData(null);
      setRawData([]);
    }
    setSelectedDatasetId(ds.id);
    setFilename(ds.name);
    setLoading(true);

    try {
      // Run both requests in parallel for speed
      const mlUrl = forceRefresh
        ? `${API_URL}/file-insights/ml-analysis/${ds.id}?refresh=true`
        : `${API_URL}/file-insights/ml-analysis/${ds.id}`;

      const [rowsRes, mlRes] = await Promise.all([
        fetch(`${API_URL}/files/${ds.id}/data?limit=500`, {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
        }).catch(() => null),
        fetch(mlUrl, {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
        })
      ]);

      // ML data is required — rows are optional (used for filter interactivity)
      if (mlRes.ok) {
        const ml = await mlRes.json();
        setMlData(ml);

        // Load raw rows if available (enables live filter recomputation)
        if (rowsRes && rowsRes.ok) {
          const rows = await rowsRes.json();
          setRawData(Array.isArray(rows) ? rows : []);
        } else {
          // Fallback: use sample_rows from the pipeline profile
          setRawData(ml?.df_stats?.sample_rows || []);
        }
      } else {
        setMlData(null);
        setLoadError({ status: mlRes.status, message: datasetLoadErrorMessage(mlRes.status), dataset: { id: ds.id, name: ds.name } });
      }
    } catch (err: any) {
      if (err?.name === 'AbortError') return;
      console.error('Error fetching dataset rows / ML insights:', err);
      setMlData(null);
      setLoadError({ status: null, message: datasetLoadErrorMessage(null), dataset: { id: ds.id, name: ds.name } });
    } finally {
      if (abortRef.current === controller) setLoading(false);
    }
  };

  const backToDatasets = () => {
    abortRef.current?.abort();
    setLoading(false);
    setLoadError(null);
    resetAnalytics();
  };

  // Drag & Drop / File Upload handlers
  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = () => {
    setIsDragging(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) uploadFile(file);
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) uploadFile(file);
    e.target.value = '';
  };

  const uploadFile = async (file: File) => {
    const ext = file.name.split('.').pop()?.toLowerCase() || '';
    if (!ACCEPTED_EXTENSIONS.includes(ext)) {
      toast.error("Please upload a CSV or Excel file (.csv, .xlsx, .xls).");
      return;
    }

    setUploading(true);
    setUploadProgress(5);
    const formData = new FormData();
    formData.append('file', file);

    try {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `${API_URL}/files/upload-dataset`, true);
      xhr.setRequestHeader('Authorization', `Bearer ${token}`);

      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) {
          const pct = Math.round((e.loaded / e.total) * 100);
          setUploadProgress(pct);
        }
      };

      xhr.onload = async () => {
        if (xhr.status === 200 || xhr.status === 201) {
          const uploadedDs = JSON.parse(xhr.responseText);
          toast.success(`${file.name} uploaded. Starting the analysis…`);
          await fetchDatasets();
          // Force refresh=true for newly uploaded files to bypass any stale cached analysis
          handleSelectDataset(uploadedDs, true);
        } else {
          let detail = '';
          try { detail = JSON.parse(xhr.responseText)?.detail; } catch { /* not JSON */ }
          toast.error(typeof detail === 'string' && detail ? detail : datasetLoadErrorMessage(xhr.status));
        }
        setUploading(false);
        setUploadProgress(0);
      };

      xhr.onerror = () => {
        toast.error("Upload failed because of a network error.");
        setUploading(false);
        setUploadProgress(0);
      };

      xhr.send(formData);
    } catch (err) {
      console.error(err);
      setUploading(false);
      setUploadProgress(0);
    }
  };

  const [datasetToDelete, setDatasetToDelete] = useState<any>(null);
  const [isDeletingDataset, setIsDeletingDataset] = useState(false);

  const handleDeleteDataset = (e: React.MouseEvent, id: any) => {
    e.stopPropagation(); // prevent select action
    setDatasetToDelete(id);
  };

  const executeDeleteDataset = async () => {
    if (!datasetToDelete) return;
    setIsDeletingDataset(true);

    try {
      const res = await fetch(`${API_URL}/files/datasets/${datasetToDelete}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` }
      });
      if (res.ok) {
        toast.success('Dataset deleted');
        fetchDatasets();
        if (selectedDatasetId === datasetToDelete) {
          setSelectedDatasetId('');
          setRawData([]);
          setMlData(null);
          setFilename('');
        }
        setDatasetToDelete(null);
      } else {
        toast.error('Failed to delete dataset');
      }
    } catch (err) {
      console.error(err);
      toast.error('Failed to delete dataset');
    } finally {
      setIsDeletingDataset(false);
    }
  };

  const filteredDatasets = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q ? datasets.filter((d) => String(d.name || '').toLowerCase().includes(q)) : datasets;
  }, [datasets, query]);

  const totalRows = datasets.reduce((sum, d) => sum + (Number(d.row_count) || 0), 0);
  const latest = datasets
    .map((d) => d.created_at)
    .filter(Boolean)
    .sort()
    .pop();
  const deletingName = datasets.find((d) => d.id === datasetToDelete)?.name;

  let content: React.ReactNode;

  if (loadError) {
    content = (
      <motion.div variants={pageVariants} initial="initial" animate="animate" className="mx-auto flex min-h-[460px] max-w-lg items-center">
        <div className="w-full rounded-2xl border border-border bg-card p-8 text-center shadow-sm">
          <span className="mx-auto mb-4 inline-flex size-12 items-center justify-center rounded-xl bg-amber-500/10 text-amber-600 dark:text-amber-400">
            <AlertTriangle className="size-6" />
          </span>
          <h2 className="text-lg font-semibold text-foreground">Could not open {loadError.dataset.name}</h2>
          <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{loadError.message}</p>
          <div className="mt-6 flex flex-wrap justify-center gap-2">
            <Button variant="outline" onClick={backToDatasets}>
              <ArrowLeft className="size-4" /> All datasets
            </Button>
            {loadError.status !== 404 && (
              <Button onClick={() => handleSelectDataset(loadError.dataset, true)}>
                <RefreshCw className="size-4" /> Try again
              </Button>
            )}
          </div>
        </div>
      </motion.div>
    );
  } else if (selectedDatasetId && loading) {
    content = (
      <motion.div variants={pageVariants} initial="initial" animate="animate" className="mx-auto flex min-h-[520px] max-w-xl items-center" role="status" aria-live="polite">
        <div className="w-full rounded-2xl border border-border bg-card p-8 shadow-sm">
          <div className="flex items-start gap-4">
            <span className="inline-flex size-12 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
              <Brain className="size-6" />
            </span>
            <div className="min-w-0">
              <h2 className="text-lg font-semibold text-foreground">Analysing your data</h2>
              <p className="truncate text-sm text-muted-foreground" title={filename}>{filename}</p>
            </div>
            <span className="ml-auto inline-flex items-center gap-1.5 rounded-full bg-muted px-2.5 py-1 text-xs tabular-nums text-muted-foreground">
              <Clock className="size-3.5" /> {Math.floor(elapsed / 60)}:{String(elapsed % 60).padStart(2, '0')}
            </span>
          </div>

          <div className="mt-6 h-1.5 overflow-hidden rounded-full bg-muted">
            <div className="csv-indeterminate h-full w-1/3 rounded-full bg-primary" />
          </div>

          <p className="mt-6 text-xs font-semibold uppercase tracking-wide text-muted-foreground">What happens now</p>
          <ul className="mt-3 space-y-2.5">
            {PIPELINE_STEPS.map(({ icon: Icon, label }) => (
              <li key={label} className="flex items-center gap-3 text-sm text-foreground">
                <span className="inline-flex size-7 items-center justify-center rounded-lg bg-muted text-muted-foreground">
                  <Icon className="size-3.5" />
                </span>
                {label}
              </li>
            ))}
          </ul>

          <p className="mt-6 text-xs leading-relaxed text-muted-foreground">
            A new file usually takes one to three minutes; files you have opened before load in seconds.
            {elapsed >= 60 ? ' Still working: large files take longer.' : ''}
          </p>
          <div className="mt-5 flex justify-end">
            <Button variant="ghost" size="sm" onClick={backToDatasets}>Cancel</Button>
          </div>
        </div>
      </motion.div>
    );
  } else if (selectedDatasetId && mlData) {
    content = (
      <DataSpeakDashboard
        templateName={filename || "Analytics Dashboard"}
        usingSampleData={false}
        mlData={mlData}
        data={rawData}
        onRefresh={() => {
          // Force fresh analysis bypassing cache
          if (selectedDatasetId && filename) {
            handleSelectDataset({ id: selectedDatasetId, name: filename }, true);
          }
        }}
        onBack={backToDatasets}
      />
    );
  } else {
    content = (
      <motion.div variants={pageVariants} initial="initial" animate="animate" className="mx-auto w-full max-w-[1440px] space-y-5">
        <header className="premium-page-header">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
            <div>
              <h1 className="text-2xl font-semibold tracking-tight text-foreground">CSV Analytics</h1>
              <p className="mt-1 max-w-2xl text-sm text-muted-foreground">
                Upload a spreadsheet and get key metrics, charts, a prediction model and AI insights in one dashboard.
              </p>
            </div>
            <dl className="grid grid-cols-3 gap-2 sm:gap-3">
              {[
                { icon: Database, label: 'Datasets', value: listLoading ? '—' : datasets.length.toLocaleString() },
                { icon: Rows3, label: 'Rows analysed', value: listLoading ? '—' : totalRows.toLocaleString() },
                { icon: Clock, label: 'Last upload', value: listLoading || !latest ? '—' : formatDatasetDate(latest) },
              ].map(({ icon: Icon, label, value }) => (
                <div key={label} className="min-w-[110px] rounded-xl border border-border bg-card px-3.5 py-2.5">
                  <dt className="flex items-center gap-1.5 text-[11px] text-muted-foreground"><Icon className="size-3.5" /> {label}</dt>
                  <dd className="mt-0.5 text-base font-semibold tabular-nums text-foreground">{value}</dd>
                </div>
              ))}
            </dl>
          </div>
        </header>

        <div className="csv-landing-grid">
          {/* Dataset library */}
          <section className="flex min-h-[420px] flex-col rounded-2xl border border-border bg-card p-5 shadow-sm">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-foreground">Your datasets</h2>
                <p className="text-xs text-muted-foreground">Open a file to see its dashboard</p>
              </div>
              {datasets.length > 0 && (
                <div className="relative w-full sm:w-64">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Search datasets"
                    aria-label="Search datasets"
                    className="h-9 pl-8"
                  />
                </div>
              )}
            </div>

            {listLoading ? (
              <div className="space-y-2.5">
                {[0, 1, 2].map((i) => <Skeleton key={i} className="h-[68px] w-full rounded-xl" />)}
              </div>
            ) : datasets.length === 0 ? (
              <div className="flex flex-1 flex-col items-center justify-center rounded-xl border border-dashed border-border p-8 text-center">
                <span className="mb-3 inline-flex size-11 items-center justify-center rounded-xl bg-muted text-muted-foreground">
                  <FileSpreadsheet className="size-5" />
                </span>
                <p className="text-sm font-medium text-foreground">No datasets yet</p>
                <p className="mt-1 max-w-xs text-xs text-muted-foreground">Upload a CSV or Excel file to create your first analytics dashboard.</p>
              </div>
            ) : filteredDatasets.length === 0 ? (
              <p className="py-10 text-center text-sm text-muted-foreground">No datasets match “{query}”.</p>
            ) : (
              <ul className="-mr-1 max-h-[460px] space-y-2 overflow-y-auto pr-1">
                {filteredDatasets.map((ds) => (
                  <li key={ds.id}>
                    <div
                      role="button"
                      tabIndex={0}
                      aria-label={`Open dataset ${ds.name}`}
                      onClick={() => handleSelectDataset(ds)}
                      onKeyDown={(e) => {
                        if ((e.key === 'Enter' || e.key === ' ') && e.target === e.currentTarget) {
                          e.preventDefault();
                          handleSelectDataset(ds);
                        }
                      }}
                      className="group flex cursor-pointer items-center gap-3 rounded-xl border border-border bg-card p-3.5 transition-colors hover:border-primary/40 hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <span className="relative inline-flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                        <FileSpreadsheet className="size-5" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <p className="truncate text-sm font-medium text-foreground" title={ds.name}>{ds.name}</p>
                          <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 text-[10px] font-semibold text-muted-foreground">{fileTypeOf(ds)}</span>
                        </div>
                        <p className="truncate text-xs text-muted-foreground">{datasetMetaLine(ds)}</p>
                      </div>
                      <button
                        type="button"
                        aria-label={`Delete dataset ${ds.name}`}
                        title="Delete dataset"
                        onClick={(e) => handleDeleteDataset(e, ds.id)}
                        className="inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-muted-foreground opacity-70 transition hover:bg-red-500/10 hover:text-red-600 group-hover:opacity-100 dark:hover:text-red-400"
                      >
                        <Trash2 className="size-4" />
                      </button>
                      <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-primary" />
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* Upload */}
          <section className="flex flex-col rounded-2xl border border-border bg-card p-5 shadow-sm">
            <div className="mb-4">
              <h2 className="text-sm font-semibold text-foreground">Upload a new dataset</h2>
              <p className="text-xs text-muted-foreground">CSV, XLSX or XLS, up to 25 MB</p>
            </div>
            <div
              role="button"
              tabIndex={0}
              aria-label="Upload a CSV or Excel file"
              className={`flex min-h-[220px] flex-1 cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed p-6 text-center transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                isDragging ? 'border-primary bg-primary/5' : 'border-border hover:border-primary/50 hover:bg-muted/40'
              }`}
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
              onClick={() => !uploading && fileInputRef.current?.click()}
              onKeyDown={(e) => {
                if ((e.key === 'Enter' || e.key === ' ') && !uploading) {
                  e.preventDefault();
                  fileInputRef.current?.click();
                }
              }}
            >
              <input
                type="file"
                ref={fileInputRef}
                onChange={handleFileChange}
                className="hidden"
                accept=".csv,.xlsx,.xls"
                data-testid="csv-file-input"
              />
              {uploading ? (
                <div className="w-full max-w-xs">
                  <Loader2 className="mx-auto mb-3 size-8 animate-spin text-primary" />
                  <p className="text-sm font-medium text-foreground">Uploading… {uploadProgress}%</p>
                  <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-muted">
                    <div className="h-full rounded-full bg-primary transition-[width] duration-150" style={{ width: `${uploadProgress}%` }} />
                  </div>
                </div>
              ) : (
                <>
                  <span className="mb-3 inline-flex size-12 items-center justify-center rounded-xl bg-primary/10 text-primary">
                    <UploadIcon className="size-6" />
                  </span>
                  <p className="text-sm font-medium text-foreground">
                    {isDragging ? 'Drop the file to upload' : 'Drag and drop a file here'}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">or</p>
                  <span className="mt-3 inline-flex h-8 items-center rounded-md bg-primary px-3 text-xs font-medium text-primary-foreground">
                    Browse files
                  </span>
                </>
              )}
            </div>

            <p className="mb-2.5 mt-5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">What you get</p>
            <ul className="grid gap-2.5 sm:grid-cols-2">
              {OUTPUTS.map(({ icon: Icon, title, text }) => (
                <li key={title} className="flex gap-2.5 rounded-lg bg-muted/50 p-2.5">
                  <Icon className="mt-0.5 size-4 shrink-0 text-primary" />
                  <span>
                    <span className="block text-xs font-medium text-foreground">{title}</span>
                    <span className="block text-[11px] leading-snug text-muted-foreground">{text}</span>
                  </span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </motion.div>
    );
  }

  return (
    <div className="premium-page min-h-full flex-1 bg-background px-4 py-6 text-foreground sm:px-6 lg:px-8">
      <style dangerouslySetInnerHTML={{ __html: `
        .csv-landing-grid {
          display: grid;
          grid-template-columns: minmax(0, 7fr) minmax(0, 5fr);
          gap: 1.25rem;
          align-items: stretch;
        }
        @media (max-width: 1024px) {
          .csv-landing-grid { grid-template-columns: minmax(0, 1fr); }
        }
        @keyframes csv-indeterminate {
          0% { transform: translateX(-100%); }
          100% { transform: translateX(300%); }
        }
        .csv-indeterminate { animation: csv-indeterminate 1.4s ease-in-out infinite; }
        @media (prefers-reduced-motion: reduce) {
          .csv-indeterminate { animation: none; width: 100%; opacity: 0.5; }
        }
      ` }} />

      {content}

      <ConfirmActionDialog
        open={Boolean(datasetToDelete)}
        onOpenChange={(open) => !open && setDatasetToDelete(null)}
        title="Delete this dataset?"
        description={`This permanently removes ${deletingName ? `“${deletingName}”` : 'the dataset'} and its saved analysis. This cannot be undone.`}
        confirmLabel="Delete dataset"
        loading={isDeletingDataset}
        onConfirm={executeDeleteDataset}
      />
    </div>
  );
}
