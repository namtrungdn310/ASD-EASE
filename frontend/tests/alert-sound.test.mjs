import assert from 'node:assert/strict';
import { before, after, test } from 'node:test';
import React, { act } from 'react';
import { JSDOM } from 'jsdom';
import { createServer } from 'vite';
import { fileURLToPath } from 'node:url';

let vite, useAlertSound, useConfirmedAlertSound, useDesktopAlertSound, useMobileAlertSound, TeacherMobile;
before(async () => {
  vite = await createServer({ configFile: false, root: fileURLToPath(new URL('../', import.meta.url)),
    define: { 'import.meta.env.PROD': 'true' },
    server: { middlewareMode: true, hmr: false, ws: false }, logLevel: 'silent' });
  ({ useAlertSound, useConfirmedAlertSound, useDesktopAlertSound } = await vite.ssrLoadModule('/src/hooks/useAlertSound.ts'));
  ({ TeacherMobile } = await vite.ssrLoadModule('/src/pages/TeacherMobile.tsx'));
  ({ useMobileAlertSound } = await vite.ssrLoadModule('/src/hooks/useMobileAlertSound.ts'));
});
after(async () => vite?.close());

async function mount(run, { unsupported = false, page = false, tracker = null, audioFails = false, audioWaits = false, decodeFails = false, decodeWaits = false, confirmed = false, desktop = false, mobile = false, pushReady = false } = {}) {
  const dom = new JSDOM('<div id="root"></div>', { url: 'https://asd-ease-test.local:8443/#teacher', pretendToBeVisual: true });
  if (pushReady) {
    Object.defineProperty(dom.window, 'isSecureContext', {value: true});
    Object.defineProperty(dom.window, 'Notification', {value: {permission: 'granted'}});
    Object.defineProperty(dom.window, 'PushManager', {value: function () {}});
    dom.window.matchMedia = () => ({matches: true});
    const registration = {pushManager: {getSubscription: async () => ({endpoint: 'https://web.push.apple.com/AUDIO-TEST'})}};
    Object.defineProperty(dom.window.navigator, 'serviceWorker', {value: Object.assign(new dom.window.EventTarget(), {
      register: async () => registration, ready: Promise.resolve(registration),
    })});
  }
  let statusTracker = tracker;
  const saved = new Map();
  let finishAudioDownload;
  for (const [key, value] of Object.entries({ window: dom.window, document: dom.window.document,
    navigator: dom.window.navigator, IS_REACT_ACT_ENVIRONMENT: true,
    fetch: async url => ({ ok: !audioFails || !String(url).includes('.mp3'), status: 200,
      arrayBuffer: async () => audioWaits && String(url).includes('.mp3')
        ? new Promise(resolve => { finishAudioDownload = () => resolve(new ArrayBuffer(32)); }) : new ArrayBuffer(32), json: async () => String(url).endsWith('/auth/teacher/me')
      ? { device_ids: tracker || pushReady ? ['ESP32-001'] : [] } : String(url).includes('/alerts/push/config')
      ? {enabled: true, public_key: 'TEST-KEY'} : String(url).includes('/alerts/push/status')
      ? {subscribed: true, device_ids: ['ESP32-001']} : String(url).includes('/teacher/telemetry')
      ? {fresh: true, age_ms: 0, telemetry: {schema_version: '1.0', device_id: 'ESP32-001', session_id: null,
          timestamp_ms: statusTracker?.last_timestamp_ms ?? 79000, data_origin: 'DEVICE', hr_bpm: 90,
          gsr: {raw: 1800, delta: null}, movement: {score: null}, signal_quality: {ppg: .8, gsr: .8, imu: .8},
          prediction: {state: 'ATTENTION', probability: .94}, firmware_version: 'test', model_version: 'test'}}
      : { tracker: statusTracker, recent_alerts: [], telegram: {} } }) })) {
    saved.set(key, Object.getOwnPropertyDescriptor(globalThis, key));
    Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  }
  const contexts = [], scheduled = [], stopped = [], sources = [], gains = [], timers = new Map(), intervals = new Map();
  let nextTimer = 1;
  dom.window.setTimeout = (fn, ms) => { const id = nextTimer++; timers.set(id, { fn, ms }); return id; };
  dom.window.clearTimeout = id => timers.delete(id);
  dom.window.setInterval = (fn, ms) => { const id = nextTimer++; intervals.set(id, { fn, ms }); return id; };
  dom.window.clearInterval = id => intervals.delete(id);
  class FakeContext extends dom.window.EventTarget {
    state = 'suspended'; currentTime = 10; destination = {};
    constructor() { super(); contexts.push(this); }
    resume() { this.resumeCalls = (this.resumeCalls ?? 0) + 1;
      return new Promise((resolve, reject) => { this.resolve = resolve; this.reject = reject; }); }
    close() { this.setState('closed'); return Promise.resolve(); }
    setState(value) { this.state = value; this.dispatchEvent(new dom.window.Event('statechange')); }
    decodeAudioData() {
      if (decodeFails) return Promise.reject(new Error('EncodingError'));
      if (decodeWaits) return new Promise(resolve => { this.decode = () => resolve({ duration: 13 }); });
      return Promise.resolve({ duration: 13 });
    }
    createBufferSource() {
      const node = { connect() {}, disconnect() {},
        start: at => scheduled.push(at), stop: at => stopped.push(at) };
      sources.push(node); return node;
    }
    createGain() {
      const levels = []; gains.push(levels);
      return { gain: { setValueAtTime(value) { levels.push(value); }, exponentialRampToValueAtTime(value) { levels.push(value); } }, connect() {}, disconnect() {} };
    }
  }
  if (!unsupported) dom.window.AudioContext = FakeContext;
  let sound, confirmedAlertId = null, connectionScope = null, notificationsReady = false;
  function Harness() {
    sound = mobile ? useMobileAlertSound(notificationsReady) : desktop ? useDesktopAlertSound(confirmedAlertId, connectionScope) :
      confirmed ? useConfirmedAlertSound(confirmedAlertId) : useAlertSound();
    return React.createElement('button', { onClick: sound.toggleSound, 'aria-pressed': sound.soundArmed,
      'data-alert-sound-control': true,
      disabled: (sound.soundState === 'starting' && !sound.waitingForGesture) || sound.soundState === 'unsupported' }, sound.soundState);
  }
  const { createRoot } = await import('react-dom/client');
  const root = createRoot(dom.window.document.getElementById('root'));
  let unmounted = false;
  try {
    await act(async () => root.render(React.createElement(page ? TeacherMobile : Harness)));
    await run({ dom, contexts, scheduled, stopped, sources, gains, timers, intervals, get sound() { return sound; },
      finishAudioDownload: () => finishAudioDownload(),
      setTracker(value) { statusTracker = value; },
      setNotificationsReady: async value => act(async () => {
        notificationsReady = value; root.render(React.createElement(Harness));
      }),
      setConfirmedAlert: async value => act(async () => {
        confirmedAlertId = value;
        root.render(React.createElement(Harness));
      }),
      beginConnection: async value => act(async () => {
        sound.prepareForConnection();
        connectionScope = value;
        root.render(React.createElement(Harness));
      }),
      endConnection: async () => act(async () => {
        connectionScope = null;
        confirmedAlertId = null;
        root.render(React.createElement(Harness));
      }),
      click: async () => act(async () => dom.window.document.querySelector('button').click()),
      unmount: async () => { await act(async () => root.unmount()); unmounted = true; } });
  } finally {
    if (!unmounted) await act(async () => root.unmount());
    dom.window.close();
    for (const [key, descriptor] of saved) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key];
    }
  }
}

test('desktop automatically arms silently and preserves manual mute until the next connection', async () => mount(async h => {
  assert.equal(h.sound.soundState, 'starting');
  const ctx = h.contexts[0];
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  assert.equal(h.sound.soundArmed, true);
  assert.equal(h.scheduled.length, 0);
  await h.beginConnection('ESP32-001');
  assert.equal(h.contexts.length, 1, 'ready audio must not be recreated or reloaded on Connect');
  await h.setConfirmedAlert('REAL-A');
  assert.equal(h.scheduled.length, 1);
  await h.click();
  assert.equal(h.sound.soundArmed, false);
  await h.setConfirmedAlert(null);
  await h.setConfirmedAlert('REAL-B');
  assert.equal(h.sound.soundState, 'off');
  assert.equal(h.scheduled.length, 1, 'polling/new alerts must not undo manual mute');
  await h.endConnection();
  const next = h.contexts.at(-1);
  assert.notEqual(next, ctx, 'ending a connection restores the default for the next one');
  await h.beginConnection('ESP32-001');
  const active = h.contexts.at(-1);
  await act(async () => { active.setState('running'); active.resolve(); });
  assert.equal(h.sound.soundArmed, true);
  assert.equal(h.scheduled.length, 1, 'automatic arming never plays a preview');
}, { desktop: true }));

test('Connect retries a blocked autoplay attempt within the click and ignores its late completion', async () => mount(async h => {
  const initial = h.contexts[0];
  await h.beginConnection('ESP32-001');
  const active = h.contexts.at(-1);
  assert.notEqual(active, initial, 'do not let pending autoplay consume the Connect gesture');
  assert.equal(initial.state, 'closed');
  await act(async () => initial.resolve());
  assert.equal(h.sound.soundArmed, false);
  await act(async () => { active.setState('running'); active.resolve(); });
  assert.equal(h.sound.soundArmed, true);
  assert.equal(h.scheduled.length, 0);
}, { desktop: true }));

test('an explicit retry re-enables a manually muted desktop connection without needing a scope change', async () => mount(async h => {
  await h.beginConnection('ESP32-001');
  let ctx = h.contexts.at(-1);
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  await h.click();
  await h.setConfirmedAlert(null);
  assert.equal(h.sound.soundState, 'off');
  await h.beginConnection('ESP32-001');
  ctx = h.contexts.at(-1);
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  assert.equal(h.sound.soundArmed, true);
  assert.equal(h.scheduled.length, 0);
}, { desktop: true }));

test('desktop playback waits for a confirmed alert and stops when it is cleared or muted', async () => mount(async h => {
  await h.click(); const ctx = h.contexts[0];
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  assert.equal(h.scheduled.length, 0, 'arming alone is silent');
  await h.setConfirmedAlert('ALERT-A');
  assert.equal(h.scheduled.length, 1);
  assert.ok([...h.intervals.values()].some(timer => timer.ms === 14000));
  await h.setConfirmedAlert('ALERT-A');
  assert.equal(h.scheduled.length, 1, 'status polling must not restart the clip');
  const stopped = h.stopped.length;
  await h.setConfirmedAlert(null);
  assert.ok(h.stopped.length > stopped);
  assert.ok(![...h.intervals.values()].some(timer => timer.ms === 14000));
  await h.setConfirmedAlert('ALERT-B');
  assert.equal(h.scheduled.length, 2);
  await h.click();
  assert.equal(h.sound.soundArmed, false);
  assert.ok(![...h.intervals.values()].some(timer => timer.ms === 14000));
}, { confirmed: true }));

test('enabling sound is silent; only an explicit alert plays the complete clip', async () => mount(async h => {
  assert.equal(h.sound.soundState, 'off'); assert.equal(h.contexts.length, 0);
  await h.click();
  const ctx = h.contexts[0];
  assert.equal(ctx.resumeCalls, 1); assert.equal(h.sound.soundState, 'starting');
  assert.equal(h.sound.soundArmed, false); assert.equal(h.scheduled.length, 0);
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  assert.equal(h.sound.soundArmed, true); assert.equal(h.scheduled.length, 0);
  assert.equal(h.sources.length, 0);
  await act(async () => h.sound.playChime());
  assert.equal(h.scheduled.length, 1);
  assert.equal(h.sources.at(-1).buffer.duration, 13);
  assert.equal(h.stopped.at(-1) - h.scheduled.at(-1), 13); // Play the chosen clip to its end.
  assert.equal(Math.max(...h.gains.at(-1)), 1); // Normalized source, no extra clipping gain.
  const stoppedBeforeRepeat = h.stopped.length;
  await act(async () => h.sound.playChime());
  assert.equal(h.scheduled.length, 1); assert.equal(h.stopped.length, stoppedBeforeRepeat);
  h.sources.at(-1).onended();
  await act(async () => h.sound.playChime());
  assert.equal(h.scheduled.length, 2); // The next phrase may start only after the previous one ends.
  await h.click();
  assert.equal(h.sound.soundState, 'off'); assert.equal(ctx.state, 'closed');
  const previousCount = h.scheduled.length;
  await act(async () => h.sound.playChime()); assert.equal(h.scheduled.length, previousCount);
}));

test('resume rejection or non-running resolution never claims audio is armed', async () => {
  for (const mode of ['reject', 'suspended', 'interrupted']) await mount(async h => {
    await h.click(); const ctx = h.contexts[0];
    await act(async () => {
      if (mode === 'reject') ctx.reject(new Error('NotAllowedError'));
      else { ctx.setState(mode); ctx.resolve(); }
    });
    assert.equal(h.sound.soundState, 'gesture'); assert.equal(h.sound.soundArmed, false);
    assert.equal(h.scheduled.length, 0);
  });
});

test('an activation delay keeps the chosen clip and permits a verified late start', async () => mount(async h => {
  await h.click(); const ctx = h.contexts[0];
  const timeout = [...h.timers.values()].find(timer => timer.ms === 4000);
  assert.ok(timeout);
  await act(async () => timeout.fn());
  assert.equal(h.sound.soundState, 'gesture');
  assert.equal(h.sound.soundArmed, false);
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  assert.equal(h.sound.soundArmed, true); assert.equal(h.scheduled.length, 0);
}));

test('iOS interruption removes the enabled status; retry rechecks running audio', async () => mount(async h => {
  await h.click(); const ctx = h.contexts[0];
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  await act(async () => ctx.setState('interrupted'));
  assert.equal(h.sound.soundState, 'gesture');
  const previousCount = h.scheduled.length;
  await act(async () => h.sound.playChime()); assert.equal(h.scheduled.length, previousCount);
  await h.click(); assert.equal(ctx.resumeCalls, 2);
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  assert.equal(h.sound.soundArmed, true);
}));

test('disable and unmount cancel pending resume, clean up resources, and ignore late success', async () => {
  for (const unmount of [false, true]) await mount(async h => {
    await h.click(); const ctx = h.contexts[0];
    if (unmount) await h.unmount(); else await act(async () => h.sound.disableSound());
    assert.equal(ctx.state, 'closed'); assert.equal(h.timers.size, 0);
    await act(async () => ctx.resolve());
    assert.equal(h.scheduled.length, 0);
    if (!unmount) assert.equal(h.sound.soundState, 'off');
  });
});

test('unsupported audio remains disabled instead of showing a false enabled status', async () => mount(async h => {
  await h.click(); assert.equal(h.sound.soundState, 'unsupported'); assert.equal(h.sound.soundArmed, false);
}, { unsupported: true }));

test('the authenticated teacher page still asks for a sound tap; pairing/authentication is not an audio gesture', async () => mount(async h => {
  const button = [...h.dom.window.document.querySelectorAll('button')].find(item => item.textContent.includes('Bật chuông báo'));
  assert.ok(button); assert.equal(button.getAttribute('aria-pressed'), 'false'); assert.equal(h.contexts.length, 0);
  await act(async () => button.click());
  assert.equal(button.textContent, 'Bật chuông báo'); assert.equal(button.disabled, false);
  const ctx = h.contexts[0];
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  assert.equal(button.textContent, 'Chuông: Đang bật'); assert.equal(button.getAttribute('aria-pressed'), 'true');
  assert.equal(h.scheduled.length, 0); // No connected device or alert: enabling must stay silent.
  await act(async () => ctx.setState('interrupted'));
  assert.equal(button.textContent, 'Bật chuông báo'); assert.equal(button.getAttribute('aria-pressed'), 'false');
  assert.equal(Boolean(h.dom.window.document.querySelector('.teacher-sound-feedback')), false);
}, { page: true }));

test('a confirmed alert is rendered and sounded on the next foreground poll, without waiting for Web Push', async () => {
  const tracker = { device_id: 'ESP32-001', stress_tier: 'HIGH', state: 'ATTENTION', probability: .94,
    fresh: true, high_hold_seconds: 9, confirmation_pending: true, snooze_remaining_seconds: 0,
    last_timestamp_ms: 79000, active_alert: null };
  await mount(async h => {
    const button = [...h.dom.window.document.querySelectorAll('button')].find(item => item.textContent.includes('Bật chuông báo'));
    await act(async () => button.click()); const ctx = h.contexts[0];
    await act(async () => { ctx.setState('running'); ctx.resolve(); });
    assert.match(h.dom.window.document.body.textContent, /9\/10/);
    assert.equal(h.scheduled.length, 0); // Even HIGH is silent until the hold is confirmed.
    const poll = async () => {
      const due = [...h.timers.values()].filter(timer => timer.ms === 500); assert.ok(due.length);
      await Promise.all(due.map(timer => timer.fn()));
    };
    h.setTracker({ ...tracker, high_hold_seconds: 10, confirmation_pending: false, active_alert: {
      alert_id: 'REAL-ALERT', device_id: 'ESP32-001', source: 'LIVE_AI', acknowledged: false,
      session_id: null, triggered_at: '2026-12-04T00:00:00Z', probability: .94, hold_seconds: 10 } });
    const before = h.scheduled.length;
    await act(async () => poll());
    assert.match(h.dom.window.document.querySelector('.mobile-teacher-alert').textContent, /Đã ghi nhận cảnh báo/);
    assert.equal(h.scheduled.length, before + 1);
    const repeat = [...h.intervals.values()].find(timer => timer.ms === 14000); assert.ok(repeat);
    assert.ok(h.sources.at(-1).buffer.duration * 1000 < repeat.ms);
    const stoppedBeforeAck = h.stopped.length;
    h.setTracker({ ...tracker, active_alert: { alert_id: 'REAL-ALERT', acknowledged: true }, stress_tier: 'NONE' });
    await act(async () => poll());
    assert.ok(![...h.intervals.values()].some(timer => timer.ms === 14000));
    assert.ok(h.stopped.length > stoppedBeforeAck); // ACK stops the playing file, not just its repeat timer.
  }, { page: true, tracker });
});

test('missing or undecodable chosen audio never marks the alarm ready', async () => {
  for (const options of [{ audioFails: true }, { decodeFails: true }]) await mount(async h => {
    await h.click(); const ctx = h.contexts[0];
    await act(async () => { ctx.setState('running'); ctx.resolve(); });
    assert.equal(h.sound.soundState, 'blocked'); assert.equal(h.scheduled.length, 0);
  }, options);
});

test('enabling sound with an existing confirmed alert plays once, without a separate preview', async () => {
  const tracker = { device_id: 'ESP32-001', stress_tier: 'HIGH', state: 'ATTENTION', probability: .94,
    fresh: true, high_hold_seconds: 10, confirmation_pending: false, snooze_remaining_seconds: 0,
    last_timestamp_ms: 79000, active_alert: {
      alert_id: 'EXISTING-ALERT', device_id: 'ESP32-001', source: 'LIVE_AI', acknowledged: false,
      session_id: null, triggered_at: '2026-12-04T00:00:00Z', probability: .94, hold_seconds: 10 } };
  await mount(async h => {
    assert.equal(h.scheduled.length, 0);
    const button = h.dom.window.document.querySelector('.mobile-sound-toggle');
    await act(async () => button.click());
    const ctx = h.contexts[0];
    await act(async () => { ctx.setState('running'); ctx.resolve(); });
    assert.equal(h.scheduled.length, 1);
    assert.equal(h.sources.length, 1);
    assert.ok([...h.intervals.values()].some(timer => timer.ms === 14000));
  }, { page: true, tracker });
});

test('audio engine running alone is insufficient; the chosen file must finish decoding', async () => mount(async h => {
  await h.click(); const ctx = h.contexts[0];
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  assert.equal(h.sound.soundArmed, false); assert.equal(h.scheduled.length, 0);
  await act(async () => ctx.decode());
  assert.equal(h.sound.soundArmed, true); assert.equal(h.scheduled.length, 0);
}, { decodeWaits: true }));


test('mobile defaults sound on after notification setup, silently, and keeps an explicit mute', async () => mount(async h => {
  assert.equal(h.contexts.length, 0);
  await h.setNotificationsReady(true);
  const ctx = h.contexts[0]; assert.ok(ctx);
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  assert.equal(h.sound.soundArmed, true);
  assert.equal(h.scheduled.length, 0);
  await h.click();
  assert.equal(h.sound.soundArmed, false);
  const count = h.contexts.length;
  await h.setNotificationsReady(false); await h.setNotificationsReady(true);
  await act(async () => h.dom.window.dispatchEvent(new h.dom.window.Event('click')));
  assert.equal(h.contexts.length, count);
  assert.equal(h.sound.soundState, 'off');
  await h.click();
  const next = h.contexts.at(-1);
  await act(async () => { next.setState('running'); next.resolve(); });
  assert.equal(h.sound.soundArmed, true);
}, { mobile: true }));

test('after reopening, the first sound tap retries suspended autoplay once without waiting for timeout or navigation', async () => mount(async h => {
  await h.setNotificationsReady(true);
  const initial = h.contexts[0];
  assert.equal(h.sound.waitingForGesture, true);
  assert.equal(h.dom.window.document.querySelector('button').disabled, false);
  await h.click();
  assert.equal(h.contexts.length, 2, 'capture and explicit toggle must not both restart audio');
  const active = h.contexts.at(-1);
  assert.equal(initial.state, 'closed');
  await act(async () => { active.setState('running'); active.resolve(); initial.resolve(); });
  assert.equal(h.sound.soundArmed, true);
  assert.equal(h.sound.waitingForGesture, false);
  assert.equal(h.scheduled.length, 0);
}, { mobile: true }));

test('opening monitor without touching the screen waits for activation instead of reporting a broken alarm', async () => mount(async h => {
  await h.setNotificationsReady(true);
  const initial = h.contexts[0];
  const timeout = [...h.timers.values()].find(timer => timer.ms === 4000); assert.ok(timeout);
  await act(async () => timeout.fn());
  assert.equal(h.sound.soundState, 'gesture');
  assert.equal(initial.state, 'suspended', 'keep a healthy engine available for late activation');
  assert.equal(h.sound.waitingForGesture, true);
  assert.equal(h.sound.soundArmed, false);
  assert.equal(h.dom.window.document.querySelector('button').disabled, false);
  await h.click(); // Same monitor screen; no navigation and no authentication round trip.
  const active = h.contexts.at(-1);
  await act(async () => { active.setState('running'); active.resolve(); initial.resolve(); });
  assert.equal(h.sound.soundState, 'ready');
  assert.equal(h.scheduled.length, 0);
}, { mobile: true }));

test('a downloaded clip awaiting iOS decoding does not turn initial activation into a false error', async () => mount(async h => {
  await h.setNotificationsReady(true);
  const initial = h.contexts[0]; assert.ok(initial.decode);
  const timeout = [...h.timers.values()].find(timer => timer.ms === 4000);
  await act(async () => timeout.fn());
  assert.equal(h.sound.soundState, 'gesture'); assert.equal(initial.state, 'suspended');
  await h.click();
  const active = h.contexts.at(-1); assert.notEqual(active, initial);
  await act(async () => { active.setState('running'); active.resolve(); active.decode(); });
  assert.equal(h.sound.soundArmed, true); assert.equal(h.scheduled.length, 0);
}, {mobile: true, decodeWaits: true}));

test('autoplay permission denial waits for a tap, but actual file failures still report an error', async () => {
  await mount(async h => {
    await h.setNotificationsReady(true);
    await act(async () => h.contexts[0].reject(new h.dom.window.DOMException('Gesture required', 'NotAllowedError')));
    assert.equal(h.sound.soundState, 'gesture');
    assert.equal(h.sound.soundArmed, false);
  }, { mobile: true });
  for (const failure of [{audioFails: true}, {decodeFails: true}]) await mount(async h => {
    await h.setNotificationsReady(true);
    assert.equal(h.sound.soundState, 'blocked');
    assert.equal(h.sound.soundArmed, false);
  }, { mobile: true, ...failure });
});

test('the first navigation click may silently unlock default audio, but never overrides manual mute', async () => mount(async h => {
  await h.setNotificationsReady(true);
  const link = h.dom.window.document.createElement('button');
  link.textContent = 'Báo cáo'; h.dom.window.document.body.appendChild(link);
  await act(async () => link.click());
  assert.equal(h.contexts.length, 2);
  const active = h.contexts.at(-1);
  await act(async () => { active.setState('running'); active.resolve(); });
  assert.equal(h.sound.soundArmed, true); assert.equal(h.scheduled.length, 0);
  await h.click();
  await act(async () => link.click());
  assert.equal(h.contexts.length, 2); assert.equal(h.sound.soundState, 'off');
}, { mobile: true }));

test('the actual monitor opens with existing push setup, shows no false sound error, and unlocks without changing page', async () => mount(async h => {
  const initial = h.contexts[0]; assert.ok(initial, 'existing notification setup defaults audio on');
  const timeout = [...h.timers.values()].find(timer => timer.ms === 4000); assert.ok(timeout);
  await act(async () => timeout.fn());
  assert.equal(h.dom.window.document.querySelector('.teacher-sound-feedback'), null);
  const button = h.dom.window.document.querySelector('.mobile-sound-toggle');
  assert.equal(button.textContent, 'Bật chuông báo'); assert.equal(button.disabled, false);
  assert.equal(button.getAttribute('aria-pressed'), 'false');
  await act(async () => button.click());
  const active = h.contexts.at(-1);
  await act(async () => { active.setState('running'); active.resolve(); initial.resolve(); });
  assert.equal(button.textContent, 'Chuông: Đang bật');
  assert.equal(h.dom.window.location.hash, '#teacher');
  assert.equal(h.scheduled.length, 0);
}, {page: true, pushReady: true}));

test('touching a read-only monitor card unlocks audio without a navigation click and never undoes mute', async () => mount(async h => {
  const initial = h.contexts[0]; assert.ok(initial);
  const card = h.dom.window.document.querySelector('.mobile-prediction'); assert.ok(card);
  await act(async () => card.dispatchEvent(new h.dom.window.Event('touchend', {bubbles: true})));
  assert.equal(h.contexts.length, 2);
  const active = h.contexts.at(-1); assert.equal(initial.state, 'closed');
  // iOS can send a compatibility click after a successful touch unlock.
  await act(async () => active.setState('running'));
  await act(async () => card.click());
  assert.equal(h.contexts.length, 2, 'one physical touch must not restart the audio twice');
  await act(async () => { active.setState('running'); active.resolve(); initial.resolve(); });
  const toggle = h.dom.window.document.querySelector('.mobile-sound-toggle');
  assert.equal(toggle.textContent, 'Chuông: Đang bật');
  assert.equal(h.dom.window.location.hash, '#teacher');
  assert.equal(h.scheduled.length, 0);
  await act(async () => toggle.click());
  await act(async () => {
    card.dispatchEvent(new h.dom.window.Event('touchend', {bubbles: true}));
    card.click();
  });
  assert.equal(h.contexts.length, 2);
  assert.equal(toggle.getAttribute('aria-pressed'), 'false');
}, {page: true, pushReady: true}));

test('a compatibility click remains available when iOS has not accepted the preceding touchend', async () => mount(async h => {
  await h.setNotificationsReady(true);
  const card = h.dom.window.document.createElement('div');
  h.dom.window.document.body.appendChild(card);
  await act(async () => card.dispatchEvent(new h.dom.window.Event('touchend', {bubbles: true})));
  const stalled = h.contexts.at(-1);
  assert.equal(h.sound.waitingForGesture, true);
  await act(async () => card.click());
  const active = h.contexts.at(-1);
  assert.notEqual(active, stalled, 'do not swallow the accepted click just because touchend ran first');
  await act(async () => { active.setState('running'); active.resolve(); stalled.resolve(); });
  assert.equal(h.sound.soundArmed, true);
  assert.equal(h.scheduled.length, 0);
}, {mobile: true}));

test('a slow first audio download does not become a permanent activation error after four seconds', async () => mount(async h => {
  const ctx = h.contexts[0];
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  const activationDeadline = [...h.timers.values()].find(timer => timer.ms === 4000);
  if (activationDeadline) await act(async () => activationDeadline.fn());
  const button = h.dom.window.document.querySelector('.mobile-sound-toggle');
  assert.equal(h.dom.window.document.querySelector('.teacher-sound-feedback'), null);
  assert.equal(button.getAttribute('aria-pressed'), 'false');
  await act(async () => h.finishAudioDownload());
  assert.equal(button.textContent, 'Chuông: Đang bật');
  assert.equal(h.dom.window.location.hash, '#teacher');
  assert.equal(h.contexts.length, 1, 'download completion needs no navigation or new gesture');
  assert.equal(h.scheduled.length, 0);
}, {page: true, pushReady: true, audioWaits: true}));

test('late automatic activation updates the actual monitor without any click or route change', async () => mount(async h => {
  const ctx = h.contexts[0];
  const deadline = [...h.timers.values()].find(timer => timer.ms === 4000);
  await act(async () => deadline.fn());
  assert.equal(h.dom.window.document.querySelector('.teacher-sound-feedback'), null);
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  assert.equal(h.dom.window.document.querySelector('.mobile-sound-toggle').textContent, 'Chuông: Đang bật');
  assert.equal(h.contexts.length, 1);
  assert.equal(h.dom.window.location.hash, '#teacher');
  assert.equal(h.scheduled.length, 0);
}, {page: true, pushReady: true}));

test('foreground restoration retries suspended sound on monitor without navigation and respects mute', async () => mount(async h => {
  await h.setNotificationsReady(true);
  const ctx = h.contexts[0];
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  await act(async () => ctx.setState('interrupted'));
  const calls = ctx.resumeCalls;
  await act(async () => h.dom.window.dispatchEvent(new h.dom.window.Event('pageshow')));
  assert.equal(ctx.resumeCalls, calls + 1);
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  assert.equal(h.sound.soundArmed, true);
  await h.click();
  const count = h.contexts.length;
  await act(async () => {
    h.dom.window.dispatchEvent(new h.dom.window.Event('pageshow'));
    h.dom.window.dispatchEvent(new h.dom.window.Event('focus'));
    h.dom.window.document.dispatchEvent(new h.dom.window.Event('visibilitychange'));
  });
  assert.equal(h.contexts.length, count);
  assert.equal(h.sound.soundState, 'off');
}, {mobile: true}));

test('a stalled file fails on its own deadline and late events cannot falsely turn the header green', async () => mount(async h => {
  const ctx = h.contexts[0];
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  const deadline = [...h.timers.values()].find(timer => timer.ms === 15000); assert.ok(deadline);
  await act(async () => deadline.fn());
  const button = h.dom.window.document.querySelector('.mobile-sound-toggle');
  assert.equal(button.textContent, 'Bật lại chuông báo');
  assert.equal(button.getAttribute('aria-pressed'), 'false');
  assert.equal(Boolean(h.dom.window.document.querySelector('.teacher-sound-feedback')), true);
  await act(async () => { h.finishAudioDownload(); ctx.setState('running'); ctx.resolve(); });
  assert.equal(button.getAttribute('aria-pressed'), 'false');
  assert.equal(h.scheduled.length, 0);
}, {page: true, pushReady: true, audioWaits: true}));

test('slow decoding on a running engine updates readiness by itself and never plays a preview', async () => mount(async h => {
  await h.setNotificationsReady(true);
  const ctx = h.contexts[0];
  const activationDeadline = [...h.timers.values()].find(timer => timer.ms === 4000);
  await act(async () => { ctx.setState('running'); ctx.resolve(); activationDeadline.fn(); });
  assert.equal(h.sound.soundState, 'starting');
  assert.equal(h.sound.soundArmed, false);
  await act(async () => ctx.decode());
  assert.equal(h.sound.soundState, 'ready');
  assert.equal(h.scheduled.length, 0);
  assert.equal(h.timers.size, 0);
}, {mobile: true, decodeWaits: true}));

test('unmount also cancels the download deadline and ignores the abandoned file', async () => mount(async h => {
  await h.click();
  const ctx = h.contexts[0];
  await h.unmount();
  assert.equal(h.timers.size, 0);
  await act(async () => { h.finishAudioDownload(); ctx.setState('running'); ctx.resolve(); });
  assert.equal(h.scheduled.length, 0);
}, {audioWaits: true}));

test('opening directly on any mobile tab has the same audio readiness and does not need a tab switch', async () => {
  for (const hash of ['#teacher', '#teacher/reports', '#teacher/settings']) await mount(async h => {
    await act(async () => {
      h.dom.window.history.replaceState(null, '', hash);
      h.dom.window.dispatchEvent(new h.dom.window.HashChangeEvent('hashchange'));
    });
    const ctx = h.contexts[0];
    const deadline = [...h.timers.values()].find(timer => timer.ms === 4000);
    await act(async () => deadline.fn());
    const button = h.dom.window.document.querySelector('.mobile-sound-toggle');
    assert.equal(button.getAttribute('aria-pressed'), 'false');
    await act(async () => { ctx.setState('running'); ctx.resolve(); });
    assert.equal(button.textContent, 'Chuông: Đang bật');
    assert.equal(h.dom.window.location.hash, hash);
    assert.equal(h.contexts.length, 1);
    assert.equal(h.scheduled.length, 0);
  }, {page: true, pushReady: true});
});

test('a foreground event also restores an engine interrupted before the browser delivered statechange', async () => mount(async h => {
  await h.setNotificationsReady(true);
  const ctx = h.contexts[0];
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  ctx.state = 'interrupted';
  await act(async () => h.dom.window.dispatchEvent(new h.dom.window.Event('focus')));
  assert.equal(ctx.resumeCalls, 2, 'restoration listeners remain installed while the header looks ready');
  await act(async () => { ctx.setState('running'); ctx.resolve(); });
  assert.equal(h.sound.soundArmed, true);
  assert.equal(h.scheduled.length, 0);
}, {mobile: true}));

test('running state plus a decoded clip can finish startup even before the resume promise settles', async () => mount(async h => {
  await h.setNotificationsReady(true);
  const ctx = h.contexts[0];
  await act(async () => ctx.setState('running'));
  assert.equal(h.sound.soundArmed, true);
  assert.equal(h.sound.waitingForGesture, false);
  assert.equal(h.timers.size, 0);
  assert.equal(h.scheduled.length, 0);
}, {mobile: true}));
