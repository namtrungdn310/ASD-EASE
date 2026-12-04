import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { RefreshCw } from 'lucide-react';
import { useDialogFocus } from '../hooks/useDialogFocus';
import { ensurePwaWorker } from '../utils/pwa';
import { preparePwaPageUpdate, validPwaVersion } from '../utils/pwaUpdate';

export { validPwaVersion } from '../utils/pwaUpdate';

const replacePage = (url: string) => window.location.replace(url);
const keepDialogOpen = () => {};

function UpdateDialog({busy, error, onUpdate}: {
  busy: boolean; error: string; onUpdate: () => void;
}) {
  const dialog = useRef<HTMLDivElement>(null);
  useDialogFocus(dialog, keepDialogOpen, true);
  return createPortal(<div className="pwa-update-backdrop">
    <div ref={dialog} className="pwa-update-notice" role="dialog" aria-modal="true"
      aria-labelledby="pwa-update-title" aria-describedby="pwa-update-description" aria-busy={busy} tabIndex={-1}>
      <span className="pwa-update-icon" aria-hidden="true"><RefreshCw size={22} /></span>
      <h2 id="pwa-update-title">Có bản cập nhật</h2>
      <p id="pwa-update-description">Cập nhật để sử dụng phiên bản mới nhất.</p>
      {error && <p className="pwa-update-error" role="alert">{error}</p>}
      <div className="pwa-update-actions">
        <button type="button" className="pwa-update-primary" disabled={busy} onClick={onUpdate}>
          {busy ? 'Đang cập nhật…' : error ? 'Thử lại' : 'Cập nhật'}
        </button>
      </div>
    </div>
  </div>, document.body);
}

export function PwaUpdateNotice({blocked = false, navigate = replacePage}: {blocked?: boolean; navigate?: (url: string) => void}) {
  const [available,setAvailable]=useState<string|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const latestBlocked=useRef(blocked); latestBlocked.current=blocked;
  const inFlight=useRef(false), lifecycle=useRef(new AbortController());
  const supported=import.meta.env.PROD && window.isSecureContext && 'serviceWorker' in navigator;
  useEffect(()=>{
    const controller=new AbortController();lifecycle.current=controller;
    const current=document.querySelector<HTMLMetaElement>('meta[name="asd-build-id"]')?.content;
    if(!supported || !current)return()=>controller.abort();
    let polling=false;
    const check=async()=>{
      if(document.hidden || polling || inFlight.current)return;polling=true;
      const timeout=new AbortController();const timer=window.setTimeout(()=>timeout.abort(),8000);
      const abort=()=>timeout.abort();controller.signal.addEventListener('abort',abort,{once:true});
      try {
        const response=await fetch('/version.json',{cache:'no-store',credentials:'omit',signal:timeout.signal});
        if(!response.ok)return;
        const version:unknown=await response.json();
        if(!controller.signal.aborted && validPwaVersion(version))setAvailable(version.build_id!==current ? version.build_id : null);
      }catch{/* Mạng gián đoạn không chen lỗi vào cảnh báo đang theo dõi. */}
      finally{polling=false;window.clearTimeout(timer);controller.signal.removeEventListener('abort',abort);}
    };
    void check();const timer=window.setInterval(()=>void check(),5000);
    const visible=()=>{if(!document.hidden)void check();};
    document.addEventListener('visibilitychange',visible);
    window.addEventListener('focus',visible);
    window.addEventListener('pageshow',visible);
    window.addEventListener('online',visible);
    return()=>{controller.abort();window.clearInterval(timer);document.removeEventListener('visibilitychange',visible);
      window.removeEventListener('focus',visible);window.removeEventListener('pageshow',visible);window.removeEventListener('online',visible);};
  },[supported]);

  const update=async()=>{
    if(inFlight.current || latestBlocked.current)return;
    inFlight.current=true;setBusy(true);setError('');
    const signal=lifecycle.current.signal;
    const active=()=>!signal.aborted;
    try {
      const target = await preparePwaPageUpdate(signal);
      if(!active() || latestBlocked.current)return;
      // Không để update()/controllerchange bị kẹt chặn bản giao diện đã tải được.
      // Giữ registration, cookie và subscription; không unregister/xóa dữ liệu.
      void ensurePwaWorker().then(registration => {
        if (!active() || latestBlocked.current) return;
        registration.waiting?.postMessage({type:'ASD_ACTIVATE_UPDATE'});
        void registration.update().catch(() => {});
      }).catch(() => {});
      navigate(target.href);
    }catch{if(active())setError('Chưa cập nhật được. Thử lại khi mạng ổn định.');}
    finally{inFlight.current=false;if(active())setBusy(false);}
  };
  // Only an in-flight user operation delays the dialog, never an unacked alert.
  if(!supported || !available || blocked)return null;
  return <UpdateDialog busy={busy} error={error} onUpdate={()=>void update()} />;
}
