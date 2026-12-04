/** Export the same React guide as a standalone handoff file. No local settings or credentials. */
import { readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { createServer } from 'vite';
import react from '@vitejs/plugin-react';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const root = fileURLToPath(new URL('../', import.meta.url));
const server = await createServer({ configFile: false, root, plugins: [react()],
  server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom', logLevel: 'error' });
try {
  const { SetupGuide } = await server.ssrLoadModule('/src/pages/SetupGuide.tsx');
  const markup = renderToStaticMarkup(React.createElement(SetupGuide));
  const typography = await readFile(join(root, 'src/typography.css'), 'utf8');
  const tokens = typography.match(/:root\s*\{([^}]+)\}/)?.[1];
  if (!tokens) throw Error('Missing shared typography tokens');
  const css = await Promise.all(['src/pages/setup-guide.css', 'src/components/command-list.css'].map(path => readFile(join(root, path), 'utf8')));
  const offline = `
document.addEventListener('click',async event=>{
  const button=event.target.closest('.command-line');
  if(!button)return;
  const code=button.querySelector('code'), status=document.getElementById('copy-status');
  try{await navigator.clipboard.writeText(code.textContent);button.dataset.copied='true';status.textContent='Đã sao chép lệnh.';setTimeout(()=>{delete button.dataset.copied;status.textContent='';},2200);}
  catch{const range=document.createRange();range.selectNodeContents(code);const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);status.textContent='Đã chọn lệnh. Nhấn Ctrl+C để sao chép.';}
});`;
  const body = markup.replace(/<a[^>]*class="guide-download"[^>]*>[^<]*<\/a>/, '');
  const html = `<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ASD-EASE · Hướng dẫn cài đặt</title><style>
:root{${tokens};--brand:#0638d8;--ink:#17243b;--muted:#627086;--border:#dfe6ef;}
*{box-sizing:border-box}body{margin:0;padding:24px;background:#f6f8fb;font-family:var(--type-font-family)}button,summary{font:inherit}:focus-visible{outline:2px solid var(--brand);outline-offset:2px}.setup-guide{max-width:1280px;margin:auto}.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0)}#copy-status{position:fixed;bottom:12px;left:50%;transform:translateX(-50%);background:white;color:var(--ink);padding:8px 12px;border-radius:8px}#copy-status:empty{display:none}@media(max-width:600px){body{padding:12px}}
${css.join('\n')}</style></head><body>${body}<p id="copy-status" role="status"></p><script>${offline}</script></body></html>\n`;
  const output = join(root, 'public/huong-dan.html');
  if (await readFile(output, 'utf8').catch(() => '') !== html) await writeFile(output, html, 'utf8');
  console.log('Đã đồng bộ bản hướng dẫn HTML ngoại tuyến.');
} finally { await server.close(); }
