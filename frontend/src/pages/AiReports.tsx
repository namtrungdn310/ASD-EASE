import { formatProbability } from '../utils/probability';
import type { ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import { FileChartColumn, Trash2 } from "lucide-react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { clearAiReports, eventTime, getAiEventHistory, listAiReportPage } from "../api/reports";
import type { AiEvent, AiEventHistory } from "../api/reports";
import { axisStyle, formatChartNumber, formatChartTime, timeAxisLayout, tooltipStyle, valueAxisLayout } from "../utils/chartFormat";
import { buildEventHeartRateData, buildEventWindowData, reportReason, reportWindowTicks } from "../utils/reportHistory";
import type { EventWindowPoint } from "../utils/reportHistory";
import { PanelTitle } from "../components/PanelTitle";
import { formatDuration } from '../utils/duration';
import { axisTicks, requestedAxisDomain } from '../utils/chartAxis';
import { stressTierLabel } from '../utils/stressTier';
import { REPORT_TIMEZONE, todayReportDate, validReportPeriod, type ReportFilter } from '../utils/reportPeriod';
import { ReportDeleteDialog, type ReportDeleteScope } from '../components/ReportDeleteDialog';
import { ReportPeriodPicker } from '../components/ReportPeriodPicker';

const clock = (value: number) => new Date(value).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: REPORT_TIMEZONE });
const dateOnly = (value: number) => new Date(value).toLocaleDateString("vi-VN", { timeZone: REPORT_TIMEZONE });

interface SensorSeriesConfig {
  dataKey: keyof EventWindowPoint;
  name: string;
  stroke: string;
  strokeDasharray?: string;
  strokeWidth?: number;
  activeDot?: boolean;
}

const reportTimeAxisLayout = { ...timeAxisLayout, height: 30, tickMargin: 10, padding: { left: 8, right: 8 } };
const reportChartMargin = { top: 8, right: 10, bottom: 0, left: 0 };

function SensorReportChart({
  title,
  legend,
  data,
  windowStartMs,
  windowEndMs,
  unit,
  allowDecimals = false,
  series,
  compact = false,
}: {
  title: string;
  legend: ReactNode;
  data: EventWindowPoint[];
  windowStartMs: number;
  windowEndMs: number;
  unit: string;
  allowDecimals?: boolean;
  series: readonly SensorSeriesConfig[];
  compact?: boolean;
}) {
  const values = data.flatMap(point => series.map(s => point[s.dataKey]).filter((value): value is number => typeof value === 'number' && Number.isFinite(value)));
  const kind = series[0]?.dataKey === 'hr' ? 'hr' : series[0]?.dataKey === 'gsr' ? 'gsr' : 'ax';
  const domain = requestedAxisDomain(kind, { min: values.length ? Math.min(...values) : null,
    max: values.length ? Math.max(...values) : null, frameTime: null, sampleTime: null });
  const timeTicks = reportWindowTicks(windowStartMs, windowEndMs);
  return (
    <section className="report-sensor-chart-card" aria-label={title}>
      <div className="sensor-chart-title">
        <h4>{title}</h4>
        {legend}
      </div>
      <div className="sensor-chart-plot" data-interactive={!compact}>
        {!data.some(p => series.some(s => p[s.dataKey] !== null)) ?
          <div className="report-empty"><span>Chưa có mẫu hợp lệ</span></div> :
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <LineChart data={data} margin={reportChartMargin} accessibilityLayer={false}>
            <CartesianGrid vertical={false} stroke="#edf1f6" strokeDasharray="3 3" />
            <XAxis
              type="number"
              dataKey="time"
              domain={[windowStartMs, windowEndMs]}
              ticks={timeTicks}
              tickFormatter={value => formatChartTime(Number(value) / 1000)}
              {...axisStyle}
              {...reportTimeAxisLayout}
              interval={compact ? 'preserveStartEnd' : 0}
              minTickGap={compact ? 8 : 5}
            />
            <YAxis domain={domain} ticks={axisTicks(domain, !allowDecimals)} {...axisStyle} {...valueAxisLayout}
              width={46} tickMargin={8} tickFormatter={formatChartNumber} allowDecimals={allowDecimals} />
            {!compact && <Tooltip
              contentStyle={tooltipStyle}
              labelFormatter={val => formatChartTime(Number(val) / 1000)}
              formatter={(val: unknown, name: unknown) => [val == null ? "Mất dữ liệu" : `${formatChartNumber(Number(val))} ${unit}`, String(name ?? "")]}
              cursor={{ stroke: "#cbd5e1", strokeDasharray: "3 3" }}
            />}
            {series.map(s => (
              <Line
                key={String(s.dataKey)}
                type="linear"
                dataKey={s.dataKey}
                name={s.name}
                stroke={s.stroke}
                strokeWidth={s.strokeWidth ?? 2}
                strokeDasharray={s.strokeDasharray}
                dot={data.filter(p => p[s.dataKey] !== null).length === 1 ? { r: 2 } : false}
                activeDot={compact || s.activeDot === false ? false : { r: 3 }}
                connectNulls={false}
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
        }
      </div>
    </section>
  );
}

export function AiReports({ deviceId, readOnly = false, mobile = false }: { deviceId: string | null; readOnly?: boolean; mobile?: boolean }) {
  const pageSize = mobile ? 2 : 10;
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [events, setEvents] = useState<AiEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [clearing, setClearing] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [history, setHistory] = useState<AiEventHistory | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState("");
  const [mode, setMode] = useState<'all' | 'day' | 'month'>('all');
  const [selectedDate, setSelectedDate] = useState(todayReportDate);
  const [cutoff, setCutoff] = useState(0);
  const [revision, setRevision] = useState('');
  const [loadedKey, setLoadedKey] = useState('');
  const [deleteScope, setDeleteScope] = useState<ReportDeleteScope | null>(null);
  const [deleteError, setDeleteError] = useState('');
  const [notice, setNotice] = useState('');
  const filter: ReportFilter = mode === 'all' ? { kind: 'all' } : { kind: mode, value: mode === 'day' ? selectedDate : selectedDate.slice(0, 7) };
  const periodValue = filter.kind === 'all' ? '' : filter.value;
  const reportBody = useRef<HTMLTableSectionElement>(null);
  const detailPanel = useRef<HTMLElement>(null);
  const [detailRequest, setDetailRequest] = useState(0);
  const scrolledRequest = useRef(0);
  const detailRequestQuery = useRef('');
  useEffect(() => {
    if (reportBody.current) reportBody.current.scrollTop = 0;
  }, [deviceId, page, mode, periodValue]);
  const queryKey = JSON.stringify([deviceId, mode, periodValue, page]);
  const currentQuery = useRef(queryKey); currentQuery.current = queryKey;
  const loadedQuery = useRef(loadedKey); loadedQuery.current = loadedKey;
  const deleteRequest = useRef<AbortController | null>(null);
  const ready = loadedKey === queryKey;
  const visibleEvents = ready ? events : [];
  const visibleTotal = ready ? total : 0;
  const pending = loading || !ready;

  useEffect(() => { setPage(1); setSelectedId(null); setTotal(0); setDeleteScope(null); setNotice(''); }, [deviceId]);
  useEffect(() => () => deleteRequest.current?.abort(), []);
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(''), 5000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const changeMode = (value: typeof mode) => { setMode(value); setPage(1); setSelectedId(null); setNotice(''); };
  const changePeriod = (value: string) => {
    if (mode === 'all' || !validReportPeriod({ kind: mode, value })) return;
    setSelectedDate(mode === 'month' ? `${value}-01` : value);
    setPage(1); setSelectedId(null); setNotice('');
  };

  const handleClear = async () => {
    if (!deleteScope || clearing) return;
    const requestedQuery = queryKey;
    const controller = new AbortController(); deleteRequest.current = controller;
    setClearing(true);
    setDeleteError('');
    try {
      const removed = await clearAiReports(deleteScope.deviceId, deleteScope.period, deleteScope.cutoff, deleteScope.count, deleteScope.revision, controller.signal);
      if (controller.signal.aborted || currentQuery.current !== requestedQuery) return;
      setDeleteScope(null);
      setLoadedKey('');
      setNotice(`Đã xóa ${removed.toLocaleString('vi-VN')} bản ghi.`);
      setPage(1);
      setSelectedId(null);
      setRetry(value => value + 1);
    } catch (err) {
      if (!controller.signal.aborted && currentQuery.current === requestedQuery) {
        setDeleteError(err instanceof Error ? err.message : 'Không xóa được báo cáo. Vui lòng thử lại.');
      }
    } finally {
      if (!controller.signal.aborted) setClearing(false);
    }
  };

  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    const controller = new AbortController();
    setError('');
    setLoading(Boolean(deviceId));
    const fetchPage = async () => {
      if (!deviceId) {
        if (active) {
          setEvents([]);
          setTotal(0);
          setLoading(false);
          setLoadedKey(queryKey);
        }
        return;
      }
      try {
        const data = await listAiReportPage(deviceId, page, controller.signal, filter, pageSize);
        if (active) {
          const lastPage = Math.max(1, Math.ceil(data.total / pageSize));
          if (page > lastPage) { setPage(lastPage); return; }
          setEvents(data.items);
          setSelectedId(current => data.items.some(item => item.id === current) ? current : data.items[0]?.id ?? null);
          setTotal(data.total);
          setCutoff(data.through_event_id);
          setRevision(data.scope_revision);
          setLoadedKey(queryKey);
          setError("");
          setLoading(false);
        }
      } catch (err: unknown) {
        if (!active || (err instanceof DOMException && err.name === "AbortError")) return;
        setError("Chưa tải được dữ liệu lịch sử dự đoán AI. Đang thử lại...");
        setLoadedKey(queryKey);
        if (loadedQuery.current !== queryKey) { setEvents([]); setTotal(0); setCutoff(0); }
        setLoading(false);
      } finally {
        if (active && !controller.signal.aborted) timer = window.setTimeout(() => void fetchPage(), 5000);
      }
    };
    void fetchPage();
    return () => {
      active = false;
      controller.abort();
      if (timer) window.clearTimeout(timer);
    };
  }, [deviceId, page, retry, mode, periodValue, pageSize]);

  const pages = Math.max(1, Math.ceil(visibleTotal / pageSize));
  const selectedEvent = visibleEvents.find(e => e.id === selectedId) ?? visibleEvents[0] ?? null;
  const anchorId = selectedEvent?.reason_event_id ?? selectedEvent?.last_event_id;
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setHistory(null);
    setHistoryError("");
    setHistoryLoading(Boolean(selectedEvent));
    if (selectedEvent) {
      void getAiEventHistory(selectedEvent, controller.signal).then(data => {
        if (active) setHistory(data);
      }).catch((err: unknown) => {
        if (active && !(err instanceof DOMException && err.name === "AbortError")) {
          setHistoryError("Chưa tải được dữ liệu đo. Thử lại.");
        }
      }).finally(() => { if (active) setHistoryLoading(false); });
    }
    return () => { active = false; controller.abort(); };
  }, [deviceId, anchorId, retry]);
  const currentHistory = history?.event_id === anchorId ? history : null;
  const { windowStartMs, windowEndMs, points: windowPoints } = buildEventWindowData(currentHistory);
  const heartRatePoints = buildEventHeartRateData(currentHistory);
  useEffect(() => {
    if (!mobile || detailRequest === 0 || scrolledRequest.current === detailRequest ||
        detailRequestQuery.current !== queryKey || historyLoading || !selectedEvent ||
        (!historyError && history?.event_id !== anchorId)) return;
    const target = detailPanel.current;
    const scroller = target?.closest<HTMLElement>('.teacher-app');
    if (!target || !scroller) return;
    const offset = target.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
    const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    scroller.scrollTo?.({ top: Math.max(0, scroller.scrollTop + offset - 14), behavior: reducedMotion ? 'instant' : 'smooth' });
    scrolledRequest.current = detailRequest;
  }, [mobile, detailRequest, queryKey, historyLoading, historyError, history, selectedEvent, anchorId]);


  return <div className={`ai-reports${mobile ? ' mobile-reports' : ''}`}>
    {error && <div className="report-error" role="alert"><span>{error}</span><button type="button" onClick={() => setRetry(value => value + 1)}>Thử lại</button></div>}

    {/* CỘT TRÁI: MASTER - BẢNG DANH SÁCH CẢNH BÁO */}
    <section className="report-table-card" aria-label="Bảng báo cáo AI">
      <div className="report-filter-bar" aria-label="Lọc báo cáo theo thời gian">
        <div className="report-filter-modes" role="group" aria-label="Phạm vi thời gian">
          {(['all', 'day', 'month'] as const).map(value => <button type="button" key={value}
            aria-pressed={mode === value} disabled={clearing} onClick={() => changeMode(value)}>
            {value === 'all' ? 'Tất cả' : value === 'day' ? 'Ngày' : 'Tháng'}
          </button>)}
        </div>
        {filter.kind !== 'all' && <ReportPeriodPicker period={filter} disabled={clearing} onChange={changePeriod} />}
        {!readOnly && <button type="button" className="report-delete-button"
          disabled={pending || clearing || !deviceId || visibleTotal === 0 || cutoff === 0 || !revision || Boolean(error)}
          onClick={() => { setDeleteError(''); setDeleteScope({ deviceId: deviceId!, period: filter, count: visibleTotal, cutoff, revision }); }}>
          <Trash2 size={14} aria-hidden="true" />{mode === 'all' ? 'Xóa tất cả' : mode === 'day' ? 'Xóa ngày này' : 'Xóa tháng này'}
        </button>}
      </div>

      <div className="report-table-scroll" aria-busy={pending}><table role="table" aria-label="Danh sách cảnh báo">
        <thead>
          <tr>
            <th scope="col" title="Thời điểm backend nhận gói, không phải giờ UTC trên ESP">Thời điểm</th>
            <th scope="col">Khoảng thời gian</th>
            <th scope="col">Trạng thái</th>
            <th scope="col" className="report-probability">Xác suất</th>
            <th scope="col" title="Nhóm đặc trưng góp phần tăng điểm ở lần đạt xác suất cao nhất; không phải kết luận nguyên nhân y khoa">Lý do</th>
          </tr>
        </thead>
        <tbody ref={reportBody} className="report-table-body" tabIndex={!mobile && visibleEvents.length ? 0 : undefined} aria-label="Các bản ghi cảnh báo">{visibleEvents.map(event => {
          const startMs = eventTime(event.created_at);
          const durationSec = event.duration_ms / 1000;
          const isSelected = event.id === selectedEvent?.id;

          return <tr
            key={event.id}
            className={`report-row ${isSelected ? "is-selected" : ""}`}
            onClick={() => { setSelectedId(event.id); if (mobile) { detailRequestQuery.current = queryKey; setDetailRequest(value => value + 1); } }}
          >
            <td data-label="Thời điểm">
              <button type="button" className="report-select-button" aria-pressed={isSelected}
                aria-controls="report-detail-panel" aria-label={`Xem cảnh báo lúc ${clock(startMs)} ngày ${dateOnly(startMs)}`}>
                <strong>{clock(startMs)}</strong>
                <span>{dateOnly(startMs)}</span>
              </button>
              {event.data_origin !== "DEVICE" && <small>{event.data_origin === "SYNTHETIC" ? "Mô phỏng" : "Chưa rõ nguồn"}</small>}
            </td>
            <td data-label="Khoảng thời gian">
              <span>{event.record_count > 1 ? formatDuration(durationSec) : "—"}</span>
            </td>
            <td className="report-state" data-label="Trạng thái">
              <span className="report-status" data-tier={event.tier??'UNKNOWN'}>
                {event.tier==='HIGH' || event.tier==='MODERATE' ? stressTierLabel(event.tier) : 'Căng thẳng'}
              </span>
              {event.tier!=='HIGH' && event.tier!=='MODERATE' && <small>Chưa rõ mức</small>}
            </td>
            <td className="report-probability" data-label="Xác suất">
              <span className="probability-pill" data-level={event.tier==='HIGH'?'high':event.tier==='MODERATE'?'medium':'unknown'}>
                {formatProbability(event.probability)}
              </span>
            </td>
            <td className="report-reason" data-label="Lý do">
              <span>{reportReason(event)}</span>
              <small>{event.record_count.toLocaleString('vi-VN')} gói ghi nhận</small>
            </td>
          </tr>;
        })}</tbody></table>{!visibleEvents.length && <div className="report-empty report-table-empty"><FileChartColumn size={28} aria-hidden="true" /><strong>{pending ? "Đang tải ..." : error ? "Chưa tải được lịch sử" : mode === 'day' ? 'Ngày này chưa có cảnh báo' : mode === 'month' ? 'Tháng này chưa có cảnh báo' : "Chưa có bản ghi"}</strong></div>}</div>

      <nav className="report-pagination" aria-label="Phân trang báo cáo">
        <span role="status">{notice || (visibleTotal ? `${(page-1)*pageSize+1}–${Math.min(page*pageSize,visibleTotal)} / ${visibleTotal.toLocaleString('vi-VN')}` : '0 kết quả')}</span>
        <div><button type="button" disabled={pending || clearing || page <= 1} onClick={() => setPage(value => value - 1)}>Trước</button>
          <span aria-live="polite">Trang {page} / {pages}</span>
          <button type="button" disabled={pending || clearing || page >= pages} onClick={() => setPage(value => value + 1)}>Sau</button></div>
      </nav>
    </section>

    {/* Dữ liệu snapshot đã lưu, tách cửa sổ model có metadata với context cũ. */}
    <section ref={detailPanel} id="report-detail-panel" className="report-history-card" aria-labelledby="report-chart-title" aria-busy={historyLoading}>
      <div className="report-section-heading">
        <PanelTitle as="h3" id="report-chart-title">Chi tiết cảnh báo</PanelTitle>
      </div>

      {selectedEvent ? (
        <div className="report-detail-content">
          {historyError ? <div className="report-empty" role="alert"><span>{historyError}</span><button type="button" onClick={() => setRetry(v => v + 1)}>Thử lại</button></div> :
          !currentHistory || currentHistory.status === "unavailable" ?
            <div className="report-empty"><FileChartColumn size={28} aria-hidden="true" /><strong>{historyLoading || !currentHistory ? "Đang tải dữ liệu đo ..." : "Không có dữ liệu đo đã lưu cho cảnh báo này"}</strong></div> : <>
          {currentHistory.truncated && <p className="report-context-note">Chỉ hiển thị 1.000 gói cuối trong khoảng này.</p>}
          {/* 3 Biểu đồ cảm biến */}
          <div className="sensor-charts-container">
            <SensorReportChart
              title="Nhịp tim"
              compact={mobile}
              legend={<span className="report-hr-legend"><span><i className="legend-line blue-line" /> HR mới</span><span><i className="legend-line report-hr-held-line" /> Duy trì</span><small>bpm</small></span>}
              data={heartRatePoints}
              windowStartMs={windowStartMs}
              windowEndMs={windowEndMs}
              unit="bpm"
              series={[
                { dataKey: "hr", name: "Nhịp tim", stroke: "#0638d8" },
                { dataKey: "hrForecast", name: "Nhịp duy trì", stroke: "#a16207", strokeDasharray: "4 4", activeDot: false },
              ]}
            />

            <SensorReportChart
              title="Điện da (GSR)"
              compact={mobile}
              legend={<small>ADC</small>}
              data={windowPoints}
              windowStartMs={windowStartMs}
              windowEndMs={windowEndMs}
              unit="ADC"
              series={[{ dataKey: "gsr", name: "Điện da", stroke: "#16705c" }]}
            />

            <SensorReportChart
              title="Gia tốc"
              compact={mobile}
              legend={
                <span className="acc-legend-note">
                  <span className="legend-line blue-line"></span> Ax
                  <span className="legend-line green-dashed-line"></span> Ay
                  <span className="legend-line brown-dotted-line"></span> Az
                  <span className="report-chart-unit">m/s²</span>
                </span>
              }
              data={windowPoints}
              windowStartMs={windowStartMs}
              windowEndMs={windowEndMs}
              unit="m/s²"
              allowDecimals
              series={[
                { dataKey: "ax", name: "Ax", stroke: "#0638d8", strokeWidth: 1.8, activeDot: false },
                { dataKey: "ay", name: "Ay", stroke: "#16705c", strokeWidth: 1.8, strokeDasharray: "7 4", activeDot: false },
                { dataKey: "az", name: "Az", stroke: "#946134", strokeWidth: 1.8, strokeDasharray: "2 3", activeDot: false },
              ]}
            />
          </div>
          </>}
        </div>
      ) : (
        <div className="report-empty">
          <FileChartColumn size={28} aria-hidden="true" />
          <strong>{pending ? "Đang tải báo cáo ..." : error ? "Chưa có dữ liệu báo cáo" : "Chưa có cảnh báo AI"}</strong>
        </div>
      )}
    </section>
    {deleteScope && <ReportDeleteDialog scope={deleteScope} busy={clearing} error={deleteError}
      onClose={() => { if (!clearing) { setDeleteScope(null); setRetry(value => value + 1); } }}
      onConfirm={() => void handleClear()} />}
  </div>;
}
