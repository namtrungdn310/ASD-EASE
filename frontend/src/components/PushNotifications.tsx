import { useEffect, useRef, useState } from 'react';
import { Bell, BellOff } from 'lucide-react';
import { fetchPushConfig, fetchPushStatus, registerPush, removePush, type PushConfig } from '../api/webPush';
import { ensurePwaWorker, isIosBrowser, isStandalone } from '../utils/pwa';

export function PushNotifications({ deviceIds, compact = false, onEnabledChange, onEnableGesture }: {
  deviceIds: string[]; compact?: boolean;
  onEnabledChange?: (enabled: boolean) => void; onEnableGesture?: () => void;
}) {
  const [config, setConfig] = useState<PushConfig | null>(null);
  const [enabled, setEnabled] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [retry, setRetry] = useState(0);
  const [loadError, setLoadError] = useState(false);
  const revision = useRef(0);
  const busyRef = useRef(false);
  const lifecycle = useRef(new AbortController());
  const secure = window.isSecureContext;
  const needsInstall = isIosBrowser() && !isStandalone();
  const supported = secure && 'Notification' in window && 'PushManager' in window && 'serviceWorker' in navigator;
  const scope = [...deviceIds].sort().join(',');
  useEffect(() => { onEnabledChange?.(enabled); }, [enabled, onEnabledChange]);

  useEffect(() => {
    const controller = new AbortController();
    lifecycle.current = controller;
    busyRef.current = false;
    setBusy(false); setEnabled(false); setConfig(null); setMessage(''); setLoadError(false);
    if (!supported || needsInstall || !scope) return () => controller.abort();
    const check = async () => {
      if (busyRef.current) return;
      const ticket = ++revision.current;
      const current = () => !controller.signal.aborted && ticket === revision.current;
      try {
        const latest = await fetchPushConfig(controller.signal);
        if (!current()) return;
        setConfig(latest); setLoadError(false);
        if (!latest.enabled) { setEnabled(false); return; }
        const registration = await ensurePwaWorker();
        const subscription = await registration.pushManager.getSubscription();
        const status = subscription ? await fetchPushStatus(subscription.endpoint, controller.signal) : null;
        if (current()) setEnabled(Boolean(status?.subscribed && deviceIds.every(id => status.device_ids.includes(id))));
      } catch {
        if (current()) { setLoadError(true); setMessage('Chưa kiểm tra được thông báo.'); }
      }
    };
    void check();
    const visible = () => { if (!document.hidden) void check(); };
    document.addEventListener('visibilitychange', visible);
    return () => { controller.abort(); revision.current++; document.removeEventListener('visibilitychange', visible); };
  }, [scope, supported, needsInstall, retry]);

  const toggle = async () => {
    if (busyRef.current || !config?.enabled || !scope) return;
    busyRef.current = true;
    const signal = lifecycle.current.signal;
    const ticket = ++revision.current;
    const current = () => !signal.aborted && ticket === revision.current;
    setBusy(true); setMessage('');
    try {
      // Resume audio in the same user gesture, before the iOS permission await.
      if (!enabled) onEnableGesture?.();
      // Permission is requested directly in the tap handler (required by iOS).
      if (!enabled && await Notification.requestPermission() !== 'granted') {
        if (current()) setMessage('Chưa được cấp quyền. Bật thông báo trong cài đặt của ứng dụng rồi thử lại.');
        return;
      }
      if (!current()) return;
      const registration = await ensurePwaWorker();
      let subscription = await registration.pushManager.getSubscription();
      if (!current()) return;
      if (enabled) {
        if (subscription) {
          const removed = await subscription.unsubscribe();
          if (!removed) throw Error('UNSUBSCRIBE_FAILED');
          await removePush(subscription.endpoint).catch(() => {});
        }
        if (current()) { setEnabled(false); setMessage('Đã tắt thông báo trên thiết bị này.'); }
        return;
      }
      const publicKey = Uint8Array.from(atob(config.public_key.replace(/-/g, '+').replace(/_/g, '/')), char => char.charCodeAt(0));
      if (subscription) {
        const previous = subscription.options.applicationServerKey;
        if (previous && (new Uint8Array(previous).length !== publicKey.length || new Uint8Array(previous).some((value, index) => value !== publicKey[index]))) {
          await subscription.unsubscribe(); subscription = null;
        }
      }
      if (!current()) return;
      subscription ??= await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: publicKey });
      if (!current()) return;
      try { await registerPush(subscription, deviceIds, signal); }
      catch (error) {
        if (!current() || (error as Error).message !== 'PUSH_SUBSCRIPTION_OTHER_SESSION') throw error;
        await subscription.unsubscribe();
        subscription = await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: publicKey });
        if (!current()) return;
        await registerPush(subscription, deviceIds, signal);
      }
      if (current()) { setEnabled(true); setMessage('Đã bật thông báo khi khóa màn hình hoặc đóng giao diện.'); }
    } catch {
      if (current()) setMessage('Chưa cập nhật được thông báo. Kiểm tra kết nối và quyền thông báo rồi thử lại.');
    } finally { if (current()) { busyRef.current = false; setBusy(false); } }
  };

  const hint = !secure ? 'Mở liên kết HTTPS trên laptop để nhận thông báo nền.'
    : needsInstall ? 'Trên iPhone: Chia sẻ → Thêm vào Màn hình chính. Mở ứng dụng vừa thêm để bật thông báo.'
    : !supported ? 'Trình duyệt này chưa hỗ trợ Web Push.'
    : config && !config.enabled ? 'Laptop này chưa thiết lập Web Push.'
    : enabled ? 'Laptop cần đang chạy và có Internet để gửi cảnh báo.'
    : 'Nhận cảnh báo cả khi khóa màn hình hoặc đóng giao diện.';
  if (compact) return enabled || !supported ? null : <div className="mobile-notification-setup">
    <button type="button" className="mobile-notification-toggle" data-alert-sound-control title={message || hint}
      disabled={busy || !supported || needsInstall || (!loadError && (!config?.enabled || !scope))}
      onClick={() => loadError ? setRetry(value => value + 1) : void toggle()}>
      <Bell size={18} aria-hidden="true" /><span>{busy ? 'Đang bật…' : loadError ? 'Thử lại thông báo' : 'Bật thông báo'}</span>
    </button>
    {message && <span className="mobile-notification-feedback" role="status">{message}</span>}
  </div>;
  return <section className="push-settings" aria-label="Thông báo hệ thống">
    <div><h2>Thông báo</h2><p>{hint}</p></div>
    {supported && !needsInstall && (loadError ? <button type="button" onClick={() => setRetry(value => value + 1)}>Thử lại</button>
      : <button type="button" disabled={busy || !config?.enabled || !scope}
        onClick={() => void toggle()} aria-pressed={enabled}>
        {enabled ? <BellOff size={16} aria-hidden="true" /> : <Bell size={16} aria-hidden="true" />}
        {busy ? 'Đang cập nhật…' : enabled ? 'Tắt thông báo' : 'Bật thông báo'}
      </button>)}
    {message && <p className="push-feedback" role="status">{message}</p>}
  </section>;
}
