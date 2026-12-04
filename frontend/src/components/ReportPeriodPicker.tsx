import { useEffect, useId, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import { createPortal } from 'react-dom';
import { CalendarDays } from 'lucide-react';
import { useDialogFocus } from '../hooks/useDialogFocus';
import { reportPeriodLabel, shiftReportPeriod, todayReportDate, type ReportPeriod } from '../utils/reportPeriod';

const weekdays = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN'];
const weekdayNames = ['Thứ hai', 'Thứ ba', 'Thứ tư', 'Thứ năm', 'Thứ sáu', 'Thứ bảy', 'Chủ nhật'];
const dateValue = (year: number, month: number, day: number) =>
  `${String(year).padStart(4, '0')}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;

export function reportCalendarDays(year: number, month: number): (string | null)[] {
  const first = new Date(`${dateValue(year, month, 1)}T00:00:00Z`);
  const offset = (first.getUTCDay() + 6) % 7;
  const end = new Date(first); end.setUTCMonth(end.getUTCMonth() + 1); end.setUTCDate(0);
  return Array.from({ length: 42 }, (_, index) => {
    const day = index - offset + 1;
    return day > 0 && day <= end.getUTCDate() ? dateValue(year, month, day) : null;
  });
}

function CalendarPopover({ id, period, anchor, onClose, onSelect }: {
  id: string; period: ReportPeriod; anchor: RefObject<HTMLButtonElement | null>;
  onClose: () => void; onSelect: (value: string) => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const close = useRef(onClose); close.current = onClose;
  const stableClose = useRef(() => close.current()).current;
  useDialogFocus(root, stableClose);
  const today = todayReportDate();
  const currentYear = Number(today.slice(0, 4));
  const [year, setYear] = useState(() => Math.min(currentYear + 1, Math.max(currentYear - 1, Number(period.value.slice(0, 4)))));
  const [month, setMonth] = useState(Number(period.value.slice(5, 7)));
  const [focusedDay, setFocusedDay] = useState(period.kind === 'day' ? period.value : `${period.value}-01`);
  const [position, setPosition] = useState({ left: 8, top: 8, width: 288, ready: false });
  const pendingFocus = useRef<string | null>(null);
  const cells = reportCalendarDays(year, month);
  const activeDay = cells.includes(focusedDay) ? focusedDay : cells.find(Boolean);
  const years = [currentYear - 1, currentYear, currentYear + 1];

  useLayoutEffect(() => {
    const place = () => {
      const rect = anchor.current?.getBoundingClientRect();
      if (!rect || !root.current) return;
      const width = Math.min(288, window.innerWidth - 16);
      const height = root.current.getBoundingClientRect().height;
      const top = rect.bottom + height + 14 <= window.innerHeight ? rect.bottom + 6 : Math.max(8, rect.top - height - 6);
      setPosition({ left: Math.max(8, Math.min(rect.left, window.innerWidth - width - 8)), top, width, ready: true });
    };
    place();
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);
    return () => { window.removeEventListener('resize', place); window.removeEventListener('scroll', place, true); };
  }, [anchor]);

  useLayoutEffect(() => {
    if (pendingFocus.current) {
      root.current?.querySelector<HTMLButtonElement>(`[data-day="${pendingFocus.current}"]`)?.focus();
      pendingFocus.current = null;
    }
  }, [focusedDay, year, month]);

  useEffect(() => {
    const outside = (event: PointerEvent) => {
      const target = event.target as Node | null;
      if (target && !root.current?.contains(target) && !anchor.current?.contains(target)) stableClose();
    };
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [anchor, stableClose]);

  return createPortal(<div id={id} ref={root} role="dialog" aria-modal="true" aria-label={period.kind === 'day' ? 'Chọn ngày' : 'Chọn tháng'}
    className="report-calendar-popover" lang="vi" style={{ left: position.left, top: position.top, width: position.width,
      visibility: position.ready ? 'visible' : 'hidden' }}>
    <div className="report-calendar-fields">
      {period.kind === 'day' && <label><span>Tháng</span><select aria-label="Tháng" value={month} onChange={event => setMonth(Number(event.target.value))}>
        {Array.from({ length: 12 }, (_, i) => <option key={i} value={i + 1}>Tháng {i + 1}</option>)}
      </select></label>}
      <label><span>Năm</span><select aria-label="Năm" value={year} onChange={event => setYear(Number(event.target.value))}>
        {years.map(value => <option key={value} value={value}>{value}</option>)}
      </select></label>
    </div>
    {period.kind === 'day' ? <table className="report-calendar-grid" role="grid" aria-label={`Tháng ${month} năm ${year}`}>
      <thead><tr>{weekdays.map((day, i) => <th key={day} scope="col" title={weekdayNames[i]}>{day}</th>)}</tr></thead>
      <tbody>{Array.from({ length: 6 }, (_, week) => <tr key={week}>
        {cells.slice(week * 7, week * 7 + 7).map((value, index) => <td key={index} aria-selected={value === period.value}>
          {value && <button type="button" data-day={value} aria-pressed={value === period.value}
            aria-current={value === today ? 'date' : undefined} tabIndex={value === activeDay ? 0 : -1}
            aria-label={`Ngày ${Number(value.slice(8))} tháng ${month} năm ${year}`} onClick={() => onSelect(value)}
            onFocus={() => setFocusedDay(value)} onKeyDown={event => {
              const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7,
                Home: -index, End: 6 - index }[event.key];
              if (step == null) return;
              event.preventDefault();
              const next = shiftReportPeriod({ kind: 'day', value }, step);
              if (!years.includes(Number(next.slice(0, 4)))) return;
              pendingFocus.current = next; setFocusedDay(next);
              setYear(Number(next.slice(0, 4))); setMonth(Number(next.slice(5, 7)));
            }}>{Number(value.slice(8))}</button>}
        </td>)}
      </tr>)}</tbody>
    </table> : <div className="report-calendar-months" role="group" aria-label="Chọn tháng trong năm">
      {Array.from({ length: 12 }, (_, i) => {
        const value = dateValue(year, i + 1, 1).slice(0, 7);
        return <button type="button" key={value} aria-pressed={value === period.value} onClick={() => onSelect(value)}>Tháng {i + 1}</button>;
      })}
    </div>}
    <div className="report-calendar-footer">
      <button type="button" onClick={() => onSelect(period.kind === 'day' ? today : today.slice(0, 7))}>{period.kind === 'day' ? 'Hôm nay' : 'Tháng này'}</button>
      <button type="button" onClick={onClose}>Đóng</button>
    </div>
  </div>, document.body);
}

export function ReportPeriodPicker({ period, disabled, onChange }: {
  period: ReportPeriod; disabled: boolean; onChange: (value: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const anchor = useRef<HTMLButtonElement>(null);
  const id = useId();
  return <>
    <button type="button" ref={anchor} className="report-period-picker" disabled={disabled}
      aria-label={period.kind === 'day' ? 'Chọn ngày' : 'Chọn tháng'} aria-haspopup="dialog" aria-expanded={open}
      aria-controls={open ? id : undefined} onClick={() => { anchor.current?.focus(); setOpen(value => !value); }}>
      <span>{period.kind === 'day' ? reportPeriodLabel(period) : `Tháng ${Number(period.value.slice(5))}/${period.value.slice(0, 4)}`}</span>
      <CalendarDays size={16} aria-hidden="true" />
    </button>
    {open && !disabled && <CalendarPopover key={period.kind} id={id} period={period} anchor={anchor} onClose={() => setOpen(false)}
      onSelect={value => { onChange(value); setOpen(false); }} />}
  </>;
}
