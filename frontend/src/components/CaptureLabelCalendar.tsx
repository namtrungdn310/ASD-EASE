import { useEffect, useRef, type PointerEvent } from 'react';
import { Check } from 'lucide-react';
import type { CaptureContext } from '../api/datasetCapture';
import type { CaptureLabel, CaptureSlot, LabelContexts, SlotLabels } from '../utils/captureIntervals';

interface Props {
  slots: CaptureSlot[];
  labels: SlotLabels;
  contexts: LabelContexts;
  contextOptions: Record<CaptureLabel, Array<{ value: CaptureContext; label: string }>>;
  onChange: (labels: SlotLabels) => void;
  onContextChange: (label: CaptureLabel, context: CaptureContext | '') => void;
  disabled: boolean;
}

export function CaptureLabelCalendar({ slots, labels, contexts, contextOptions, onChange, onContextChange, disabled }: Props) {
  const board = useRef<HTMLDivElement>(null);
  const stroke = useRef<{ pointerId: number; anchor: number; label: CaptureLabel; erase: boolean; before: SlotLabels } | null>(null);
  useEffect(() => {
    const stop = () => { stroke.current = null; };
    window.addEventListener('pointerup', stop);
    window.addEventListener('pointercancel', stop);
    window.addEventListener('blur', stop);
    return () => {
      window.removeEventListener('pointerup', stop);
      window.removeEventListener('pointercancel', stop);
      window.removeEventListener('blur', stop);
    };
  }, []);
  useEffect(() => { stroke.current = null; }, [disabled, slots]);

  const paint = (index: number, label: CaptureLabel) => {
    const current = stroke.current;
    if (!current || disabled || current.label !== label) return;
    const next = [...current.before];
    for (let row = Math.min(current.anchor, index); row <= Math.max(current.anchor, index); row++) {
      if (!current.erase || next[row] === label) next[row] = current.erase ? null : label;
    }
    onChange(next);
  };
  const start = (event: PointerEvent<HTMLButtonElement>, index: number, label: CaptureLabel) => {
    if (disabled || event.button !== 0 || event.isPrimary === false) return;
    event.preventDefault();
    event.currentTarget.focus({ preventScroll: true });
    stroke.current = { pointerId: event.pointerId, anchor: index, label, erase: labels[index] === label, before: [...labels] };
    paint(index, label);
  };
  const move = (event: PointerEvent<HTMLDivElement>) => {
    if (!stroke.current || event.pointerId !== stroke.current.pointerId) return;
    // Touch may keep the initial cell as its implicit pointer-capture target.
    const cell = document.elementFromPoint?.(event.clientX, event.clientY)?.closest<HTMLButtonElement>('[data-capture-slot]');
    if (cell && board.current?.contains(cell)) paint(Number(cell.dataset.captureSlot), Number(cell.dataset.captureLabel) as CaptureLabel);
  };
  const toggle = (index: number, label: CaptureLabel) => {
    const next = [...labels];
    next[index] = next[index] === label ? null : label;
    onChange(next);
  };

  return <div className="capture-calendar">
    <div ref={board} className="capture-calendar-scroll" onPointerMove={move}>
      <table className="capture-calendar-table" aria-label="Gán nhãn từng đoạn 10 giây">
        <thead><tr>
          <th scope="col">Giây</th>
          {([0, 1] as const).map(label => <th scope="col" key={label} data-label={label}>
            <div className="capture-calendar-heading">
              <span>{label === 0 ? 'No stress' : 'Stress'}</span>
              <div className="capture-calendar-bulk">
                <button type="button" aria-label={label===0?'No stress hết':'Stress hết'}
                  disabled={disabled||!slots.length} onClick={()=>onChange(slots.map(()=>label))}>Chọn hết</button>
              </div>
            </div>
            <select aria-label={`Ngữ cảnh ${label === 0 ? 'No stress' : 'Stress'}`} value={contexts[label]} disabled={disabled}
              onChange={event => onContextChange(label, event.target.value as CaptureContext | '')}>
              <option value="">Chọn ngữ cảnh…</option>
              {contextOptions[label].map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
            </select>
          </th>)}
        </tr></thead>
        <tbody>{slots.map((slot, index) => <tr key={slot.startMs}>
          <th scope="row">{slot.startSeconds}–{slot.endSeconds}</th>
          {([0, 1] as const).map(label => <td key={label}>
            <button type="button" className="capture-calendar-cell" data-label={label} data-capture-slot={index} data-capture-label={label}
              aria-label={`${label === 0 ? 'No stress' : 'Stress'}: ${slot.startSeconds}–${slot.endSeconds} giây`}
              aria-pressed={labels[index] === label} disabled={disabled}
              onPointerDown={event => start(event, index, label)}
              onPointerEnter={event => { if (event.pointerId === stroke.current?.pointerId) paint(index, label); }}
              onClick={event => { if (event.detail === 0) toggle(index, label); }}>
              {labels[index] === label && <Check size={18} aria-hidden="true" />}
            </button>
          </td>)}
        </tr>)}</tbody>
      </table>
    </div>
    {!slots.length && <p className="capture-calendar-hint">Chưa có dữ liệu để chia khoảng.</p>}
    <div className="capture-calendar-tools">
      <span role="status">{labels.filter(label => label != null).length}/{slots.length} đoạn đã chọn</span>
      <button type="button" className="capture-calendar-clear" disabled={disabled || !labels.some(label => label != null)} onClick={() => onChange(slots.map(() => null))}>Bỏ chọn hết</button>
    </div>
  </div>;
}
