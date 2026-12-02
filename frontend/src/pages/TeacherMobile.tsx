import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  Activity,
  BellRing,
  CheckCircle2,
  Clock,
  KeyRound,
  ShieldAlert,
  ShieldCheck,
  Sun,
  Volume2,
  VolumeX,
  Waves,
} from "lucide-react";
import {
  acknowledgeTeacherAlert,
  fetchAlertStatus,
  listTeacherDevices,
  pairTeacherPhoneSession,
  snoozeTeacherAlert,
  type AlertStatusResponse,
  type TeacherAlertItem,
} from "../api/alerts";
import type { StressTier } from "../utils/stressTier";

function extractPinFromHash(hash: string): string | null {
  const qIndex = hash.indexOf("?");
  if (qIndex < 0) return null;
  const params = new URLSearchParams(hash.slice(qIndex + 1));
  const pin = params.get("pin")?.trim() ?? "";
  return /^\d{6}$/.test(pin) ? pin : null;
}

function formatAlertClock(iso: string | null | undefined): string {
  if (!iso) return "—";
  const parsed = Date.parse(iso);
  if (!Number.isFinite(parsed)) return "—";
  return new Date(parsed).toLocaleTimeString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function TeacherMobile() {
  const [authState, setAuthState] = useState<"checking" | "needs_pin" | "ready">("checking");
  const [pinInput, setPinInput] = useState("");
  const [pairing, setPairing] = useState(false);
  const [authError, setAuthError] = useState("");

  const [deviceIds, setDeviceIds] = useState<string[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(null);
  const [snapshot, setSnapshot] = useState<AlertStatusResponse | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionFeedback, setActionFeedback] = useState("");

  const [soundArmed, setSoundArmed] = useState(false);
  const [wakeLockActive, setWakeLockActive] = useState(false);

  const audioCtxRef = useRef<AudioContext | null>(null);
  const wakeLockRef = useRef<{ release: () => Promise<void> } | null>(null);
  const lastVibratedAlertIdRef = useRef<string | null>(null);
  const currentDevice=useRef(selectedDeviceId);currentDevice.current=selectedDeviceId;
  const receivedAt=useRef<number|null>(null);
  const [nowMs,setNowMs]=useState(()=>performance.now());
  useEffect(()=>{const timer=window.setInterval(()=>setNowMs(performance.now()),1000);return()=>window.clearInterval(timer);},[]);
  useEffect(()=>{setSnapshot(null);setActionFeedback('');receivedAt.current=null;},[selectedDeviceId]);
  useEffect(()=>()=>{void audioCtxRef.current?.close();void wakeLockRef.current?.release();},[]);

  const playChime = useCallback((urgent: boolean) => {
    if (typeof window === "undefined") return;
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    try {
      if (!audioCtxRef.current) {
        audioCtxRef.current = new AudioCtx();
      }
      const ctx = audioCtxRef.current;
      if (ctx.state === "suspended") {
        void ctx.resume();
      }
      const now = ctx.currentTime;
      const notes = urgent ? [659.25, 880, 659.25, 880] : [523.25, 659.25];
      const step = urgent ? 0.16 : 0.14;
      notes.forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(freq, now + idx * step);
        gain.gain.setValueAtTime(0.0001, now + idx * step);
        gain.gain.exponentialRampToValueAtTime(urgent ? 0.24 : 0.12, now + idx * step + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * step + step - 0.02);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + idx * step);
        osc.stop(now + idx * step + step);
      });
    } catch {
      /* Trình duyệt chặn âm thanh nếu chưa chạm màn hình */
    }
  }, []);

  const toggleSound = () => {
    const next = !soundArmed;
    setSoundArmed(next);
    if (next) {
      playChime(false);
      if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
        navigator.vibrate(80);
      }
    }
  };

  const toggleWakeLock = async () => {
    if (wakeLockActive && wakeLockRef.current) {
      try {
        await wakeLockRef.current.release();
      } catch { /* ignore */ }
      wakeLockRef.current = null;
      setWakeLockActive(false);
      return;
    }
    const nav = navigator as Navigator & {
      wakeLock?: { request: (type: "screen") => Promise<{ release: () => Promise<void> }> };
    };
    if (!nav.wakeLock) {
      setActionFeedback("Trình duyệt này chưa hỗ trợ tự giữ sáng màn hình.");
      return;
    }
    try {
      wakeLockRef.current = await nav.wakeLock.request("screen");
      setWakeLockActive(true);
    } catch {
      setWakeLockActive(false);
    }
  };

  // Bước 1: Kiểm tra phiên sẵn có hoặc tự ghép nối bằng ?pin=XXXXXX trong hash
  useEffect(() => {
    let active = true;
    const bootstrap = async () => {
      const controller = new AbortController();
      const urlPin = typeof window !== "undefined" ? extractPinFromHash(window.location.hash) : null;
      if (urlPin) {
        try {
          await pairTeacherPhoneSession(urlPin);
          if (typeof window !== "undefined") {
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
        await fetchAlertStatus(null, controller.signal);
        if (active) setAuthState("ready");
      } catch {
        if (active) setAuthState("needs_pin");
      }
    };
    void bootstrap();
    return () => {
      active = false;
    };
  }, []);

  const handlePinSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!/^\d{6}$/.test(pinInput.trim()) || pairing) return;
    setPairing(true);
    setAuthError("");
    try {
      await pairTeacherPhoneSession(pinInput.trim());
      setAuthState("ready");
      playChime(false);
      setSoundArmed(true);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Không thể ghép nối thiết bị.");
    } finally {
      setPairing(false);
    }
  };

  // Bước 2: Tải danh sách thiết bị & cập nhật trạng thái cảnh báo mỗi 1.2 giây
  useEffect(() => {
    if (authState !== "ready") return;
    let active = true;
    const controller = new AbortController();
    void listTeacherDevices(controller.signal)
      .then(rows => {
        if (!active) return;
        const ids = rows.map(r => r.device_id);
        setDeviceIds(ids);
        setSelectedDeviceId(prev => (prev && ids.includes(prev) ? prev : ids[0] ?? null));
      })
      .catch(() => {
        if (active) setSelectedDeviceId(null);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [authState]);

  const refreshStatus = useCallback(async (signal?:AbortSignal) => {
    if (authState !== "ready" || !selectedDeviceId) return;
    try {
      const res = await fetchAlertStatus(selectedDeviceId,signal);
      if (res && !signal?.aborted && currentDevice.current===selectedDeviceId){receivedAt.current=performance.now();setSnapshot(res);}
    } catch (err) {
      if (!signal?.aborted && currentDevice.current===selectedDeviceId && err instanceof Error && err.message === "UNAUTHORIZED") {
        setAuthState("needs_pin");
      }
    }
  }, [authState, selectedDeviceId]);

  useEffect(() => {
    if (authState !== "ready") return;
    const controller=new AbortController();let timer:number|undefined;
    const poll=async()=>{await refreshStatus(controller.signal);if(!controller.signal.aborted)timer=window.setTimeout(poll,1200);};
    void poll();return()=>{controller.abort();window.clearTimeout(timer);};
  }, [authState, refreshStatus]);

  const tracker = snapshot?.tracker?.device_id===selectedDeviceId?snapshot.tracker:null;
  const stale=tracker?.fresh===false || receivedAt.current===null || nowMs-receivedAt.current>5000;
  const activeAlert: TeacherAlertItem | null = tracker?.active_alert ?? null;
  const unackedAlert = activeAlert && !activeAlert.acknowledged ? activeAlert : null;

  // Phát chuông lặp mỗi 4s + rung điện thoại khi có cảnh báo mức CAO >= 10s chưa xác nhận
  useEffect(() => {
    if (!unackedAlert) return;
    if (lastVibratedAlertIdRef.current !== unackedAlert.alert_id) {
      lastVibratedAlertIdRef.current = unackedAlert.alert_id;
      if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
        navigator.vibrate([320, 140, 320, 140, 420]);
      }
    }
    if (!soundArmed) return;
    playChime(true);
    const interval = window.setInterval(() => {
      playChime(true);
      if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
        navigator.vibrate([260, 120, 260]);
      }
    }, 4000);
    return () => window.clearInterval(interval);
  }, [unackedAlert?.alert_id, soundArmed, playChime]);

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
      await acknowledgeTeacherAlert(alertId, "Giáo viên trên ĐT", "Đã tiếp cận hỗ trợ học sinh");
      if(currentDevice.current!==actionScope)return;
      setActionFeedback("Đã xác nhận hỗ trợ · Đồng bộ thành công với Dashboard.");
      await refreshStatus();
    } catch {
      if(currentDevice.current===actionScope)setActionFeedback("Chưa gửi được xác nhận. Vui lòng chạm lại.");
    } finally {
      setActionBusy(false);
    }
  };

  const handleSnooze = async () => {
    const targetId = selectedDeviceId ?? tracker?.device_id;
    if (!targetId || actionBusy) return;
    setActionBusy(true);
    try {
      await snoozeTeacherAlert(targetId, 3);
      if(currentDevice.current!==targetId)return;
      setActionFeedback("Đã tạm hoãn chuông 3 phút trong lúc hỗ trợ học sinh.");
      await refreshStatus();
    } catch {
      if(currentDevice.current===targetId)setActionFeedback("Chưa tạm hoãn được. Vui lòng thử lại.");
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
              Trên Laptop Dashboard, bấm nút <strong>Điện thoại GV</strong> để xem mã PIN 6 số nội bộ rồi nhập vào bên dưới.
            </p>
            <form className="teacher-pin-form" onSubmit={event => void handlePinSubmit(event)}>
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
                autoFocus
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
                <span>{pairing ? "Đang xác thực..." : "Kết nối & Bật nhận cảnh báo"}</span>
              </button>
            </form>
          </section>
        </div>
      </main>
    );
  }

  const tier: StressTier = tracker?.stress_tier ?? "NONE";
  const probPct = tracker?.probability != null ? `${Math.round(tracker.probability * 100)}%` : "—";
  const holdSec = Math.min(10, Math.floor(tracker?.high_hold_seconds ?? 0));
  const holdPct = Math.min(100, Math.round(((tracker?.high_hold_seconds ?? 0) / 10) * 100));

  return (
    <main className="teacher-mobile-shell" data-urgent={Boolean(unackedAlert)}>
      <div className="teacher-mobile-container">
        <header className="teacher-mobile-header">
          <div className="teacher-brand-row">
            <div className="teacher-brand-title">
              <img src="/brand/asd-ease-mark.svg" alt="" width={28} height={28} aria-hidden="true" />
              <div className="teacher-brand-copy">
                <strong>ASD-EASE</strong>
                <span>Trực cảnh báo Giáo viên</span>
              </div>
            </div>
            {deviceIds.length > 1 ? (
              <select
                aria-label="Chọn vòng tay học sinh"
                className="teacher-device-select"
                value={selectedDeviceId ?? ""}
                onChange={e => setSelectedDeviceId(e.target.value)}
              >
                {deviceIds.map(id => (
                  <option key={id} value={id}>
                    {id}
                  </option>
                ))}
              </select>
            ) : (
              <span className="teacher-device-chip">
                <span className="teacher-live-dot" aria-hidden="true" />
                {selectedDeviceId ?? "Chưa có thiết bị"}
              </span>
            )}
          </div>

          <div className="teacher-quick-toggles">
            <button
              type="button"
              className="teacher-toggle-btn"
              data-active={soundArmed}
              aria-pressed={soundArmed}
              onClick={toggleSound}
            >
              {soundArmed ? <Volume2 size={17} aria-hidden="true" /> : <VolumeX size={17} aria-hidden="true" />}
              <span>{soundArmed ? "Chuông: Đang bật" : "Bật chuông báo"}</span>
            </button>
            <button
              type="button"
              className="teacher-toggle-btn"
              data-active={wakeLockActive}
              aria-pressed={wakeLockActive}
              onClick={() => void toggleWakeLock()}
            >
              <Sun size={17} aria-hidden="true" />
              <span>{wakeLockActive ? "Màn hình: Luôn sáng" : "Giữ sáng màn hình"}</span>
            </button>
          </div>
        </header>

        {unackedAlert ? (
          <section className="teacher-hero-card" data-variant="urgent" role="alert" aria-live="assertive">
            <div className="teacher-urgent-badge">
              <BellRing size={20} aria-hidden="true" />
              <span>
                {unackedAlert.source === "TEST"
                  ? "CẢNH BÁO THỬ NGHIỆM"
                  : "CẢNH BÁO CĂNG THẲNG MỨC CAO"}
              </span>
            </div>
            <h1>Cần giáo viên quan sát hỗ trợ</h1>
            <p className="teacher-hero-desc">
              Dự đoán AI đạt <strong>{Math.round(unackedAlert.probability * 100)}%</strong> và duy trì liên tục{" "}
              <strong>{Math.round(unackedAlert.hold_seconds)} giây</strong> (&gt;= 10 giây) lúc{" "}
              {formatAlertClock(unackedAlert.triggered_at)}.
            </p>
            {stale&&<p className="teacher-calmed-note">Chưa có dữ liệu mới. Cảnh báo này vẫn chờ xác nhận.</p>}
            {unackedAlert.student_calmed && (
              <p className="teacher-calmed-note">
                Chỉ số tức thời đang bắt đầu hạ nhiệt, giáo viên vẫn nên kiểm tra nhẹ nhàng.
              </p>
            )}
            <dl className="teacher-vitals-strip">
              <div>
                <dt>Xác suất đỉnh</dt>
                <dd>{Math.round(unackedAlert.probability * 100)}%</dd>
              </div>
              <div>
                <dt>Nhịp tim</dt>
                <dd>{unackedAlert.hr_bpm != null ? `${Math.round(unackedAlert.hr_bpm)} BPM` : "—"}</dd>
              </div>
              <div>
                <dt>Điện da GSR</dt>
                <dd>{unackedAlert.gsr_raw != null ? `${unackedAlert.gsr_raw}` : "—"}</dd>
              </div>
            </dl>
            <div className="teacher-urgent-actions">
              <button
                type="button"
                className="teacher-ack-cta"
                disabled={actionBusy}
                onClick={() => void handleAcknowledge(unackedAlert.alert_id)}
              >
                <CheckCircle2 size={20} aria-hidden="true" />
                <span>Đã tiếp cận hỗ trợ học sinh</span>
              </button>
              <button
                type="button"
                className="teacher-snooze-cta"
                disabled={actionBusy}
                onClick={() => void handleSnooze()}
              >
                <Clock size={18} aria-hidden="true" />
                <span>Tạm hoãn chuông 3 phút</span>
              </button>
            </div>
          </section>
        ) : stale || tracker?.state==='UNCERTAIN' ? (
          <section className="teacher-hero-card" data-variant="calm" role="status">
            <h1>{stale?'Chưa có dữ liệu mới':'Chưa xác định'}</h1>
            <p className="teacher-hero-desc">Chờ kết quả đo hợp lệ từ thiết bị.</p>
          </section>
        ) : tier === "HIGH" ? (
          <section className="teacher-hero-card" data-variant="verifying" aria-live="polite">
            <div className="teacher-status-pill" data-variant="verifying">
              <ShieldAlert size={18} aria-hidden="true" />
              <span>Mức cao · Đang kiểm chứng {holdSec}/10 giây</span>
            </div>
            <h1>Xác suất hiện tại: {probPct}</h1>
            <p className="teacher-hero-desc">
              Chờ hai kết quả AI mức cao cách nhau đủ 10 giây trước khi báo giáo viên.
            </p>
            <div className="teacher-mobile-progress" aria-hidden="true">
              <span style={{ width: `${holdPct}%` }} />
            </div>
          </section>
        ) : tier === "MODERATE" ? (
          <section className="teacher-hero-card" data-variant="moderate" aria-live="polite">
            <div className="teacher-status-pill" data-variant="moderate">
              <ShieldAlert size={18} aria-hidden="true" />
              <span>Căng thẳng mức vừa · Giữ yên lặng điện thoại</span>
            </div>
            <h1>Xác suất hiện tại: {probPct}</h1>
            <p className="teacher-hero-desc">
              Hệ thống hiển thị mức vừa trên Dashboard, <strong>chưa báo chuông điện thoại</strong>.
            </p>
          </section>
        ) : (
          <section className="teacher-hero-card" data-variant="calm" aria-live="polite">
            <div className="teacher-status-pill" data-variant="calm">
              <ShieldCheck size={18} aria-hidden="true" />
              <span>
                {tracker?.state === "CALIBRATING"
                  ? "Đang hiệu chuẩn 60 giây đầu"
                  : tracker?.last_timestamp_ms
                  ? "Trạng thái bình thường · Đang trực cảnh báo"
                  : "Đang chờ dữ liệu từ vòng tay"}
              </span>
            </div>
            <h1>{tracker?.probability != null ? `Mức AI: ${probPct}` : "Sẵn sàng nhận cảnh báo"}</h1>
            <p className="teacher-hero-desc">
              {tracker?.snooze_remaining_seconds
                ? `Đang tạm hoãn chuông thêm ${tracker.snooze_remaining_seconds} giây.`
                : "Điện thoại sẽ tự phát chuông và rung ngay khi căng thẳng mức CAO (>= 90%) duy trì liên tục đủ 10 giây."}
            </p>
          </section>
        )}

        {actionFeedback && (
          <p className="teacher-action-toast" role="status">
            {actionFeedback}
          </p>
        )}

        {!unackedAlert && (
          <section className="teacher-live-metrics" aria-label="Chỉ số sinh lý trực tiếp">
            <div className="teacher-metric-tile">
              <div className="teacher-metric-head">
                <Activity size={16} aria-hidden="true" />
                <span>Nhịp tim</span>
              </div>
              <strong>{tracker?.hr_bpm != null ? `${tracker.hr_bpm.toFixed(0)} bpm` : "—"}</strong>
            </div>
            <div className="teacher-metric-tile">
              <div className="teacher-metric-head">
                <Waves size={16} aria-hidden="true" />
                <span>Điện da (GSR)</span>
              </div>
              <strong>{tracker?.gsr_raw != null ? `${tracker.gsr_raw} ADC` : "—"}</strong>
            </div>
          </section>
        )}

        <section className="teacher-rules-card" aria-labelledby="teacher-rules-heading">
          <h2 id="teacher-rules-heading">Cơ chế phân tầng cảnh báo 3 mức</h2>
          <div className="teacher-tier-legend">
            <div className="teacher-tier-row">
              <span className="teacher-legend-chip" data-level="calm">&le; 65%</span>
              <div>
                <strong>Bình thường</strong>
                <span>Trạng thái sinh lý ổn định trên lớp</span>
              </div>
            </div>
            <div className="teacher-tier-row">
              <span className="teacher-legend-chip" data-level="moderate">80–89%</span>
              <div>
                <strong>Căng thẳng vừa · Không báo ĐT</strong>
                <span>Chỉ hiển thị Dashboard (Cao về Vừa &le; 85%)</span>
              </div>
            </div>
            <div className="teacher-tier-row">
              <span className="teacher-legend-chip" data-level="high">&ge; 90% · 10s</span>
              <div>
                <strong>Căng thẳng cao · Báo Điện thoại</strong>
                <span>Giữ liên tục đủ 10 giây mới phát chuông</span>
              </div>
            </div>
          </div>
        </section>

        <section className="teacher-history-card" aria-labelledby="teacher-history-heading">
          <h2 id="teacher-history-heading">Lịch sử cảnh báo gần đây</h2>
          {snapshot?.recent_alerts.length ? (
            <ul className="teacher-history-list">
              {snapshot.recent_alerts.slice(0, 5).map(item => (
                <li key={item.alert_id} className="teacher-history-item">
                  <div>
                    <strong>
                      {formatAlertClock(item.triggered_at)} · {Math.round(item.probability * 100)}%
                      {item.source === "TEST" ? " (Thử)" : ""}
                    </strong>
                    <span>
                      {item.acknowledged
                        ? `Đã hỗ trợ (${item.acknowledged_by ?? "Giáo viên"})`
                        : "Chưa xác nhận"}
                    </span>
                  </div>
                  {!item.acknowledged && (
                    <button
                      type="button"
                      className="teacher-mini-ack-btn"
                      disabled={actionBusy}
                      onClick={() => void handleAcknowledge(item.alert_id)}
                    >
                      Xác nhận
                    </button>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p className="teacher-empty-history">Chưa có cảnh báo mức cao nào trong phiên này.</p>
          )}
        </section>
      </div>
    </main>
  );
}
