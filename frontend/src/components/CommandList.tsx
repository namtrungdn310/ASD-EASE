import { useEffect, useRef, useState } from 'react';
import { Check } from 'lucide-react';
import './command-list.css';

/** Copy one command at a time; never executes commands on the user's machine. */
export function CommandList({ commands, label = 'Các lệnh' }: { commands: readonly string[]; label?: string }) {
  const [copied, setCopied] = useState<number | null>(null);
  const [error, setError] = useState(false);
  const revision = useRef(0);
  useEffect(() => () => { ++revision.current; }, []);
  useEffect(() => {
    if (copied == null) return;
    const timer = window.setTimeout(() => setCopied(null), 2200);
    return () => window.clearTimeout(timer);
  }, [copied]);
  const copy = async (command: string, index: number) => {
    const ticket = ++revision.current;
    setError(false);
    try { await navigator.clipboard.writeText(command); if (ticket === revision.current) setCopied(index); }
    catch { if (ticket === revision.current) setError(true); }
  };
  return <>
    <div className="command-list" role="group" aria-label={label}>
      {commands.map((command, index) => <button key={`${index}:${command}`} type="button" className="command-line"
        title="Bấm để sao chép" aria-label={`Sao chép lệnh ${index + 1}: ${command}`} data-copied={copied === index}
        onClick={() => void copy(command, index)}>
        <code>{command}</code><Check size={16} className="command-copied" aria-hidden="true" />
      </button>)}
    </div>
    <span className="sr-only" role="status">{copied != null ? `Đã sao chép lệnh ${copied + 1}.` : ''}</span>
    {error && <p className="teacher-copy-error" role="alert">Chưa sao chép được. Bạn có thể chọn và chép lệnh trong khung.</p>}
  </>;
}
