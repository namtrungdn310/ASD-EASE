/** Backend giữ lượt thu bền, độc lập kết quả AI và thao tác F5. */
import { useCallback, useEffect, useRef, useState } from "react";
import { captureRequest, type CaptureSamplePayload } from "../api/datasetCapture";
import type { Telemetry } from "../types/telemetry";

export interface PendingDatasetCapture {
  captureId?: string;
  displayBatchNumber?: number;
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
  completion_reason?:string;
  sample_count?:number;
}

export function useDatasetCapture(telemetry: Telemetry | null, monitoring: boolean, selectedDeviceId?:string|null) {
  const [pendingCapture, setPendingCapture] = useState<PendingDatasetCapture | null>(null);
  const [error, setError] = useState("");
  const deviceId = selectedDeviceId ?? (telemetry?.data_origin === "DEVICE" ? telemetry.device_id : null);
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
    // Old READY runs never interrupt startup/reconnect. Only an expired
    // contact/HR grace period completes the automatic post-measurement flow.
    const observedOpen=new Set<string>();
    // Number label prompts within this connection only; capture_id remains
    // the durable identity used to save data, regardless of browser restarts.
    let nextDisplayBatch = 1;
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
        const completedAfterGrace=(run:CaptureRunSummary)=>run.state==='READY' &&
          (run.completion_reason==='WEAR_LOST' || run.completion_reason==='HR_EXPIRED');
        const ready=items.find(run=>completedAfterGrace(run) && (run.sample_count??0)>=5 && observedOpen.has(run.capture_id) && !handled.current.has(run.capture_id));
        if (ready && !pendingRef.current) {
          const run = await captureRequest(`/${encodeURIComponent(ready.capture_id)}`,"GET",controller.signal);
          if (active && epoch===actionEpoch.current && !pendingRef.current && completedAfterGrace(run)){
            handled.current.add(run.capture_id);
            showCapture({ captureId: run.capture_id, displayBatchNumber: nextDisplayBatch++, deviceId: run.device_id,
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
  return { pendingCapture, dismissCapture, captureError: error };
}
