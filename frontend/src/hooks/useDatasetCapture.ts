/** Backend giữ lượt thu bền, độc lập kết quả AI và thao tác F5. */
import { useCallback, useEffect, useRef, useState } from "react";
import { captureRequest, type CaptureSamplePayload } from "../api/datasetCapture";
import type { Telemetry } from "../types/telemetry";

export interface PendingDatasetCapture {
  captureId?: string;
  batchNumber?: number;
  deviceId: string;
  sessionId: string | null;
  samples: CaptureSamplePayload[];
  durationSeconds: number;
  wearerSubjectId?:string|null;
  capturePolicy?:string;
}

interface CaptureRunSummary {
  capture_id: string;
  state: string;
  device_id: string;
  session_id: string | null;
  firmware_version: string;
  model_version: string;
  measurement_id?: string | null;
  capture_policy?:string;
  sample_count?:number;
}

export function useDatasetCapture(telemetry: Telemetry | null, monitoring: boolean, selectedDeviceId?:string|null) {
  const [pendingCapture, setPendingCapture] = useState<PendingDatasetCapture | null>(null);
  const [error, setError] = useState("");
  const deviceId = selectedDeviceId ?? (telemetry?.data_origin === "DEVICE" ? telemetry.device_id : null);
  const scope=useRef(deviceId);scope.current=deviceId;
  const latestTelemetry=useRef(telemetry);latestTelemetry.current=telemetry;
  const pendingRef=useRef<PendingDatasetCapture|null>(null);
  const handled=useRef(new Set<string>());
  const actionEpoch=useRef(0);
  const showCapture=useCallback((capture:PendingDatasetCapture|null)=>{
    pendingRef.current=capture;setPendingCapture(capture);
  },[]);
  useEffect(() => {
    showCapture(null);setError('');handled.current.clear();++actionEpoch.current;
    let active = true;
    // Only a run observed OPEN during this monitoring cycle may interrupt it.
    // READY runs from startup/reconnect stay available through explicit review.
    const observedOpen=new Set<string>();
    const controller=new AbortController();
    let timer: ReturnType<typeof setTimeout>|undefined;
    const poll = async () => {
      if (!deviceId || !monitoring) return;
      const epoch=actionEpoch.current;
      try {
        const result = await captureRequest(`/pending?device_id=${encodeURIComponent(deviceId)}`,"GET",controller.signal);
        if(!active || epoch!==actionEpoch.current)return;
        const items:CaptureRunSummary[]=result.items;
        const current=latestTelemetry.current;
        const life=current?.inference?.lifecycle;
        for(const run of items){
          if(run.state==='OPEN' && run.capture_policy==='post-initial-calibration-v1' && run.device_id===current?.device_id &&
             run.session_id===current?.session_id && run.firmware_version===current?.firmware_version &&
             run.model_version===current?.model_version &&
             (run.measurement_id??null)===(life?.version===3?life.measurement_id:null))observedOpen.add(run.capture_id);
        }
        const ready=items.find(run=>run.state==='READY' && (run.sample_count??0)>=5 && observedOpen.has(run.capture_id) && !handled.current.has(run.capture_id));
        if (ready && !pendingRef.current) {
          const run = await captureRequest(`/${encodeURIComponent(ready.capture_id)}`,"GET",controller.signal);
          if (active && epoch===actionEpoch.current && !pendingRef.current && run.state==='READY'){
            handled.current.add(run.capture_id);
            showCapture({ captureId: run.capture_id, batchNumber: run.batch_number, deviceId: run.device_id,
            sessionId: run.session_id, samples: run.samples, durationSeconds: run.duration_seconds,wearerSubjectId:run.wearer_subject_id,capturePolicy:run.capture_policy });}
        }
        if (active && epoch===actionEpoch.current) setError(result.capacity_reached ? "Có nhiều lượt chờ gán nhãn; số đo vẫn được lưu trong lịch sử." : "");
      } catch { if (active && epoch===actionEpoch.current) setError("Chưa tải được lượt thu đã lưu."); }
      finally { if (active) timer = setTimeout(poll, 3000); }
    };
    void poll();
    return () => { active = false;++actionEpoch.current;controller.abort();clearTimeout(timer); };
  }, [deviceId,monitoring,showCapture]);
  const dismissCapture = useCallback(() => {
    const id = pendingRef.current?.captureId;
    const epoch=++actionEpoch.current;
    showCapture(null);
    if (id){handled.current.add(id);
      void captureRequest(`/${encodeURIComponent(id)}/dismiss`, "POST").catch(() => {
        if(epoch===actionEpoch.current)setError("Lượt thu vẫn được giữ, chưa đóng được.");
      });}
  }, [showCapture]);
  const reviewCapture=useCallback(async()=>{
    if(!deviceId)return false;
    const epoch=++actionEpoch.current;
    const current=()=>scope.current===deviceId && epoch===actionEpoch.current;
    setError('');
    try {
    const result=await captureRequest(`/pending?device_id=${encodeURIComponent(deviceId)}`);
    if(!current())return false;
    const run=result.items.find((r:{state:string})=>r.state==='READY')??
      result.items.find((r:{state:string})=>r.state==='PENDING_REVIEW')??result.items.find((r:{state:string})=>r.state==='OPEN');
    if(!run){setError('Chưa có lượt đo sau hiệu chuẩn để gán nhãn.');return false;}
    if(run.state==='OPEN')await captureRequest(`/${encodeURIComponent(run.capture_id)}/close`,'POST');
    const detail=await captureRequest(`/${encodeURIComponent(run.capture_id)}`);
    if(!current())return false;
    handled.current.add(detail.capture_id);
    showCapture({captureId:detail.capture_id,batchNumber:detail.batch_number,deviceId:detail.device_id,sessionId:detail.session_id,
      samples:detail.samples,durationSeconds:detail.duration_seconds,wearerSubjectId:detail.wearer_subject_id,capturePolicy:detail.capture_policy});return true;
    } catch {
      if(current())setError('Chưa mở được dữ liệu đã thu. Thử lại sau.');
      return false;
    }
  },[deviceId,showCapture]);
  return { pendingCapture, dismissCapture, captureError: error, reviewCapture };
}
