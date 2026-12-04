import { API_BASE_URL } from "./index";
import { openLocalSession } from "../utils/localSession";

export interface CaptureSamplePayload {
  timestamp_ms: number;
  hr_bpm: number | null;
  gsr_raw: number | null;
  gsr_delta: number | null;
  ax: number | null;
  ay: number | null;
  az: number | null;
  gx: number | null;
  gy: number | null;
  gz: number | null;
}

export type CaptureContext = "rest" | "active" | "stress_mild" | "stress_high";
export interface LabelInterval {start_ms:number;end_ms:number;label:0|1;context:CaptureContext}

export interface DatasetCaptureRequest {
  capture_id?: string;
  device_id: string;
  session_id: string | null;
  subject_id?: string | null;
  subject_group_id?: string;
  create_subject?: boolean;
  context?: CaptureContext | null;
  label: 0 | 1;
  samples: CaptureSamplePayload[];
  intervals?: LabelInterval[];
}

export interface DatasetCaptureResponse {
  saved: boolean;
  batch_number: number;
  device_id: string;
  subject_id: string;
  context: string;
  label: 0 | 1;
  sample_count: number;
  window_count: number;
  duration_seconds: number;
  storage?: "backend_history";
  sample_kind?: "telemetry_snapshot";
}

export interface PreviousBatchSummary {
  batch_number: number;
  duration_seconds: number;
  sample_count: number;
  label: 0 | 1 | null;
  subject_id?: string | null;
  context?: string | null;
}

export interface DatasetCaptureSummary {
  completed_batches: number;
  next_batch_number: number;
  total_samples_before: number;
  last_subject_id: string | null;
  known_subject_ids: string[];
  previous_batch: PreviousBatchSummary | null;
}

const base = API_BASE_URL.replace(/\/$/, "");
const apiRoot = () => (base.endsWith("/api/v1") ? base : `${base}/api/v1`);

export async function fetchDatasetCaptureSummary(): Promise<DatasetCaptureSummary> {
  const url = `${apiRoot()}/dataset/captures/summary`;
  const send = () =>
    fetch(url, {
      method: "GET",
      credentials: "include",
      cache: "no-store",
    });

  let response = await send();
  if (response.status === 401 && import.meta.env.DEV) {
    await openLocalSession(new AbortController().signal);
    response = await send();
  }
  if (!response.ok) {
    throw new Error(`CAPTURE_SUMMARY_FAILED_${response.status}`);
  }
  return (await response.json()) as DatasetCaptureSummary;
}

export async function saveDatasetCapture(payload: DatasetCaptureRequest): Promise<DatasetCaptureResponse> {
  if (!payload.capture_id) throw new Error("CAPTURE_ID_REQUIRED");
  const url = `${apiRoot()}/dataset/captures/${encodeURIComponent(payload.capture_id)}/label`;
  const send = () =>
    fetch(url, {
      method: "POST",
      credentials: "include",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subject_id: payload.subject_id, context: payload.context, label: payload.label,
        ...(payload.subject_group_id?{subject_group_id:payload.subject_group_id}:{}),
        ...(payload.create_subject?{create_subject:true}:{}),
        ...(payload.intervals?{intervals:payload.intervals}:{}) }),
    });

  let response = await send();
  if (response.status === 401 && import.meta.env.DEV) {
    await openLocalSession(new AbortController().signal);
    response = await send();
  }
  if (!response.ok) {
    if(response.status===409){
      let detail:unknown;
      try { detail=(await response.json()).detail; }catch{/* Keep the generic error for a non-JSON response. */}
      if(detail==='SUBJECT_CODE_CHANGED_REFRESH')throw new Error('SUBJECT_CODE_CHANGED_REFRESH');
    }
    throw new Error(`CAPTURE_SAVE_FAILED_${response.status}`);
  }
  return (await response.json()) as DatasetCaptureResponse;
}

export interface SubjectGroup {
  group_id: string; name: string; kind: 'individual'|'school'|'other';
  prefix: string; padding: number; subject_ids: string[]; next_subject_id: string|null;
}
export interface SubjectCatalog { groups: SubjectGroup[] }
export interface SubjectSelection { subjectId: string; groupId: string; createSubject: boolean }

async function subjectRequest(path: string, name?: string) {
  const send = () => fetch(`${apiRoot()}/dataset/${path}`, {
    method:name===undefined?'GET':'POST',credentials:'include',cache:'no-store',
    ...(name===undefined?{}:{headers:{'Content-Type':'application/json'},body:JSON.stringify({name})}),
    signal:AbortSignal.timeout(15000),
  });
  let response=await send();
  if(response.status===401 && import.meta.env.DEV){await openLocalSession(new AbortController().signal);response=await send();}
  if(!response.ok)throw new Error(`SUBJECT_CATALOG_FAILED_${response.status}`);
  return response.json();
}
export const fetchSubjectCatalog = ():Promise<SubjectCatalog> => subjectRequest('subjects');
export const createSchoolGroup = (name:string):Promise<SubjectGroup> => subjectRequest('subject-groups',name);

export async function captureRequest(path: string, method = "GET", signal:AbortSignal=AbortSignal.timeout(15000)) {
  const send = () => fetch(`${apiRoot()}/dataset/captures${path}`, { method, credentials: "include", cache: "no-store",signal });
  let response = await send();
  if (response.status === 401 && import.meta.env.DEV) {
    await openLocalSession(signal);
    response = await send();
  }
  if (!response.ok) throw new Error(`CAPTURE_REQUEST_FAILED_${response.status}`);
  return response.json();
}
