import {useEffect,useRef,useState} from 'react';
import {fetchDatasetCaptureSummary} from '../api/datasetCapture';
import {useDialogFocus} from '../hooks/useDialogFocus';

export function WearerDialog({deviceId,onApply,onReview,onClose}:{deviceId:string|null;onApply:(id:string)=>Promise<void>;onReview:()=>Promise<void>;onClose:()=>void}){
  const [subject,setSubject]=useState('');const [known,setKnown]=useState<string[]>([]);
  const [busy,setBusy]=useState(false);const [error,setError]=useState('');
  const dialog=useRef<HTMLDivElement>(null);const alive=useRef(true);
  useDialogFocus(dialog,onClose,busy);
  useEffect(()=>{alive.current=true;void fetchDatasetCaptureSummary().then(value=>{if(alive.current)setKnown(value.known_subject_ids);}).catch(()=>{});
    return()=>{alive.current=false;};},[]);
  const apply=async()=>{if(busy)return;const id=subject.trim();
    if(!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(id)){setError('Chọn hoặc nhập mã người đeo hợp lệ.');return;}
    setBusy(true);setError('');try{await onApply(id);if(alive.current)onClose();}
    catch{if(alive.current)setError('Chưa đổi được người đeo. Kiểm tra kết nối ESP rồi thử lại.');}
    finally{if(alive.current)setBusy(false);}};
  return <div ref={dialog} tabIndex={-1} className="capture-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="wearer-title">
    <div className="capture-modal-card"><h2 id="wearer-title" className="capture-modal-title">Người đeo</h2>
      <p className="capture-modal-subtitle">Đổi người sẽ đóng lượt thu cũ, xóa cửa sổ AI và bắt đầu đo 60 giây. Nhãn được xác nhận riêng sau khi thu.</p>
      <div className="capture-modal-field"><label htmlFor="wearer-id">Mã người đeo</label>
        <input id="wearer-id" value={subject} onChange={e=>setSubject(e.target.value)} list="wearer-known" maxLength={64} disabled={busy}/>
        <datalist id="wearer-known">{known.map(id=><option key={id} value={id}/>)}</datalist></div>
      {error&&<p role="alert" className="capture-modal-feedback" data-error="true">{error}</p>}
      <div className="capture-modal-actions"><button className="capture-btn-secondary" disabled={busy} onClick={onClose}>Đóng</button>
        <button className="capture-btn-secondary" disabled={busy||!deviceId} onClick={()=>{void onReview().catch(()=>setError('Chưa có lượt thu để gán nhãn.'));}}>Gán nhãn lượt đã thu</button>
        <button className="capture-btn-primary" disabled={!deviceId||busy} onClick={()=>void apply()}>{busy?'Đang đổi…':'Bắt đầu với người này'}</button></div>
    </div></div>;
}
