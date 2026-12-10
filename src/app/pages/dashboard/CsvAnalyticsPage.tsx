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
import { CHART_SERIES_LIGHT, datasetAccent, datasetLoadErrorMessage } from './csvAnalytics';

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

  // Drop anywhere on the page: a counter keeps the overlay steady while the pointer
  // crosses child elements, and only drags that carry files are taken.
  const dragDepth = useRef(0);
  const carriesFiles = (e: React.DragEvent) => Array.from(e.dataTransfer?.types || []).includes('Files');

  const handleDragEnter = (e: React.DragEvent) => {
    if (!showingLanding || !carriesFiles(e)) return;
    e.preventDefault();
    dragDepth.current += 1;
    setIsDragging(true);
  };

  const handleDragOver = (e: React.DragEvent) => {
    if (!showingLanding || !carriesFiles(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
  };

  const handleDragLeave = (e: React.DragEvent) => {
    if (!showingLanding || !carriesFiles(e)) return;
    dragDepth.current = Math.max(0, dragDepth.current - 1);
    if (dragDepth.current === 0) setIsDragging(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    if (!showingLanding || !carriesFiles(e)) return;
    e.preventDefault();
    dragDepth.current = 0;
    setIsDragging(false);
    const file = e.dataTransfer.files[0];
    if (file && !uploading) uploadFile(file);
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
  const showingLanding = !loadError && !(selectedDatasetId && loading) && !(selectedDatasetId && mlData);
  const openPicker = () => { if (!uploading) fileInputRef.current?.click(); };

  if (loadError) {
    content = (
      <motion.div variants={pageVariants} initial="initial" animate="animate" className="mx-auto flex min-h-[460px] max-w-lg items-center">
        <div className="csv-card csv-accent-top w-full p-8 text-center" style={{ '--accent': '#D97706' } as React.CSSProperties}>
          <span className="csv-icon-solid mx-auto mb-4 size-12">
            <AlertTriangle className="size-6" />
          </span>
          <h2 className="text-lg font-semibold text-foreground">Could not open {loadError.dataset.name}</h2>
          <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{loadError.message}</p>
          <div className="mt-6 flex flex-wrap justify-center gap-2">
            <Button variant="outline" className="rounded-full" onClick={backToDatasets}>
              <ArrowLeft className="size-4" /> All datasets
            </Button>
            {loadError.status !== 404 && (
              <Button className="rounded-full" onClick={() => handleSelectDataset(loadError.dataset, true)}>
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
        <div className="csv-card csv-accent-top w-full p-8">
          <div className="flex items-start gap-4">
            <span className="csv-icon-solid size-12">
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
            <div className="csv-indeterminate h-full w-1/3 rounded-full" style={{ background: 'linear-gradient(90deg, #4F46E5, #7C3AED, #0D9488)' }} />
          </div>

          <p className="mt-6 text-xs font-semibold uppercase tracking-wide text-muted-foreground">What happens now</p>
          <ul className="mt-3 space-y-2.5">
            {PIPELINE_STEPS.map(({ icon: Icon, label }, idx) => (
              <li key={label} className="flex items-center gap-3 text-sm text-foreground">
                <span className="csv-icon size-7 rounded-lg" style={{ '--accent': CHART_SERIES_LIGHT[idx % CHART_SERIES_LIGHT.length] } as React.CSSProperties}>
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
      <motion.div variants={pageVariants} initial="initial" animate="animate" className="mx-auto w-full max-w-[1440px] space-y-7">
        <header className="csv-hero">
          <div className="flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
            <div className="min-w-0 max-w-2xl">
              <span className="csv-glass inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[11px] font-semibold uppercase tracking-wide text-foreground">
                <Sparkles className="size-3.5" /> AutoML · Charts · AI insights
              </span>
              <h1 className="mt-3 text-3xl font-semibold tracking-tight text-foreground sm:text-[34px]">CSV Analytics</h1>
              <p className="csv-hero-muted mt-2 text-sm leading-relaxed sm:text-[15px]">
                Upload a spreadsheet and get key metrics, charts, a prediction model and AI insights in one dashboard.
              </p>
              <div className="mt-5 flex flex-wrap items-center gap-3">
                <button type="button" className="csv-solid-btn h-10 px-4 text-sm" onClick={openPicker} disabled={uploading}>
                  {uploading ? <Loader2 className="size-4 animate-spin" /> : <UploadIcon className="size-4" />}
                  {uploading ? `Uploading… ${uploadProgress}%` : 'Upload dataset'}
                </button>
                <span className="csv-hero-faint text-xs">or drop a CSV, XLSX or XLS file anywhere on this page · up to 25 MB</span>
              </div>
              {uploading && (
                <div className="mt-4 h-1.5 max-w-sm overflow-hidden rounded-full bg-muted">
                  <div className="h-full rounded-full bg-primary transition-[width] duration-150" style={{ width: `${uploadProgress}%` }} />
                </div>
              )}
              <input
                type="file"
                ref={fileInputRef}
                onChange={handleFileChange}
                className="hidden"
                accept=".csv,.xlsx,.xls"
                data-testid="csv-file-input"
              />
            </div>
            <dl className="grid grid-cols-3 gap-2.5 sm:gap-3 lg:w-[500px] lg:shrink-0">
              {[
                { icon: Database, label: 'Datasets', value: listLoading ? '—' : datasets.length.toLocaleString() },
                { icon: Rows3, label: 'Rows analysed', value: listLoading ? '—' : totalRows.toLocaleString() },
                { icon: Clock, label: 'Last upload', value: listLoading || !latest ? '—' : formatDatasetDate(latest) },
              ].map(({ icon: Icon, label, value }) => (
                <div key={label} className="csv-glass min-w-0 rounded-2xl px-3.5 py-3">
                  <dt className="csv-hero-muted flex items-center gap-1.5 text-[11px]"><Icon className="size-3.5 shrink-0" /> <span className="truncate">{label}</span></dt>
                  <dd className="mt-1 truncate text-lg font-semibold tabular-nums text-foreground">{value}</dd>
                </div>
              ))}
            </dl>
          </div>
          <ul className="mt-6 hidden gap-2.5 sm:grid sm:grid-cols-2 xl:grid-cols-4">
            {OUTPUTS.map(({ icon: Icon, title, text }) => (
              <li key={title} className="flex gap-2.5 csv-tile rounded-xl p-3">
                <span className="inline-flex size-8 shrink-0 items-center justify-center csv-tile-icon rounded-lg"><Icon className="size-4" /></span>
                <span className="min-w-0">
                  <span className="block text-xs font-semibold text-foreground">{title}</span>
                  <span className="csv-hero-faint block text-[11px] leading-snug">{text}</span>
                </span>
              </li>
            ))}
          </ul>
        </header>

        <section>
          <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold tracking-tight text-foreground">
                Your datasets
                {!listLoading && datasets.length > 0 && (
                  <span className="ml-2 rounded-full bg-primary/10 px-2 py-0.5 align-middle text-xs font-semibold text-primary">{datasets.length}</span>
                )}
              </h2>
              <p className="text-sm text-muted-foreground">Open a file to see its dashboard</p>
            </div>
            {datasets.length > 0 && (
              <div className="relative w-full sm:w-72">
                <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search datasets"
                  aria-label="Search datasets"
                  className="h-10 rounded-full bg-[var(--csv-card)] pl-9"
                />
              </div>
            )}
          </div>

          {listLoading ? (
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {[0, 1, 2].map((i) => <Skeleton key={i} className="h-[184px] w-full rounded-[1.125rem]" />)}
            </div>
          ) : datasets.length === 0 ? (
            <div className="csv-card flex flex-col items-center justify-center border-dashed px-6 py-14 text-center">
              <span className="csv-icon-solid mb-4 size-14">
                <FileSpreadsheet className="size-7" />
              </span>
              <p className="text-base font-semibold text-foreground">No datasets yet</p>
              <p className="mt-1 max-w-sm text-sm text-muted-foreground">Upload a CSV or Excel file to create your first analytics dashboard, or drop it anywhere on this page.</p>
              <Button className="mt-5 rounded-full" onClick={openPicker} disabled={uploading}>
                <UploadIcon className="size-4" /> Upload dataset
              </Button>
            </div>
          ) : filteredDatasets.length === 0 ? (
            <p className="csv-card py-10 text-center text-sm text-muted-foreground">No datasets match “{query}”.</p>
          ) : (
            <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {filteredDatasets.map((ds) => {
                const rows = Number(ds.row_count) > 0 ? Number(ds.row_count).toLocaleString() : '—';
                const cols = Array.isArray(ds.columns) && ds.columns.length ? String(ds.columns.length) : '—';
                const size = formatDatasetSize(ds.file_size);
                const date = formatDatasetDate(ds.created_at);
                return (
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
                      style={{ '--accent': datasetAccent(ds.name) } as React.CSSProperties}
                      className="csv-card csv-accent-top csv-hoverable group flex h-full cursor-pointer flex-col p-5 hover:-translate-y-0.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <div className="flex items-start gap-3">
                        <span className="csv-file-logo size-11" aria-hidden="true">
                          <img
                            src={fileTypeOf(ds) === 'XLSX' ? '/assets/logos/microsoft-excel.svg' : '/assets/logos/csv.svg'}
                            alt=""
                            width={28}
                            height={28}
                          />
                        </span>
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-[15px] font-semibold text-foreground" title={ds.name}>{ds.name}</p>
                          <span className="csv-icon mt-1 rounded-md px-1.5 py-0.5 text-[10px] font-bold tracking-wide">{fileTypeOf(ds)}</span>
                        </div>
                        <button
                          type="button"
                          aria-label={`Delete dataset ${ds.name}`}
                          title="Delete dataset"
                          onClick={(e) => handleDeleteDataset(e, ds.id)}
                          className="inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-muted-foreground opacity-60 transition hover:bg-red-500/10 hover:text-red-600 group-hover:opacity-100 dark:hover:text-red-400"
                        >
                          <Trash2 className="size-4" />
                        </button>
                      </div>
                      <dl className="mt-4 grid grid-cols-3 gap-2 rounded-xl bg-muted/50 p-3">
                        {[['Rows', rows], ['Columns', cols], ['Size', size === 'Auto Size' ? '—' : size]].map(([label, value]) => (
                          <div key={label} className="min-w-0">
                            <dt className="text-[11px] text-muted-foreground">{label}</dt>
                            <dd className="truncate text-sm font-semibold tabular-nums text-foreground">{value}</dd>
                          </div>
                        ))}
                      </dl>
                      <div className="mt-4 flex items-center justify-between gap-2 text-xs">
                        <span className="inline-flex items-center gap-1.5 text-muted-foreground">
                          <Clock className="size-3.5" /> {date || 'Date unknown'}
                        </span>
                        <span className="inline-flex items-center gap-1 font-semibold" style={{ color: 'var(--accent)' }}>
                          Open dashboard <ChevronRight className="size-3.5 transition-transform group-hover:translate-x-0.5" />
                        </span>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </motion.div>
    );
  }

  return (
    <div
      className="premium-page csv-canvas relative min-h-full flex-1 px-4 py-6 text-foreground sm:px-6 lg:px-8"
      onDragEnter={handleDragEnter}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      <style dangerouslySetInnerHTML={{ __html: `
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

      {isDragging && showingLanding && (
        <div className="csv-drop-overlay" role="presentation">
          <div className="csv-drop-target pointer-events-none">
            <span className="mx-auto mb-4 inline-flex size-14 items-center justify-center csv-tile-icon rounded-2xl">
              <UploadIcon className="size-7" />
            </span>
            <p className="text-xl font-semibold">Drop to upload and analyse</p>
            <p className="mt-1.5 text-sm text-white/75">CSV, XLSX or XLS, up to 25 MB</p>
          </div>
        </div>
      )}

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
