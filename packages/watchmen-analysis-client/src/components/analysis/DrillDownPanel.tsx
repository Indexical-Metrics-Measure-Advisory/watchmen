import React, { useState, useEffect } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Badge } from '@/components/ui/badge';
import { Separator } from '@/components/ui/separator';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Loader2, TrendingDown, TrendingUp, Filter, X, BarChart3, AlertCircle } from 'lucide-react';
import { MetricDimension } from '@/model/analysis';
import { findDimensionsByMetric } from '@/services/metricsManagementService';
import { metricsService } from '@/services/metricsService';
import { transformMetricFlowToChartData, buildDrillDownWhere } from '@/utils/biAnalysisUtils';
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, PieChart, Pie, Cell } from 'recharts';

interface DrillDownPanelProps {
  metricId: string;
  metricName: string;
  isOpen: boolean;
  onClose: () => void;
  onDrillDown?: (dimension: string, value: string) => void;
}

export interface DrillDownFilter {
  dimension: string;
  value: string;
  operator?: 'equals' | 'contains' | 'greater_than' | 'less_than';
}

export interface DrillDownResponse {
  dimension: string;
  data: Array<{
    name: string;
    value: number;
    percentage: number;
    [key: string]: unknown;
  }>;
  totalCount: number;
  hasMore: boolean;
}

const COLORS = ['#0088FE', '#00C49F', '#FFBB28', '#FF8042', '#8884D8', '#82CA9D'];
const DRILL_DOWN_LIMIT = 15;

export const DrillDownPanel: React.FC<DrillDownPanelProps> = ({
  metricId,
  metricName,
  isOpen,
  onClose,
  onDrillDown
}) => {
  const [dimensions, setDimensions] = useState<MetricDimension[]>([]);
  const [selectedDimension, setSelectedDimension] = useState<string>('');
  const [drillDownData, setDrillDownData] = useState<DrillDownResponse | null>(null);
  const [appliedFilters, setAppliedFilters] = useState<DrillDownFilter[]>([]);
  const [loading, setLoading] = useState(false);
  // starts true: the first frame would otherwise flash an empty state before the effect below runs
  const [dimensionsLoading, setDimensionsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [chartType, setChartType] = useState<'bar' | 'pie'>('bar');

  // Load available dimensions when the panel opens. The panel stays mounted
  // between opens, so everything fetched for the previous target is dropped
  // first: when both metrics share the same first dimension, the selection
  // does not change and the chart below would never be re-queried, leaving the
  // previous metric's data on screen.
  useEffect(() => {
    if (!isOpen || !metricId) {
      return;
    }

    setDimensions([]);
    setSelectedDimension('');
    setAppliedFilters([]);
    setDrillDownData(null);
    setLoadError(null);
    setLoading(false);

    let cancelled = false;
    setDimensionsLoading(true);
    findDimensionsByMetric(metricId)
      .then(response => {
        if (cancelled) {
          return;
        }
        const dims = response.dimensions || [];
        setDimensions(dims);
        if (dims.length > 0) {
          setSelectedDimension(dims[0].qualified_name || dims[0].name);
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

  // Load drill-down data when the dimension or the filters change
  useEffect(() => {
    if (!selectedDimension) {
      return;
    }

    // a superseded request (dimension switched mid-flight, panel closed) must not write state
    let cancelled = false;
    const loadDrillDownData = async () => {
      setLoading(true);
      setLoadError(null);
      try {
        const where = buildDrillDownWhere(appliedFilters);

        const response = await metricsService.getMetricValue({
          metric: metricId,
          group_by: [selectedDimension],
          where: where,
          limit: DRILL_DOWN_LIMIT
        });
        if (cancelled) {
          return;
        }

        const chartData = transformMetricFlowToChartData(response);

        // Calculate total for percentages
        const total = chartData.reduce((sum, item) => sum + (Number(item.value) || 0), 0);

        const formattedData = chartData.map(item => {
          // time dimensions are keyed `date` instead of `name` (see transformMetricFlowToChart)
          const label = item.name ?? item.date;
          return {
            name: label ? String(label) : 'Unknown',
            value: Number(item.value) || 0,
            percentage: total > 0 ? ((Number(item.value) || 0) / total * 100) : 0
          };
        });

        setDrillDownData({
          dimension: selectedDimension,
          data: formattedData,
          totalCount: formattedData.length,
          hasMore: formattedData.length >= DRILL_DOWN_LIMIT
        });
      } catch (error) {
        console.error('Error loading drill-down data:', error);
        if (!cancelled) {
          setLoadError(error instanceof Error ? error.message : String(error));
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };

    loadDrillDownData();

    return () => {
      cancelled = true;
    };
  }, [metricId, selectedDimension, appliedFilters]);

  const handleDimensionChange = (dimension: string) => {
    setSelectedDimension(dimension);
    setAppliedFilters([]); // Clear filters when changing dimension
  };

  const addFilter = (dimension: string, value: string) => {
    const newFilter: DrillDownFilter = {
      dimension,
      value,
      operator: 'equals'
    };
    setAppliedFilters(prev => [...prev, newFilter]);
    if (onDrillDown) {
      onDrillDown(dimension, value);
    }
  };

  const removeFilter = (index: number) => {
    setAppliedFilters(prev => prev.filter((_, i) => i !== index));
  };

  const formatValue = (value: number): string => {
    if (value >= 1000000) {
      return `${(value / 1000000).toFixed(1)}M`;
    } else if (value >= 1000) {
      return `${(value / 1000).toFixed(1)}K`;
    }
    return value.toString();
  };

  const renderChart = () => {
    if (!drillDownData?.data) return null;

    if (chartType === 'pie') {
      return (
        <ResponsiveContainer width="100%" height={300}>
          <PieChart>
            <Pie
              data={drillDownData.data}
              cx="50%"
              cy="50%"
              labelLine={false}
              label={({ name, percentage }) => `${name}: ${Number(percentage).toFixed(1)}%`}
              outerRadius={80}
              fill="#8884d8"
              dataKey="value"
            >
              {drillDownData.data.map((entry, index) => (
                <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
              ))}
            </Pie>
            <Tooltip formatter={(value: number) => [formatValue(value), 'Value']} />
          </PieChart>
        </ResponsiveContainer>
      );
    }

    return (
      <ResponsiveContainer width="100%" height={300}>
        <BarChart data={drillDownData.data}>
          <XAxis 
            dataKey="name" 
            angle={-45}
            textAnchor="end"
            height={80}
            fontSize={12}
          />
          <YAxis tickFormatter={formatValue} />
          <Tooltip 
            formatter={(value: number) => [formatValue(value), 'Value']}
            labelFormatter={(label) => `${label}`}
          />
          <Bar 
            dataKey="value" 
            fill="#0088FE"
            onClick={(data) => {
              if (data && data.name) {
                addFilter(selectedDimension, data.name);
              }
            }}
            style={{ cursor: 'pointer' }}
          />
        </BarChart>
      </ResponsiveContainer>
    );
  };

  if (!isOpen) return null;

  return (
    <Dialog open={isOpen} onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="max-w-4xl max-h-[90vh] overflow-y-auto p-0 gap-0">
        <Card className="border-0 shadow-none">
        <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-4 pr-10">
          <DialogTitle asChild>
            <CardTitle className="text-xl font-semibold">
              <BarChart3 className="inline-block w-5 h-5 mr-2" />
              Drill Down Analysis: {metricName}
            </CardTitle>
          </DialogTitle>
        </CardHeader>
        
        <CardContent className="space-y-4">
          {/* Dimension Selection */}
          <div className="flex items-center space-x-4">
            <div className="flex-1">
              <label className="text-sm font-medium mb-2 block">Select Dimension</label>
              <Select value={selectedDimension} onValueChange={handleDimensionChange}>
                <SelectTrigger>
                  <SelectValue placeholder="Choose a dimension to analyze" />
                </SelectTrigger>
                <SelectContent>
                  {dimensions.map((dim) => (
                    <SelectItem key={dim.qualified_name || dim.name} value={dim.qualified_name || dim.name}>
                      <div className="flex items-center justify-between w-full">
                        <span>{dim.name}</span>
                        {dim.importance && (
                          <Badge variant="secondary" className="ml-2">
                            {Math.round(dim.importance * 100)}%
                          </Badge>
                        )}
                      </div>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            
            <div className="flex items-center space-x-2">
              <label className="text-sm font-medium">Chart Type:</label>
              <Select value={chartType} onValueChange={(value: 'bar' | 'pie') => setChartType(value)}>
                <SelectTrigger className="w-24">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="bar">Bar</SelectItem>
                  <SelectItem value="pie">Pie</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>

          {/* Applied Filters */}
          {appliedFilters.length > 0 && (
            <div className="space-y-2">
              <label className="text-sm font-medium flex items-center">
                <Filter className="w-4 h-4 mr-1" />
                Applied Filters
              </label>
              <div className="flex flex-wrap gap-2">
                {appliedFilters.map((filter, index) => (
                  <Badge key={index} variant="outline" className="flex items-center gap-1">
                    {filter.dimension}: {filter.value}
                    <Button
                      variant="ghost"
                      size="sm"
                      className="h-4 w-4 p-0 hover:bg-transparent"
                      onClick={() => removeFilter(index)}
                    >
                      <X className="h-3 w-3" />
                    </Button>
                  </Badge>
                ))}
              </div>
            </div>
          )}

          <Separator />

          {/* Loading State */}
          {(loading || dimensionsLoading) && (
            <div className="flex items-center justify-center py-8">
              <Loader2 className="h-6 w-6 animate-spin mr-2" />
              <span>Loading drill-down data...</span>
            </div>
          )}

          {/* Chart and Data */}
          {!loading && !dimensionsLoading && !loadError && drillDownData && drillDownData.data.length > 0 && (
            <div className="space-y-4">
              {/* Chart */}
              <div className="bg-gray-50 rounded-lg p-4">
                {renderChart()}
              </div>

              {/* Data Table */}
              <div className="space-y-2">
                <h4 className="font-medium">Detailed Breakdown</h4>
                <ScrollArea className="h-48 border rounded">
                  <div className="p-4 space-y-2">
                    {drillDownData.data.map((item, index) => (
                      <div 
                        key={index} 
                        className="flex items-center justify-between p-2 hover:bg-gray-50 rounded cursor-pointer"
                        onClick={() => addFilter(selectedDimension, item.name)}
                      >
                        <div className="flex items-center space-x-3">
                          <div 
                            className="w-3 h-3 rounded-full" 
                            style={{ backgroundColor: COLORS[index % COLORS.length] }}
                          />
                          <span className="font-medium">{item.name}</span>
                        </div>
                        <div className="flex items-center space-x-4 text-sm text-gray-600">
                          <span>{formatValue(item.value)}</span>
                          <span className="flex items-center">
                            {item.percentage > 20 ? (
                              <TrendingUp className="w-4 h-4 text-green-500 mr-1" />
                            ) : (
                              <TrendingDown className="w-4 h-4 text-red-500 mr-1" />
                            )}
                            {item.percentage.toFixed(1)}%
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </ScrollArea>
              </div>

              {/* Summary */}
              <div className="bg-blue-50 p-3 rounded-lg">
                <p className="text-sm text-blue-800">
                  <strong>Total Items:</strong> {drillDownData.totalCount} | 
                  <strong> Showing:</strong> {drillDownData.data.length} items
                  {drillDownData.hasMore && ' (more available)'}
                </p>
              </div>
            </div>
          )}

          {/* Error State */}
          {!loading && !dimensionsLoading && loadError && (
            <div className="text-center py-8 text-red-500">
              <AlertCircle className="h-12 w-12 mx-auto mb-2 opacity-50" />
              <p>Failed to load drill-down data</p>
              <p className="text-xs mt-1 text-muted-foreground">{loadError}</p>
            </div>
          )}

          {/* No Data State: the metric has no dimensions, or the selected one returned no rows */}
          {!loading && !dimensionsLoading && !loadError
            && (!selectedDimension || drillDownData?.data.length === 0) && (
            <div className="text-center py-8 text-gray-500">
              <BarChart3 className="h-12 w-12 mx-auto mb-2 opacity-50" />
              <p>
                {selectedDimension
                  ? 'No drill-down data available for this dimension'
                  : 'No dimensions available for this metric'}
              </p>
            </div>
          )}
        </CardContent>
      </Card>
      </DialogContent>
    </Dialog>
  );
};