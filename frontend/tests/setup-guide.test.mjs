import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import React, { act } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { JSDOM } from 'jsdom';
import { createServer } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'node:url';
import { readFile } from 'node:fs/promises';

let server, SetupGuide, GUIDE_STEPS;
before(async () => {
  server = await createServer({ configFile: false, root: fileURLToPath(new URL('../', import.meta.url)),
    plugins: [react()], server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom', logLevel: 'silent' });
  ({ SetupGuide, GUIDE_STEPS } = await server.ssrLoadModule('/src/pages/SetupGuide.tsx'));
});
after(async () => { await server?.close(); });

test('guide retains requested steps and terminal installs without removed sections', () => {
  const dom = new JSDOM(renderToStaticMarkup(React.createElement(SetupGuide)));
  try {
    const doc = dom.window.document;
    assert.equal(doc.querySelectorAll('.guide-step').length, GUIDE_STEPS.length);
    assert.deepEqual([...doc.querySelectorAll('.guide-step')].map(item => item.id), GUIDE_STEPS.map(([id]) => 'guide-' + id));
    assert.ok(doc.querySelector('.guide-download[download]'));
    assert.equal(doc.querySelector('#guide-prepare a,.guide-index,[data-guide-target],.guide-heading p'), null);
    assert.doesNotMatch(doc.body.textContent, /Chạy lệnh kiểm tra của từng công cụ/);
    const commands = selector => [...doc.querySelectorAll(selector + ' .command-line code')].map(code => code.textContent);
    assert.deepEqual(commands('.guide-installs'), ['Git.Git', 'OpenJS.NodeJS.22', 'Python.Python.3.12', 'Docker.DockerDesktop', 'Microsoft.VisualStudioCode']
      .map(id => `winget install --exact --id ${id} --source winget`));
    assert.ok(commands('#guide-prepare').includes('Repair-WinGetPackageManager -AllUsers'));
    assert.ok(commands('#guide-prepare').includes('wsl --install --no-distribution'));
    assert.ok(commands('#guide-python').includes('.\\.venv\\Scripts\\python.exe -m pip install -r backend/requirements.txt'));
    assert.ok(commands('#guide-python').includes('.\\.venv\\Scripts\\python.exe -m pip install -r scripts/requirements-local.txt'));
    assert.match(doc.querySelector('#guide-phone').textContent, /iPhone/);
    assert.match(doc.querySelector('#guide-phone').textContent, /Android/);
    assert.deepEqual(GUIDE_STEPS.map(([id]) => id), ['prepare','source','python','first-run','firewall','phone']);
    assert.deepEqual(commands('#guide-first-run'), ['Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned']);
    const lan = commands('#guide-firewall').join('\n');
    assert.match(lan, /Get-NetIPAddress.*-ErrorAction Stop/);
    assert.match(lan, /InterfaceAlias=\$asdLanInterface; RemoteAddress='LocalSubnet'/);
    assert.match(lan, /-LocalAddress \$asdLanIp,'224\.0\.0\.251'/);
    assert.match(lan, /Set-NetFirewallRule/);
    assert.doesNotMatch(lan, /Set-NetConnectionProfile|Set-NetFirewallProfile|Profile='Private'/);
    assert.equal(doc.querySelector('#guide-network,#guide-firmware-config,#guide-flash,#guide-https,#guide-desktop,#guide-alerts,#guide-daily,#guide-troubleshooting'), null);
  } finally { dom.window.close(); }
});

test('guide copies individual install commands without navigating or executing them', async () => {
  const dom = new JSDOM('<div id="root"></div>', { url: 'http://localhost:5173/#guide' });
  const saved = new Map(), copied = [];
  const globals = { window: dom.window, document: dom.window.document, navigator: dom.window.navigator,
    HTMLElement: dom.window.HTMLElement, IS_REACT_ACT_ENVIRONMENT: true };
  Object.defineProperty(dom.window.navigator, 'clipboard', { value: { writeText: async value => copied.push(value) } });
  for (const [key, value] of Object.entries(globals)) { saved.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
    Object.defineProperty(globalThis, key, { value, configurable: true, writable: true }); }
  const { createRoot } = await import('react-dom/client');
  const root = createRoot(dom.window.document.getElementById('root'));
  try {
    await act(async () => root.render(React.createElement(SetupGuide)));
    await act(async () => dom.window.document.querySelector('.guide-installs .command-line').click());
    assert.deepEqual(copied, ['winget install --exact --id Git.Git --source winget']);
    assert.equal(dom.window.location.hash, '#guide');
  } finally {
    await act(async () => root.unmount()); dom.window.close();
    for (const [key, descriptor] of saved) { if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key]; }
  }
});

test('standalone handoff guide works without the app, including copying and selecting commands', async () => {
  const html = await readFile(new URL('../public/huong-dan.html', import.meta.url), 'utf8');
  const dom = new JSDOM(html, { url: 'file:///ASD-EASE-huong-dan.html', runScripts: 'dangerously' });
  try {
    const doc = dom.window.document;
    assert.equal(doc.querySelectorAll('.guide-step').length, GUIDE_STEPS.length);
    assert.equal(doc.querySelector('script[src],link[rel="stylesheet"],.guide-download'), null);
    const commands = [...doc.querySelectorAll('.command-line code')].map(code => code.textContent);
    const live = new JSDOM(renderToStaticMarkup(React.createElement(SetupGuide)));
    try { assert.deepEqual(commands, [...live.window.document.querySelectorAll('.command-line code')].map(code => code.textContent)); }
    finally { live.window.close(); }
    const copied = [];
    Object.defineProperty(dom.window.navigator, 'clipboard', { configurable: true,
      value: { writeText: async text => copied.push(text) } });
    doc.querySelector('#guide-first-run [aria-label="Cho phép chạy npm.ps1"] .command-line').click();
    await new Promise(resolve => setTimeout(resolve, 0));
    assert.deepEqual(copied, ['Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned']);
    assert.equal(doc.querySelector('#guide-first-run [aria-label="Cho phép chạy npm.ps1"] .command-line').dataset.copied, 'true');
    Object.defineProperty(dom.window.navigator, 'clipboard', { value: undefined });
    doc.querySelector('#guide-source .command-line').click();
    await new Promise(resolve => setTimeout(resolve, 0));
    assert.equal(dom.window.getSelection().toString(), doc.querySelector('#guide-source .command-line code').textContent);
    assert.match(doc.querySelector('#copy-status').textContent, /Ctrl\+C/);
  } finally { dom.window.close(); }
});
