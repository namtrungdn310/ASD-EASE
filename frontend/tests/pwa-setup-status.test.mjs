import assert from 'node:assert/strict';
import { test } from 'node:test';
import { mkdtemp, mkdir, readFile, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { readPwaSetupStatus } from '../dev/pwa-setup-status.mjs';
import { localSessionMiddleware } from '../dev/local-session.mjs';

test('setup detection validates actual local TLS/VAPID files without modifying or exposing them', async () => {
  const project = fileURLToPath(new URL('../../', import.meta.url));
  const directory = await mkdtemp(join(tmpdir(), 'asd-setup-status-'));
  const local = join(directory, 'infra/pwa/local');
  try {
    assert.deepEqual(await readPwaSetupStatus(local), { state: 'missing' });
    const credentials = join(directory, 'infra/mosquitto/local/dev');
    await mkdir(credentials, { recursive: true });
    await writeFile(join(credentials, 'backend.env'), 'CORS_ORIGINS=http://localhost:5173\n');
    const python = join(project, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
    const created = spawnSync(python, ['-c', 'import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);from setup_pwa import setup;setup(Path(sys.argv[2]),"192.168.137.1","demo@example.com")',
      join(project, 'scripts'), directory], { encoding: 'utf8' });
    assert.equal(created.status, 0, created.stderr);
    const settingsPath = join(local, 'settings.json');
    const settingsText = await readFile(settingsPath, 'utf8'), settings = JSON.parse(settingsText);
    const keyPath = join(local, 'tls/server-key.pem'), key = await readFile(keyPath);
    const state = await readPwaSetupStatus(local);
    assert.deepEqual(state, { state: 'ready', origin: settings.origin });
    assert.ok(!JSON.stringify(state).includes('PRIVATE KEY') && !JSON.stringify(state).includes('demo@example.com'));
    assert.equal(await readFile(settingsPath, 'utf8'), settingsText);
    assert.deepEqual(await readFile(keyPath), key);
    await writeFile(settingsPath, JSON.stringify({ ...settings, origin: 'https://wrong.local:8443' }));
    assert.deepEqual(await readPwaSetupStatus(local), { state: 'incomplete' });
    await writeFile(settingsPath, settingsText);
    await writeFile(keyPath, 'not a private key');
    assert.deepEqual(await readPwaSetupStatus(local), { state: 'incomplete' });
    await writeFile(keyPath, key);
    await writeFile(settingsPath, '{broken');
    assert.deepEqual(await readPwaSetupStatus(local), { state: 'incomplete' });
  } finally {
    const target = resolve(directory);
    assert.ok(target.startsWith(resolve(tmpdir()) + sep));
    await rm(target, { recursive: true, force: true });
  }
});

test('local setup status enforces loopback/Host/Origin/method and never issues a cookie', async () => {
  const middleware = localSessionMiddleware({ credentialsFile: 'must-not-be-read', fetchImpl: () => { throw Error('must-not-call'); } });
  const base = { method: 'POST', url: '/__local/pwa-status', socket: { remoteAddress: '127.0.0.1' },
    headers: { host: 'localhost:5173', origin: 'http://localhost:5173', 'sec-fetch-site': 'same-origin' } };
  for (const [patch, expected] of [[{}, 200], [{ method: 'GET' }, 405], [{ url: '/__local/pwa-status?file=secret' }, 400],
    [{ socket: { remoteAddress: '192.168.137.10' } }, 403], [{ headers: { ...base.headers, host: 'evil.test' } }, 403],
    [{ headers: { ...base.headers, origin: 'https://evil.test' } }, 403], [{ headers: { host: 'localhost:5173' } }, 403],
    [{ headers: { ...base.headers, 'sec-fetch-site': 'cross-site' } }, 403]]) {
    const response = { statusCode: 0, headers: {}, body: '', setHeader(key, value) { this.headers[key.toLowerCase()] = value; }, end(value) { this.body = value; } };
    await middleware({ ...base, ...patch }, response, () => assert.fail('must be handled'));
    assert.equal(response.statusCode, expected);
    assert.equal(response.headers['cache-control'], 'no-store');
    assert.equal(response.headers['set-cookie'], undefined);
    if (expected === 200) assert.deepEqual(JSON.parse(response.body), { state: 'missing' });
  }
});
