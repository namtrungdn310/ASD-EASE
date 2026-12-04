import { useEffect, type RefObject } from 'react';

/** Keep keyboard focus in the active modal and restore its trigger on close. */
export function useDialogFocus(ref:RefObject<HTMLElement|null>,onClose:()=>void,locked=false){
  useEffect(()=>{
    const root=ref.current;
    if(!root)return;
    const trigger=document.activeElement instanceof HTMLElement?document.activeElement:null;
    const selector='button:not(:disabled),input:not(:disabled),select:not(:disabled),a[href],[tabindex="0"]';
    (root.querySelector<HTMLElement>(selector)??root).focus();
    const key=(event:KeyboardEvent)=>{
      if(event.key==='Escape' && !locked){event.preventDefault();onClose();}
      if(event.key!=='Tab')return;
      const nodes=Array.from(root.querySelectorAll<HTMLElement>(selector)).filter(el=>!el.hidden);
      if(!nodes.length){event.preventDefault();root.focus();return;}
      const first=nodes[0],last=nodes[nodes.length-1];
      if(event.shiftKey && (document.activeElement===first || !root.contains(document.activeElement))){event.preventDefault();last.focus();}
      else if(!event.shiftKey && (document.activeElement===last || !root.contains(document.activeElement))){event.preventDefault();first.focus();}
    };
    root.addEventListener('keydown',key);
    return()=>{root.removeEventListener('keydown',key);if(trigger?.isConnected)trigger.focus();};
  },[ref,onClose,locked]);
}
