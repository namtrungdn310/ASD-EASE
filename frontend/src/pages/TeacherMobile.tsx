import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ChevronDown, KeyRound, Monitor, FileChartColumn, Settings, Volume2, VolumeX } from 'lucide-react';
import { MobileDevice } from '../components/MobileDevice';
import { TeacherAlertNotice } from '../components/TeacherAlertNotice';
import { AiReports } from './AiReports';
import { formatChartTime } from '../utils/chartFormat';
import { PushNotifications } from '../components/PushNotifications';
import { PwaUpdateNotice } from '../components/PwaUpdateNotice';
import { useTeacherMetrics } from '../hooks/useTeacherMetrics';
import { useTeacherPresence } from '../hooks/useTeacherPresence';
import { useMobileAlertSound } from '../hooks/useMobileAlertSound';
import { withAcknowledgedAlert } from '../utils/alertAcknowledgement';
import { currentTeacherAlert, pendingTeacherAlert } from '../utils/currentTeacherAlert';
import { ALERT_REPEAT_MS } from '../hooks/useAlertSound';
import {
  acknowledgeTeacherAlert,
  fetchAlertStatus,
  listTeacherDevices,
  logoutTeacherPhone,
  pairTeacherPhoneSession,
  parseTeacherPairingLink,
  type AlertStatusResponse,
  type TeacherAlertItem,
} from "../api/alerts";

function extractPinFromHash(hash: string): string | null {
  const qIndex = hash.indexOf("?");
  if (qIndex < 0) return null;
  const params = new URLSearchParams(hash.slice(qIndex + 1));
  const pin = params.get("pin")?.trim() ?? "";
  return /^\d{6}$/.test(pin) ? pin : null;
}

export function TeacherMobile() {
  const readPage = () => window.location.hash.startsWith('#teacher/reports') ? 'reports' as const
    : window.location.hash.startsWith('#teacher/settings') ? 'settings' as const : 'monitor' as const;
  const [page, setPage] = useState(readPage);
  const contentRef = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const changed = () => { setPage(readPage()); contentRef.current?.scrollTo?.({ top: 0 }); };
    window.addEventListener('hashchange', changed);
    return () => window.removeEventListener('hashchange', changed);
  }, []);
  const [authState, setAuthState] = useState<"checking" | "needs_pin" | "ready">("checking");
  useTeacherPresence(authState === 'ready');
  const [pinInput, setPinInput] = useState("");
  const [pairingLink, setPairingLink] = useState(() => window.location.hash.includes('pair=') ? window.location.href : '');
  const [pairing, setPairing] = useState(false);
  const [authError, setAuthError] = useState("");

  const [deviceIds, setDeviceIds] = useState<string[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(null);
  const [snapshot, setSnapshot] = useState<AlertStatusResponse | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionFeedback, setActionFeedback] = useState("");

  const [notificationsReady, setNotificationsReady] = useState(false);
  const [actionFailed, setActionFailed] = useState(false);
  const { soundState, soundArmed, waitingForGesture, playChime, stopChime, toggleSound, disableSound, prepareSound } = useMobileAlertSound(notificationsReady);
  const pushSupported = window.isSecureContext && 'Notification' in window && 'PushManager' in window && 'serviceWorker' in navigator;
  const lastVibratedAlertIdRef = useRef<string | null>(null);
  const currentDevice=useRef(selectedDeviceId);currentDevice.current=selectedDeviceId;
  const refreshRevision = useRef(0);
  const receivedAt=useRef<number|null>(null);
  const [nowMs,setNowMs]=useState(()=>performance.now());
  const liveMetrics = useTeacherMetrics(selectedDeviceId, authState === 'ready', nowMs);
  useEffect(()=>{const timer=window.setInterval(()=>setNowMs(performance.now()),250);return()=>window.clearInterval(timer);},[]);
  useEffect(()=>{setSnapshot(null);setActionFeedback('');receivedAt.current=null;},[selectedDeviceId]);
  // Bước 1: Kiểm tra phiên sẵn có hoặc tự ghép nối bằng ?pin=XXXXXX trong hash
  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    const bootstrap = async () => {
      const urlPin = typeof window !== "undefined" ? extractPinFromHash(window.location.hash) : null;
      if (urlPin) {
        try {
          await pairTeacherPhoneSession(urlPin);
          if (active && typeof window !== "undefined") {
            window.history.replaceState(null, "", "#teacher");
          }
          if (active) {
            setAuthState("ready");
            setAuthError("");
          }
          return;
        } catch (err) {
          if (active) {
            setPinInput(urlPin);
            setAuthError(err instanceof Error ? err.message : "Mã PIN không hợp lệ.");
            setAuthState("needs_pin");
          }
          return;
        }
      }

      try {
        await listTeacherDevices(controller.signal);
        if (active) setAuthState("ready");
      } catch {
        if (active) setAuthState("needs_pin");
      }
    };
    void bootstrap();
    return () => {
      active = false;
      controller.abort();
    };
  }, []);

  const handlePinSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!/^\d{6}$/.test(pinInput.trim()) || pairing) return;
    setPairing(true);
    setAuthError("");
    try {
      const link = pairingLink ? parseTeacherPairingLink(pairingLink) : null;
      await pairTeacherPhoneSession(pinInput.trim(), link?.pairId);
      window.history.replaceState(null, '', '#teacher');
      setPairingLink(''); setPinInput('');
      setAuthState("ready");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Không thể ghép nối thiết bị.");
    } finally {
      setPairing(false);
    }
  };

  // Khi trang đang mở, nhận cảnh báo trực tiếp từ backend, không đợi Web Push.
  useEffect(() => {
    if (authState !== "ready") return;
    let active = true;
    const controller = new AbortController();
    void listTeacherDevices(controller.signal)
      .then(rows => {
        if (!active) return;
        const ids = rows.map(r => r.device_id);
        setDeviceIds(ids);
        const preferred = new URLSearchParams(window.location.hash.split('?')[1] || '').get('device');
        setSelectedDeviceId(prev => (prev && ids.includes(prev) ? prev : preferred && ids.includes(preferred) ? preferred : ids[0] ?? null));
      })
      .catch(() => {
        if (active) setSelectedDeviceId(null);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [authState]);

  useEffect(() => {
    const selectRequestedDevice = () => {
      const preferred = new URLSearchParams(window.location.hash.split('?')[1] || '').get('device');
      if (preferred && deviceIds.includes(preferred)) setSelectedDeviceId(preferred);
    };
    window.addEventListener('hashchange', selectRequestedDevice);
    return () => window.removeEventListener('hashchange', selectRequestedDevice);
  }, [deviceIds]);

  const refreshStatus = useCallback(async (signal?:AbortSignal) => {
    if (authState !== "ready" || !selectedDeviceId) return;
    const revision = ++refreshRevision.current;
    try {
      const res = await fetchAlertStatus(selectedDeviceId,signal);
      if (res && !signal?.aborted && revision === refreshRevision.current && currentDevice.current===selectedDeviceId){receivedAt.current=performance.now();setSnapshot(res);}
    } catch (err) {
      if (!signal?.aborted && revision === refreshRevision.current && currentDevice.current===selectedDeviceId && err instanceof Error && err.message === "UNAUTHORIZED") {
        setAuthState("needs_pin");
      }
    }
  }, [authState, selectedDeviceId]);

  useEffect(() => {
    if (authState !== "ready") return;
    const controller=new AbortController();let timer:number|undefined;let polling=false;
    const poll=async()=>{if(polling || controller.signal.aborted)return;polling=true;await refreshStatus(controller.signal);polling=false;if(!controller.signal.aborted)timer=window.setTimeout(poll,document.hidden?5000:500);};
    const resume=()=>{if(!document.hidden){window.clearTimeout(timer);void poll();}};
    document.addEventListener('visibilitychange',resume);window.addEventListener('online',resume);
    void poll();return()=>{controller.abort();window.clearTimeout(timer);document.removeEventListener('visibilitychange',resume);window.removeEventListener('online',resume);};
  }, [authState, refreshStatus]);

  useEffect(() => {
    if (!('serviceWorker' in navigator)) return;
    const refresh = (event: MessageEvent) => {
      if (event.data?.type === 'ASD_ALERT_REFRESH' && event.data.device_id === currentDevice.current) void refreshStatus();
    };
    navigator.serviceWorker.addEventListener('message', refresh);
    return () => navigator.serviceWorker.removeEventListener('message', refresh);
  }, [refreshStatus]);

  const tracker = snapshot?.tracker?.device_id===selectedDeviceId?snapshot.tracker:null;
  const stale=tracker?.fresh===false || receivedAt.current===null || nowMs-receivedAt.current>5000;
  const activeAlert: TeacherAlertItem | null = currentTeacherAlert(tracker?.active_alert,
    liveMetrics.telemetry, liveMetrics.live && !stale, selectedDeviceId);
  const unackedAlert = activeAlert && !activeAlert.acknowledged ? activeAlert : null;
  const confirmationAlert = pendingTeacherAlert(snapshot, selectedDeviceId) ?? activeAlert;

  // Phát trọn đoạn kèn 13 s, nghỉ ngắn rồi lặp; ACK/tắt chuông dừng ngay.
  useEffect(() => {
    if (authState !== 'ready' || !unackedAlert) return;
    if (lastVibratedAlertIdRef.current !== unackedAlert.alert_id) {
      lastVibratedAlertIdRef.current = unackedAlert.alert_id;
      if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
        navigator.vibrate([320, 140, 320, 140, 420]);
      }
    }
    if (!soundArmed) return;
    playChime();
    const interval = window.setInterval(() => {
      playChime();
      if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
        navigator.vibrate([260, 120, 260]);
      }
    }, ALERT_REPEAT_MS);
    return () => { window.clearInterval(interval); stopChime(); };
  }, [authState, unackedAlert?.alert_id, soundArmed, playChime, stopChime]);

  useEffect(() => {
    if (!actionFeedback) return;
    const t = window.setTimeout(() => setActionFeedback(""), 4000);
    return () => window.clearTimeout(t);
  }, [actionFeedback]);

  const handleAcknowledge = async (alertId: string) => {
    if (actionBusy) return;
    const actionScope=selectedDeviceId;
    setActionBusy(true);
    try {
      const confirmed = await acknowledgeTeacherAlert(alertId, "Giáo viên trên ĐT", "Đã tiếp cận hỗ trợ học sinh");
      if(currentDevice.current!==actionScope)return;
      ++refreshRevision.current;
      setSnapshot(previous => withAcknowledgedAlert(previous, confirmed));
      setActionFailed(false);
      setActionFeedback("Đã xác nhận · Đã đồng bộ");
      await refreshStatus();
    } catch {
      if(currentDevice.current===actionScope){setActionFailed(true);setActionFeedback("Chưa xác nhận được. Thử lại.");}
    } finally {
      setActionBusy(false);
    }
  };

  if (authState === "checking") {
    return (
      <main className="teacher-mobile-shell">
        <div className="teacher-mobile-container">
          <section className="teacher-auth-card" aria-busy="true">
            <img src="/brand/asd-ease-logo.svg" alt="ASD-EASE" width={164} height={36} />
            <h1>Đang kết nối kênh Giáo viên...</h1>
            <p>Vui lòng chờ trong giây lát.</p>
          </section>
        </div>
      </main>
    );
  }

  if (authState === "needs_pin") {
    return (
      <main className="teacher-mobile-shell">
        <div className="teacher-mobile-container">
          <section className="teacher-auth-card">
            <img src="/brand/asd-ease-logo.svg" alt="ASD-EASE" width={164} height={36} />
            <h1>Ghép nối Điện thoại Giáo viên</h1>
            <p>
              Mở <strong>Điện thoại</strong> trên laptop. Quét QR hoặc dán liên kết ghép nối bên dưới.
            </p>
            <form className="teacher-pin-form" onSubmit={event => void handlePinSubmit(event)}>
              <label htmlFor="teacher-pair-link">Liên kết ghép nối</label>
              <input id="teacher-pair-link" type="url" value={pairingLink} autoComplete="off"
                placeholder="https://…/#teacher?pair=…" onChange={event => {
                  const value = event.target.value;
                  setPairingLink(value);
                  try { const parsed = parseTeacherPairingLink(value); if (parsed.pin) setPinInput(parsed.pin); } catch { /* Validate on submit. */ }
                }} />
              <label htmlFor="teacher-pin-input">Mã PIN 6 chữ số</label>
              <input
                id="teacher-pin-input"
                type="text"
                inputMode="numeric"
                pattern="[0-9]{6}"
                maxLength={6}
                placeholder="123456"
                value={pinInput}
                onChange={event => setPinInput(event.target.value.replace(/\D/g, "").slice(0, 6))}
              />
              {authError && (
                <p className="teacher-pin-error" role="alert">
                  {authError}
                </p>
              )}
              <button
                type="submit"
                className="teacher-primary-cta"
                disabled={pairing || pinInput.trim().length !== 6}
              >
                <KeyRound size={18} aria-hidden="true" />
                <span>{pairing ? "Đang xác thực…" : "Kết nối điện thoại"}</span>
              </button>
            </form>
          </section>
        </div>
      </main>
    );
  }

  const latest = liveMetrics.telemetry;
  return <div className="teacher-mobile-screen">
      <header className="mobile-app-header">
        <img src="/brand/asd-ease-logo.svg" alt="ASD-EASE" width={144} height={32} />
        <PushNotifications deviceIds={deviceIds} compact onEnabledChange={setNotificationsReady} onEnableGesture={prepareSound} />
        {(notificationsReady || !pushSupported) && <button type="button" className="mobile-sound-toggle" data-alert-sound-control aria-label={soundArmed ? 'Tắt chuông báo' : 'Bật chuông báo'}
          aria-pressed={soundArmed} aria-busy={soundState === 'starting' && !waitingForGesture} disabled={(soundState === 'starting' && !waitingForGesture) || soundState === 'unsupported'}
          onClick={toggleSound}>
          {soundArmed ? <Volume2 size={18} aria-hidden="true" /> : <VolumeX size={18} aria-hidden="true" />}
          <span>{soundArmed ? 'Chuông: Đang bật' : waitingForGesture ? 'Bật chuông báo' : soundState === 'starting' ? 'Đang bật chuông…' : soundState === 'blocked' ? 'Bật lại chuông báo' : 'Bật chuông báo'}</span>
        </button>}
      </header>
    <main className="teacher-mobile-shell teacher-app" data-urgent={Boolean(unackedAlert)} ref={contentRef}>
    <div className="teacher-mobile-container">

      {(soundState === 'blocked' || soundState === 'unsupported') && <p className="teacher-sound-feedback" role="status">
        {soundState === 'unsupported' ? 'Trình duyệt chưa hỗ trợ chuông trong trang.' : 'Chuông chưa sẵn sàng. Chạm “Bật lại chuông báo” và kiểm tra âm lượng.'}
      </p>}
      <PwaUpdateNotice blocked={actionBusy} />
      {actionFeedback && <p className="teacher-action-toast" data-error={actionFailed} role="status">{actionFeedback}</p>}
      <div className="mobile-page" key={`${page}:${selectedDeviceId}`}>
        {page === 'monitor' && <>
          {confirmationAlert && <TeacherAlertNotice alert={confirmationAlert} urgent className="mobile-teacher-alert"
            busy={actionBusy} onAcknowledge={() => void handleAcknowledge(confirmationAlert.alert_id)} />}
          {!stale && tracker?.stress_tier === 'HIGH' && !confirmationAlert && <TeacherAlertNotice
            className="mobile-teacher-alert"
            holdSeconds={tracker.high_hold_seconds} holdTargetSeconds={tracker.hold_threshold_seconds}
            waitingForAi={Boolean(tracker.confirmation_pending && tracker.high_hold_seconds >= 10)}
          />}
          <MobileDevice deviceId={selectedDeviceId} stream={liveMetrics.stream} live={liveMetrics.live && !stale} nowMs={nowMs} tracker={tracker} />
        </>}
        {page === 'reports' && <AiReports deviceId={selectedDeviceId} mobile />}
        {page === 'settings' && <div className="mobile-settings">
      <div className="mobile-device-bar">
        <span className="mobile-device-name" title={selectedDeviceId ?? undefined}>{selectedDeviceId || 'Chưa có thiết bị'}</span>
        <span className="mobile-connection" data-live={liveMetrics.live}>{liveMetrics.live ? 'Đã kết nối' : 'Chưa kết nối'}</span>
        {deviceIds.length > 1 && <>
          <ChevronDown className="mobile-device-chevron" size={16} aria-hidden="true" />
          <select id="mobile-device" aria-label="Chọn thiết bị" value={selectedDeviceId ?? ''}
            onChange={event => { setSelectedDeviceId(event.target.value); const url = new URL(window.location.href); const params = new URLSearchParams(url.hash.split('?')[1]); params.set('device', event.target.value); window.history.replaceState(null, '', `${url.hash.split('?')[0]}?${params}`); }}>
            {deviceIds.map(id => <option value={id} key={id}>{id}</option>)}
          </select>
        </>}
      </div>
          <section className="mobile-settings-card"><h2>Thiết bị</h2><dl className="mobile-device-info">
            <div><dt>Firmware</dt><dd>{latest?.firmware_version ?? '—'}</dd></div>
            <div><dt>Gói dữ liệu</dt><dd>{latest?.schema_version ?? '—'}</dd></div>
            <div><dt>Thời gian thiết bị</dt><dd>{latest ? formatChartTime(latest.timestamp_ms / 1000) : '—'}</dd></div>
            <div><dt>Mô hình</dt><dd>{latest?.model_version ?? '—'}</dd></div>
          </dl></section>
          <section className="mobile-settings-card"><h2>Về theo dõi</h2><p>Dữ liệu nghiên cứu. Không dùng để chẩn đoán.</p>
            <p>Chuông phát khi đang mở ứng dụng. Bật thông báo để nhận cảnh báo khi khóa màn hình.</p>
          </section>
          <button type="button" className="mobile-unpair" disabled={actionBusy} onClick={async () => {
            if (!window.confirm('Ngắt ghép nối điện thoại này? Bạn cần PIN mới để vào lại.')) return;
            setActionBusy(true);
            try { await logoutTeacherPhone(); setSnapshot(null); setSelectedDeviceId(null); setDeviceIds([]); setNotificationsReady(false); disableSound(); setAuthState('needs_pin'); }
            catch { setActionFailed(true); setActionFeedback('Chưa ngắt ghép nối được. Thử lại.'); }
            finally { setActionBusy(false); }
          }}>Ngắt ghép nối</button>
        </div>}
      </div>
    </div>
    <nav className="mobile-bottom-nav" aria-label="Điều hướng điện thoại">
      {([{ key: 'monitor', path: '#teacher', label: 'Theo dõi', icon: Monitor },
        { key: 'reports', path: '#teacher/reports', label: 'Báo cáo', icon: FileChartColumn },
        { key: 'settings', path: '#teacher/settings', label: 'Thông tin', icon: Settings }] as const).map(item =>
        <a key={item.key} href={`${item.path}${selectedDeviceId ? `?device=${encodeURIComponent(selectedDeviceId)}` : ''}`} aria-current={page === item.key ? 'page' : undefined}>
          <item.icon size={20} aria-hidden="true" /><span>{item.label}</span>
        </a>)}
    </nav>
  </main></div>;
}
