import { useState, type FormEvent } from 'react';
import { CommandList } from './CommandList';

export function PhoneSetup({ onCheck }: { onCheck: () => void }) {
  const [email, setEmail] = useState('');
  const [commands, setCommands] = useState<string[]>([]);
  const [invalid, setInvalid] = useState(false);

  const generate = (event: FormEvent) => {
    event.preventDefault();
    const value = email.trim();
    // Conservative email syntax also excludes shell expansion and command separators.
    if (value.length > 254 || !/^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}$/.test(value)) { setInvalid(true); return; }
    setInvalid(false);
    setCommands([`npm run pwa:setup -- --contact "${value}"`, 'npm run dev']);
  };
  return <div className="phone-setup">
    <form className="phone-setup-form" onSubmit={generate} noValidate>
      <label htmlFor="pwa-contact-email">Nhập email</label>
      <div className="phone-setup-email"><input id="pwa-contact-email" type="email" autoComplete="email" inputMode="email"
        placeholder="ban@example.com" value={email} maxLength={254} aria-describedby={invalid ? 'pwa-email-error' : undefined}
        aria-invalid={invalid} onChange={event => { setEmail(event.target.value); setInvalid(false); setCommands([]); }} />
        <button className="teacher-inline-btn" type="submit">Sinh lệnh</button></div>
      {invalid && <p id="pwa-email-error" className="teacher-copy-error" role="alert">Nhập email hợp lệ, ví dụ ban@example.com.</p>}
    </form>
    {commands.length > 0 && <CommandList key={commands.join('\n')} commands={commands} label="Các lệnh thiết lập" />}
    <button className="phone-text-action phone-setup-recheck" onClick={onCheck}>Kiểm tra lại thiết lập</button>
  </div>;
}
