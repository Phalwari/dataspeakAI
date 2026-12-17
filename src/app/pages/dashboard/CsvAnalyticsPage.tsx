import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import { motion } from 'motion/react';
import {
  FileSpreadsheet, Sparkles, Brain, BarChart2, Upload as UploadIcon, Trash2, Loader2, Search,
  AlertTriangle, ArrowLeft, RefreshCw, Gauge, LineChart, Lightbulb, Clock, Rows3, Database, ChevronRight,
  MessageSquare, Send, SlidersHorizontal
} from 'lucide-react';
import { API_BASE_URL } from '../../config/api';
import { toast } from 'sonner';
import { useAnalytics } from '../../context/AnalyticsContext';
import DataSpeakDashboard from '../../components/templates/ECommerceTemplate';
import { ConfirmActionDialog } from '../../components/ConfirmActionDialog';
import { Button } from '../../components/ui/button';
import { Input } from '../../components/ui/input';
import { Skeleton } from '../../components/ui/skeleton';
import { ANALYTICS_HUB_TABS, PageShell, PageSubNav } from '../../components/shell/PageShell';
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
type StreamProgress = { stage?: string; step: number; total: number; message: string };
type ChatMessage = { role: 'user' | 'assistant'; content: string };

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
  const [streaming, setStreaming] = useState(false);
  const [streamProgress, setStreamProgress] = useState<StreamProgress | null>(null);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [loadError, setLoadError] = useState<LoadError | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [isDragging, setIsDragging] = useState(false);
  const [selectedTarget, setSelectedTarget] = useState<string>('');
  const [selectedProblemType, setSelectedProblemType] = useState<string>('auto');
  const [chatInput, setChatInput] = useState('');
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [chatLoading, setChatLoading] = useState(false);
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
    if (!loading && !streaming) return undefined;
    setElapsed(0);
    const started = Date.now();
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [loading, streaming]);

  // Keep target/problem-type selectors synced with loaded analysis
  useEffect(() => {
    const t = mlData?.selected_target || mlData?.problem_info?.target_column || '';
    const p = mlData?.selected_problem_type || mlData?.problem_info?.problem_type || 'auto';
    if (t) setSelectedTarget(t);
    if (p) setSelectedProblemType(p);
  }, [mlData]);

  const handleSelectDataset = async (
    ds: any,
    optionsOrForce: boolean | { forceRefresh?: boolean; targetColumn?: string; problemType?: string; skipQuickStats?: boolean } = false
  ) => {
    const opts = typeof optionsOrForce === 'boolean'
      ? { forceRefresh: optionsOrForce }
      : optionsOrForce;
    const forceRefresh = Boolean(opts.forceRefresh);
    const targetColumn = opts.targetColumn;
    const problemType = opts.problemType;
    const skipQuickStats = Boolean(opts.skipQuickStats);

    if (ds?.storage_available === false) {
      return;
    }

    // If same dataset is already loaded in context and no forced refresh, display instantly
    if (!forceRefresh && !targetColumn && selectedDatasetId === ds.id && mlData) {
      return;
    }

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoadError(null);
    setStreamError(null);
    if (selectedDatasetId !== ds.id) {
      // Never show the previous dataset's analysis under a new name.
      setMlData(null);
      setRawData([]);
      setChatMessages([]);
      setSelectedTarget('');
      setSelectedProblemType('auto');
    }
    setSelectedDatasetId(ds.id);
    setFilename(ds.name);

    let quickStatsLoaded = Boolean(skipQuickStats && mlData);
    if (!quickStatsLoaded) {
      setLoading(true);
      try {
        const [rowsRes, quickRes] = await Promise.all([
          fetch(`${API_URL}/files/${ds.id}/data?limit=500`, {
            headers: { Authorization: `Bearer ${token}` },
            signal: controller.signal,
          }).catch(() => null),
          fetch(`${API_URL}/file-insights/quick-stats/${ds.id}`, {
            headers: { Authorization: `Bearer ${token}` },
            signal: controller.signal,
          }),
        ]);

        if (quickRes.ok) {
          const quickJson = await quickRes.json();
          setMlData(quickJson);
          quickStatsLoaded = true;
          if (rowsRes && rowsRes.ok) {
            const rows = await rowsRes.json();
            setRawData(Array.isArray(rows) ? rows : []);
          } else {
            setRawData(quickJson?.df_stats?.sample_rows || []);
          }
          setLoading(false);
        } else {
          setMlData(null);
          setLoadError({
            status: quickRes.status,
            message: datasetLoadErrorMessage(quickRes.status),
            dataset: { id: ds.id, name: ds.name },
          });
          setLoading(false);
          return;
        }
      } catch (err: any) {
        if (err?.name === 'AbortError') return;
        console.error('Error fetching quick-stats:', err);
        setMlData(null);
        setLoadError({
          status: null,
          message: datasetLoadErrorMessage(null),
          dataset: { id: ds.id, name: ds.name },
        });
        setLoading(false);
        return;
      }
    }

    // Phase B: stream AutoML + AI insights via SSE
    setStreaming(true);
    setStreamProgress({ stage: 'profiling', step: 1, total: 6, message: 'Starting AutoML & AI insights...' });

    try {
      const params = new URLSearchParams();
      if (forceRefresh) params.set('refresh', 'true');
      if (targetColumn && targetColumn !== 'auto') params.set('target_column', targetColumn);
      if (problemType && problemType !== 'auto') params.set('problem_type', problemType);
      const qs = params.toString();
      const streamUrl = `${API_URL}/file-insights/stream-ml/${ds.id}${qs ? `?${qs}` : ''}`;

      const streamRes = await fetch(streamUrl, {
        headers: { Authorization: `Bearer ${token}` },
        signal: controller.signal,
      });

      if (!streamRes.ok) {
        const msg = datasetLoadErrorMessage(streamRes.status);
        if (quickStatsLoaded) {
          setStreamError(msg);
          toast.warning('Quick stats loaded, but AutoML streaming could not complete.');
        } else {
          setLoadError({ status: streamRes.status, message: msg, dataset: { id: ds.id, name: ds.name } });
        }
        return;
      }

      const contentType = streamRes.headers.get('content-type') || '';
      if (contentType.includes('text/event-stream') && streamRes.body && typeof streamRes.body.getReader === 'function') {
        const reader = streamRes.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split('\n\n');
          buffer = frames.pop() || '';

          for (const frame of frames) {
            const dataLine = frame
              .split('\n')
              .find((l) => l.startsWith('data:'));
            if (!dataLine) continue;
            const rawJson = dataLine.slice(5).trim();
            if (!rawJson) continue;
            try {
              const ev = JSON.parse(rawJson);
              if (ev.type === 'progress') {
                setStreamProgress({
                  stage: ev.stage,
                  step: Number(ev.step) || 1,
                  total: Number(ev.total) || 6,
                  message: ev.message || 'Running AutoML...',
                });
              } else if (ev.type === 'result' && ev.data) {
                setMlData(ev.data);
                setStreamProgress(null);
              } else if (ev.type === 'error') {
                const errMsg = ev.message || 'AutoML analysis failed.';
                setStreamError(errMsg);
                toast.error(errMsg);
              }
            } catch {
              // ignore malformed keepalive/partial SSE frames
            }
          }
        }
      } else {
        const json = await streamRes.json();
        const payload = json?.data || json;
        if (payload && typeof payload === 'object') {
          setMlData(payload);
        }
      }
    } catch (err: any) {
      if (err?.name === 'AbortError') return;
      console.error('Error streaming ML insights:', err);
      if (quickStatsLoaded) {
        setStreamError('Live AutoML stream disconnected. Quick stats remain available.');
      } else {
        setLoadError({
          status: null,
          message: datasetLoadErrorMessage(null),
          dataset: { id: ds.id, name: ds.name },
        });
      }
    } finally {
      if (abortRef.current === controller) {
        setLoading(false);
        setStreaming(false);
        setStreamProgress(null);
      }
    }
  };

  const backToDatasets = () => {
    abortRef.current?.abort();
    setLoading(false);
    setStreaming(false);
    setStreamProgress(null);
    setStreamError(null);
    setLoadError(null);
    setChatMessages([]);
    resetAnalytics();
  };

  const handleAskCsv = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = chatInput.trim();
    if (!q || !selectedDatasetId || chatLoading) return;

    const history = chatMessages.map((m) => ({ role: m.role, content: m.content }));
    setChatMessages((prev) => [...prev, { role: 'user', content: q }]);
    setChatInput('');
    setChatLoading(true);
    try {
      const res = await fetch(`${API_URL}/file-insights/chat/${selectedDatasetId}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ message: q, chat_history: history }),
      });
      if (!res.ok) {
        throw new Error('Failed to get answer');
      }
      const data = await res.json();
      setChatMessages((prev) => [
        ...prev,
        { role: 'assistant', content: data.response || 'No answer returned.' },
      ]);
    } catch {
      toast.error('Could not answer that question right now.');
    } finally {
      setChatLoading(false);
    }
  };

  // Drop anywhere on the page (both landing and active dashboard): a counter keeps
  // the overlay steady while the pointer crosses child elements.
  const dragDepth = useRef(0);
  const carriesFiles = (e: React.DragEvent) => Array.from(e.dataTransfer?.types || []).includes('Files');

  const handleDragEnter = (e: React.DragEvent) => {
    if (!carriesFiles(e)) return;
    e.preventDefault();
    dragDepth.current += 1;
    setIsDragging(true);
  };

  const handleDragOver = (e: React.DragEvent) => {
    if (!carriesFiles(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
  };

  const handleDragLeave = (e: React.DragEvent) => {
    if (!carriesFiles(e)) return;
    dragDepth.current = Math.max(0, dragDepth.current - 1);
    if (dragDepth.current === 0) setIsDragging(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    if (!carriesFiles(e)) return;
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
    const targetOptions: string[] = Array.isArray(mlData?.available_targets) && mlData.available_targets.length > 0
      ? mlData.available_targets.map((t: any) => t.column)
      : (Array.isArray(mlData?.df_stats?.columns) ? mlData.df_stats.columns : []);
    const leakageWarnings: string[] = Array.isArray(mlData?.automl_results?.leakage_warnings)
      ? mlData.automl_results.leakage_warnings
      : [];

    content = (
      <div className="mx-auto w-full max-w-[1440px] space-y-4">
        <div className="csv-card flex flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="rounded-full"
              onClick={openPicker}
              disabled={uploading}
            >
              {uploading ? <Loader2 className="size-3.5 animate-spin" /> : <UploadIcon className="size-3.5" />}
              {uploading ? `Uploading… ${uploadProgress}%` : 'Upload CSV / Excel'}
            </Button>

            {targetOptions.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1 text-xs font-medium text-muted-foreground">
                  <SlidersHorizontal className="size-3.5" /> Target:
                </span>
                <select
                  aria-label="Target column"
                  value={selectedTarget}
                  onChange={(e) => setSelectedTarget(e.target.value)}
                  className="h-8 rounded-full border border-border bg-background px-3 text-xs font-medium text-foreground"
                >
                  <option value="">Auto-detect</option>
                  {targetOptions.map((col) => (
                    <option key={col} value={col}>{col}</option>
                  ))}
                </select>
                <select
                  aria-label="Problem type"
                  value={selectedProblemType}
                  onChange={(e) => setSelectedProblemType(e.target.value)}
                  className="h-8 rounded-full border border-border bg-background px-3 text-xs font-medium text-foreground"
                >
                  <option value="auto">Auto task</option>
                  <option value="regression">Regression</option>
                  <option value="classification">Classification</option>
                </select>
                <Button
                  type="button"
                  size="sm"
                  className="h-8 rounded-full"
                  disabled={streaming}
                  onClick={() =>
                    handleSelectDataset(
                      { id: selectedDatasetId, name: filename },
                      {
                        forceRefresh: true,
                        targetColumn: selectedTarget || undefined,
                        problemType: selectedProblemType,
                        skipQuickStats: true,
                      }
                    )
                  }
                >
                  <RefreshCw className={`size-3.5 ${streaming ? 'animate-spin' : ''}`} />
                  Re-train Model
                </Button>
              </div>
            )}
          </div>

          {streaming && streamProgress && (
            <div className="flex items-center gap-3 text-xs text-muted-foreground" role="status" aria-live="polite">
              <Loader2 className="size-3.5 animate-spin text-primary" />
              <span className="font-medium text-foreground">{streamProgress.message}</span>
              <span className="tabular-nums">Step {streamProgress.step}/{streamProgress.total}</span>
            </div>
          )}
        </div>

        {streaming && streamProgress && (
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full transition-[width] duration-300"
              style={{
                width: `${Math.min(100, Math.max(10, Math.round((streamProgress.step / Math.max(1, streamProgress.total)) * 100)))}%`,
                background: 'linear-gradient(90deg, #4F46E5, #7C3AED, #0D9488)',
              }}
            />
          </div>
        )}

        {streamError && (
          <div className="csv-card flex items-center justify-between gap-3 border-amber-500/40 bg-amber-500/5 px-4 py-2.5 text-xs text-amber-700 dark:text-amber-300">
            <span>{streamError}</span>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() =>
                handleSelectDataset(
                  { id: selectedDatasetId, name: filename },
                  { forceRefresh: true, skipQuickStats: true }
                )
              }
            >
              Retry AutoML
            </Button>
          </div>
        )}

        {leakageWarnings.length > 0 && (
          <div className="csv-card flex items-start gap-2.5 border-amber-500/40 bg-amber-500/5 px-4 py-2.5 text-xs text-amber-700 dark:text-amber-300">
            <AlertTriangle className="mt-0.5 size-4 shrink-0" />
            <div>
              <p className="font-semibold">Target-leakage guard applied</p>
              <p>{leakageWarnings.join(' ')}</p>
            </div>
          </div>
        )}

        <div className="csv-card p-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <MessageSquare className="size-4 text-primary" />
              <h3 className="text-sm font-semibold text-foreground">Ask this CSV</h3>
              <span className="text-xs text-muted-foreground">Ask natural-language questions about {filename}</span>
            </div>
            {chatMessages.length > 0 && (
              <Button type="button" variant="ghost" size="sm" onClick={() => setChatMessages([])}>
                Clear
              </Button>
            )}
          </div>
          <form onSubmit={handleAskCsv} className="mt-3 flex gap-2">
            <Input
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              placeholder="Ask a question about this CSV (e.g. What drives churn?)"
              aria-label="Ask this CSV"
              disabled={chatLoading}
              className="h-9 flex-1 bg-background"
            />
            <Button type="submit" size="sm" className="h-9 rounded-full px-4" disabled={chatLoading || !chatInput.trim()}>
              {chatLoading ? <Loader2 className="size-3.5 animate-spin" /> : <Send className="size-3.5" />}
              Ask
            </Button>
          </form>
          {chatMessages.length > 0 && (
            <div className="mt-3 space-y-2 border-t border-border/60 pt-3">
              {chatMessages.map((msg, idx) => (
                <div
                  key={idx}
                  className={`rounded-xl px-3 py-2 text-xs leading-relaxed ${
                    msg.role === 'user'
                      ? 'bg-primary/10 font-medium text-foreground'
                      : 'bg-muted/60 text-foreground'
                  }`}
                >
                  <span className="mr-1.5 font-semibold uppercase tracking-wide text-muted-foreground">
                    {msg.role === 'user' ? 'You:' : 'AI:'}
                  </span>
                  {msg.content}
                </div>
              ))}
            </div>
          )}
        </div>

        <DataSpeakDashboard
          templateName={filename || "Analytics Dashboard"}
          usingSampleData={false}
          mlData={mlData}
          data={rawData}
          onRefresh={() => {
            if (selectedDatasetId && filename) {
              handleSelectDataset(
                { id: selectedDatasetId, name: filename },
                {
                  forceRefresh: true,
                  targetColumn: selectedTarget || undefined,
                  problemType: selectedProblemType,
                  skipQuickStats: true,
                }
              );
            }
          }}
          onBack={backToDatasets}
        />
      </div>
    );
  } else {
    content = (
      <motion.div variants={pageVariants} initial="initial" animate="animate" className="mx-auto w-full max-w-[1440px] space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <PageSubNav items={ANALYTICS_HUB_TABS} label="Analytics Hub navigation" />
        </div>
        <header className="csv-hero" data-tour-target="csv-analytics-hero">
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
                const isMissingFile = ds.storage_available === false;
                return (
                  <li key={ds.id}>
                    <div
                      role="button"
                      tabIndex={isMissingFile ? -1 : 0}
                      aria-disabled={isMissingFile || undefined}
                      aria-label={isMissingFile ? `Missing dataset file ${ds.name}` : `Open dataset ${ds.name}`}
                      onClick={() => { if (!isMissingFile) handleSelectDataset(ds); }}
                      onKeyDown={(e) => {
                        if (!isMissingFile && (e.key === 'Enter' || e.key === ' ') && e.target === e.currentTarget) {
                          e.preventDefault();
                          handleSelectDataset(ds);
                        }
                      }}
                      style={{ '--accent': datasetAccent(ds.name) } as React.CSSProperties}
                      className={`csv-card csv-accent-top group flex h-full flex-col p-5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                        isMissingFile
                          ? 'cursor-not-allowed opacity-75'
                          : 'csv-hoverable cursor-pointer hover:-translate-y-0.5'
                      }`}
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
                          <div className="mt-1 flex flex-wrap items-center gap-1.5">
                            <span className="csv-icon rounded-md px-1.5 py-0.5 text-[10px] font-bold tracking-wide">{fileTypeOf(ds)}</span>
                            {isMissingFile && (
                              <span className="inline-flex items-center gap-1 rounded-md bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-700 dark:text-amber-300">
                                <AlertTriangle className="size-3" /> File missing
                              </span>
                            )}
                          </div>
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
                        {isMissingFile ? (
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            className="h-7 rounded-full text-xs text-red-600 hover:text-red-700 dark:text-red-400"
                            onClick={(e) => handleDeleteDataset(e, ds.id)}
                          >
                            Remove
                          </Button>
                        ) : (
                          <span className="inline-flex items-center gap-1 font-semibold" style={{ color: 'var(--accent)' }}>
                            Open dashboard <ChevronRight className="size-3.5 transition-transform group-hover:translate-x-0.5" />
                          </span>
                        )}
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

      <PageShell>{content}</PageShell>

      {showingLanding ? null : (
        <input
          type="file"
          ref={fileInputRef}
          onChange={handleFileChange}
          className="hidden"
          accept=".csv,.xlsx,.xls"
          data-testid="csv-file-input"
        />
      )}

      {isDragging && (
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
