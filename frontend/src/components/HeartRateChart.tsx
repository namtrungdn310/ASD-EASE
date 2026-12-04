import type { ChartPoint } from "../types/telemetry";
import { memo } from 'react';
import { MetricChart } from "./MetricChart";
import { heartRatePlot } from "../utils/heartRateDisplay";
export const HeartRateChart = memo(({data, embedded = false, tracked = false, compact = false}: {data: ChartPoint[]; embedded?: boolean; tracked?: boolean; compact?: boolean}) => <>
  <MetricChart title="Nhịp tim" data={heartRatePlot(data, tracked)} dataKey="hr" color="#0638d8" unit="bpm" embedded={embedded}
    compact={compact} forecast={tracked ? { dataKey: "hrForecast", name: "Nhịp duy trì", color: "#a16207" } : undefined} />
  {tracked && !embedded && <p className="chart-caption">Nét đứt: nhịp duy trì tối đa 12 giây.</p>}
</>);

