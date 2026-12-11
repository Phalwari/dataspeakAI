// @ts-nocheck
import React, { useState, useMemo, useEffect, useRef } from 'react';
import { motion, AnimatePresence } from 'motion/react';
import { useTheme as useNextTheme } from 'next-themes';
import {
  BarChart, Bar, LineChart, Line, AreaChart, Area,
  XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, PieChart, Pie, Cell,
  ScatterChart, Scatter, LabelList
} from 'recharts';

import {
  BarChart2, Brain, Sparkles, TrendingUp, TrendingDown, Minus, AlertTriangle, AlertCircle,
  PieChart as PieChartIcon, Grid, Activity, LayoutGrid, Filter, Database, Check, RefreshCw,
  Download, ArrowLeft, X, ChevronDown, ChevronUp, DollarSign, Percent, Hash, Lightbulb,
  Rows3, Columns3, Table2, ShieldAlert
} from 'lucide-react';
import { Button } from '../ui/button';
import {
  chartSeries, categoryColor, MAX_CATEGORY_COLORS, DIVERGING_POSITIVE, DIVERGING_NEGATIVE, humanizeColumn, formatAxisTick,
  formatCompactNumber, summarizeModel, columnProfileRows, insightItems, foldCategories, isNumericCell
} from '../../pages/dashboard/csvAnalytics';

const useTheme = () => {
  const { resolvedTheme, setTheme } = useNextTheme();
  const darkMode = resolvedTheme === 'dark';
  return { darkMode, toggleTheme: () => setTheme(darkMode ? 'light' : 'dark') };
};

// Used by the sample-data helpers at the bottom of this file.
const CHART_COLORS = ['#4F46E5', '#0D9488', '#D97706', '#DB2777'];
const VISIBLE_FILTERS = 4;
const TONE_STYLE = {
  critical: { icon: AlertTriangle, label: 'High impact', text: 'text-red-600 dark:text-red-400', bg: 'bg-red-500/[0.07]', border: 'border-red-500' },
  warning: { icon: AlertCircle, label: 'Watch', text: 'text-amber-600 dark:text-amber-400', bg: 'bg-amber-500/[0.07]', border: 'border-amber-500' },
  info: { icon: Lightbulb, label: 'Finding', text: 'text-primary', bg: 'bg-primary/[0.06]', border: 'border-primary' },
};

function SectionTitle({ icon: Icon, title, meta = null, action = null }) {
  return (
    <div className="flex items-center justify-between gap-3 mb-4">
      <div className="flex items-center gap-2.5 min-w-0">
        <span className="csv-icon size-9">
          <Icon className="size-4" />
        </span>
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-foreground truncate">{title}</h2>
          {meta && <p className="text-xs text-muted-foreground truncate">{meta}</p>}
        </div>
      </div>
      {action}
    </div>
  );
}

function MetaChip({ icon: Icon, children, title = undefined }) {
  return (
    <span title={title} className="csv-glass inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium text-foreground">
      <Icon className="size-3.5" />
      {children}
    </span>
  );
}

export const DataSpeakDashboard: React.FC<any> = ({
  mlData,
  usingSampleData,
  templateName = "Manufacturing QC Dashboard",
  onBack,
  onRefresh,
  data: passedData,
  showPreviewTable = true,
  isDatabase = false,
  backText = ''
}) => {
  const { darkMode } = useTheme();
  const series = chartSeries(darkMode);
  const [selectedFilters, setSelectedFilters] = useState({});
  const [showRowsCount, setShowRowsCount] = useState(10);
  const [activeDropdownCol, setActiveDropdownCol] = useState(null);
  const [showAllFilters, setShowAllFilters] = useState(false);
  const [showProfile, setShowProfile] = useState(false);
  const filterBarRef = useRef(null);

  // Close an open filter menu on any click outside the filter bar.
  useEffect(() => {
    if (!activeDropdownCol) return undefined;
    const onDown = (e) => {
      if (filterBarRef.current && !filterBarRef.current.contains(e.target)) setActiveDropdownCol(null);
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [activeDropdownCol]);

  // Detect template type from templateName
  const templateType = useMemo(() => {
    const nameLower = templateName.toLowerCase();
    if (nameLower.includes('manufacturing') || nameLower.includes('qc')) return 'manufacturing';
    if (nameLower.includes('ecommerce') || nameLower.includes('sales')) return 'ecommerce';
    if (nameLower.includes('hr') || nameLower.includes('workforce') || nameLower.includes('employee')) return 'hr';
    if (nameLower.includes('finance') || nameLower.includes('financial') || nameLower.includes('p&l')) return 'financial';
    if (nameLower.includes('marketing') || nameLower.includes('campaign')) return 'marketing';
    if (nameLower.includes('supply') || nameLower.includes('logistic')) return 'supply_chain';
    return 'general';
  }, [templateName]);

  // Retrieve raw data rows
  const rawRows = useMemo(() => {
    if (passedData && passedData.length > 0) return passedData;
    if (mlData?.df_stats?.sample_rows && mlData.df_stats.sample_rows.length > 0) return mlData.df_stats.sample_rows;
    return [];
  }, [mlData, passedData]);

  // Extract filterable columns
  const filterCols = useMemo(() => {
    // If backend provided recommended filters (Phase 2E), use all of them dynamically
    if (mlData?.filters && Array.isArray(mlData.filters) && mlData.filters.length > 0) {
      return mlData.filters.map(f => (typeof f === 'string' ? f : f.column || f.name)).filter(Boolean);
    }
    if (!usingSampleData) {
      // Real data only: never show template filters for columns the file does not have.
      if (!mlData?.df_stats?.columns) return [];
      return mlData.df_stats.columns.filter(col => {
        const stats = mlData.df_stats.column_stats?.[col];
        return stats?.type === 'categorical' &&
               stats?.unique_count <= 50 &&
               stats?.unique_count >= 2;
      });
    }
    // Default sample filters
    if (templateType === 'manufacturing') return ['Factory', 'Shift', 'Year', 'Machine'];
    if (templateType === 'ecommerce') return ['Month', 'City', 'Status'];
    if (templateType === 'hr') return ['Department', 'Gender'];
    if (templateType === 'financial') return ['Quarter', 'Region'];
    if (templateType === 'marketing') return ['Channel', 'Campaign'];
    return ['Month', 'Status'];
  }, [mlData, usingSampleData, templateType]);

  // Get unique options for filter column
  const getFilterOptions = (col) => {
    const matchedFilter = mlData?.filters?.find(f => typeof f === 'object' && (f.column === col || f.name === col));
    if (matchedFilter && Array.isArray(matchedFilter.options) && matchedFilter.options.length > 0) {
      return matchedFilter.options.map(opt => typeof opt === 'object' ? (opt.value ?? opt.label) : opt);
    }
    const vals = rawRows.map(r => r[col]).filter(v => v !== undefined && v !== null && v !== '');
    return Array.from(new Set(vals)).slice(0, 30);
  };

  // Filtered rows
  const filteredRows = useMemo(() => {
    return rawRows.filter(row => {
      for (const [col, val] of Object.entries(selectedFilters)) {
        if (val && String(row[col]) !== String(val)) return false;
      }
      return true;
    });
  }, [rawRows, selectedFilters]);

  const activeFilterCount = Object.keys(selectedFilters).length;

  // KPIs calculation — completely dynamic, displays ALL KPIs computed from data
  const kpis = useMemo(() => {
    if (!usingSampleData) {
      if (mlData?.key_metrics && mlData.key_metrics.length > 0) {
        return mlData.key_metrics.map(m => {
          const hasActiveFilters = Object.keys(selectedFilters).length > 0;
          // The pipeline sends `format` ("currency" / "percent"), not a prefix or suffix.
          const prefix = m.prefix ?? (m.format === 'currency' ? '$' : '');
          const suffix = m.suffix ?? (m.format === 'percent' || /%$/.test(String(m.value || '')) ? '%' : '');
          let displayValue;
          if (hasActiveFilters && filteredRows.length > 0 && m.column) {
            const computed = computeKpiValue(filteredRows, m.column, m.aggregation, m.label, m.format);
            displayValue = (computed !== null && computed !== undefined && !isNaN(computed))
              ? (m.format === 'percent' ? `${Number(computed.toFixed(2))}%` : formatVal(computed, prefix, suffix))
              : (m.value || '—');
          } else {
            displayValue = m.value || formatVal(m.raw_value, prefix, suffix) || '—';
          }
          const trendDir = m.trend_direction || (m.trend_pct != null ? (m.trend_pct >= 0 ? 'up' : 'down') : null);
          const trendText = m.trend_pct != null
            ? `${m.trend_pct > 0 ? '+' : ''}${m.trend_pct.toFixed(1)}%${m.trend_text ? ` ${m.trend_text}` : ''}`
            : (m.trend_text || null);
          return {
            label: m.label,
            value: displayValue,
            trend: trendDir,
            trendText: trendText,
            format: m.format,
            column: m.column,
          };
        });
      }
      return []; // Honest empty state — no hardcoded fake fallback
    }
    return getSampleKPIs(templateType, filteredRows);
  }, [mlData, usingSampleData, templateType, filteredRows, selectedFilters]);

  // Charts Config & Data
  const charts = useMemo(() => {
    if (!usingSampleData) {
      if (mlData?.charts && mlData.charts.length > 0) {
        return mlData.charts.map((c) => {
          const sampleRow = filteredRows[0] || rawRows[0];

          if (c.type === 'scatter') {
            const xKey = findColKey(sampleRow, c.x_column);
            const yKey = findColKey(sampleRow, c.y_column);

            const pairs = filteredRows
              .filter(r => r[xKey] != null && r[yKey] != null)
              .map(r => ({ x: Number(r[xKey]), y: Number(r[yKey]) }))
              .filter(p => !isNaN(p.x) && !isNaN(p.y));

            let sampled = pairs;
            if (pairs.length > 150) {
              const step = pairs.length / 150;
              sampled = [];
              for (let k = 0; k < 150; k++) {
                sampled.push(pairs[Math.floor(k * step)]);
              }
            }

            return {
              ...c,
              data: sampled,
              meta: `${sampled.length.toLocaleString()} of ${pairs.length.toLocaleString()} points plotted`,
            };
          }

          if (c.type === 'gauge') {
            const yKey = findColKey(sampleRow, c.y_column || c.column);
            const vals = filteredRows.map(r => Number(r[yKey])).filter(v => !isNaN(v));
            const avg = vals.length > 0 ? vals.reduce((a, b) => a + b, 0) / vals.length : 0;
            return {
              ...c,
              data: [{ value: Number(avg.toFixed(2)) }],
              meta: `Average of ${humanizeColumn(c.y_column || c.column)} across ${filteredRows.length.toLocaleString()} rows`,
            };
          }

          if (c.type === 'heatmap') {
            const cols = c.columns || [];
            if (cols.length < 2 || filteredRows.length === 0) {
              return { ...c };
            }
            const realCols = cols.map(col => findColKey(sampleRow, col));
            const heatData = [];
            realCols.forEach((c1, idx1) => {
              realCols.forEach((c2, idx2) => {
                let val = 1.0;
                if (c1 !== c2) {
                  const v1 = filteredRows.map(r => Number(r[c1]) || 0);
                  const v2 = filteredRows.map(r => Number(r[c2]) || 0);
                  const m1 = v1.reduce((a, b) => a + b, 0) / (v1.length || 1);
                  const m2 = v2.reduce((a, b) => a + b, 0) / (v2.length || 1);
                  const num = v1.reduce((s, a, idx) => s + (a - m1) * (v2[idx] - m2), 0);
                  const d1 = Math.sqrt(v1.reduce((s, a) => s + Math.pow(a - m1, 2), 0));
                  const d2 = Math.sqrt(v2.reduce((s, a) => s + Math.pow(a - m2, 2), 0));
                  val = (d1 && d2) ? num / (d1 * d2) : 0;
                }
                heatData.push({ x: cols[idx1] || c1, y: cols[idx2] || c2, value: Number(val.toFixed(2)) });
              });
            });
            return {
              ...c,
              data: heatData,
              meta: `Pearson correlation across ${filteredRows.length.toLocaleString()} rows`,
            };
          }

          // bar/line/area/donut
          const hasActiveFilters = Object.keys(selectedFilters).length > 0;
          let finalData;
          if (!hasActiveFilters && c.data && Array.isArray(c.data) && c.data.length > 0) {
            finalData = c.data;
          } else {
            finalData = computeChartData(filteredRows, c.x_column, c.y_column, c.aggregation, c.type);
          }
          const axes = c.x_column && c.y_column
            ? `${humanizeColumn(c.y_column)} by ${humanizeColumn(c.x_column)}`
            : null;
          return {
            ...c,
            data: finalData,
            meta: axes,
          };
        });
      }
      return []; // Honest empty state
    }
    return getSampleCharts(templateType, filteredRows);
  }, [mlData, usingSampleData, templateType, filteredRows, rawRows, selectedFilters]);

  // AI Insights
  const insights = useMemo(() => {
    if (usingSampleData) return getSampleInsights(templateType).map(text => ({ text, tone: 'info' }));
    return insightItems(mlData);
  }, [mlData, usingSampleData, templateType]);

  const targetColumn = mlData?.problem_info?.target_column || mlData?.strategy?.target_column || null;
  const model = useMemo(
    () => (isDatabase ? null : summarizeModel(mlData?.automl_results, targetColumn)),
    [mlData, isDatabase, targetColumn]
  );
  const profileRows = useMemo(() => columnProfileRows(mlData?.df_stats), [mlData]);
  const totalRows = Number(mlData?.df_stats?.total_rows) || filteredRows.length;
  const totalCols = Number(mlData?.df_stats?.total_columns) || Object.keys(rawRows[0] || {}).length;
  const domain = mlData?.strategy?.domain;
  const context = mlData?.strategy?.business_context || mlData?.problem_info?.business_question || null;
  const previewCols = Object.keys(rawRows[0] || {});

  const handleFilterClick = (col, val) => {
    setSelectedFilters(prev => {
      const next = { ...prev };
      if (val === null) {
        delete next[col];
      } else {
        next[col] = val;
      }
      return next;
    });
    setActiveDropdownCol(null);
  };

  const handleResetFilters = () => {
    setSelectedFilters({});
    setActiveDropdownCol(null);
  };

  const handleDownloadChart = (chartIndex, chartTitle) => {
    const chartCard = document.getElementById(`chart-card-${chartIndex}`);
    if (!chartCard) return;

    const svgElement = chartCard.querySelector('.recharts-wrapper svg, svg.recharts-surface');
    if (!svgElement) {
      return;
    }

    try {
      const svgString = new XMLSerializer().serializeToString(svgElement);
      const bounds = svgElement.getBoundingClientRect();
      const width = bounds.width || 400;
      const height = bounds.height || 250;

      const canvas = document.createElement('canvas');
      const scale = 2; // High-resolution export
      canvas.width = width * scale;
      canvas.height = height * scale;
      const ctx = canvas.getContext('2d');

      // Background matches current theme
      ctx.fillStyle = darkMode ? '#121A2B' : '#ffffff';
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      const img = new Image();
      const blob = new Blob([svgString], { type: 'image/svg+xml;charset=utf-8' });
      const url = URL.createObjectURL(blob);

      img.onload = () => {
        ctx.scale(scale, scale);
        ctx.drawImage(img, 0, 0, width, height);
        URL.revokeObjectURL(url);

        const pngUrl = canvas.toDataURL('image/png');
        const link = document.createElement('a');
        link.href = pngUrl;
        link.download = `${(chartTitle || 'chart').toLowerCase().replace(/[^a-z0-9]/g, '_')}.png`;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
      };

      img.src = url;
    } catch (err) {
      console.error("Download chart error:", err);
    }
  };

  const handleDownloadDashboardPNG = async () => {
    const container = document.getElementById('full-dashboard-container');
    if (!container) return;

    const actionBtns = container.querySelectorAll('[data-export-hide]');
    try {
      // Hide buttons temporarily for clean capture
      actionBtns.forEach(btn => { btn.style.visibility = 'hidden'; });

      const { default: html2canvas } = await import('html2canvas');
      const canvas = await html2canvas(container, {
        backgroundColor: darkMode ? '#090D17' : '#F2F4FB',
        scale: 2, // Crisp High-DPI export
        useCORS: true,
        logging: false,
        allowTaint: true
      });

      const image = canvas.toDataURL('image/png');
      const link = document.createElement('a');
      link.href = image;
      link.download = `${(templateName || 'dashboard').toLowerCase().replace(/[^a-z0-9]/g, '_')}_screenshot.png`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    } catch (err) {
      console.error("Dashboard screenshot error:", err);
      // Fallback to print
      window.print();
    } finally {
      actionBtns.forEach(btn => { btn.style.visibility = ''; });
    }
  };

  // Two charts per row; a heatmap takes a full row, and so does a last chart left alone.
  const halfWidthCharts = charts.filter(c => c.type !== 'heatmap');
  const visibleFilterCols = showAllFilters ? filterCols : filterCols.slice(0, VISIBLE_FILTERS);
  const hiddenFilterCount = Math.max(0, filterCols.length - VISIBLE_FILTERS);

  // Accents for each section; chart cards take the colour of their own chart.
  const accent = {
    filters: series[0],
    insights: series[5],
    model: series[1],
    preview: series[4],
    profile: series[2],
  };
  const rawScore = Number(mlData?.automl_results?.best_model?.score);
  const scoreRing = model && Number.isFinite(rawScore) && rawScore >= 0 && rawScore <= 1 ? rawScore : null;

  return (
    <div id="full-dashboard-container" className="csv-dashboard text-foreground">
      <style dangerouslySetInnerHTML={{ __html: `
        .csv-dashboard .csv-chart-grid {
          display: grid;
          grid-template-columns: repeat(2, minmax(0, 1fr));
          gap: 1.25rem;
        }
        .csv-dashboard .csv-chart-grid > .span-full { grid-column: 1 / -1; }
        .csv-dashboard .csv-kpi-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
          gap: 0.875rem;
        }
        .csv-dashboard .csv-split {
          display: grid;
          grid-template-columns: minmax(0, 7fr) minmax(0, 5fr);
          gap: 1.25rem;
        }
        .csv-dashboard .csv-table th { position: sticky; top: 0; z-index: 1; background: var(--csv-card); }
        .csv-dashboard .csv-table tbody tr:nth-child(even) { background: color-mix(in srgb, var(--accent) 3%, transparent); }
        .csv-dashboard .csv-table tbody tr:hover { background: color-mix(in srgb, var(--accent) 8%, transparent); }
        .csv-dashboard .csv-heat { border-collapse: separate; border-spacing: 3px; }
        @media (max-width: 1100px) {
          .csv-dashboard .csv-split { grid-template-columns: minmax(0, 1fr); }
        }
        @media (max-width: 860px) {
          .csv-dashboard .csv-chart-grid { grid-template-columns: minmax(0, 1fr); }
        }
        @media print {
          body { -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }
          [data-export-hide], nav, [class*="sidebar"], [id*="sidebar"] { display: none !important; }
          #full-dashboard-container { position: absolute !important; left: 0 !important; top: 0 !important; width: 100% !important; z-index: 99999 !important; }
          .csv-dashboard .csv-card { break-inside: avoid; page-break-inside: avoid; }
        }
      ` }} />

      <div className="mx-auto w-full max-w-[1440px] space-y-6">

        {/* SECTION 1: GRADIENT HERO WITH KEY METRICS */}
        <header className="csv-hero">
          <div className="flex flex-col gap-5 lg:flex-row lg:items-start lg:justify-between">
            <div className="min-w-0 space-y-2.5">
              {onBack && (
                <button
                  type="button"
                  data-export-hide
                  onClick={onBack}
                  className="csv-hero-muted inline-flex items-center gap-1.5 text-xs font-medium transition-colors hover:text-foreground"
                >
                  <ArrowLeft className="size-3.5" />
                  {backText || (isDatabase ? 'Back to databases' : 'All datasets')}
                </button>
              )}
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="truncate text-2xl font-semibold tracking-tight text-foreground sm:text-[28px]" title={templateName}>
                  {templateName}
                </h1>
                {domain && (
                  <span className="csv-glass rounded-full px-3 py-0.5 text-xs font-semibold capitalize text-foreground">
                    {String(domain).replace(/_/g, ' ')}
                  </span>
                )}
              </div>
              {context && <p className="csv-hero-muted max-w-3xl text-sm leading-relaxed">{context}</p>}
              <div className="flex flex-wrap gap-2 pt-1">
                <MetaChip icon={Rows3}>
                  {totalRows.toLocaleString()} {isDatabase ? 'records analyzed' : 'rows'}
                </MetaChip>
                {totalCols > 0 && <MetaChip icon={Columns3}>{totalCols} columns</MetaChip>}
                <MetaChip icon={BarChart2}>{charts.length} charts</MetaChip>
                {isDatabase && <MetaChip icon={Database}>Deterministic pipeline</MetaChip>}
                {model && (
                  <MetaChip icon={Brain} title={`${model.metricLabel}${model.holdout ? ' on held-out rows' : ' on validation rows'}`}>
                    {model.name} · {model.scoreText}
                  </MetaChip>
                )}
              </div>
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2" data-export-hide>
              {onRefresh && (
                <button type="button" className="csv-glass-btn" onClick={onRefresh} title="Run the analysis again on the current file">
                  <RefreshCw className="size-3.5" /> Re-run analysis
                </button>
              )}
              <button type="button" className="csv-solid-btn" onClick={handleDownloadDashboardPNG} title="Download the whole dashboard as a PNG image">
                <Download className="size-3.5" /> Download
              </button>
            </div>
          </div>

          {kpis.length > 0 ? (
            <div className="csv-kpi-grid mt-6">
              {kpis.map((k, idx) => {
                const isUp = k.trend === 'up' || k.trend === 'positive';
                const isDown = k.trend === 'down' || k.trend === 'negative';
                const KpiIcon = k.format === 'currency' ? DollarSign : k.format === 'percent' || /%$/.test(String(k.value)) ? Percent : Hash;
                return (
                  <div className="csv-glass rounded-2xl p-4" key={idx}>
                    <div className="flex items-start justify-between gap-3">
                      <span className="csv-hero-muted text-xs font-medium leading-snug">{k.label}</span>
                      <span className="inline-flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                        <KpiIcon className="size-3.5" />
                      </span>
                    </div>
                    <div className="mt-2 text-[26px] font-semibold leading-tight tracking-tight text-foreground tabular-nums">
                      {k.value}
                    </div>
                    {k.trendText ? (
                      <div className="mt-2 inline-flex items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-foreground">
                        {isUp ? <TrendingUp className="size-3.5" /> : isDown ? <TrendingDown className="size-3.5" /> : <Minus className="size-3.5" />}
                        {k.trendText}
                      </div>
                    ) : k.column ? (
                      <div className="csv-hero-faint mt-1.5 truncate text-xs" title={k.column}>
                        {humanizeColumn(k.column)}
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="csv-glass csv-hero-muted mt-6 rounded-2xl p-4 text-center text-sm">
              This file has no numeric columns to summarise as key metrics.
            </p>
          )}
        </header>

        {/* SECTION 2: FILTER BAR */}
        {filterCols.length > 0 && (
          <div ref={filterBarRef} className="csv-card px-4 py-3" style={{ '--accent': accent.filters }} data-export-hide>
            <div className="flex flex-wrap items-center gap-2">
              <span className="mr-1 inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                <span className="csv-icon size-6 rounded-md"><Filter className="size-3.5" /></span> Filters
                {activeFilterCount > 0 && (
                  <span className="rounded-full bg-primary px-1.5 text-[10px] leading-4 text-primary-foreground">{activeFilterCount}</span>
                )}
              </span>
              {visibleFilterCols.map(col => {
                const selectedVal = selectedFilters[col];
                const isOpen = activeDropdownCol === col;
                return (
                  <div key={col} className="relative">
                    <button
                      type="button"
                      aria-expanded={isOpen}
                      aria-haspopup="listbox"
                      onClick={() => setActiveDropdownCol(isOpen ? null : col)}
                      className={`inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-xs transition-colors ${
                        selectedVal
                          ? 'border-primary bg-primary/10 font-medium text-primary'
                          : 'border-border bg-background/60 text-muted-foreground hover:border-primary/40 hover:text-foreground'
                      }`}
                    >
                      <span className="max-w-[140px] truncate">{humanizeColumn(col)}</span>
                      <span className="text-muted-foreground/70">·</span>
                      <span className="max-w-[120px] truncate font-medium">{selectedVal || 'All'}</span>
                      <ChevronDown className="size-3.5 opacity-70" />
                    </button>
                    <AnimatePresence>
                      {isOpen && (
                        <motion.div
                          initial={{ opacity: 0, y: 4 }}
                          animate={{ opacity: 1, y: 0 }}
                          exit={{ opacity: 0, y: 4 }}
                          role="listbox"
                          className="absolute left-0 top-full z-50 mt-1.5 max-h-64 w-56 overflow-y-auto rounded-xl border border-border bg-popover p-1 shadow-lg"
                        >
                          {[null, ...getFilterOptions(col)].map(val => {
                            const selected = val === null ? !selectedVal : String(selectedVal) === String(val);
                            return (
                              <button
                                type="button"
                                role="option"
                                aria-selected={selected}
                                key={val === null ? '__all__' : String(val)}
                                onClick={() => handleFilterClick(col, val)}
                                className="flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-1.5 text-left text-xs text-foreground hover:bg-muted"
                              >
                                <span className="truncate">{val === null ? 'All values' : String(val)}</span>
                                {selected && <Check className="size-3.5 text-primary" />}
                              </button>
                            );
                          })}
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </div>
                );
              })}
              {hiddenFilterCount > 0 && (
                <button
                  type="button"
                  onClick={() => setShowAllFilters(v => !v)}
                  className="inline-flex h-8 items-center gap-1 rounded-full px-2.5 text-xs font-medium text-primary hover:bg-primary/10"
                >
                  {showAllFilters ? <>Fewer filters <ChevronUp className="size-3.5" /></> : <>+{hiddenFilterCount} more filters <ChevronDown className="size-3.5" /></>}
                </button>
              )}
              {activeFilterCount > 0 && (
                <button
                  type="button"
                  onClick={handleResetFilters}
                  className="ml-auto inline-flex h-8 items-center gap-1.5 rounded-full px-2.5 text-xs font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <X className="size-3.5" /> Clear filters
                </button>
              )}
            </div>
            {activeFilterCount > 0 && (
              <p className="mt-2 text-xs text-muted-foreground">
                Showing {filteredRows.length.toLocaleString()} of {rawRows.length.toLocaleString()} loaded rows. Cards and charts are recalculated for these rows.
              </p>
            )}
          </div>
        )}

        {/* SECTION 3: AI INSIGHTS + MODEL */}
        <div className={model ? 'csv-split' : ''}>
          <section className="csv-card csv-accent-top p-5 sm:p-6" style={{ '--accent': accent.insights }}>
            <SectionTitle icon={Sparkles} title="AI insights" meta={insights.length ? `${insights.length} findings from your data` : null} />
            {insights.length > 0 ? (
              <ol className="space-y-2.5">
                {insights.map((ins, idx) => {
                  const tone = TONE_STYLE[ins.tone] || TONE_STYLE.info;
                  const ToneIcon = tone.icon;
                  return (
                    <li key={idx} className={`flex gap-3 rounded-xl border-l-[3px] ${tone.border} ${tone.bg} p-3.5`}>
                      <span className={`inline-flex size-7 shrink-0 items-center justify-center rounded-lg bg-background/70 ${tone.text}`}>
                        <ToneIcon className="size-3.5" />
                      </span>
                      <div className="min-w-0">
                        <span className={`text-[11px] font-semibold uppercase tracking-wide ${tone.text}`}>
                          {tone.label}
                        </span>
                        <p className="mt-0.5 text-sm leading-relaxed text-foreground">{ins.text}</p>
                      </div>
                    </li>
                  );
                })}
              </ol>
            ) : (
              <p className="py-3 text-sm text-muted-foreground">No AI insights were generated for this file yet.</p>
            )}
          </section>

          {model && (
            <section className="csv-card csv-accent-top p-5 sm:p-6" style={{ '--accent': accent.model }}>
              <SectionTitle
                icon={Brain}
                title="Predictive model"
                meta={`${model.metricLabel}${model.holdout ? ' on held-out rows' : ' on validation rows'}`}
              />
              <div className="flex items-center gap-4 rounded-2xl p-4" style={{ background: `linear-gradient(135deg, color-mix(in srgb, ${accent.model} 14%, transparent), color-mix(in srgb, ${series[0]} 10%, transparent))` }}>
                {scoreRing != null && (
                  <svg width="76" height="76" viewBox="0 0 76 76" role="img" aria-label={`Score ${model.scoreText}`} className="shrink-0">
                    <defs>
                      <linearGradient id="csv-score-ring" x1="0" y1="0" x2="1" y2="1">
                        <stop offset="0%" stopColor={accent.model} />
                        <stop offset="100%" stopColor={series[0]} />
                      </linearGradient>
                    </defs>
                    <circle cx="38" cy="38" r="31" fill="none" stroke="var(--muted)" strokeWidth="8" />
                    <circle cx="38" cy="38" r="31" fill="none" stroke="url(#csv-score-ring)" strokeWidth="8" strokeLinecap="round"
                      strokeDasharray={2 * Math.PI * 31} strokeDashoffset={2 * Math.PI * 31 * (1 - scoreRing)} transform="rotate(-90 38 38)" />
                    <text x="38" y="42" textAnchor="middle" fontSize="13" fontWeight="600" fill="var(--foreground)">
                      {model.problemType === 'regression' || model.problemType === 'clustering' ? scoreRing.toFixed(2) : `${Math.round(scoreRing * 100)}%`}
                    </text>
                  </svg>
                )}
                <div className="min-w-0 flex-1">
                  <p className="text-xs text-muted-foreground">Best model</p>
                  <p className="truncate text-base font-semibold text-foreground">{model.name}</p>
                </div>
                <p className="text-2xl font-semibold tabular-nums text-foreground">{model.scoreText}</p>
              </div>

              {(model.leakageSuspected || model.imbalanceWarning || model.insufficientData) && (
                <div className="mt-3 space-y-2">
                  {model.leakageSuspected && (
                    <p className="flex gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-2.5 text-xs leading-relaxed text-amber-700 dark:text-amber-300">
                      <ShieldAlert className="mt-0.5 size-3.5 shrink-0" />
                      <span>A near-perfect score often means one column already contains the answer (for example a total built from other columns). Check the top drivers before relying on predictions.</span>
                    </p>
                  )}
                  {model.imbalanceWarning && (
                    <p className="flex gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-2.5 text-xs leading-relaxed text-amber-700 dark:text-amber-300">
                      <AlertTriangle className="mt-0.5 size-3.5 shrink-0" /> <span>{model.imbalanceWarning}</span>
                    </p>
                  )}
                  {model.insufficientData && (
                    <p className="flex gap-2 rounded-lg border border-border bg-muted/60 p-2.5 text-xs text-muted-foreground">
                      <AlertCircle className="mt-0.5 size-3.5 shrink-0" /> <span>Fewer than 20 rows, so the model result is not reliable.</span>
                    </p>
                  )}
                </div>
              )}

              {model.details.length > 0 && (
                <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3">
                  {model.details.map(d => (
                    <div key={d.label} className="min-w-0">
                      <dt className="text-xs text-muted-foreground">{d.label}</dt>
                      <dd className="truncate text-sm font-medium text-foreground" title={d.value}>{d.value}</dd>
                    </div>
                  ))}
                </dl>
              )}

              {model.features.length > 0 && (
                <div className="mt-5">
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Top drivers</p>
                  <ul className="space-y-2.5">
                    {model.features.map(f => (
                      <li key={f.name} className="grid grid-cols-[minmax(0,9rem)_1fr] items-center gap-3">
                        <span className="truncate text-xs text-foreground" title={f.name}>{f.name}</span>
                        <span className="h-2.5 rounded-full bg-muted">
                          <span className="block h-2.5 rounded-full" style={{ width: `${Math.max(4, f.share * 100)}%`, background: `linear-gradient(90deg, ${series[0]}, ${accent.model})` }} />
                        </span>
                      </li>
                    ))}
                  </ul>
                  <p className="mt-2 text-[11px] text-muted-foreground">Relative importance, longest bar = strongest driver.</p>
                </div>
              )}

              {model.compared.length > 1 && (
                <div className="mt-5">
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Models compared</p>
                  <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border">
                    {model.compared.map(m => (
                      <li key={m.name} className={`flex items-center justify-between px-3 py-2 text-xs ${m.best ? 'bg-primary/5' : ''}`}>
                        <span className={m.best ? 'font-semibold text-foreground' : 'text-muted-foreground'}>
                          {m.name}{m.best && <span className="ml-1.5 rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-semibold text-primary">Selected</span>}
                        </span>
                        <span className="tabular-nums text-foreground">{m.scoreText}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </section>
          )}
        </div>

        {/* SECTION 4: CHARTS GRID */}
        {charts.length > 0 ? (
          <div className="csv-chart-grid">
            {charts.map((c, i) => {
              const Icon = getChartIcon(c.type);
              const isFull = c.type === 'heatmap' || (halfWidthCharts.length % 2 === 1 && c === halfWidthCharts[halfWidthCharts.length - 1]);
              const narrative = c.subtitle && c.subtitle !== c.meta ? c.subtitle : null;
              const multi = usesCategoryColors(c);
              const chartColor = multi || c.type === 'heatmap' ? series[0] : series[i % series.length];
              return (
                <section key={i} id={`chart-card-${i}`} className={`csv-card csv-accent-top csv-hoverable flex flex-col p-5 sm:p-6 ${isFull ? 'span-full' : ''}`} style={{ '--accent': chartColor }}>
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex min-w-0 items-start gap-3">
                      <span className="csv-icon-solid size-9">
                        <Icon className="size-4" />
                      </span>
                      <div className="min-w-0">
                        <h3 className="text-sm font-semibold text-foreground">{c.title}</h3>
                        {c.meta && <p className="text-xs text-muted-foreground">{c.meta}</p>}
                      </div>
                    </div>
                    <button
                      type="button"
                      data-export-hide
                      onClick={() => handleDownloadChart(i, c.title)}
                      title="Download this chart as PNG"
                      aria-label={`Download chart ${c.title}`}
                      className="inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground"
                    >
                      <Download className="size-4" />
                    </button>
                  </div>
                  {narrative && <p className="mt-2 text-xs leading-relaxed text-muted-foreground">{narrative}</p>}
                  <div className="relative mt-4" style={{ height: c.type === 'heatmap' ? 'auto' : '290px' }}>
                    {renderRecharts(c, { series, darkMode, filteredRows, color: chartColor, multi, uid: `c${i}` })}
                  </div>
                </section>
              );
            })}
          </div>
        ) : (
          <div className="csv-card p-6 text-center text-sm text-muted-foreground">
            No charts could be planned for the columns in this file.
          </div>
        )}

        {/* SECTION 5: DATA PREVIEW TABLE */}
        {showPreviewTable && (
          <section className="csv-card csv-accent-top overflow-hidden" style={{ '--accent': accent.preview }}>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-5 py-4">
              <div className="flex items-center gap-2.5">
                <span className="csv-icon size-8"><Table2 className="size-4" /></span>
                <div>
                  <h2 className="text-sm font-semibold text-foreground">Data preview</h2>
                  <p className="text-xs text-muted-foreground">
                    Showing {Math.min(showRowsCount, filteredRows.length).toLocaleString()} of {filteredRows.length.toLocaleString()} loaded rows · {previewCols.length} columns
                    {totalRows > rawRows.length ? ` · ${totalRows.toLocaleString()} rows in the file` : ''}
                  </p>
                </div>
              </div>
            </div>
            {rawRows.length > 0 ? (
              <>
                <div className="max-h-[520px] overflow-auto">
                  <table className="csv-table w-full border-collapse text-xs">
                    <thead>
                      <tr className="border-b border-border">
                        {previewCols.map((col) => {
                          const numeric = isNumericCell(rawRows[0]?.[col]);
                          return (
                            <th
                              key={col}
                              title={humanizeColumn(col)}
                              className={`whitespace-nowrap px-4 py-2.5 text-[11px] font-semibold text-muted-foreground ${numeric ? 'text-right' : 'text-left'}`}
                            >
                              {col}
                            </th>
                          );
                        })}
                      </tr>
                    </thead>
                    <tbody>
                      {filteredRows.slice(0, showRowsCount).map((row, idx) => (
                        <tr key={idx} className="border-b border-border/60">
                          {previewCols.map((col) => {
                            const v = row[col];
                            const empty = v === null || v === undefined || v === '' || v === 'null';
                            const numeric = isNumericCell(v);
                            return (
                              <td
                                key={col}
                                title={empty ? undefined : String(v)}
                                className={`max-w-[220px] truncate whitespace-nowrap px-4 py-2.5 ${numeric ? 'text-right tabular-nums' : 'text-left'} ${empty ? 'text-muted-foreground/60' : 'text-foreground'}`}
                              >
                                {empty ? '—' : numeric ? v.toLocaleString() : String(v)}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {filteredRows.length > showRowsCount && (
                  <div className="flex justify-center border-t border-border p-3" data-export-hide>
                    <Button variant="outline" size="sm" className="rounded-full" onClick={() => setShowRowsCount(prev => prev + 25)}>
                      Show 25 more rows
                    </Button>
                  </div>
                )}
              </>
            ) : (
              <div className="p-6 text-center text-sm text-muted-foreground">No preview rows are available for this file.</div>
            )}
          </section>
        )}

        {/* SECTION 6: COLUMN PROFILE */}
        {profileRows.length > 0 && (
          <section className="csv-card" style={{ '--accent': accent.profile }}>
            <button
              type="button"
              onClick={() => setShowProfile(v => !v)}
              aria-expanded={showProfile}
              className="flex w-full items-center justify-between gap-3 px-5 py-4 text-left"
            >
              <span className="flex items-center gap-2.5">
                <span className="csv-icon size-8"><Columns3 className="size-4" /></span>
                <span>
                  <span className="block text-sm font-semibold text-foreground">Column profile</span>
                  <span className="block text-xs text-muted-foreground">
                    Type, missing values and distinct values for all {profileRows.length} columns
                  </span>
                </span>
              </span>
              {showProfile ? <ChevronUp className="size-4 text-muted-foreground" /> : <ChevronDown className="size-4 text-muted-foreground" />}
            </button>
            {showProfile && (
              <div className="overflow-x-auto border-t border-border">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border text-left text-[11px] font-semibold text-muted-foreground">
                      <th className="px-5 py-2.5">Column</th>
                      <th className="px-4 py-2.5">Type</th>
                      <th className="px-4 py-2.5">Missing</th>
                      <th className="px-5 py-2.5 text-right">Distinct values</th>
                    </tr>
                  </thead>
                  <tbody>
                    {profileRows.map(p => (
                      <tr key={p.name} className="border-b border-border/60 last:border-0">
                        <td className="px-5 py-2.5">
                          <span className="font-medium text-foreground">{p.label}</span>
                          <span className="ml-2 font-mono text-[11px] text-muted-foreground">{p.name}</span>
                        </td>
                        <td className="px-4 py-2.5">
                          <span className="rounded-md bg-muted px-2 py-0.5 text-[11px] capitalize text-muted-foreground">{p.type}</span>
                        </td>
                        <td className="px-4 py-2.5">
                          <span className="flex items-center gap-2">
                            <span className="h-1.5 w-20 rounded-full bg-muted">
                              <span className="block h-1.5 rounded-full" style={{ width: `${Math.min(100, p.missingPct)}%`, background: p.missingPct > 20 ? '#D97706' : series[1] }} />
                            </span>
                            <span className="tabular-nums text-muted-foreground">{p.missingPct.toFixed(1)}%</span>
                          </span>
                        </td>
                        <td className="px-5 py-2.5 text-right tabular-nums text-foreground">{p.unique == null ? '—' : p.unique.toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}

      </div>
    </div>
  );
};

const getChartIcon = (type) => {
  switch (type) {
    case 'bar':
    case 'horizontal_bar':
      return BarChart2;
    case 'line':
    case 'area':
      return TrendingUp;
    case 'donut':
    case 'pie':
      return PieChartIcon;
    case 'scatter':
      return Activity;
    case 'treemap':
      return LayoutGrid;
    case 'heatmap':
      return Grid;
    default:
      return Activity;
  }
};

const AXIS_TICK = { fontSize: 11, fill: 'var(--muted-foreground)' };
const TEMPORAL_COLUMN = /date|time|month|year|day|week|period|quarter/i;

/** Time axes keep one hue: colour per bar only makes sense for unordered categories. */
const looksTemporal = (c) => {
  if (TEMPORAL_COLUMN.test(String(c.x_column || c.x_field || ''))) return true;
  const names = (c.data || []).map(d => String(d?.name ?? ''));
  return names.length > 0 && names.every(n => /^\d{4}[-/]\d{1,2}/.test(n));
};

/** True when each category gets its own hue (few, unordered categories, or part-to-whole charts). */
const usesCategoryColors = (c) => {
  const n = (c.data || []).length;
  if (c.type === 'donut' || c.type === 'pie' || c.type === 'treemap') return true;
  if (c.type !== 'bar' && c.type !== 'horizontal_bar' && c.type !== undefined) return false;
  return n >= 2 && n <= MAX_CATEGORY_COLORS && !looksTemporal(c);
};

function ChartTooltip({ active, payload, label, xName, yName, swatch = null }) {
  if (!active || !payload || !payload.length) return null;
  return (
    <div className="min-w-[160px] rounded-xl border border-border bg-popover/95 px-3 py-2 shadow-lg backdrop-blur">
      <p className="text-[11px] text-muted-foreground">{xName}</p>
      <p className="text-xs font-semibold text-foreground">{formatAxisTick(label ?? payload[0]?.payload?.name, 40)}</p>
      {payload.map((p, idx) => (
        <p key={idx} className="mt-1 flex items-center gap-1.5 text-xs text-foreground">
          <span className="inline-block size-2.5 rounded-full" style={{ background: p.payload?.__color || swatch || p.color }} />
          <span className="text-muted-foreground">{yName}:</span>
          <span className="font-semibold tabular-nums">{typeof p.value === 'number' ? p.value.toLocaleString(undefined, { maximumFractionDigits: 2 }) : p.value}</span>
        </p>
      ))}
    </div>
  );
}

/** Top-to-bottom gradient for a bar (or left-to-right for horizontal bars). */
function BarGradient({ id, color, horizontal = false }) {
  return (
    <linearGradient id={id} x1="0" y1={horizontal ? '0' : '0'} x2={horizontal ? '1' : '0'} y2={horizontal ? '0' : '1'}>
      <stop offset="0%" stopColor={color} stopOpacity={horizontal ? 0.6 : 1} />
      <stop offset="100%" stopColor={color} stopOpacity={horizontal ? 1 : 0.6} />
    </linearGradient>
  );
}

const renderRecharts = (c, { series, darkMode, filteredRows = [], color = series[0], multi = false, uid = 'c' }) => {
  const rawData = c.data || [];

  if (rawData.length === 0) {
    return (
      <div className="flex h-full items-center justify-center text-xs text-muted-foreground">
        No rows match the selected filters
      </div>
    );
  }

  const xName = humanizeColumn(c.x_column || c.x_field || (c.type === 'line' || c.type === 'area' ? 'Period' : 'Category'));
  const yName = humanizeColumn(c.y_column || c.y_field || c.metric_col || 'Value');
  const grid = <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="3 4" strokeOpacity={0.8} />;
  const gid = `csv-${uid}`;

  switch (c.type) {
    case 'line':
    case 'area': {
      const data = rawData;
      return (
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 8, right: 12, left: 0, bottom: 4 }}>
            <defs>
              <linearGradient id={`${gid}-area`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={color} stopOpacity={darkMode ? 0.45 : 0.32} />
                <stop offset="100%" stopColor={color} stopOpacity={0} />
              </linearGradient>
            </defs>
            {grid}
            <XAxis dataKey="name" tick={AXIS_TICK} tickFormatter={v => formatAxisTick(v, 12)} axisLine={{ stroke: 'var(--border)' }} tickLine={false} minTickGap={24} />
            <YAxis tickFormatter={v => formatCompactNumber(v)} width={56} tick={AXIS_TICK} axisLine={false} tickLine={false} />
            <Tooltip cursor={{ stroke: color, strokeOpacity: 0.5, strokeDasharray: '3 3' }} content={<ChartTooltip xName={xName} yName={yName} swatch={color} />} />
            <Area
              type="monotone"
              dataKey="value"
              stroke={color}
              strokeWidth={c.type === 'line' ? 2.5 : 2}
              fill={`url(#${gid}-area)`}
              dot={false}
              activeDot={{ r: 5, fill: color, stroke: 'var(--csv-card, var(--card))', strokeWidth: 2 }}
            />
          </AreaChart>
        </ResponsiveContainer>
      );
    }

    case 'horizontal_bar': {
      const data = rawData.map((d, i) => ({ ...d, __color: multi ? categoryColor(series, i, d.name) : color }));
      return (
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} layout="vertical" margin={{ top: 4, right: 40, left: 4, bottom: 4 }} barCategoryGap="24%">
            <defs>
              {data.map((d, i) => <BarGradient key={i} id={`${gid}-h${i}`} color={d.__color} horizontal />)}
            </defs>
            <CartesianGrid horizontal={false} stroke="var(--border)" strokeDasharray="3 4" strokeOpacity={0.8} />
            <XAxis type="number" tickFormatter={v => formatCompactNumber(v)} tick={AXIS_TICK} axisLine={false} tickLine={false} />
            <YAxis dataKey="name" type="category" tick={AXIS_TICK} tickFormatter={v => formatAxisTick(v, 20)} axisLine={false} tickLine={false} width={140} interval={0} />
            <Tooltip cursor={{ fill: 'var(--muted)', opacity: 0.5 }} content={<ChartTooltip xName={xName} yName={yName} />} />
            <Bar dataKey="value" radius={[0, 8, 8, 0]} maxBarSize={24} background={{ fill: 'var(--muted)', fillOpacity: 0.45, radius: 8 }}>
              {data.map((d, i) => <Cell key={i} fill={`url(#${gid}-h${i})`} />)}
              {data.length <= 12 && (
                <LabelList dataKey="value" position="right" formatter={v => formatCompactNumber(v)} style={{ fontSize: 11, fill: 'var(--muted-foreground)', fontWeight: 600 }} />
              )}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      );
    }

    case 'donut':
    case 'pie': {
      const slices = foldCategories(rawData, MAX_CATEGORY_COLORS).map((s, i) => ({ ...s, __color: categoryColor(series, i, s.name) }));
      const total = slices.reduce((sum, d) => sum + d.value, 0);
      return (
        <div className="grid h-full grid-cols-1 items-center gap-5 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <div className="relative h-[240px]">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <defs>
                  {slices.map((s, i) => (
                    <linearGradient key={i} id={`${gid}-p${i}`} x1="0" y1="0" x2="1" y2="1">
                      <stop offset="0%" stopColor={s.__color} stopOpacity={1} />
                      <stop offset="100%" stopColor={s.__color} stopOpacity={0.72} />
                    </linearGradient>
                  ))}
                </defs>
                <Pie data={slices} cx="50%" cy="50%" innerRadius="56%" outerRadius="94%" paddingAngle={2} cornerRadius={6} dataKey="value" stroke="var(--csv-card, var(--card))" strokeWidth={2}>
                  {slices.map((s, index) => (
                    <Cell key={`cell-${index}`} fill={`url(#${gid}-p${index})`} />
                  ))}
                </Pie>
                <Tooltip content={<ChartTooltip xName={xName} yName={yName} />} />
              </PieChart>
            </ResponsiveContainer>
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-xl font-semibold tabular-nums text-foreground">{formatCompactNumber(total)}</span>
              <span className="text-[11px] text-muted-foreground">Total</span>
            </div>
          </div>
          <ul className="space-y-2.5">
            {slices.map((entry) => {
              const pct = total > 0 ? (entry.value / total) * 100 : 0;
              return (
                <li key={entry.name} className="text-xs">
                  <div className="flex items-center justify-between gap-3">
                    <span className="flex min-w-0 items-center gap-2">
                      <span className="size-2.5 shrink-0 rounded-full" style={{ background: entry.__color }} />
                      <span className="truncate text-foreground" title={entry.name}>{entry.name}</span>
                    </span>
                    <span className="shrink-0 tabular-nums text-muted-foreground">
                      <span className="font-semibold text-foreground">{pct.toFixed(1)}%</span> · {formatCompactNumber(entry.value)}
                    </span>
                  </div>
                  <span className="mt-1 block h-1 rounded-full bg-muted">
                    <span className="block h-1 rounded-full" style={{ width: `${Math.max(2, pct)}%`, background: entry.__color }} />
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      );
    }

    case 'scatter': {
      const points = rawData.map(d => ({
        x: d.x !== undefined ? d.x : (typeof d.name === 'number' ? d.name : parseFloat(d.name) || 0),
        y: d.y !== undefined ? d.y : (typeof d.value === 'number' ? d.value : parseFloat(d.value) || 0),
      }));
      const scatterX = humanizeColumn(c.x_column || 'X');
      const scatterY = humanizeColumn(c.y_column || 'Y');
      const ScatterTip = ({ active, payload }) => {
        if (!active || !payload || !payload.length) return null;
        const pt = payload[0].payload;
        return (
          <div className="rounded-xl border border-border bg-popover/95 px-3 py-2 text-xs shadow-lg backdrop-blur">
            <p className="text-muted-foreground">{scatterX}: <span className="font-semibold text-foreground tabular-nums">{Number(pt.x).toLocaleString()}</span></p>
            <p className="text-muted-foreground">{scatterY}: <span className="font-semibold text-foreground tabular-nums">{Number(pt.y).toLocaleString()}</span></p>
          </div>
        );
      };
      return (
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 8, right: 12, left: 0, bottom: 18 }}>
            <CartesianGrid stroke="var(--border)" strokeDasharray="3 4" strokeOpacity={0.8} />
            <XAxis type="number" dataKey="x" name={scatterX} tick={AXIS_TICK} tickFormatter={v => formatCompactNumber(v)} axisLine={{ stroke: 'var(--border)' }} tickLine={false} domain={['auto', 'auto']}
              label={{ value: scatterX, position: 'insideBottom', offset: -12, fill: 'var(--muted-foreground)', fontSize: 11 }} />
            <YAxis type="number" dataKey="y" name={scatterY} tick={AXIS_TICK} tickFormatter={v => formatCompactNumber(v)} axisLine={false} tickLine={false} width={56} domain={['auto', 'auto']} />
            <Tooltip cursor={{ strokeDasharray: '3 3', stroke: 'var(--muted-foreground)' }} content={<ScatterTip />} />
            <Scatter data={points} fill={color} fillOpacity={0.6} stroke="var(--csv-card, var(--card))" strokeWidth={1.5} />
          </ScatterChart>
        </ResponsiveContainer>
      );
    }

    case 'gauge': {
      const val = Number(rawData[0]?.value) || 0;
      const pct = Math.min(Math.max(val, 0), 100);
      return (
        <div className="flex h-full flex-col items-center justify-center">
          <svg width="220" height="122" viewBox="0 0 180 100" role="img" aria-label={`${pct.toFixed(1)}%`}>
            <defs>
              <linearGradient id={`${gid}-gauge`} x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor={series[1]} />
                <stop offset="100%" stopColor={color} />
              </linearGradient>
            </defs>
            <path d="M 20 90 A 70 70 0 0 1 160 90" fill="none" stroke="var(--muted)" strokeWidth="14" strokeLinecap="round" />
            <path d="M 20 90 A 70 70 0 0 1 160 90" fill="none" stroke={`url(#${gid}-gauge)`} strokeWidth="14" strokeLinecap="round"
              strokeDasharray="220" strokeDashoffset={220 - (220 * pct) / 100} style={{ transition: 'stroke-dashoffset 0.6s ease' }} />
          </svg>
          <div className="-mt-9 text-3xl font-semibold tabular-nums text-foreground">{val.toFixed(1)}%</div>
        </div>
      );
    }

    case 'treemap': {
      const slices = foldCategories(rawData, MAX_CATEGORY_COLORS);
      const total = slices.reduce((sum, d) => sum + d.value, 0) || 1;
      return (
        <div className="flex h-full gap-1.5">
          {slices.map((item, idx) => {
            const tile = categoryColor(series, idx, item.name);
            return (
              <div key={item.name} className="flex min-w-[60px] flex-col justify-end overflow-hidden rounded-xl p-3"
                title={`${item.name}: ${item.value.toLocaleString()}`}
                style={{ background: `linear-gradient(160deg, ${tile}, color-mix(in srgb, ${tile} 70%, #0F172A))`, flexGrow: Math.max(item.value / total, 0.08) }}>
                <span className="truncate text-[11px] font-medium text-white/90">{item.name}</span>
                <span className="text-base font-semibold text-white">{((item.value / total) * 100).toFixed(0)}%</span>
              </div>
            );
          })}
        </div>
      );
    }

    case 'heatmap': {
      let columns = c.columns || [];
      let heatData = c.data || [];

      // If columns or heatData is missing but filteredRows exist, compute correlation dynamically
      if ((columns.length === 0 || heatData.length === 0) && filteredRows && filteredRows.length > 0) {
        const sampleRow = filteredRows[0];
        const numericCols = Object.keys(sampleRow).filter(k => typeof sampleRow[k] === 'number' && !isNaN(sampleRow[k])).slice(0, 6);
        if (numericCols.length >= 2) {
          columns = numericCols;
          heatData = [];
          numericCols.forEach(c1 => {
            numericCols.forEach(c2 => {
              let val = 1.0;
              if (c1 !== c2) {
                const vals1 = filteredRows.map(r => Number(r[c1]) || 0);
                const vals2 = filteredRows.map(r => Number(r[c2]) || 0);
                const mean1 = vals1.reduce((a, b) => a + b, 0) / (vals1.length || 1);
                const mean2 = vals2.reduce((a, b) => a + b, 0) / (vals2.length || 1);
                const num = vals1.reduce((sum, v1, idx) => sum + (v1 - mean1) * (vals2[idx] - mean2), 0);
                const den1 = Math.sqrt(vals1.reduce((sum, v1) => sum + Math.pow(v1 - mean1, 2), 0));
                const den2 = Math.sqrt(vals2.reduce((sum, v2) => sum + Math.pow(v2 - mean2, 2), 0));
                val = (den1 && den2) ? num / (den1 * den2) : 0;
              }
              heatData.push({ x: c1, y: c2, value: Number(val.toFixed(2)) });
            });
          });
        }
      }

      if (columns.length === 0 || heatData.length === 0) {
        return (
          <div className="flex h-40 items-center justify-center text-xs text-muted-foreground">
            No correlation data available
          </div>
        );
      }

      const valueMap = {};
      heatData.forEach(d => {
        valueMap[`${d.x}|${d.y}`] = d.value;
      });
      const pos = darkMode ? DIVERGING_POSITIVE.dark : DIVERGING_POSITIVE.light;
      const neg = darkMode ? DIVERGING_NEGATIVE.dark : DIVERGING_NEGATIVE.light;

      return (
        <div>
          <div className="overflow-x-auto">
            <table className="csv-heat w-full text-[11px]">
              <thead>
                <tr>
                  <th />
                  {columns.map(h => (
                    <th key={h} className="px-1 pb-1.5 text-center font-medium text-muted-foreground" title={humanizeColumn(h)}>
                      <span className="mx-auto block max-w-[110px] truncate">{humanizeColumn(h)}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {columns.map((rowCol, idx) => (
                  <tr key={idx}>
                    <td className="whitespace-nowrap pr-3 text-right font-medium text-muted-foreground" title={rowCol}>{humanizeColumn(rowCol)}</td>
                    {columns.map((colCol, vIdx) => {
                      const v = Number(valueMap[`${rowCol}|${colCol}`] ?? 0);
                      const strength = Math.min(1, Math.abs(v));
                      const hue = v >= 0 ? pos : neg;
                      const bg = `color-mix(in srgb, ${hue} ${Math.round(strength * 88)}%, var(--muted))`;
                      return (
                        <td key={vIdx} className="h-11 min-w-[64px] rounded-lg text-center font-semibold tabular-nums"
                          style={{ background: bg, color: strength > 0.5 ? '#fff' : 'var(--foreground)' }}
                          title={`${humanizeColumn(rowCol)} × ${humanizeColumn(colCol)}: ${v.toFixed(2)}`}>
                          {v.toFixed(2)}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex items-center justify-end gap-2 text-[11px] text-muted-foreground">
            <span>−1</span>
            <span className="h-2 w-40 rounded-full" style={{ background: `linear-gradient(90deg, ${neg}, var(--muted), ${pos})` }} />
            <span>+1</span>
            <span className="ml-2">Negative · none · positive correlation</span>
          </div>
        </div>
      );
    }

    case 'bar':
    default: {
      const data = rawData.map((d, i) => ({ ...d, __color: multi ? categoryColor(series, i, d.name) : color }));
      const manyCategories = data.length > 6;
      return (
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 22, right: 12, left: 0, bottom: manyCategories ? 36 : 4 }} barCategoryGap={manyCategories ? '18%' : '28%'}>
            <defs>
              {multi
                ? data.map((d, i) => <BarGradient key={i} id={`${gid}-b${i}`} color={d.__color} />)
                : <BarGradient id={`${gid}-b`} color={color} />}
            </defs>
            {grid}
            <XAxis
              dataKey="name"
              tick={AXIS_TICK}
              tickFormatter={v => formatAxisTick(v, manyCategories ? 12 : 16)}
              axisLine={{ stroke: 'var(--border)' }}
              tickLine={false}
              interval={manyCategories && data.length > 14 ? 'preserveStartEnd' : 0}
              angle={manyCategories ? -30 : 0}
              textAnchor={manyCategories ? 'end' : 'middle'}
              height={manyCategories ? 56 : 30}
            />
            <YAxis tickFormatter={v => formatCompactNumber(v)} width={56} tick={AXIS_TICK} axisLine={false} tickLine={false} />
            <Tooltip cursor={{ fill: 'var(--muted)', opacity: 0.5 }} content={<ChartTooltip xName={xName} yName={yName} />} />
            <Bar dataKey="value" radius={[8, 8, 2, 2]} maxBarSize={52} fill={`url(#${gid}-b)`}>
              {multi && data.map((d, i) => <Cell key={i} fill={`url(#${gid}-b${i})`} />)}
              {!manyCategories && (
                <LabelList dataKey="value" position="top" formatter={v => formatCompactNumber(v)} style={{ fontSize: 11, fill: 'var(--muted-foreground)', fontWeight: 600 }} />
              )}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      );
    }
  }
};

const findColKey = (row, targetCol) => {
  if (!row || !targetCol) return targetCol;
  if (targetCol in row) return targetCol;
  const norm = targetCol.toLowerCase().replace(/[^a-z0-9]/g, '');
  const found = Object.keys(row).find(k => k.toLowerCase().replace(/[^a-z0-9]/g, '') === norm);
  return found || targetCol;
};

const calculateMetric = (rows, column, aggregation, label = '') => {
  if (!rows || rows.length === 0 || !column) return 0;
  const colKey = findColKey(rows[0], column);
  const values = rows.map(r => parseFloat(r[colKey])).filter(v => !isNaN(v));
  if (values.length === 0) return 0;

  let agg = aggregation?.toLowerCase();
  const colLower = String(column).toLowerCase();
  const labelLower = String(label).toLowerCase();
  
  if (!agg || agg === 'sum') {
    if (['age', 'rating', 'score', 'tenure', 'temp', 'prob', 'ratio', 'rate', 'pct', 'percent', 'satisfaction'].some(kw => colLower.includes(kw)) ||
        ['avg', 'average', 'mean', 'rate', 'ratio', 'score', 'rating'].some(kw => labelLower.includes(kw))) {
      agg = 'avg';
    }
  }

  switch (agg) {
    case 'sum':
      return values.reduce((sum, v) => sum + v, 0);
    case 'avg':
    case 'average':
    case 'mean':
      return values.reduce((sum, v) => sum + v, 0) / values.length;
    case 'count':
      return rows.length;
    case 'min':
      return Math.min(...values);
    case 'max':
      return Math.max(...values);
    default:
      return values.reduce((sum, v) => sum + v, 0);
  }
};

// Mirrors the backend compute_kpis rules: a 0/1 flag shown as a percent is averaged
// (never summed), and a percent KPI over fractions (0.1425) is scaled to 14.25.
export const computeKpiValue = (rows, column, aggregation, label = '', format = undefined) => {
  if (!rows || rows.length === 0 || !column) return 0;
  const colKey = findColKey(rows[0], column);
  const values = rows.map(r => parseFloat(r[colKey])).filter(v => !isNaN(v));
  let agg = aggregation?.toLowerCase();
  const isPercent = format === 'percent';
  if (isPercent && (!agg || agg === 'sum') && values.length > 0 && values.every(v => v === 0 || v === 1)) {
    agg = 'mean';
  }
  const computed = calculateMetric(rows, column, agg, label);
  if (isPercent && agg !== 'count' && values.length > 0 && values.every(v => v >= 0 && v <= 1)) {
    return computed * 100;
  }
  return computed;
};

const formatVal = (val, prefix = '', suffix = '') => {
  if (typeof val !== 'number' || isNaN(val)) return String(val || '—');
  const abs = Math.abs(val);
  if (abs >= 1e9) return `${prefix}${(val / 1e9).toFixed(1)}B${suffix}`;
  if (abs >= 1e6) return `${prefix}${(val / 1e6).toFixed(1)}M${suffix}`;
  if (abs >= 1e3 && (prefix || abs >= 10000)) return `${prefix}${(val / 1e3).toFixed(1)}K${suffix}`;
  return Number.isInteger(val) ? `${prefix}${val}${suffix}` : `${prefix}${val.toFixed(1)}${suffix}`;
};

const computeChartData = (rows, xCol, yCol, agg, type) => {
  if (!rows || rows.length === 0 || !xCol) return [];

  const realXCol = findColKey(rows[0], xCol);
  const groups = {};
  rows.forEach(r => {
    const key = String(r[realXCol] || 'Unknown');
    if (!groups[key]) groups[key] = [];
    groups[key].push(r);
  });

  const chartData = Object.entries(groups).map(([name, groupRows]) => {
    const val = calculateMetric(groupRows, yCol, agg);
    return { name, value: val };
  });

  return chartData.slice(0, 10);
};

// ─── SAMPLE DATA GENERATOR FUNCTIONS ─────────────────────────────────────────

// eslint-disable-next-line no-unused-vars
const getSampleDataRows = (type) => {
  if (type === 'manufacturing') {
    return [
      { Machine: 'M-101', Assembly: 3391, Dimensional: 3280, Material: 3528, Surface: 3332, Total: 13531 },
      { Machine: 'M-102', Assembly: 4196, Dimensional: 4481, Material: 5127, Surface: 4808, Total: 18612 },
      { Machine: 'M-103', Assembly: 12740, Dimensional: 12218, Material: 11027, Surface: 11264, Total: 47249 },
      { Machine: 'M-104', Assembly: 3571, Dimensional: 3905, Material: 3783, Surface: 4377, Total: 15636 },
      { Machine: 'M-105', Assembly: 2299, Dimensional: 2795, Material: 2575, Surface: 2284, Total: 9953 }
    ];
  }
  return [
    { Month: 'Jan', Assembly: 1200, Dimensional: 3280, Material: 1528, Surface: 2332, Total: 8340 },
    { Month: 'Feb', Assembly: 1500, Dimensional: 4481, Material: 1827, Surface: 2808, Total: 10616 },
    { Month: 'Mar', Assembly: 1800, Dimensional: 12218, Material: 2102, Surface: 3264, Total: 19384 }
  ];
};

const getSampleKPIs = (type, rows) => {
  if (rows && rows.length > 0) {
    const sampleRow = rows[0];
    const numericCols = Object.keys(sampleRow).filter(
      k => typeof sampleRow[k] === 'number' && !isNaN(sampleRow[k])
    );
    if (numericCols.length > 0) {
      return numericCols.slice(0, 5).map((col, idx) => {
        const sum = rows.reduce((acc, r) => acc + (Number(r[col]) || 0), 0);
        return {
          label: col.replace(/_/g, ' ').toUpperCase(),
          value: formatVal(sum),
          trend: 'flat',
          trendText: 'Dataset total',
          color: CHART_COLORS[idx % CHART_COLORS.length]
        };
      });
    }
  }

  if (type === 'manufacturing') {
    return [
      { label: 'Defect rate', value: '7.82%', trend: 'up', trendText: '0.3% vs last month', color: '#6c47ff' },
      { label: 'Efficiency', value: '82.96%', trend: 'up', trendText: '2.1% vs last month', color: '#00c2cb' },
      { label: 'Total units', value: '1.0M', trend: 'up', trendText: '12K vs last month', color: '#6c47ff' },
      { label: 'Downtime', value: '167K min', trend: 'neutral', trendText: 'No change', color: '#f59e0b' },
      { label: 'Scrap cost', value: '52.5M', trend: 'up', trendText: '1.2M vs last month', color: '#e24b4a' }
    ];
  }

  return [];
};

const getSampleCharts = (type, rows) => {
  if (rows && rows.length > 0 && type !== 'manufacturing') {
    return [
      {
        id: 'c1', title: 'Defect rate by machine', type: 'bar',
        x_column: 'Machine', y_column: 'Total', aggregation: 'sum',
        subtitle: 'M-103 is the clear outlier at 17.2K',
        color: '#6c47ff',
        data: [
          { name: 'M-103', value: 17200 },
          { name: 'M-102', value: 7100 },
          { name: 'M-104', value: 5800 },
          { name: 'M-101', value: 5000 },
          { name: 'M-105', value: 3700 }
        ]
      },
      {
        id: 'c2', title: 'Defect type breakdown', type: 'donut',
        x_column: 'Type', y_column: 'Defects', aggregation: 'sum',
        subtitle: '4 near-equal segments',
        color: '#00c2cb',
        data: [
          { name: 'Dimensional', value: 26679 },
          { name: 'Assembly', value: 26197 },
          { name: 'Surface', value: 26065 },
          { name: 'Material', value: 26040 }
        ]
      },
      {
        id: 'c3', title: 'Monthly production trend', type: 'area',
        x_column: 'Month', y_column: 'Production', aggregation: 'sum',
        subtitle: 'Seasonal peak in June, dip in April',
        color: '#f59e0b',
        data: [
          { name: 'Jan', value: 52000 },
          { name: 'Feb', value: 48000 },
          { name: 'Mar', value: 55000 },
          { name: 'Apr', value: 43000 },
          { name: 'May', value: 58000 },
          { name: 'Jun', value: 61000 },
          { name: 'Jul', value: 57000 },
          { name: 'Aug', value: 50000 },
          { name: 'Sep', value: 54000 },
          { name: 'Oct', value: 49000 },
          { name: 'Nov', value: 53000 },
          { name: 'Dec', value: 46000 }
        ]
      },
      {
        id: 'c4', title: 'Downtime by shift', type: 'bar',
        x_column: 'Shift', y_column: 'Downtime', aggregation: 'sum',
        subtitle: 'Night shift nearly 2× evening, 3× morning',
        color: '#e24b4a',
        data: [
          { name: 'Night', value: 91000 },
          { name: 'Evening', value: 48000 },
          { name: 'Morning', value: 28000 }
        ]
      },
      {
        id: 'c5', title: 'Temperature vs defect rate', type: 'scatter',
        x_column: 'Temp', y_column: 'Defects', aggregation: 'avg',
        subtitle: 'Weak positive correlation above 78°C',
        color: '#6c47ff',
        data: [
          { name: '72', value: 4.1 },
          { name: '74', value: 4.8 },
          { name: '75', value: 5.2 },
          { name: '77', value: 6.0 },
          { name: '78', value: 7.1 },
          { name: '79', value: 8.4 },
          { name: '80', value: 9.0 },
          { name: '82', value: 10.8 },
          { name: '83', value: 11.5 },
          { name: '85', value: 13.2 }
        ]
      },
      {
        id: 'c6', title: 'OEE score', type: 'gauge',
        x_column: 'OEE', y_column: 'Score', aggregation: 'avg',
        subtitle: 'Overall equipment effectiveness vs target',
        color: '#00c2cb',
        data: [{ name: 'OEE', value: 71.2 }]
      },
      {
        id: 'c7', title: 'Scrap cost by product line', type: 'treemap',
        x_column: 'Line', y_column: 'Scrap', aggregation: 'sum',
        subtitle: 'Engine Part B drives over a third of scrap cost',
        color: '#f59e0b',
        data: [
          { name: 'Engine Part B', value: 36 },
          { name: 'Suspension Unit', value: 24 },
          { name: 'Chassis Frame', value: 19 },
          { name: 'Gearbox', value: 13 },
          { name: 'Other', value: 8 }
        ]
      },
      {
        id: 'c8', title: 'Defect correlation heatmap', type: 'heatmap',
        x_column: 'Correlation', y_column: 'Matrix', aggregation: 'avg',
        subtitle: 'Dimensional and assembly defects move closely together',
        color: '#e24b4a',
        data: [
          { name: 'Correlation', value: 100 }
        ]
      }
    ];
  }

  // Fallback e-commerce sample charts
  return [
    {
      id: 'c1', title: 'Monthly Revenue Growth', type: 'area',
      x_column: 'Month', y_column: 'Revenue', aggregation: 'sum',
      data: computeChartData(rows, 'Month', 'Revenue', 'sum')
    },
    {
      id: 'c2', title: 'City Performance Breakdown', type: 'donut',
      x_column: 'City', y_column: 'Revenue', aggregation: 'sum',
      data: computeChartData(rows, 'City', 'Revenue', 'sum')
    },
    {
      id: 'c3', title: 'Product Order Volumes', type: 'horizontal_bar',
      x_column: 'Status', y_column: 'Units', aggregation: 'sum',
      data: computeChartData(rows, 'Status', 'Units', 'sum')
    },
    {
      id: 'c4', title: 'Freight Semicircle', type: 'gauge',
      x_column: 'Month', y_column: 'Freight', aggregation: 'avg',
      data: [{ name: 'Freight Target', value: 76.5 }]
    }
  ];
};

const getSampleInsights = (type) => {
  if (type === 'manufacturing') {
    return [
      'Machine M-103 accounts for 34% of all defects despite running only 22% of total hours — likely a calibration issue.',
      'Night shift downtime is 3.2× higher than morning — staffing and lighting review recommended.',
      'Scrap cost grew 1.2M this month — correlated with Engine Part B and Suspension Unit product lines.'
    ];
  }
  return [
    'Revenue increased by 8.4% compared to previous monthly calculations.',
    'Karachi and Lahore accounts for 68% of overall transaction volume.',
    'Delivery logistics freight costs decreased by 4.5% due to optimized shipping routes.'
  ];
};

// Map components for unified rendering
export const ECommerceTemplate = DataSpeakDashboard;
export const ManufacturingTemplate = DataSpeakDashboard;
export default DataSpeakDashboard;
