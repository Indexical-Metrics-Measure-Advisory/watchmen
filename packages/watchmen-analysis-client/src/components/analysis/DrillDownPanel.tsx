import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Separator } from '@/components/ui/separator';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Input } from '@/components/ui/input';
import { Checkbox } from '@/components/ui/checkbox';
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, PieChart, Pie, Cell, LineChart, Line } from 'recharts';
import { AlertCircle, BarChart3, ChevronRight, Loader2, Plus, Search, X } from 'lucide-react';
import { MetricDimension } from '@/model/analysis';
import type { ChartDatum } from '@/components/bi/charts/types';
import { inferType } from '@/components/bi/utils';
import { findDimensionsByMetric } from '@/services/metricsManagementService';
import { metricsService } from '@/services/metricsService';
import { buildDrillDownWhere, transformMetricFlowToChart } from '@/utils/biAnalysisUtils';
import type { DrillDownWhereFilter } from '@/utils/biAnalysisUtils';

interface DrillDownPanelProps {
  metricId: string;
  metricName: string;
  isOpen: boolean;
  onClose: () => void;
  onDrillDown?: (dimension: string, value: string) => void;
}

/** A value that was drilled into; every displayed chart is filtered by the fixed values */
export type DrillDownFilter = DrillDownWhereFilter;

interface DrillDownRow {
  name: string;
  value: number;
  percentage: number;
}

interface DrillDownChartState {
  rows: DrillDownRow[] | null;
  hasMore: boolean;
  loading: boolean;
  error: string | null;
}

interface ChartRequest {
  key: string;
  grain?: string;
  groupBy: string;
  limit: number;
}

const COLORS = ['#0088FE', '#00C49F', '#FFBB28', '#FF8042', '#8884D8', '#82CA9D'];
const CATEGORY_LIMIT = 15;
const DEFAULT_GRAIN = 'month';
const CHART_HEIGHT = 220;
const EMPTY_CHART: DrillDownChartState = { rows: null, hasMore: false, loading: false, error: null };

// A time dimension shows the newest periods rather than the largest values, as many as listed here
const TIME_GRAINS = [
  { value: 'day', label: 'Day', periods: 30 },
  { value: 'week', label: 'Week', periods: 26 },
  { value: 'month', label: 'Month', periods: 12 },
  { value: 'quarter', label: 'Quarter', periods: 12 },
  { value: 'year', label: 'Year', periods: 10 }
];

const dimKey = (dim: MetricDimension) => dim.qualified_name || dim.name;

const isTimeDimension = (dim: MetricDimension) => {
  // the metricflow API reports the type in `type`; only payloads without any type fall back to the name heuristic
  const declared = (dim.type ?? dim.dimensionType ?? '').toString().toUpperCase();
  return declared ? declared === 'TIME' : inferType(dim) === 'TIME';
};

const periodsFor = (grain: string) => TIME_GRAINS.find(item => item.value === grain)?.periods ?? 0;

// percentages are shares of the rows the server returned
const toRows = (chartData: ChartDatum[]): DrillDownRow[] => {
  const total = chartData.reduce((sum, item) => sum + (Number(item.value) || 0), 0);
  return chartData.map(item => {
    // time rows are keyed `date` instead of `name` (see transformMetricFlowToChart)
    const label = item.name ?? item.date;
    const value = Number(item.value) || 0;
    return {
      name: label ? String(label) : 'Unknown',
      value,
      percentage: total > 0 ? value / total * 100 : 0
    };
  });
};

const errorMessage = (error: unknown) => (error instanceof Error ? error.message : String(error));

export const DrillDownPanel: React.FC<DrillDownPanelProps> = ({
  metricId,
  metricName,
  isOpen,
  onClose,
  onDrillDown
}) => {
  const [dimensions, setDimensions] = useState<MetricDimension[]>([]);
  // one chart is shown per selected dimension
  const [selected, setSelected] = useState<string[]>([]);
  const [filters, setFilters] = useState<DrillDownFilter[]>([]);
  const [grains, setGrains] = useState<Record<string, string>>({});
  const [chartTypes, setChartTypes] = useState<Record<string, 'bar' | 'pie'>>({});
  const [charts, setCharts] = useState<Record<string, DrillDownChartState>>({});
  // starts true: the first frame would otherwise flash an empty state before the dimensions arrive
  const [dimensionsLoading, setDimensionsLoading] = useState(true);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pickerQuery, setPickerQuery] = useState('');
  // the period the pointer is on, per trend chart
  const [hovered, setHovered] = useState<Record<string, string | null>>({});
  const [target, setTarget] = useState({ open: isOpen, metricId });
  // signature of the request each chart last completed, so that charts unaffected by a change are not fetched again
  const completed = useRef(new Map<string, string>());

  // The panel can stay mounted between opens. Everything of the previous target
  // is reset while rendering, so neither the screen nor an effect ever sees its
  // stale charts for a moment.
  if (target.open !== isOpen || target.metricId !== metricId) {
    setTarget({ open: isOpen, metricId });
    setDimensions([]);
    setSelected([]);
    setFilters([]);
    setGrains({});
    setChartTypes({});
    setCharts({});
    setHovered({});
    setDimensionsLoading(true);
  }

  // Load the available dimensions when the panel opens
  useEffect(() => {
    if (!isOpen || !metricId) {
      return;
    }

    let cancelled = false;
    completed.current.clear();
    findDimensionsByMetric(metricId)
      .then(response => {
        if (cancelled) {
          return;
        }
        const dims = response.dimensions || [];
        setDimensions(dims);
        // a breakdown starts on a categorical dimension; time dimensions are trends
        const first = dims.find(dim => !isTimeDimension(dim)) ?? dims[0];
        if (first) {
          setSelected([dimKey(first)]);
        }
      })
      .catch(error => {
        console.error('Error loading dimensions:', error);
      })
      .finally(() => {
        if (!cancelled) {
          setDimensionsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [isOpen, metricId]);

  const byKey = useMemo(() => new Map(dimensions.map(dim => [dimKey(dim), dim])), [dimensions]);
  const fixedKeys = useMemo(() => new Set(filters.map(filter => filter.dimension)), [filters]);
  // a dimension with a fixed value is summarised in the breadcrumb instead of a chart
  const visible = useMemo(() => selected.filter(key => !fixedKeys.has(key)), [selected, fixedKeys]);
  const where = buildDrillDownWhere(filters);

  // what to fetch for every visible chart
  const requests = useMemo<ChartRequest[]>(() => visible.map(key => {
    const grain = isTimeDimension(byKey.get(key) ?? { name: key }) ? (grains[key] ?? DEFAULT_GRAIN) : undefined;
    return { key, grain, groupBy: grain ? `${key}__${grain}` : key, limit: grain ? periodsFor(grain) : CATEGORY_LIMIT };
  }), [visible, byKey, grains]);

  // Load the charts whose request changed; adding a dimension leaves the other charts untouched
  useEffect(() => {
    const signatureOf = (request: ChartRequest) => `${request.groupBy}\u0000${where ?? ''}`;
    const pending = requests.filter(request => completed.current.get(request.key) !== signatureOf(request));
    if (pending.length === 0) {
      return;
    }

    // charts of a superseded batch must not write state
    let alive = true;
    const patch = (key: string, state: Partial<DrillDownChartState>) => {
      setCharts(prev => ({ ...prev, [key]: { ...(prev[key] ?? EMPTY_CHART), ...state } }));
    };

    pending.forEach(({ key, grain, groupBy, limit }) => {
      patch(key, { loading: true, error: null });
      metricsService.getMetricValue({
        metric: metricId,
        group_by: [groupBy],
        where,
        // the server keeps the largest rows; a trend wants the newest periods instead
        order: grain ? [`-${groupBy}`] : undefined,
        limit
      })
        .then(response => {
          if (!alive) {
            return;
          }
          const chartData = transformMetricFlowToChart(response, { isTimeDimension: () => Boolean(grain) }).rows;
          const rows = toRows(chartData);
          completed.current.set(key, `${groupBy}\u0000${where ?? ''}`);
          patch(key, { rows, hasMore: rows.length >= limit, loading: false });
        })
        .catch(error => {
          console.error(`Error loading the drill-down chart for [${key}]:`, error);
          if (alive) {
            patch(key, { error: errorMessage(error), loading: false });
          }
        });
    });

    return () => {
      alive = false;
      pending.forEach(({ key }) => patch(key, { loading: false }));
    };
  }, [metricId, requests, where]);

  const toggleDimension = (key: string) => {
    if (selected.includes(key)) {
      setSelected(prev => prev.filter(item => item !== key));
      // a dimension that is taken away takes its fixed value and chart with it
      completed.current.delete(key);
      setFilters(prev => prev.filter(filter => filter.dimension !== key));
      setCharts(prev => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
    } else {
      setSelected(prev => [...prev, key]);
    }
  };

  // fixing a value in one chart filters every other chart by it
  const fixValue = (key: string, value: string) => {
    if (filters.some(filter => filter.dimension === key && filter.value === value)) {
      return;
    }
    const grain = requests.find(item => item.key === key)?.grain;
    setFilters(prev => [...prev.filter(filter => filter.dimension !== key), { dimension: key, value, grain }]);
    if (onDrillDown) {
      onDrillDown(key, value);
    }
  };

  // keep the first `level` filters, which releases the dimension of that level again
  const drillBack = (level: number) => {
    setFilters(prev => prev.slice(0, level));
  };

  // recharts hands its element handlers the rendered entry; the source row is the entry's payload
  const fixFromEntry = (key: string, entry?: { name?: unknown; payload?: { name?: unknown } }) => {
    const name = entry?.payload?.name ?? entry?.name;
    if (typeof name === 'string') {
      fixValue(key, name);
    }
  };

  const formatValue = (value: number): string => {
    if (value >= 1000000) {
      return `${(value / 1000000).toFixed(1)}M`;
    } else if (value >= 1000) {
      return `${(value / 1000).toFixed(1)}K`;
    }
    return value.toString();
  };

  const renderChart = (key: string, rows: DrillDownRow[], grain: string | undefined, chartType: 'bar' | 'pie') => {
    const hoveredPoint = hovered[key] ?? null;

    if (grain) {
      // Hovering a period makes the chart draw its own, handler-less active dot on top of the
      // data point, so the click is taken on the whole plot for the period the pointer is on.
      return (
        <div
          style={{ cursor: hoveredPoint ? 'pointer' : 'default' }}
          onClick={() => { if (hoveredPoint) fixValue(key, hoveredPoint); }}
        >
          <ResponsiveContainer width="100%" height={CHART_HEIGHT}>
            <LineChart
              data={rows}
              margin={{ top: 10, right: 16, bottom: 0, left: 0 }}
              onMouseMove={(state: { activeLabel?: string }) => setHovered(prev => ({ ...prev, [key]: state?.activeLabel ?? null }))}
              onMouseLeave={() => setHovered(prev => ({ ...prev, [key]: null }))}
            >
              {/* the padding keeps the first and last period inside the plot, where the pointer can reach them */}
              <XAxis dataKey="name" tick={{ fontSize: 11 }} tickMargin={6} minTickGap={40} padding={{ left: 12, right: 12 }} />
              <YAxis tickFormatter={formatValue} tick={{ fontSize: 11 }} />
              <Tooltip formatter={(value: number) => [formatValue(value), 'Value']} />
              <Line type="monotone" dataKey="value" stroke="#0088FE" strokeWidth={2} dot={{ r: 3 }} activeDot={{ r: 5 }} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      );
    }

    if (chartType === 'pie') {
      return (
        <ResponsiveContainer width="100%" height={CHART_HEIGHT}>
          <PieChart>
            <Pie
              data={rows}
              cx="50%"
              cy="50%"
              labelLine={false}
              label={({ name, percentage }) => `${name}: ${Number(percentage).toFixed(1)}%`}
              outerRadius={72}
              fill="#8884d8"
              dataKey="value"
              style={{ cursor: 'pointer' }}
              onClick={(entry) => fixFromEntry(key, entry)}
            >
              {rows.map((row, index) => (
                <Cell key={row.name} fill={COLORS[index % COLORS.length]} />
              ))}
            </Pie>
            <Tooltip formatter={(value: number) => [formatValue(value), 'Value']} />
          </PieChart>
        </ResponsiveContainer>
      );
    }

    return (
      <ResponsiveContainer width="100%" height={CHART_HEIGHT}>
        <BarChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <XAxis dataKey="name" angle={-45} textAnchor="end" height={70} fontSize={11} />
          <YAxis tickFormatter={formatValue} tick={{ fontSize: 11 }} />
          <Tooltip formatter={(value: number) => [formatValue(value), 'Value']} />
          <Bar dataKey="value" fill="#0088FE" style={{ cursor: 'pointer' }} onClick={(entry) => fixFromEntry(key, entry)} />
        </BarChart>
      </ResponsiveContainer>
    );
  };

  const renderChartCard = (key: string) => {
    const grain = requests.find(item => item.key === key)?.grain;
    const chart = charts[key] ?? EMPTY_CHART;
    const rows = chart.rows ?? [];
    const chartType = chartTypes[key] ?? 'bar';
    const caption = grain
      ? `Latest ${rows.length} ${grain}${rows.length === 1 ? '' : 's'}`
      : (chart.hasMore ? `Top ${rows.length} by value, more available` : `${rows.length} values`);

    return (
      <div className="rounded-lg border p-3 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            <h4 className="text-sm font-semibold truncate" title={key}>{key}</h4>
            {rows.length > 0 && <div className="text-xs text-muted-foreground">{caption}</div>}
          </div>
          {grain ? (
            <div className="flex items-center gap-2">
              <span className="text-xs text-muted-foreground">Granularity</span>
              <Select value={grain} onValueChange={(value) => setGrains(prev => ({ ...prev, [key]: value }))}>
                <SelectTrigger className="h-8 w-28">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {TIME_GRAINS.map(item => (
                    <SelectItem key={item.value} value={item.value}>{item.label}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          ) : (
            <Select value={chartType} onValueChange={(value: 'bar' | 'pie') => setChartTypes(prev => ({ ...prev, [key]: value }))}>
              <SelectTrigger className="h-8 w-24">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="bar">Bar</SelectItem>
                <SelectItem value="pie">Pie</SelectItem>
              </SelectContent>
            </Select>
          )}
        </div>

        {chart.rows === null && chart.loading && (
          <div className="flex items-center justify-center text-sm text-muted-foreground" style={{ height: CHART_HEIGHT }}>
            <Loader2 className="h-5 w-5 animate-spin mr-2" />
            <span>Loading...</span>
          </div>
        )}
        {chart.error && (
          <div className="text-center py-8 text-red-500">
            <AlertCircle className="h-10 w-10 mx-auto mb-2 opacity-50" />
            <p>Failed to load this chart</p>
            <p className="text-xs mt-1 text-muted-foreground break-all">{chart.error}</p>
          </div>
        )}
        {chart.rows !== null && !chart.error && rows.length === 0 && (
          <div className="flex items-center justify-center text-gray-500" style={{ height: CHART_HEIGHT }}>
            No data for this dimension under the current filters
          </div>
        )}
        {rows.length > 0 && !chart.error && (
          <>
            <div className="relative bg-gray-50 rounded-lg p-2">
              <div className={chart.loading ? 'opacity-50 pointer-events-none' : ''}>
                {renderChart(key, rows, grain, chartType)}
              </div>
              {chart.loading && (
                <div className="absolute inset-0 flex items-center justify-center">
                  <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
                </div>
              )}
            </div>
            <ScrollArea className="h-28 border rounded">
              <div className="p-2 space-y-0.5">
                {rows.map((row, index) => (
                  <div
                    key={row.name}
                    className="flex items-center justify-between gap-3 p-1.5 hover:bg-gray-50 rounded cursor-pointer"
                    onClick={() => fixValue(key, row.name)}
                  >
                    <div className="flex items-center space-x-2 min-w-0">
                      <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: COLORS[index % COLORS.length] }} />
                      <span className="font-medium truncate" title={row.name}>{row.name}</span>
                    </div>
                    <div className="flex items-center gap-3 text-sm text-gray-600 shrink-0">
                      <span>{formatValue(row.value)}</span>
                      <span className="w-14 text-right">{row.percentage.toFixed(1)}%</span>
                      <ChevronRight className="w-4 h-4 text-muted-foreground" />
                    </div>
                  </div>
                ))}
              </div>
            </ScrollArea>
          </>
        )}
      </div>
    );
  };

  if (!isOpen) return null;

  const pickerNeedle = pickerQuery.trim().toLowerCase();
  const pickerOptions = dimensions.filter(dim => {
    if (!pickerNeedle) return true;
    return `${dimKey(dim)} ${dim.description ?? ''}`.toLowerCase().includes(pickerNeedle);
  });

  return (
    <Dialog open={isOpen} onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className={`max-h-[90vh] overflow-y-auto p-0 gap-0 ${visible.length > 1 ? 'max-w-6xl' : 'max-w-4xl'}`}>
        <Card className="border-0 shadow-none">
        <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-4 pr-10">
          <DialogTitle asChild>
            <CardTitle className="text-xl font-semibold">
              <BarChart3 className="inline-block w-5 h-5 mr-2" />
              Drill Down Analysis: {metricName}
            </CardTitle>
          </DialogTitle>
        </CardHeader>

        <CardContent className="space-y-3">
          {/* Every selected dimension gets its own chart */}
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium mr-1">Dimensions</span>
            {selected.map(key => (
              <Badge key={key} variant="outline" className="h-7 gap-1.5 pl-2 pr-1">
                {key}
                <button
                  type="button"
                  aria-label={`Remove ${key}`}
                  className="rounded-full p-0.5 hover:bg-muted"
                  onClick={() => toggleDimension(key)}
                >
                  <X className="h-3 w-3" />
                </button>
              </Badge>
            ))}

            <Popover
              modal
              open={pickerOpen}
              onOpenChange={(open) => { setPickerOpen(open); if (!open) setPickerQuery(''); }}
            >
              <PopoverTrigger asChild>
                <Button variant="outline" size="sm" className="h-7" disabled={dimensions.length === 0}>
                  <Plus className="h-3 w-3 mr-1" />
                  Add dimension
                </Button>
              </PopoverTrigger>
              <PopoverContent className="w-80 p-0" align="start">
                <div className="relative border-b">
                  <Search className="absolute left-2 top-2.5 h-4 w-4 text-muted-foreground" />
                  <Input
                    value={pickerQuery}
                    onChange={(event) => setPickerQuery(event.target.value)}
                    placeholder="Search dimensions"
                    className="h-9 pl-8 border-0 focus-visible:ring-0"
                  />
                </div>
                <ScrollArea className="h-60">
                  <div className="p-1">
                    {pickerOptions.length === 0 && (
                      <div className="px-2 py-6 text-center text-sm text-muted-foreground">No dimension matches</div>
                    )}
                    {pickerOptions.map(dim => {
                      const key = dimKey(dim);
                      const isChecked = selected.includes(key);
                      return (
                        <div
                          key={key}
                          className={`flex items-center gap-2 px-2 py-1.5 rounded-sm text-sm cursor-pointer ${isChecked ? 'bg-accent/50' : 'hover:bg-accent/20'}`}
                          onClick={() => toggleDimension(key)}
                        >
                          <Checkbox
                            checked={isChecked}
                            onCheckedChange={() => toggleDimension(key)}
                            onClick={(event) => event.stopPropagation()}
                            className="h-4 w-4"
                          />
                          <div className="min-w-0 flex-1">
                            <div className="truncate">{key}</div>
                            {dim.description && (
                              <div className="truncate text-xs text-muted-foreground" title={dim.description}>
                                {dim.description}
                              </div>
                            )}
                          </div>
                          {isTimeDimension(dim) && (
                            <Badge variant="secondary" className="shrink-0 text-[10px]">Time</Badge>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </ScrollArea>
              </PopoverContent>
            </Popover>
          </div>

          {/* Where we are: every fixed value is a way back */}
          {filters.length > 0 && (
            <div className="flex flex-wrap items-center gap-1 text-sm">
              <button type="button" className="text-primary hover:underline" onClick={() => drillBack(0)}>
                All
              </button>
              {filters.map((filter, index) => (
                <React.Fragment key={filter.dimension}>
                  <ChevronRight className="h-3.5 w-3.5 text-muted-foreground" />
                  <button
                    type="button"
                    className="text-primary hover:underline"
                    onClick={() => drillBack(index)}
                  >
                    {filter.dimension} = {filter.value}
                  </button>
                </React.Fragment>
              ))}
            </div>
          )}

          <Separator />

          {dimensionsLoading && (
            <div className="flex items-center justify-center py-8">
              <Loader2 className="h-6 w-6 animate-spin mr-2" />
              <span>Loading drill-down data...</span>
            </div>
          )}

          {!dimensionsLoading && dimensions.length === 0 && (
            <div className="text-center py-8 text-gray-500">
              <BarChart3 className="h-12 w-12 mx-auto mb-2 opacity-50" />
              <p>No dimensions available for this metric</p>
            </div>
          )}

          {!dimensionsLoading && dimensions.length > 0 && selected.length === 0 && (
            <div className="text-center py-8 text-gray-500">
              <BarChart3 className="h-12 w-12 mx-auto mb-2 opacity-50" />
              <p>Pick a dimension to start drilling</p>
            </div>
          )}

          {!dimensionsLoading && selected.length > 0 && visible.length === 0 && (
            <div className="text-center py-8 text-gray-500">
              <BarChart3 className="h-12 w-12 mx-auto mb-2 opacity-50" />
              <p>Every selected dimension has a fixed value now.</p>
              <p className="text-sm">Remove one from the filter line to go back, or add a dimension to keep drilling.</p>
            </div>
          )}

          {!dimensionsLoading && visible.length > 0 && (
            <div className="space-y-3">
              <p className="text-xs text-muted-foreground">
                Click a bar, point or row to drill into it: the other charts follow, and the one you clicked moves up to the filter line.
              </p>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {visible.map(key => renderChartCard(key))}
              </div>
            </div>
          )}
        </CardContent>
      </Card>
      </DialogContent>
    </Dialog>
  );
};
