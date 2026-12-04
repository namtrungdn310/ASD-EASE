import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Copy, RefreshCw, Smartphone, X } from "lucide-react";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { getTeacherPairingStatus, requestTeacherAccessPin, type TeacherAccessPinInfo } from "../api/alerts";
import { PairedPhones } from './PairedPhones';
import { getLocalPwaSetup, type LocalPwaSetup } from '../api/localPwaSetup';
import { PhoneSetup } from './PhoneSetup';

export function TeacherPhoneModal({ deviceId, onClose }: {
  deviceId: string | null;
  onClose: () => void;
}) {
  const [accessInfo, setAccessInfo] = useState<TeacherAccessPinInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [expired, setExpired] = useState(false);
  const [remainingSeconds, setRemainingSeconds] = useState(300);
  const [loadError, setLoadError] = useState(false);
  const [copyError, setCopyError] = useState(false);
  const [copiedField, setCopiedField] = useState<"url" | "pin" | null>(null);
  const [qrImage, setQrImage] = useState('');
  const [view, setView] = useState<'pair' | 'sessions'>('pair');
  const [setup, setSetup] = useState<LocalPwaSetup | { state: 'checking' | 'error' }>({ state: 'checking' });
  const [setupCheck, setSetupCheck] = useState(0);
  const [restartRequired, setRestartRequired] = useState(false);
  const dialog = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose); closeRef.current = onClose;
  const stableClose = useRef(() => closeRef.current()).current;
  useDialogFocus(dialog, stableClose);
  const controller = useRef(new AbortController());
  const copyTimer = useRef<number | undefined>(undefined);
  const pinRequest = useRef(0);
  const pinFlight = useRef(false);
  const accessRef = useRef<TeacherAccessPinInfo | null>(null);

  useEffect(() => {
    const current = new AbortController();
    setSetup({ state: 'checking' });
    void getLocalPwaSetup(current.signal).then(result => {
      if (!current.signal.aborted) setSetup(result);
    }).catch(() => { if (!current.signal.aborted) setSetup({ state: 'error' }); });
    return () => current.abort();
  }, [setupCheck]);

  const loadPin = useCallback(async () => {
    const signal = controller.current.signal;
    if (setup.state !== 'ready' || signal.aborted || pinFlight.current) return;
    const ticket = ++pinRequest.current;
    pinFlight.current = true;
    window.clearTimeout(copyTimer.current);
    setLoading(true); setAccessInfo(null); setLoadError(false); setRestartRequired(false); setCopyError(false); setCopiedField(null);
    try {
      const info = await requestTeacherAccessPin(deviceId, signal, accessRef.current?.pairId);
      if (signal.aborted || ticket !== pinRequest.current) return;
      if (new URL(info.teacherUrl).origin !== setup.origin) {
        setAccessInfo(null); setLoadError(true); setRestartRequired(true); return;
      }
      accessRef.current = info;
      setAccessInfo(info);
      const seconds = Math.max(0, Math.ceil((info.expiresAtMs - Date.now()) / 1000));
      setRemainingSeconds(seconds); setExpired(seconds === 0);
    } catch {
      if (signal.aborted || ticket !== pinRequest.current) return;
      setAccessInfo(null); setLoadError(true);
    } finally {
      if (!signal.aborted && ticket === pinRequest.current) { pinFlight.current = false; setLoading(false); }
    }
  }, [deviceId, setup]);

  useEffect(() => {
    controller.current = new AbortController();
    pinFlight.current = false; accessRef.current = null;
    setAccessInfo(null); setExpired(false); setCopyError(false); setCopiedField(null); setView('pair');
    if (deviceId && setup.state === 'ready') void loadPin();
    else { setLoading(false); setLoadError(false); }
    const current = controller.current;
    return () => { current.abort(); window.clearTimeout(copyTimer.current); };
  }, [deviceId, setup, loadPin]);

  useEffect(() => {
    if (!accessInfo || view !== 'pair' || setup.state !== 'ready') return;
    const current = new AbortController();
    const ticket = pinRequest.current;
    let timer: number | undefined, checking = false, nextCheck = Date.now() + 3000;
    const check = async () => {
      checking = true;
      try {
        const state = await getTeacherPairingStatus(accessInfo.pairId, current.signal);
        if (!current.signal.aborted && ticket === pinRequest.current && state !== 'available') {
          setExpired(true); void loadPin();
        }
      } catch { /* Keep a valid code; an expired code gets one refresh attempt via tick. */ }
      finally { checking = false; }
    };
    const tick = () => {
      window.clearTimeout(timer);
      if (current.signal.aborted || document.hidden) return;
      const seconds = Math.max(0, Math.ceil((accessInfo.expiresAtMs - Date.now()) / 1000));
      setRemainingSeconds(seconds); setExpired(seconds === 0);
      if (seconds === 0) { setCopiedField(null); void loadPin(); return; }
      if (!checking && !pinFlight.current && Date.now() >= nextCheck) {
        nextCheck = Date.now() + 3000; void check();
      }
      timer = window.setTimeout(tick, 1000);
    };
    tick();
    document.addEventListener('visibilitychange', tick);
    return () => { current.abort(); window.clearTimeout(timer); document.removeEventListener('visibilitychange', tick); };
  }, [accessInfo, view, setup.state, loadPin]);

  useEffect(() => {
    let active = true;
    setQrImage('');
    if (accessInfo && !expired) void import('qrcode').then(async module => {
      const svg = await module.toString(accessInfo.pairUrl, { type: 'svg', errorCorrectionLevel: 'M', margin: 4, width: 192 });
      if (active) setQrImage(`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`);
    }).catch(() => {});
    return () => { active = false; };
  }, [accessInfo, expired]);

  const copyText = async (value: string, field: "url" | "pin") => {
    if (loading || expired || !accessInfo || Date.now() >= accessInfo.expiresAtMs) return;
    const signal = controller.current.signal;
    const ticket = pinRequest.current;
    setCopyError(false);
    try {
      await navigator.clipboard.writeText(value);
      if (signal.aborted || ticket !== pinRequest.current) return;
      setCopiedField(field);
      window.clearTimeout(copyTimer.current);
      copyTimer.current = window.setTimeout(() => setCopiedField(null), 2200);
    } catch {
      if (!signal.aborted && ticket === pinRequest.current) setCopyError(true);
    }
  };

  const formattedPin = accessInfo ? `${accessInfo.pin.slice(0, 3)} ${accessInfo.pin.slice(3)}` : "—";

  return <div className="teacher-modal-backdrop" role="presentation"
    onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
    <div className="teacher-modal-dialog" ref={dialog} tabIndex={-1} role="dialog" aria-modal="true"
      aria-labelledby="teacher-modal-title" aria-describedby="teacher-pair-description">
      <div className="teacher-modal-header">
        <div className="teacher-modal-title-group">
          <Smartphone size={20} aria-hidden="true" />
          <div>
            <h2 id="teacher-modal-title">Điện thoại</h2>
            <p id="teacher-pair-description" data-ready={setup.state === 'ready'}>
              {setup.state === 'ready' ? 'Đã thiết lập HTTPS/PWA trên laptop này.'
                : setup.state === 'checking' ? 'Đang kiểm tra thiết lập HTTPS/PWA…'
                : setup.state === 'missing' ? 'Laptop chưa thiết lập HTTPS/PWA.'
                : setup.state === 'incomplete' ? 'Thiết lập HTTPS/PWA cần được kiểm tra lại.' : 'Chưa kiểm tra được thiết lập HTTPS/PWA.'}
            </p>
          </div>
        </div>
        <button type="button" className="teacher-modal-close" aria-label="Đóng hộp thoại" onClick={onClose}>
          <X size={18} aria-hidden="true" />
        </button>
      </div>

      <div className="teacher-modal-body" aria-busy={setup.state === 'checking' || (setup.state === 'ready' && loading)}>
        {setup.state === 'checking' ? <p className="teacher-muted-note" role="status">Vui lòng đợi…</p>
          : setup.state === 'error' ? <div className="teacher-pair-error">
            <p role="alert">Mở Dashboard tại localhost:5173 bằng npm run dev rồi thử lại.</p>
            <button className="teacher-inline-btn" onClick={() => setSetupCheck(value => value + 1)}>Thử lại</button>
          </div>
          : setup.state !== 'ready' ? <PhoneSetup onCheck={() => setSetupCheck(value => value + 1)} /> : <>
        {deviceId && <div className="phone-view-switch" role="group" aria-label="Quản lý điện thoại">
          <button type="button" aria-pressed={view === 'pair'} onClick={() => setView('pair')}>Ghép nối</button>
          <button type="button" aria-pressed={view === 'sessions'} onClick={() => setView('sessions')}>Đã ghép</button>
        </div>}
        {view === 'sessions' ? <PairedPhones key={deviceId} deviceId={deviceId} onPair={() => setView('pair')} />
          : !deviceId ? <p className="teacher-muted-note">Chọn thiết bị trên Dashboard trước khi kết nối điện thoại.</p>
          : loading ? <p className="teacher-muted-note" role="status">Đang tạo liên kết…</p>
          : loadError ? <div className="teacher-pair-error">
            <p role="alert">{restartRequired ? 'Chạy lại npm run dev để áp dụng HTTPS/PWA rồi thử lại.' : 'Chưa tạo được liên kết. Kiểm tra backend rồi thử lại.'}</p>
            <button type="button" className="teacher-inline-btn" onClick={() => void loadPin()}>Thử lại</button>
          </div>
          : accessInfo && <>
            <div className="teacher-pair-box">
              {qrImage && <img className="teacher-pair-qr" src={qrImage} width={192} height={192}
                alt="Quét mã để kết nối điện thoại" />}
              <div className="teacher-pair-link">
              <div className="teacher-section-head">
                <span>Liên kết trên điện thoại</span>
              </div>
              <code className="teacher-pair-url">{accessInfo.teacherUrl}</code>
              <button type="button" className="teacher-pair-copy" disabled={expired}
                onClick={() => void copyText(accessInfo.pairUrl, "url")}>
                {copiedField === "url" ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}
                {copiedField === "url" ? "Đã sao chép liên kết" : "Sao chép liên kết"}
              </button>
              </div>
            </div>

            <div className="teacher-pin-strip">
              <div className="teacher-pin-badge">
                <span>PIN ghép nối</span>
                <strong data-expired={expired}>{formattedPin}</strong>
              </div>
              <div className="teacher-pin-actions">
                <button type="button" className="teacher-inline-btn" disabled={expired}
                  onClick={() => void copyText(accessInfo.pin, "pin")}>
                  {copiedField === "pin" ? <Check size={15} aria-hidden="true" /> : <Copy size={15} aria-hidden="true" />}
                  {copiedField === "pin" ? "Đã sao chép" : "Chép PIN"}
                </button>
                <button type="button" className="teacher-inline-btn" onClick={() => void loadPin()}>
                  <RefreshCw size={15} aria-hidden="true" />Đổi mã
                </button>
              </div>
            </div>
            <p className="teacher-muted-note">{expired ? 'Mã đã hết hạn. Đang tạo mã mới…' : <>
              Mã dùng một lần · Còn <span className="teacher-pin-countdown" role="timer" aria-live="off">
                {`${String(Math.floor(remainingSeconds / 60)).padStart(2, '0')}:${String(remainingSeconds % 60).padStart(2, '0')}`}
              </span>.
            </>}</p>
            {copiedField && <span className="sr-only" role="status">{copiedField === "url" ? "Đã sao chép liên kết kèm PIN." : "Đã sao chép PIN."}</span>}
            {copyError && <p className="teacher-copy-error" role="alert">Chưa sao chép được. Bạn có thể chép liên kết và PIN ở trên.</p>}
          </>}
        </>}
      </div>
    </div>
  </div>;
}
