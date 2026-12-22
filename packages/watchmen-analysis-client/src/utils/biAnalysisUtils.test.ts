import { describe, it, expect } from 'vitest';
import { buildDrillDownWhere, timeBucketDays, transformMetricFlowToChart } from '@/utils/biAnalysisUtils';
import { isTimeDimensionByName } from '@/utils/dimensionQuery';
import type { MetricFlowResponse } from '@/model/metricFlow';

const resp = (columnNames: string[], data: unknown[][]): MetricFlowResponse =>
  ({ column_names: columnNames, data } as unknown as MetricFlowResponse);

describe('transformMetricFlowToChart', () => {
  it('aggregates a single time dimension into sorted {date, value} rows', () => {
    const dataset = transformMetricFlowToChart(resp(
      ['order_date', 'value'],
      [
        ['2024-01-02', 5],
        ['2024-01-01', 3],
        ['2024-01-01', 2],
      ],
    ));
    expect(dataset.axisIsTime).toBe(true);
    expect(dataset.facets).toBeNull();
    expect(dataset.rows).toEqual([
      { date: '2024-01-01', value: 5 },
      { date: '2024-01-02', value: 5 },
    ]);
  });

  it('aggregates a single categorical dimension into ranked {name, value} rows', () => {
    const dataset = transformMetricFlowToChart(resp(
      ['region', 'value'],
      [
        ['North', 4],
        ['South', 1],
        ['North', 6],
      ],
    ));
    expect(dataset.rows).toEqual([
      { name: 'North', value: 10 },
      { name: 'South', value: 1 },
    ]);
  });

  it('pivots axis × series with real series keys (no composite concatenation)', () => {
    const dataset = transformMetricFlowToChart(resp(
      ['region', 'channel', 'value'],
      [
        ['North', 'Web', 4],
        ['North', 'Store', 6],
        ['South', 'Web', 1],
      ],
    ));
    expect(dataset.rows).toEqual([
      { name: 'North', Web: 4, Store: 6 },
      { name: 'South', Web: 1 },
    ]);
  });

  it('uses the time column as the axis when mixed with a categorical dimension', () => {
    const dataset = transformMetricFlowToChart(resp(
      ['region', 'order_date__month', 'value'],
      [
        ['North', '2024-01', 1],
        ['South', '2024-01', 2],
        ['North', '2024-02', 3],
      ],
    ));
    expect(dataset.axisIsTime).toBe(true);
    expect(dataset.rows).toEqual([
      { date: '2024-01', North: 1, South: 2 },
      { date: '2024-02', North: 3 },
    ]);
  });

  it('honours explicit role assignments over inference', () => {
    const dataset = transformMetricFlowToChart(resp(
      ['region', 'channel', 'value'],
      [
        ['North', 'Web', 2],
        ['South', 'Web', 1],
        ['North', 'Store', 3],
        ['South', 'Store', 4],
      ],
    ), { seriesDimension: 'region', axisDimension: 'channel' });
    // channel becomes the axis, region the series
    expect(dataset.rows).toEqual([
      { name: 'Store', North: 3, South: 4 },
      { name: 'Web', North: 2, South: 1 },
    ]);
  });

  it('splits data into facet groups ordered by facet total', () => {
    // dims: date (axis) × region (series) × channel (facet)
    const dataset = transformMetricFlowToChart(resp(
      ['order_date', 'region', 'channel', 'value'],
      [
        ['2024-01', 'North', 'Web', 1],
        ['2024-01', 'South', 'Web', 2],
        ['2024-01', 'North', 'Store', 10],
        ['2024-01', 'South', 'Store', 5],
      ],
    ), { facetDimension: 'channel', isTimeDimension: isTimeDimensionByName });
    expect(dataset.facets).not.toBeNull();
    expect(dataset.facets!.map(f => f.value)).toEqual(['Store', 'Web']);
    expect(dataset.facets![0].rows).toEqual([
      { date: '2024-01', North: 10, South: 5 },
    ]);
    expect(dataset.facets![1].rows).toEqual([
      { date: '2024-01', North: 1, South: 2 },
    ]);
  });

  it('uses valueBucket as the default axis without ordinary dimensions', () => {
    const dataset = transformMetricFlowToChart(resp(
      ['valueBucket', 'revenue'],
      [['Low', 10], ['High', 20]],
    ));
    expect(dataset.rows).toEqual([
      { name: 'High', value: 20 },
      { name: 'Low', value: 10 },
    ]);
  });

  it('uses valueBucket as the series after inferring a time axis', () => {
    const dataset = transformMetricFlowToChart(resp(
      ['order_date', 'valueBucket', 'revenue'],
      [
        ['2024-01-01', 'Low', 10],
        ['2024-01-01', 'High', 20],
        ['2024-01-02', 'Low', 15],
      ],
    ), { isTimeDimension: isTimeDimensionByName });
    expect(dataset.rows).toEqual([
      { date: '2024-01-01', High: 20, Low: 10 },
      { date: '2024-01-02', Low: 15 },
    ]);
  });

  it('honours valueBucket as an explicit facet and keeps the metric value last', () => {
    const dataset = transformMetricFlowToChart(resp(
      ['region', 'valueBucket', 'revenue'],
      [
        ['North', 'Low', 10],
        ['North', 'High', 20],
        ['South', 'High', 5],
      ],
    ), { axisDimension: 'region', facetDimension: 'valueBucket' });
    expect(dataset.facets!.map(facet => facet.value)).toEqual(['High', 'Low']);
    expect(dataset.facets![0].rows).toEqual([
      { name: 'North', value: 20 },
      { name: 'South', value: 5 },
    ]);
    expect(dataset.facets![1].rows).toEqual([{ name: 'North', value: 10 }]);
  });

  it('sums to a single KPI row without dimensions', () => {
    const dataset = transformMetricFlowToChart(resp(['value'], [[2], [3]]));
    expect(dataset.rows).toEqual([{ value: 5 }]);
  });

  it('returns empty rows for malformed payloads', () => {
    expect(transformMetricFlowToChart(null as unknown as MetricFlowResponse).rows).toEqual([]);
    expect(transformMetricFlowToChart({} as MetricFlowResponse).rows).toEqual([]);
  });
});

describe('buildDrillDownWhere', () => {
  it('emits MetricFlow template conditions and keeps labels quoted', () => {
    expect(buildDrillDownWhere([
      { dimension: 'distribution_channel', value: 'Bancassurance' },
      { dimension: 'policy_year_num', value: '3' },
    ])).toBe(
      "{{ Dimension('distribution_channel') }} = 'Bancassurance' " +
      "AND {{ Dimension('policy_year_num') }} = '3'",
    );
  });

  it('escapes quotes and skips blank filters', () => {
    expect(buildDrillDownWhere([
      { dimension: ' branch_name ', value: "O'Brien" },
      { dimension: '   ', value: 'x' },
      { dimension: 'branch_name', value: '' },
    ])).toBe("{{ Dimension('branch_name') }} = 'O''Brien'");
    expect(buildDrillDownWhere([])).toBeUndefined();
  });

  it('expands a time bucket into the days of that period', () => {
    expect(buildDrillDownWhere([{ dimension: 'issue_date', value: '2026-10-31', grain: 'day' }]))
      .toBe("{{ Dimension('issue_date') }} = '2026-10-31'");
    expect(buildDrillDownWhere([{ dimension: 'issue_date', value: '2026-44', grain: 'week' }]))
      .toBe("{{ Dimension('issue_date') }} IN ('2026-10-26', '2026-10-27', '2026-10-28', '2026-10-29', " +
        "'2026-10-30', '2026-10-31', '2026-11-01')");
    expect(buildDrillDownWhere([{ dimension: 'issue_date', value: '2026-10', grain: 'month' }]))
      .toMatch(/^\{\{ Dimension\('issue_date'\) \}\} IN \('2026-10-01', .*'2026-10-31'\)$/);
    // combines with an ordinary filter like any other level
    expect(buildDrillDownWhere([
      { dimension: 'distribution_channel', value: 'Direct' },
      { dimension: 'issue_date', value: '2026-Q4', grain: 'quarter' },
    ]).startsWith("{{ Dimension('distribution_channel') }} = 'Direct' AND {{ Dimension('issue_date') }} IN ('2026-10-01'"))
      .toBe(true);
  });

  it('falls back to the raw label when it does not match the grain', () => {
    expect(buildDrillDownWhere([{ dimension: 'issue_date', value: 'Oct', grain: 'month' }]))
      .toBe("{{ Dimension('issue_date') }} = 'Oct'");
    expect(buildDrillDownWhere([{ dimension: 'issue_date', value: '2026-10', grain: 'fortnight' }]))
      .toBe("{{ Dimension('issue_date') }} = '2026-10'");
  });
});

describe('timeBucketDays', () => {
  const firstAndCount = (value: string, grain: string) => {
    const days = timeBucketDays(value, grain);
    return days ? [days[0], days[days.length - 1], days.length] : null;
  };

  it('resolves the bucket keys of the direct bypass', () => {
    expect(timeBucketDays('2026-10-31', 'day')).toEqual(['2026-10-31']);
    expect(firstAndCount('2026-44', 'week')).toEqual(['2026-10-26', '2026-11-01', 7]);
    // ISO week 1 of 2026 starts in the previous calendar year
    expect(firstAndCount('2026-01', 'week')).toEqual(['2025-12-29', '2026-01-04', 7]);
    expect(firstAndCount('2026-10', 'month')).toEqual(['2026-10-01', '2026-10-31', 31]);
    expect(firstAndCount('2024-02', 'month')).toEqual(['2024-02-01', '2024-02-29', 29]);
    expect(firstAndCount('2026-Q4', 'quarter')).toEqual(['2026-10-01', '2026-12-31', 92]);
    expect(firstAndCount('2026', 'year')).toEqual(['2026-01-01', '2026-12-31', 365]);
    expect(firstAndCount('2024', 'year')).toEqual(['2024-01-01', '2024-12-31', 366]);
  });

  it('reads a bare date on a coarser grain as the first day of the bucket', () => {
    expect(firstAndCount('2026-10-26', 'week')).toEqual(['2026-10-26', '2026-11-01', 7]);
    expect(firstAndCount('2026-10-01', 'month')).toEqual(['2026-10-01', '2026-10-31', 31]);
    expect(firstAndCount('2026-10-01', 'quarter')).toEqual(['2026-10-01', '2026-12-31', 92]);
    expect(firstAndCount('2026-01-01', 'year')).toEqual(['2026-01-01', '2026-12-31', 365]);
  });

  it('returns null for a label that does not match the grain', () => {
    expect(timeBucketDays('2026-10', 'day')).toBeNull();
    expect(timeBucketDays('Oct', 'month')).toBeNull();
    expect(timeBucketDays('2026-10', 'fortnight')).toBeNull();
  });
});
