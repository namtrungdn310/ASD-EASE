import type { ChartPoint } from "../types/telemetry";
import { memo } from 'react';
import { MetricChart } from "./MetricChart";
export const GSRChart = memo(({data, embedded = false, compact = false}: {data: ChartPoint[]; embedded?: boolean; compact?: boolean}) =>
  <MetricChart title="Điện da" data={data} dataKey="gsr" color="#16705c" unit="ADC" embedded={embedded} compact={compact} />);

