import { useEffect, useRef, useState, type FormEvent } from "react";
import { useDialogFocus } from '../hooks/useDialogFocus';
import {
  BellRing,
  Check,
  Copy,
  ExternalLink,
  KeyRound,
  RefreshCw,
  Send,
  Smartphone,
  X,
} from "lucide-react";
import {
  requestTeacherAccessPin,
  saveTelegramAlertConfig,
  triggerTestTeacherAlert,
  type TeacherAccessPinInfo,
  type TelegramConfigStatus,
} from "../api/alerts";

export function TeacherPhoneModal({
  deviceId,
  initialTelegram,
  onClose,
  onChanged,
}: {
  deviceId: string | null;
  initialTelegram: TelegramConfigStatus | null;
  onClose: () => void;
  onChanged?: () => void;
}) {
  const [accessInfo, setAccessInfo] = useState<TeacherAccessPinInfo | null>(null);
  const [loadingPin, setLoadingPin] = useState(true);
  const [copiedField, setCopiedField] = useState<"url" | "pin" | null>(null);
  const [testingAlert, setTestingAlert] = useState(false);
  const [savingTelegram, setSavingTelegram] = useState(false);
  const [telegramStatus, setTelegramStatus] = useState<TelegramConfigStatus | null>(initialTelegram);
  const [botToken, setBotToken] = useState("");
  const [chatId, setChatId] = useState(initialTelegram?.chat_id ?? "");
  const [telegramEnabled, setTelegramEnabled] = useState(initialTelegram?.enabled ?? true);
  const [feedback, setFeedback] = useState<{ text: string; error: boolean } | null>(null);
  const dialog=useRef<HTMLDivElement>(null);
  const closeRef=useRef(onClose);closeRef.current=onClose;
  const stableClose=useRef(()=>closeRef.current()).current;
  useDialogFocus(dialog,stableClose,savingTelegram||testingAlert);
  const controller=useRef(new AbortController());
  const copyTimer=useRef<number | undefined>(undefined);
  const pinRequest=useRef(0);

  const loadPin = async (rotate = false) => {
    const signal=controller.current.signal;
    const ticket=++pinRequest.current;
    setLoadingPin(true);
    try {
      const info = await requestTeacherAccessPin(rotate, deviceId, signal);
      if (signal.aborted || ticket!==pinRequest.current) return;
      setAccessInfo(info);
    } catch {
      if (signal.aborted || ticket!==pinRequest.current) return;
      setAccessInfo(null);
    } finally {
      if (!signal.aborted && ticket===pinRequest.current) setLoadingPin(false);
    }
  };

  useEffect(() => {
    controller.current=new AbortController();
    setAccessInfo(null); setFeedback(null); setCopiedField(null);
    setTestingAlert(false); setSavingTelegram(false);
    void loadPin(false);
    const current=controller.current;
    return () => { current.abort(); window.clearTimeout(copyTimer.current); };
  }, [deviceId]);

  const copyText = async (value: string, field: "url" | "pin") => {
    const signal=controller.current.signal;
    try {
      await navigator.clipboard.writeText(value);
      if (signal.aborted) return;
      setCopiedField(field);
      window.clearTimeout(copyTimer.current);
      copyTimer.current=window.setTimeout(() => setCopiedField(prev => (prev === field ? null : prev)), 2200);
    } catch {
      if (signal.aborted) return;
      setFeedback({ text: "Không thể tự sao chép; vui lòng chép thủ công địa chỉ bên trên.", error: true });
    }
  };

  const handleSendTest = async () => {
    if (!deviceId) return;
    const signal=controller.current.signal;
    setTestingAlert(true);
    setFeedback(null);
    try {
      const res = await triggerTestTeacherAlert(deviceId, signal);
      if (signal.aborted) return;
      setTelegramStatus(res.telegram);
      onChanged?.();
      setFeedback({
        text: res.alert.telegram_sent
          ? "Đã phát cảnh báo thử nghiệm tới trang Điện thoại GV và Telegram!"
          : "Đã phát cảnh báo thử nghiệm tới trang Điện thoại GV (#teacher)!",
        error: false,
      });
    } catch {
      if (signal.aborted) return;
      setFeedback({ text: "Chưa gửi được cảnh báo thử nghiệm. Kiểm tra kết nối Backend.", error: true });
    } finally {
      if (!signal.aborted) setTestingAlert(false);
    }
  };

  const handleSaveTelegram = async (event: FormEvent) => {
    event.preventDefault();
    const signal=controller.current.signal;
    setSavingTelegram(true);
    setFeedback(null);
    try {
      const updated = await saveTelegramAlertConfig({
        bot_token: botToken.trim() || undefined,
        chat_id: chatId.trim(),
        enabled: telegramEnabled,
      }, signal);
      if (signal.aborted) return;
      setTelegramStatus(updated);
      setBotToken("");
      onChanged?.();
      setFeedback({
        text: updated.enabled
          ? "Đã lưu cấu hình Telegram Bot cho thông báo màn hình khóa."
          : "Đã cập nhật trạng thái thông báo Telegram.",
        error: false,
      });
    } catch {
      if (signal.aborted) return;
      setFeedback({ text: "Không lưu được cấu hình Telegram. Vui lòng thử lại.", error: true });
    } finally {
      if (!signal.aborted) setSavingTelegram(false);
    }
  };

  const formattedPin = accessInfo?.pin
    ? `${accessInfo.pin.slice(0, 3)} ${accessInfo.pin.slice(3)}`
    : "— — —";

  return (
    <div
      className="teacher-modal-backdrop"
      role="presentation"
      onClick={event => {
        if (event.target === event.currentTarget && !savingTelegram && !testingAlert) onClose();
      }}
    >
      <div
        className="teacher-modal-dialog"
        ref={dialog} tabIndex={-1} role="dialog"
        aria-modal="true"
        aria-labelledby="teacher-modal-title"
      >
        <div className="teacher-modal-header">
          <div className="teacher-modal-title-group">
            <Smartphone size={20} aria-hidden="true" />
            <div>
              <h2 id="teacher-modal-title">Kết nối Điện thoại Giáo viên</h2>
              <p>Chỉ báo chuông điện thoại khi căng thẳng mức CAO (&gt;= 90%) giữ liên tục đủ 10 giây</p>
            </div>
          </div>
          <button
            type="button"
            className="teacher-modal-close"
            aria-label="Đóng hộp thoại"
            disabled={savingTelegram || testingAlert}
            onClick={onClose}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <div className="teacher-modal-body">
          <section className="teacher-modal-section" aria-labelledby="lan-pair-heading">
            <div className="teacher-section-head">
              <h3 id="lan-pair-heading">1. Mở trang trực cảnh báo trên điện thoại (Wi-Fi LAN)</h3>
              <a
                className="teacher-preview-link"
                href="/#teacher"
                target="_blank"
                rel="noreferrer"
              >
                <ExternalLink size={14} aria-hidden="true" />
                <span>Mở xem thử</span>
              </a>
            </div>

            {loadingPin ? (
              <p className="teacher-muted-note">Đang khởi tạo mã ghép nối nội bộ...</p>
            ) : accessInfo ? (
              <div className="teacher-pair-box">
                <div className="teacher-pair-url-row">
                  <div className="teacher-pair-url-text">
                    <span>Địa chỉ trên điện thoại (cùng Wi-Fi / Hotspot với Laptop):</span>
                    <code>{accessInfo.teacherUrl}</code>
                  </div>
                  <button
                    type="button"
                    className="teacher-inline-btn"
                    onClick={() => void copyText(accessInfo.pairUrl, "url")}
                  >
                    {copiedField === "url" ? <Check size={15} aria-hidden="true" /> : <Copy size={15} aria-hidden="true" />}
                    <span>{copiedField === "url" ? "Đã chép link" : "Chép link kèm PIN"}</span>
                  </button>
                </div>

                <div className="teacher-pin-strip">
                  <div className="teacher-pin-badge">
                    <KeyRound size={16} aria-hidden="true" />
                    <span>Mã PIN ghép nối:</span>
                    <strong>{formattedPin}</strong>
                  </div>
                  <div className="teacher-pin-actions">
                    <button
                      type="button"
                      className="teacher-inline-btn"
                      onClick={() => void copyText(accessInfo.pin, "pin")}
                    >
                      {copiedField === "pin" ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
                      <span>{copiedField === "pin" ? "Đã chép" : "Chép PIN"}</span>
                    </button>
                    <button
                      type="button"
                      className="teacher-inline-btn"
                      onClick={() => void loadPin(true)}
                      disabled={loadingPin}
                      title="Tạo mã PIN 6 số mới"
                    >
                      <RefreshCw size={14} aria-hidden="true" />
                      <span>Đổi mã</span>
                    </button>
                  </div>
                </div>
              </div>
            ) : (
              <p className="teacher-muted-note">
                Mở trang <code>/#teacher</code> trên trình duyệt để xem giao diện điện thoại giáo viên.
              </p>
            )}

            <div className="teacher-test-bar">
              <div>
                <strong>Kiểm tra chuông &amp; rung trước khi thuyết trình</strong>
                <p>Gửi ngay 1 cảnh báo thử nghiệm tới điện thoại giáo viên đang mở.</p>
              </div>
              <button
                type="button"
                className="teacher-test-btn"
                disabled={testingAlert || !deviceId}
                onClick={() => void handleSendTest()}
              >
                <BellRing size={16} aria-hidden="true" />
                <span>{testingAlert ? "Đang gửi..." : "Gửi cảnh báo thử"}</span>
              </button>
            </div>
          </section>

          <section className="teacher-modal-section" aria-labelledby="telegram-heading">
            <div className="teacher-section-head">
              <h3 id="telegram-heading">2. Đẩy thông báo màn hình khóa qua Telegram Bot (Tùy chọn)</h3>
              <span
                className="teacher-tg-badge"
                data-active={Boolean(telegramStatus?.enabled)}
              >
                {telegramStatus?.enabled ? "Đã bật" : "Chưa cấu hình"}
              </span>
            </div>
            <form className="teacher-tg-form" onSubmit={event => void handleSaveTelegram(event)}>
              <div className="teacher-tg-grid">
                <div className="teacher-field">
                  <label htmlFor="tg-bot-token">
                    Bot Token {telegramStatus?.masked_token ? `(đã lưu: ${telegramStatus.masked_token})` : ""}
                  </label>
                  <input
                    id="tg-bot-token"
                    type="password"
                    autoComplete="off"
                    placeholder={telegramStatus?.configured ? "Để trống nếu giữ nguyên token cũ" : "123456789:AAH..."}
                    value={botToken}
                    onChange={event => setBotToken(event.target.value)}
                  />
                </div>
                <div className="teacher-field">
                  <label htmlFor="tg-chat-id">Chat ID giáo viên</label>
                  <input
                    id="tg-chat-id"
                    type="text"
                    placeholder="Ví dụ: 987654321"
                    value={chatId}
                    onChange={event => setChatId(event.target.value)}
                  />
                </div>
              </div>
              <div className="teacher-tg-footer">
                <label className="teacher-checkbox">
                  <input
                    type="checkbox"
                    checked={telegramEnabled}
                    onChange={event => setTelegramEnabled(event.target.checked)}
                  />
                  <span>Tự động gửi Telegram khi mức CAO duy trì đủ 10 giây</span>
                </label>
                <button type="submit" className="teacher-save-btn" disabled={savingTelegram}>
                  <Send size={15} aria-hidden="true" />
                  <span>{savingTelegram ? "Đang lưu..." : "Lưu Telegram"}</span>
                </button>
              </div>
            </form>
          </section>

          {feedback && (
            <p
              className="teacher-modal-feedback"
              data-error={feedback.error}
              role={feedback.error ? "alert" : "status"}
            >
              {feedback.text}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
