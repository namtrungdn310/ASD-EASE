import { useEffect, useRef, useState } from "react";
import { useDialogFocus } from '../hooks/useDialogFocus';
import {
  fetchDatasetCaptureSummary,
  saveDatasetCapture,
  type CaptureContext,
  type DatasetCaptureRequest,
  type DatasetCaptureResponse,
  type DatasetCaptureSummary,
  type LabelInterval,
} from "../api/datasetCapture";
import type { PendingDatasetCapture } from "../hooks/useDatasetCapture";

const CONTEXT_OPTIONS: Record<0 | 1, Array<{ value: CaptureContext; label: string }>> = {
  0: [
    { value: "rest", label: "Ngồi yên / thư giãn" },
    { value: "active", label: "Vận động bình thường" },
  ],
  1: [
    { value: "stress_mild", label: "Căng thẳng nhẹ" },
    { value: "stress_high", label: "Căng thẳng mạnh" },
  ],
};

function formatCaptureDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} giây`;
  const mins = Math.floor(s / 60);
  const rem = s % 60;
  return rem === 0 ? `${mins} phút` : `${mins} phút ${rem} giây`;
}

export function DataLabelModal({
  capture,
  onClose,
  onSave = saveDatasetCapture,
  onLoadSummary = fetchDatasetCaptureSummary,
  initialSummary = null,
  previewOnly = false,
}: {
  capture: PendingDatasetCapture;
  onClose: () => void;
  onSave?: (payload: DatasetCaptureRequest) => Promise<DatasetCaptureResponse>;
  onLoadSummary?: () => Promise<DatasetCaptureSummary>;
  initialSummary?: DatasetCaptureSummary | null;
  previewOnly?: boolean;
}) {
  const [label, setLabel] = useState<0 | 1 | null>(null);
  const [context, setContext] = useState<CaptureContext>("rest");
  const [subjectId, setSubjectId] = useState<string>(capture.wearerSubjectId || initialSummary?.last_subject_id || "");
  const [subjectTouched, setSubjectTouched] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedResult, setSavedResult] = useState<DatasetCaptureResponse | null>(null);
  const [summary, setSummary] = useState<DatasetCaptureSummary | null>(initialSummary);
  const [byInterval,setByInterval]=useState(false);
  const [intervals,setIntervals]=useState<Array<{start:string;end:string;context:CaptureContext|''}>>([]);
  const dialog=useRef<HTMLDivElement>(null);
  const closeTimer=useRef<number|undefined>(undefined);
  const alive=useRef(true);
  const currentCapture=useRef(capture.captureId);currentCapture.current=capture.captureId;
  const touched=useRef(subjectTouched);touched.current=subjectTouched;
  const closeRef=useRef(onClose);closeRef.current=onClose;
  const stableClose=useRef(()=>closeRef.current()).current;
  useDialogFocus(dialog,stableClose,saving);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;window.clearTimeout(closeTimer.current);};},[]);
  useEffect(()=>{
    setLabel(null);setContext('rest');setSavedResult(null);setError(null);setSaving(false);
    setSubjectTouched(false);window.clearTimeout(closeTimer.current);
    setSubjectId(capture.wearerSubjectId||'');
    setByInterval(false);setIntervals([]);
  },[capture.captureId]);

  useEffect(() => {
    let active = true;
    onLoadSummary()
      .then(data => {
        if (!active) return;
        setSummary(data);
        if (!touched.current && !capture.wearerSubjectId && data.last_subject_id) {
          setSubjectId(data.last_subject_id);
        }
      })
      .catch(() => {
        // Giữ nguyên trạng thái mặc định nếu chưa tải được lịch sử đợt
      });
    return () => {
      active = false;
    };
  }, [onLoadSummary, capture.captureId]);

  const currentBatch = capture.batchNumber ?? summary?.next_batch_number ?? 1;
  const previousBatch = summary?.previous_batch ?? null;
  const totalSamplesBefore = summary ? summary.total_samples_before : 0;
  const subjectPresets = Array.from(
    new Set(summary?.known_subject_ids ?? []),
  );
  const handleLabelChange = (nextLabel: 0 | 1) => {
    setLabel(nextLabel);
    setContext(CONTEXT_OPTIONS[nextLabel][0].value);
  };

  const handleSubmit = async () => {
    if (previewOnly || saving) return;
    const cleanedSubject = subjectId.trim();
    if(!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(cleanedSubject)){
      setError('Nhập mã người hợp lệ: chữ, số, dấu gạch ngang hoặc gạch dưới.');return;
    }
    let parts:LabelInterval[]|undefined;
    let actualLabel=label,actualContext=context;
    if(byInterval){
      const first=capture.samples[0]?.timestamp_ms,last=capture.samples.at(-1)?.timestamp_ms;
      let previous=first;
      parts=[];
      for(const part of intervals){
        const start=Number(part.start),end=Number(part.end);
        if(first===undefined||last===undefined||part.start.trim()===''||part.end.trim()===''||!part.context||
          !Number.isFinite(start)||!Number.isFinite(end)||start<0||end<=start||
          first+Math.round(start*1000)<(previous??first)||first+Math.round(end*1000)>last+1){
          setError('Kiểm tra khoảng thời gian: không chồng lấn, nằm trong lượt thu và có nhãn.');return;}
        const ctx=part.context;
        parts.push({start_ms:first+Math.round(start*1000),end_ms:first+Math.round(end*1000),
          label:ctx==='rest'||ctx==='active'?0:1,context:ctx});previous=first+Math.round(end*1000);
      }
      if(!parts.length){setError('Thêm ít nhất một khoảng đã quan sát.');return;}
      actualLabel=parts[0].label;actualContext=parts[0].context;
    }
    if(actualLabel===null){setError('Chọn nhãn dựa trên quan sát thực tế trước khi lưu.');return;}
    setSaving(true);
    setError(null);
    const requestedCapture=capture.captureId;
    try {
      const result = await onSave({
        capture_id: capture.captureId,
        device_id: capture.deviceId,
        session_id: capture.sessionId,
        subject_id: cleanedSubject,
        context:actualContext,
        label:actualLabel,
        ...(parts?{intervals:parts}:{}),
        samples: capture.samples,
      });
      if(!alive.current || currentCapture.current!==requestedCapture)return;
      setSavedResult(result);
      closeTimer.current=window.setTimeout(stableClose, 900);
    } catch {
      if(alive.current && currentCapture.current===requestedCapture)setError("Không lưu được dữ liệu. Kiểm tra backend rồi thử lại.");
    } finally {
      if(alive.current && currentCapture.current===requestedCapture)setSaving(false);
    }
  };

  return (
    <div ref={dialog} tabIndex={-1} className="capture-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="capture-modal-title">
      <div className="capture-modal-card">
        <div className="capture-modal-header">
          <h2 id="capture-modal-title" className="capture-modal-title">Gán nhãn dữ liệu vừa thu</h2>
          <span className="capture-batch-badge">{previewOnly ? "Xem trước" : `Đợt ${currentBatch}`}</span>
        </div>
        <p className="capture-modal-subtitle">
          {previewOnly
            ? "Chế độ xem trước offline (chưa kết nối ESP32 — dùng để kiểm tra danh sách đối tượng & biểu mẫu gán nhãn)."
            : "Dữ liệu đã lưu trên backend, gồm cả đoạn thiếu và hiệu chuẩn để kiểm tra."}
        </p>

        <dl className="capture-modal-stats">
          <div>
            <dt>Thời gian đợt này</dt>
            <dd>{formatCaptureDuration(capture.durationSeconds)}</dd>
          </div>
          <div>
            <dt>Gói dữ liệu đợt này</dt>
            <dd>{capture.samples.length} gói</dd>
          </div>
        </dl>

        <dl className="capture-modal-history">
          <div>
            <dt>{previousBatch ? `Đợt trước (Đợt ${previousBatch.batch_number})` : "Đợt trước"}</dt>
            <dd>
              {previousBatch
                ? `${formatCaptureDuration(previousBatch.duration_seconds)} · ${previousBatch.sample_count} gói`
                : "Chưa có"}
            </dd>
          </div>
          <div>
            <dt>Tổng gói đã lưu trước đợt này</dt>
            <dd>{totalSamplesBefore} gói</dd>
          </div>
        </dl>

        <label className="capture-modal-subtitle"><input type="checkbox" checked={byInterval} disabled={saving||savedResult!==null}
          onChange={e=>setByInterval(e.target.checked)}/> Gán nhãn theo khoảng thời gian</label>
        {byInterval?<div className="capture-intervals">
          <p className="capture-modal-subtitle">Giây tính từ đầu lượt thu. Đoạn không gán nhãn được giữ nguyên và loại khỏi tập huấn luyện.</p>
          {intervals.map((part,index)=><div className="capture-interval-row" key={index}>
            <label>Từ (s)<input type="number" min="0" step="0.001" value={part.start} disabled={saving}
              onChange={e=>setIntervals(items=>items.map((p,i)=>i===index?{...p,start:e.target.value}:p))}/></label>
            <label>Đến (s)<input type="number" min="0" step="0.001" value={part.end} disabled={saving}
              onChange={e=>setIntervals(items=>items.map((p,i)=>i===index?{...p,end:e.target.value}:p))}/></label>
            <label>Ngữ cảnh<select value={part.context} disabled={saving} onChange={e=>setIntervals(items=>items.map((p,i)=>i===index?{...p,context:e.target.value as CaptureContext}:p))}>
              <option value="">Chọn nhãn…</option>{Object.values(CONTEXT_OPTIONS).flat().map(opt=><option key={opt.value} value={opt.value}>{opt.label}</option>)}</select></label>
            <button className="capture-btn-secondary" disabled={saving} onClick={()=>setIntervals(items=>items.filter((_,i)=>i!==index))} aria-label={`Xóa khoảng ${index+1}`}>Xóa</button>
          </div>)}
          <button className="capture-btn-secondary" disabled={saving||intervals.length>=100} onClick={()=>setIntervals(items=>[...items,{start:'',end:'',context:''}])}>Thêm khoảng</button>
        </div>:<div className="capture-modal-row">
          <div className="capture-modal-field">
            <label htmlFor="capture-label-select">Nhãn trạng thái</label>
            <select
              id="capture-label-select"
              value={label===null?'':String(label)}
              disabled={saving || savedResult !== null}
              onChange={event => event.target.value===''?setLabel(null):handleLabelChange(event.target.value === "1" ? 1 : 0)}
            >
              <option value="">Chọn nhãn…</option>
              <option value="0">No stress</option>
              <option value="1">Stress</option>
            </select>
          </div>

          <div className="capture-modal-field">
            <label htmlFor="capture-context-select">Ngữ cảnh</label>
            <select
              id="capture-context-select"
              value={context}
              disabled={saving || savedResult !== null}
              onChange={event => setContext(event.target.value as CaptureContext)}
            >
              {(label===null?Object.values(CONTEXT_OPTIONS).flat():CONTEXT_OPTIONS[label]).map(opt => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        </div>}

        <div className="capture-modal-field">
          <label htmlFor="capture-subject-input">Người đeo (Subject ID)</label>
          <input
            id="capture-subject-input"
            type="text"
            value={subjectId}
            maxLength={64}
            list="capture-subject-options"
            disabled={saving || savedResult !== null}
            placeholder="Chọn mã đã lưu hoặc nhập mã mới"
            onChange={event => {
              setSubjectTouched(true);
              setSubjectId(event.target.value);
            }}
          />
          <datalist id="capture-subject-options">
            {subjectPresets.map(preset => (
              <option key={preset} value={preset} />
            ))}
          </datalist>
        </div>

        {error && <p className="capture-modal-feedback" role="alert" data-error="true">{error}</p>}
        {savedResult && (
          <p className="capture-modal-feedback" role="status" data-error="false">
            Đã lưu Đợt {currentBatch} ({savedResult.subject_id}): {savedResult.window_count} cửa sổ ({savedResult.sample_count} gói).
          </p>
        )}

        <div className="capture-modal-actions">
          <button type="button" className="capture-btn-secondary" disabled={saving} onClick={onClose}>
            {previewOnly ? "Đóng" : "Bỏ qua"}
          </button>
          <button
            type="button"
            className="capture-btn-primary"
            disabled={previewOnly || saving || savedResult !== null}
            title={previewOnly ? "Cần thu dữ liệu thực tế từ ESP32 để lưu batch" : undefined}
            onClick={handleSubmit}
          >
            {saving ? "Đang lưu..." : savedResult ? "Đã lưu" : "Lưu dữ liệu"}
          </button>
        </div>
      </div>
    </div>
  );
}
