import { useEffect, useMemo, useRef, useState } from "react";
import { useDialogFocus } from '../hooks/useDialogFocus';
import { CaptureLabelCalendar } from './CaptureLabelCalendar';
import { CaptureSubjectPicker } from './CaptureSubjectPicker';
import { captureSlots, captureLabelIntervals, type LabelContexts, type SlotLabels } from '../utils/captureIntervals';
import {
  fetchDatasetCaptureSummary,
  saveDatasetCapture,
  type CaptureContext,
  type DatasetCaptureRequest,
  type DatasetCaptureResponse,
  type DatasetCaptureSummary,
  type LabelInterval,
  type SubjectCatalog,
  type SubjectGroup,
  type SubjectSelection,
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
  const s = Math.max(0, Math.ceil(seconds));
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
  onLoadSubjects,
  onCreateSchool,
  initialSubjects = null,
}: {
  capture: PendingDatasetCapture;
  onClose: () => void;
  onSave?: (payload: DatasetCaptureRequest) => Promise<DatasetCaptureResponse>;
  onLoadSummary?: () => Promise<DatasetCaptureSummary>;
  initialSummary?: DatasetCaptureSummary | null;
  previewOnly?: boolean;
  onLoadSubjects?: () => Promise<SubjectCatalog>;
  onCreateSchool?: (name:string) => Promise<SubjectGroup>;
  initialSubjects?: SubjectCatalog | null;
}) {
  const [subject, setSubject] = useState<SubjectSelection>({subjectId:capture.wearerSubjectId||'',groupId:'individual',createSubject:false});
  const [subjectRefresh,setSubjectRefresh]=useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedResult, setSavedResult] = useState<DatasetCaptureResponse | null>(null);
  const [summary, setSummary] = useState<DatasetCaptureSummary | null>(initialSummary);
  const slots = useMemo(() => captureSlots(capture.samples), [capture.samples]);
  const [slotLabels, setSlotLabels] = useState<SlotLabels>([]);
  const [intervalContexts, setIntervalContexts] = useState<LabelContexts>({0:'',1:''});
  const dialog=useRef<HTMLDivElement>(null);
  const closeTimer=useRef<number|undefined>(undefined);
  const alive=useRef(true);
  const currentCapture=useRef(capture.captureId);currentCapture.current=capture.captureId;
  const closeRef=useRef(onClose);closeRef.current=onClose;
  const stableClose=useRef(()=>closeRef.current()).current;
  useDialogFocus(dialog,stableClose,saving);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;window.clearTimeout(closeTimer.current);};},[]);
  useEffect(()=>{
    setSavedResult(null);setError(null);setSaving(false);
    window.clearTimeout(closeTimer.current);
    setSubject({subjectId:capture.wearerSubjectId||'',groupId:'individual',createSubject:false});
    setSlotLabels([]);setIntervalContexts({0:'',1:''});
  },[capture.captureId]);

  useEffect(() => {
    let active = true;
    onLoadSummary()
      .then(data => {
        if (!active) return;
        setSummary(data);
      })
      .catch(() => {
        // Giữ nguyên trạng thái mặc định nếu chưa tải được lịch sử đợt
      });
    return () => {
      active = false;
    };
  }, [onLoadSummary, capture.captureId]);

  const currentBatch = capture.displayBatchNumber ?? 1;
  const previousBatch = summary?.previous_batch ?? null;
  const totalSamplesBefore = summary ? summary.total_samples_before : 0;
  const handleSubmit = async () => {
    if (previewOnly || saving) return;
    const cleanedSubject = subject.subjectId.trim();
    if(!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(cleanedSubject)){
      setError('Chọn người đeo trong danh sách trước khi lưu.');return;
    }
    let parts:LabelInterval[];
    try { parts=captureLabelIntervals(slots,slotLabels,intervalContexts); }
    catch (failure) { setError((failure as Error).message);return; }
    if(!parts.length){setError('Tô ít nhất một đoạn đã quan sát.');return;}
    if(parts.length>100){setError('Tối đa 100 khoảng nhãn sau khi gộp các đoạn liền nhau.');return;}
    setSaving(true);
    setError(null);
    const requestedCapture=capture.captureId;
    try {
      const result = await onSave({
        capture_id: capture.captureId,
        device_id: capture.deviceId,
        session_id: capture.sessionId,
        subject_id: cleanedSubject,
        subject_group_id:subject.groupId,
        create_subject:subject.createSubject,
        context:parts[0].context,
        label:parts[0].label,
        intervals:parts,
        samples: capture.samples,
      });
      if(!alive.current || currentCapture.current!==requestedCapture)return;
      setSavedResult(result);
      closeTimer.current=window.setTimeout(stableClose, 900);
    } catch (failure) {
      if(alive.current && currentCapture.current===requestedCapture){
        if((failure as Error).message?.includes('SUBJECT_CODE_CHANGED_REFRESH')){
          setError('Mã người mới vừa được dùng. Chọn mã tiếp theo trong danh sách.');setSubjectRefresh(value=>value+1);
        }else setError("Không lưu được dữ liệu. Kiểm tra backend rồi thử lại.");
      }
    } finally {
      if(alive.current && currentCapture.current===requestedCapture)setSaving(false);
    }
  };

  return (
    <div ref={dialog} tabIndex={-1} className="capture-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="capture-modal-title">
      <div className="capture-modal-card capture-modal-card-calendar">
        <div className="capture-modal-header">
          <h2 id="capture-modal-title" className="capture-modal-title">Gán nhãn dữ liệu vừa thu</h2>
          <span className="capture-batch-badge">{previewOnly ? "Xem trước" : `Đợt ${currentBatch}`}</span>
        </div>

        <div className="capture-modal-body">
        <dl className="capture-modal-stats">
          <div>
            <dt>Thời lượng:</dt>
            <dd>{formatCaptureDuration(capture.durationSeconds)}</dd>
          </div>
          <div>
            <dt>Dữ liệu:</dt>
            <dd>{capture.samples.length} gói</dd>
          </div>
        </dl>

        <CaptureSubjectPicker key={capture.captureId} value={subject} onChange={setSubject}
          refreshKey={subjectRefresh} onLoad={onLoadSubjects} onCreateSchool={onCreateSchool} initialCatalog={initialSubjects}
          disabled={saving || savedResult!==null || previewOnly} />

        <CaptureLabelCalendar slots={slots} labels={slotLabels} contexts={intervalContexts}
          contextOptions={CONTEXT_OPTIONS} onChange={setSlotLabels}
          onContextChange={(label, value) => setIntervalContexts(current => ({...current,[label]:value}))}
          disabled={saving || savedResult!==null || previewOnly} />

        <details className="capture-history-details">
          <summary tabIndex={0}>Lượt đã lưu</summary>
          <dl className="capture-modal-history">
            <div>
              <dt>Lượt đã lưu gần nhất</dt>
              <dd>{previousBatch
                ? `${formatCaptureDuration(previousBatch.duration_seconds)} · ${previousBatch.sample_count} gói`
                : "Chưa có"}</dd>
            </div>
            <div><dt>Tổng dữ liệu trước lượt này</dt><dd>{totalSamplesBefore} gói</dd></div>
          </dl>
        </details>

        {error && <p className="capture-modal-feedback" role="alert" data-error="true">{error}</p>}
        {savedResult && (
          <p className="capture-modal-feedback" role="status" data-error="false">
            Đã lưu Đợt {currentBatch} ({savedResult.subject_id}): {savedResult.window_count} cửa sổ ({savedResult.sample_count} gói).
          </p>
        )}
        </div>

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
