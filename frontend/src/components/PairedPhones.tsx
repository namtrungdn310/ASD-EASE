import { useEffect, useRef, useState } from 'react';
import { listPairedPhones, renamePairedPhone, revokePairedPhone, type PairedPhone } from '../api/teacherPhones';

export function phoneIsActive(phone: PairedPhone, now = Date.now()): boolean {
  return phone.status === 'active' && !phone.revoked && phone.expires_at * 1000 > now &&
    phone.last_seen_at != null && Number.isFinite(phone.last_seen_at) &&
    now - phone.last_seen_at * 1000 < 60000;
}

function lastActivity(epoch: number | null): string | null {
  if (epoch == null || !Number.isFinite(epoch)) return null;
  const date = new Date(epoch * 1000);
  if (!Number.isFinite(date.getTime())) return null;
  const time = new Intl.DateTimeFormat('vi-VN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' }).format(date);
  const day = new Intl.DateTimeFormat('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric' }).format(date);
  return `${time} · ${day}`;
}

export function PairedPhones({ deviceId, onPair }: { deviceId: string | null; onPair: () => void }) {
  const [phones, setPhones] = useState<PairedPhone[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const [confirming, setConfirming] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState('');
  const [checkedAt, setCheckedAt] = useState(Date.now);
  const controller = useRef(new AbortController());
  const revision = useRef(0), actionBusy = useRef(false);
  const refreshRef = useRef<() => Promise<void>>(async () => {});

  useEffect(() => {
    const current = new AbortController(); controller.current = current;
    let timer: number | undefined;
    actionBusy.current = false;
    setPhones([]); setLoading(true); setLoadError(false); setBusy(false); setEditing(null); setConfirming(null); setFeedback('');
    const refresh = async () => {
      if (!deviceId || current.signal.aborted) { setLoading(false); return; }
      const ticket = ++revision.current;
      try {
        const rows = await listPairedPhones(deviceId, current.signal);
        if (!current.signal.aborted && ticket === revision.current) { setPhones(rows); setLoadError(false); }
      } catch { if (!current.signal.aborted && ticket === revision.current) setLoadError(true); }
      finally { if (!current.signal.aborted && ticket === revision.current) setLoading(false); }
    };
    refreshRef.current = refresh;
    const poll = async () => {
      setCheckedAt(Date.now());
      if (!document.hidden && !actionBusy.current) await refresh();
      if (!current.signal.aborted) timer = window.setTimeout(poll, 10000);
    };
    void poll();
    return () => { current.abort(); ++revision.current; window.clearTimeout(timer); };
  }, [deviceId]);

  const change = async (phone: PairedPhone, kind: 'rename' | 'revoke') => {
    if (actionBusy.current) return;
    const name = draft.trim();
    if (kind === 'rename' && !name) return;
    actionBusy.current = true; ++revision.current; setBusy(true); setFeedback('');
    const signal = controller.current.signal;
    try {
      if (kind === 'rename') await renamePairedPhone(phone.session_id, name, signal);
      else await revokePairedPhone(phone.session_id, signal);
      if (signal.aborted) return;
      if (kind === 'revoke') setPhones(rows => rows.filter(row => row.session_id !== phone.session_id));
      setEditing(null); setConfirming(null);
      setFeedback(kind === 'rename' ? 'Đã đổi tên điện thoại.' : 'Đã thu hồi quyền truy cập và nhận cảnh báo.');
      await refreshRef.current();
    } catch {
      if (!signal.aborted) setFeedback(kind === 'rename' ? 'Chưa đổi tên được. Thử lại.' : 'Chưa thu hồi được quyền. Thử lại.');
    } finally { if (!signal.aborted) { actionBusy.current = false; setBusy(false); } }
  };

  return <section className="paired-phones" aria-label="Điện thoại đã ghép" aria-busy={loading || busy}>
    {!deviceId ? <p className="teacher-muted-note">Chọn thiết bị trước khi xem điện thoại đã ghép.</p>
      : loading ? <p className="teacher-muted-note" role="status">Đang tải điện thoại…</p>
      : <>
        {loadError && <div className="teacher-pair-error"><p role="alert">Chưa cập nhật được danh sách.</p>
          <button className="teacher-inline-btn" onClick={() => void refreshRef.current()}>Thử lại</button></div>}
        {!loadError && !phones.length && <div className="paired-phones-empty"><p>Chưa có điện thoại đã ghép.</p>
          <button className="teacher-inline-btn" onClick={onPair}>Ghép điện thoại</button></div>}
        <ul className="paired-phones-list">
          {phones.map(phone => {
            const active = phoneIsActive(phone, checkedAt);
            const lastSeen = active ? null : lastActivity(phone.last_seen_at);
            return <li key={phone.session_id} className="paired-phone">
            {editing === phone.session_id ? <form className="paired-phone-rename" onSubmit={event => { event.preventDefault(); void change(phone, 'rename'); }}>
              <label htmlFor="phone-display-name">Tên điện thoại</label>
              <input id="phone-display-name" value={draft} maxLength={48} autoFocus disabled={busy} onChange={event => setDraft(event.target.value)} />
              <div className="paired-phone-actions"><button className="teacher-inline-btn" type="submit" disabled={busy || !draft.trim()}>Lưu</button>
                <button className="teacher-inline-btn" type="button" disabled={busy} onClick={() => setEditing(null)}>Hủy</button></div>
            </form> : <>
              <div className="paired-phone-heading"><strong>{phone.display_name}</strong></div>
              <div className="paired-phone-meta">
                <p className="paired-phone-status" data-active={active}>
                  {active ? 'Đang hoạt động' : lastSeen ? `Hoạt động gần nhất: ${lastSeen}` : 'Chưa ghi nhận hoạt động'}
                </p>
                {confirming !== phone.session_id && <div className="paired-phone-actions">
                  <button className="phone-text-action" disabled={busy} aria-label={`Đổi tên ${phone.display_name}`}
                    onClick={() => { setEditing(phone.session_id); setDraft(phone.display_name); setConfirming(null); setFeedback(''); }}>Đổi tên</button>
                  <button className="phone-text-action phone-revoke" disabled={busy}
                    aria-label={`Thu hồi quyền ${phone.display_name}`} onClick={() => { setConfirming(phone.session_id); setFeedback(''); }}>Thu hồi quyền</button>
                </div>}
              </div>
              {confirming === phone.session_id && <div className="paired-phone-confirm">
                <p>Thu hồi quyền của {phone.display_name}? Máy này sẽ cần ghép lại.</p>
                <div className="paired-phone-actions"><button className="teacher-inline-btn" disabled={busy} onClick={() => setConfirming(null)}>Hủy</button>
                  <button className="teacher-inline-btn phone-revoke" disabled={busy} onClick={() => void change(phone, 'revoke')}>Thu hồi quyền</button></div>
              </div>}
            </>}
          </li>; })}
        </ul>
        {feedback && <p className="teacher-muted-note" role="status">{feedback}</p>}
      </>}
  </section>;
}
