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
}

export function useDatasetCapture(telemetry: Telemetry | null, _live: boolean) {
  const [pendingCapture, setPendingCapture] = useState<PendingDatasetCapture | null>(null);
  const [error, setError] = useState("");
  const deviceId = telemetry?.data_origin === "DEVICE" ? telemetry.device_id : null;
  const scope=useRef(deviceId);scope.current=deviceId;
  const loadedId=useRef<string|null>(null);
  useEffect(() => {
    setPendingCapture(null);setError('');loadedId.current=null;
    let active = true;
    const controller=new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      if (!deviceId) { setPendingCapture(null); return; }
      try {
        const result = await captureRequest(`/pending?device_id=${encodeURIComponent(deviceId)}`,"GET",controller.signal);
        const ready = result.items.find((r: {state: string}) => r.state === "READY");
        if (ready && loadedId.current!==ready.capture_id) {
          const run = await captureRequest(`/${encodeURIComponent(ready.capture_id)}`,"GET",controller.signal);
          if (active){loadedId.current=run.capture_id;setPendingCapture({ captureId: run.capture_id, batchNumber: run.batch_number, deviceId: run.device_id,
            sessionId: run.session_id, samples: run.samples, durationSeconds: run.duration_seconds,wearerSubjectId:run.wearer_subject_id });}
        } else if (!ready && active){loadedId.current=null;setPendingCapture(null);}
        if (active) setError(result.capacity_reached ? "Có nhiều lượt chờ gán nhãn; số đo vẫn được lưu trong lịch sử." : "");
      } catch { if (active) setError("Chưa tải được lượt thu đã lưu."); }
      finally { if (active) timer = setTimeout(poll, 3000); }
    };
    void poll();
    return () => { active = false;controller.abort();clearTimeout(timer); };
  }, [deviceId]);
  const dismissCapture = useCallback(() => {
    const id = pendingCapture?.captureId;
    setPendingCapture(null);
    if (id) void captureRequest(`/${encodeURIComponent(id)}/dismiss`, "POST").catch(() => setError("Lượt thu vẫn được giữ, chưa đóng được."));
  }, [pendingCapture]);
  const reviewCapture=useCallback(async()=>{
    if(!deviceId)return false;
    const result=await captureRequest(`/pending?device_id=${encodeURIComponent(deviceId)}`);
    const run=result.items.find((r:{state:string})=>r.state==='READY')??
      result.items.find((r:{state:string})=>r.state==='PENDING_REVIEW')??result.items.find((r:{state:string})=>r.state==='OPEN');
    if(!run)return false;
    if(run.state==='OPEN')await captureRequest(`/${encodeURIComponent(run.capture_id)}/close`,'POST');
    const detail=await captureRequest(`/${encodeURIComponent(run.capture_id)}`);
    if(scope.current!==deviceId)return false;
    setPendingCapture({captureId:detail.capture_id,batchNumber:detail.batch_number,deviceId:detail.device_id,sessionId:detail.session_id,
      samples:detail.samples,durationSeconds:detail.duration_seconds,wearerSubjectId:detail.wearer_subject_id});return true;
  },[deviceId]);
  return { pendingCapture, dismissCapture, captureError: error, reviewCapture };
}
