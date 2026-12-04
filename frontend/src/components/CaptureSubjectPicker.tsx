import { useEffect, useRef, useState } from 'react';
import { fetchSubjectCatalog, createSchoolGroup, type SubjectCatalog, type SubjectGroup, type SubjectSelection } from '../api/datasetCapture';

export function CaptureSubjectPicker({ value, onChange, disabled, refreshKey=0,
  onLoad=fetchSubjectCatalog, onCreateSchool=createSchoolGroup, initialCatalog=null }: {
  value:SubjectSelection; onChange:(value:SubjectSelection)=>void; disabled:boolean; refreshKey?:number;
  onLoad?:()=>Promise<SubjectCatalog>; onCreateSchool?:(name:string)=>Promise<SubjectGroup>; initialCatalog?:SubjectCatalog|null;
}) {
  const [catalog,setCatalog]=useState<SubjectCatalog|null>(initialCatalog);
  const [loading,setLoading]=useState(!initialCatalog);
  const [error,setError]=useState('');
  const [revision,setRevision]=useState(0);
  const [addingSchool,setAddingSchool]=useState(false);
  const [schoolName,setSchoolName]=useState('');
  const [creating,setCreating]=useState(false);
  const current=useRef({value,onChange});current.current={value,onChange};
  const alive=useRef(true);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
  useEffect(()=>{
    let active=true;setLoading(true);setError('');
    onLoad().then(data=>{
      if(!active)return;
      setCatalog(data);
      const selected=current.current.value;
      const group=data.groups.find(g=>g.group_id===selected.groupId);
      if(selected.createSubject && group?.next_subject_id!==selected.subjectId){
        current.current.onChange({...selected,subjectId:'',createSubject:false});
      }else if(selected.subjectId && !selected.createSubject){
        const owner=data.groups.find(g=>g.subject_ids.includes(selected.subjectId));
        if(owner && owner.group_id!==selected.groupId)current.current.onChange({...selected,groupId:owner.group_id});
      }
    }).catch(()=>{if(active)setError('Chưa tải được danh sách người đeo.');})
      .finally(()=>{if(active)setLoading(false);});
    return()=>{active=false;};
  },[onLoad,revision,refreshKey]);
  const group=catalog?.groups.find(g=>g.group_id===value.groupId);
  const locked=disabled||creating;
  const addSchool=async()=>{
    if(locked||schoolName.trim().length<2)return;
    setCreating(true);setError('');
    try {
      const school=await onCreateSchool(schoolName.trim());
      if(!alive.current)return;
      setCatalog(data=>({groups:[...(data?.groups??[]).filter(g=>g.group_id!==school.group_id),school]}));
      current.current.onChange({groupId:school.group_id,subjectId:'',createSubject:false});
      setAddingSchool(false);setSchoolName('');
    }catch{if(alive.current)setError('Chưa thêm được trường. Kiểm tra tên trường rồi thử lại.');}
    finally{if(alive.current)setCreating(false);}
  };
  const personName=(id:string)=>{
    const suffix=group?id.slice(group.prefix.length):'';
    return /^\d+$/.test(suffix)?`Người ${Number(suffix)}`:id;
  };
  return <div className="capture-subject-picker">
    <div className="capture-modal-row">
      <div className="capture-modal-field">
        <label htmlFor="capture-subject-group">Trường / Nhóm</label>
        <select id="capture-subject-group" value={addingSchool?'__new_school__':value.groupId} disabled={locked||loading}
          onChange={event=>{
            if(event.target.value==='__new_school__'){setAddingSchool(true);return;}
            setAddingSchool(false);onChange({groupId:event.target.value,subjectId:'',createSubject:false});
          }}>
          {!catalog && <option value="individual">{loading?'Đang tải…':'Chưa có danh sách'}</option>}
          {catalog?.groups.map(item=><option key={item.group_id} value={item.group_id}>{item.name}</option>)}
          <option value="__new_school__">+ Thêm trường…</option>
        </select>
      </div>
      <div className="capture-modal-field">
        <label htmlFor="capture-subject-select">Người đeo</label>
        <select id="capture-subject-select" value={value.subjectId} title={value.subjectId||undefined}
          disabled={locked||loading||addingSchool||!group}
          onChange={event=>onChange({groupId:value.groupId,subjectId:event.target.value,
            createSubject:event.target.value===group?.next_subject_id})}>
          <option value="">Chọn người…</option>
          {group?.subject_ids.map(id=><option value={id} key={id}>{personName(id)} — {id}</option>)}
          {group?.next_subject_id && <option value={group.next_subject_id}>{personName(group.next_subject_id)} (mới) — {group.next_subject_id}</option>}
        </select>
      </div>
    </div>
    {addingSchool && <div className="capture-school-create">
      <label htmlFor="capture-school-name">Tên trường
        <input id="capture-school-name" value={schoolName} maxLength={80} disabled={locked}
          placeholder="Nhập tên trường" onChange={event=>setSchoolName(event.target.value)} />
      </label>
      <button type="button" className="capture-btn-secondary" disabled={locked||schoolName.trim().length<2} onClick={()=>void addSchool()}>{creating?'Đang thêm…':'Thêm'}</button>
    </div>}
    {error && <p className="capture-modal-feedback" role="alert">{error} <button type="button" className="capture-calendar-clear" disabled={locked} onClick={()=>setRevision(value=>value+1)}>Tải lại</button></p>}
  </div>;
}
