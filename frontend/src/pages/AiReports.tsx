import type { ReactNode } from "react";
import { useEffect, useState } from "react";
import { FileChartColumn, Trash2 } from "lucide-react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { clearAiReports, eventTime, getAiEventHistory, listAiReportPage } from "../api/reports";
import type { AiEvent, AiEventHistory } from "../api/reports";
import { axisStyle, formatChartNumber, formatChartTime, timeAxisLayout, tooltipStyle, valueAxisLayout } from "../utils/chartFormat";
import { buildEventWindowData, reportReason } from "../utils/reportHistory";
import type { EventWindowPoint } from "../utils/reportHistory";
import { PanelTitle } from "../components/PanelTitle";

const clock = (value: number) => new Date(value).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const dateOnly = (value: number) => new Date(value).toLocaleDateString("vi-VN");

export function formatDuration(seconds: number): string {
  const total = Math.max(0, Math.round(seconds));
  if (total <= 59) {
    return `${total} giây`;
  }
  const minutes = Math.floor(total / 60);
  const remaining = total % 60;
  if (remaining === 0) {
    return `${minutes} phút`;
  }
  return `${minutes} phút ${remaining} giây`;
}

interface SensorSeriesConfig {
  dataKey: keyof EventWindowPoint;
  name: string;
  stroke: string;
  strokeDasharray?: string;
  strokeWidth?: number;
  activeDot?: boolean;
}

const reportTimeAxisLayout = { ...timeAxisLayout, height: 34, tickMargin: 14, padding: { left: 16, right: 8 } };
const reportChartMargin = { top: 8, right: 8, bottom: 0, left: 0 };

function SensorReportChart({
  title,
  legend,
  data,
  windowStartMs,
  windowEndMs,
  unit,
  allowDecimals = false,
  series,
}: {
  title: string;
  legend: ReactNode;
  data: EventWindowPoint[];
  windowStartMs: number;
  windowEndMs: number;
  unit: string;
  allowDecimals?: boolean;
  series: readonly SensorSeriesConfig[];
}) {
  return (
    <div className="report-sensor-chart-card">
      <div className="sensor-chart-title">
        <span>{title}</span>
        {legend}
      </div>
      <div className="sensor-chart-plot">
        {!data.some(p => series.some(s => p[s.dataKey] !== null)) ?
          <div className="report-empty"><span>Chưa có mẫu hợp lệ</span></div> :
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <LineChart data={data} margin={reportChartMargin} accessibilityLayer={false}>
            <CartesianGrid vertical={false} stroke="#edf1f6" strokeDasharray="3 3" />
            <XAxis
              type="number"
              dataKey="time"
              domain={[windowStartMs, windowEndMs]}
              ticks={[windowStartMs, windowEndMs]}
              tickFormatter={value => formatChartTime(Number(value) / 1000)}
              {...axisStyle}
              {...reportTimeAxisLayout}
              interval={0}
            />
            <YAxis domain={["auto", "auto"]} {...axisStyle} {...valueAxisLayout} tickFormatter={formatChartNumber} allowDecimals={allowDecimals} />
            <Tooltip
              contentStyle={tooltipStyle}
              labelFormatter={val => formatChartTime(Number(val) / 1000)}
              formatter={(val: unknown, name: unknown) => [val == null ? "Mất dữ liệu" : `${formatChartNumber(Number(val))} ${unit}`, String(name ?? "")]}
              cursor={{ stroke: "#cbd5e1", strokeDasharray: "3 3" }}
            />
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
                activeDot={s.activeDot === false ? false : { r: 3 }}
                connectNulls={false}
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
        }
      </div>
    </div>
  );
}

export function AiReports({ deviceId }: { deviceId: string | null }) {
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

  const handleClear = async () => {
    if (!deviceId || clearing) return;
    const confirmed = typeof window === "undefined" || typeof window.confirm !== "function" ||
      window.confirm("Bạn có chắc chắn muốn xóa toàn bộ lịch sử báo cáo AI để quan sát lại từ đầu không?");
    if (!confirmed) return;
    setClearing(true);
    try {
      await clearAiReports(deviceId);
      setPage(1);
      setSelectedId(null);
      setRetry(value => value + 1);
    } catch {
      setError("Không thể xóa dữ liệu báo cáo. Vui lòng thử lại.");
    } finally {
      setClearing(false);
    }
  };

  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    const controller = new AbortController();
    setEvents([]);
    setLoading(Boolean(deviceId));
    const fetchPage = async () => {
      if (!deviceId) {
        if (active) {
          setEvents([]);
          setTotal(0);
          setLoading(false);
        }
        return;
      }
      try {
        const data = await listAiReportPage(deviceId, page, controller.signal);
        if (active) {
          const lastPage = Math.max(1, Math.ceil(data.total / 10));
          if (page > lastPage) { setPage(lastPage); return; }
          setEvents(data.items);
          setTotal(data.total);
          setError("");
          setLoading(false);
        }
      } catch (err: unknown) {
        if (!active || (err instanceof DOMException && err.name === "AbortError")) return;
        setError("Chưa tải được dữ liệu lịch sử dự đoán AI. Đang thử lại...");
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
  }, [deviceId, page, retry]);

  const pages = Math.max(1, Math.ceil(total / 10));
  const selectedEvent = events.find(e => e.id === selectedId) ?? events[0] ?? null;
  const anchorId = selectedEvent?.last_event_id;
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

  return <div className="ai-reports">
    {error && <div className="report-error" role="alert"><span>{error}</span><button type="button" onClick={() => setRetry(value => value + 1)}>Thử lại</button></div>}

    {/* CỘT TRÁI: MASTER - BẢNG DANH SÁCH CẢNH BÁO */}
    <section className="report-table-card" aria-label="Bảng báo cáo AI">
      <div className="report-section-heading">
        <div className="heading-title-group">
          <PanelTitle as="h3" id="report-table-title">Danh sách cảnh báo</PanelTitle>
          <span className="report-total-badge">{total} sự kiện</span>
        </div>
        <button
          type="button"
          className="report-delete-button"
          title="Xóa dữ liệu để quan sát từ đầu"
          aria-label="Xóa dữ liệu để quan sát từ đầu"
          disabled={loading || clearing || (!events.length && total === 0)}
          onClick={() => void handleClear()}
        >
          <Trash2 size={16} aria-hidden="true" />
        </button>
      </div>

      <div className="report-table-scroll"><table>
        <colgroup>
          <col className="report-time-column" />
          <col className="report-period-column" />
          <col className="report-state-column" />
          <col className="report-probability-column" />
          <col />
        </colgroup>
        <thead>
          <tr>
            <th title="Thời điểm backend nhận gói, không phải giờ UTC trên ESP">Thời điểm nhận</th>
            <th>Khoảng thời gian</th>
            <th>Trạng thái</th>
            <th>Xác suất</th>
            <th>Lý do</th>
          </tr>
        </thead>
        <tbody>{events.map(event => {
          const startMs = eventTime(event.created_at);
          const endMs = eventTime(event.ended_at);
          const durationSec = event.duration_ms / 1000;
          const hasRange = event.record_count > 1 && endMs > startMs;
          const isSelected = event.id === selectedEvent?.id;

          return <tr
            key={event.id}
            className={`report-row ${isSelected ? "is-selected" : ""}`}
            onClick={() => setSelectedId(event.id)}
            tabIndex={0}
            role="button"
            aria-selected={isSelected}
            onKeyDown={e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSelectedId(event.id); } }}
          >
            <td>
              <strong>{clock(startMs)}</strong>
              <strong>{dateOnly(startMs)}</strong>
              {event.data_origin !== "DEVICE" && <small>{event.data_origin === "SYNTHETIC" ? "Mô phỏng" : "Chưa rõ nguồn"}</small>}
            </td>
            <td>
              <span>{hasRange ? `${clock(startMs)} – ${clock(endMs)}` : "—"}</span>
              <small>{event.record_count > 1 ? formatDuration(durationSec) : "Một gói ghi nhận"}</small>
            </td>
            <td>
              <span className="attention-label">Cần theo dõi</span>
              <span className="report-tier-tag" data-tier={event.tier??'UNKNOWN'}>
                {event.tier==='HIGH'?'Mức cao':event.tier==='MODERATE'?'Mức vừa':'Chưa rõ mức'}
              </span>
            </td>
            <td>
              <span className="probability-pill" data-level={event.tier==='HIGH'?'high':event.tier==='MODERATE'?'medium':'unknown'}>
                {Math.round(event.probability * 100)}%
              </span>
            </td>
            <td className="report-reason">
              <span>{reportReason(event)}</span>
              <small>{event.record_count} gói ghi nhận</small>
            </td>
          </tr>;
        })}</tbody></table>{!events.length && <div className="report-empty report-table-empty"><FileChartColumn size={28} aria-hidden="true" /><strong>{loading ? "Đang tải ..." : error ? "Chưa tải được lịch sử" : "Chưa có bản ghi"}</strong></div>}</div>

      <nav className="report-pagination" aria-label="Phân trang báo cáo">
        <span>{total} kết quả</span>
        <div><button type="button" disabled={loading || page <= 1} onClick={() => setPage(value => value - 1)}>Trước</button>
          <span aria-live="polite">Trang {page} / {pages}</span>
          <button type="button" disabled={loading || page >= pages} onClick={() => setPage(value => value + 1)}>Sau</button></div>
      </nav>
    </section>

    {/* Dữ liệu snapshot đã lưu, tách cửa sổ model có metadata với context cũ. */}
    <section className="report-history-card" aria-labelledby="report-chart-title">
      <div className="report-section-heading">
        <PanelTitle as="h3" id="report-chart-title">Chi tiết cảnh báo</PanelTitle>
      </div>

      {selectedEvent ? (
        <div className="report-detail-content">
          <p className="report-context-note">
            {selectedEvent.data_origin === "SYNTHETIC" ? "Nguồn mô phỏng" : selectedEvent.data_origin === "UNKNOWN" ? "Chưa rõ nguồn" : "Nguồn thiết bị"}
            {selectedEvent.model_version && ` · ${selectedEvent.model_version}`}
            <br />{currentHistory?.model_window_known
              ? 'Snapshot trong cửa sổ suy luận 60 giây. Trục thời gian tính trên thiết bị.'
              : 'Dữ liệu quan sát tối đa 60 giây trước gói cuối. Trục thời gian tính trên thiết bị.'}
          </p>
          {historyError ? <div className="report-empty" role="alert"><span>{historyError}</span><button type="button" onClick={() => setRetry(v => v + 1)}>Thử lại</button></div> :
          !currentHistory || currentHistory.status === "unavailable" ?
            <div className="report-empty"><FileChartColumn size={28} aria-hidden="true" /><strong>{historyLoading || !currentHistory ? "Đang tải dữ liệu đo ..." : "Không có dữ liệu đo đã lưu cho cảnh báo này"}</strong></div> : <>
          {currentHistory.truncated && <p className="report-context-note">Chỉ hiển thị 1.000 gói cuối trong khoảng này.</p>}
          {/* 3 Biểu đồ cảm biến */}
          <div className="sensor-charts-container">
            <SensorReportChart
              title="Nhịp tim (BPM)"
              legend={
                <span className="bpm-legend-note">
                  <span className="legend-line blue-line"></span> Giá trị thiết bị gửi
                </span>
              }
              data={windowPoints}
              windowStartMs={windowStartMs}
              windowEndMs={windowEndMs}
              unit="bpm"
              series={[
                { dataKey: "hr", name: "Nhịp tim", stroke: "#0638d8" },
              ]}
            />

            <SensorReportChart
              title="Điện da (GSR)"
              legend={<small>ADC Grove</small>}
              data={windowPoints}
              windowStartMs={windowStartMs}
              windowEndMs={windowEndMs}
              unit="ADC"
              series={[{ dataKey: "gsr", name: "Điện da", stroke: "#16705c" }]}
            />

            <SensorReportChart
              title="Gia tốc (ACC)"
              legend={
                <span className="acc-legend-note">
                  <span className="legend-line blue-line"></span> Ax
                  <span className="legend-line green-dashed-line"></span> Ay
                  <span className="legend-line brown-dotted-line"></span> Az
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
          <strong>{loading ? "Đang tải báo cáo ..." : error ? "Chưa có dữ liệu báo cáo" : "Chưa có cảnh báo AI"}</strong>
        </div>
      )}
    </section>
  </div>;
}
