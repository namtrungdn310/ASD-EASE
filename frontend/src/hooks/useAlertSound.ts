import { useCallback, useEffect, useRef, useState } from 'react';
import alarmUrl from '../assets/audio/teacher-reveille.mp3?url';

type SoundState = 'off' | 'starting' | 'gesture' | 'ready' | 'blocked' | 'unsupported';
export const ALERT_REPEAT_MS = 14000;

// Chỉ truyền ID cảnh báo đã được backend xác nhận, không truyền bộ đếm dự đoán.
export function useConfirmedAlertSound(alertId: string | null) {
  const sound = useAlertSound();
  const { soundArmed, playChime, stopChime } = sound;
  useEffect(() => {
    if (!alertId || !soundArmed) return;
    playChime();
    const timer = window.setInterval(playChime, ALERT_REPEAT_MS);
    return () => { window.clearInterval(timer); stopChime(); };
  }, [alertId, soundArmed, playChime, stopChime]);
  return sound;
}

// Mặc định bật cho mỗi kết nối laptop. Tắt thủ công được giữ nguyên qua
// telemetry, đổi trang, mất mạng/nối lại; chỉ kết nối mới mới tự bật lại.
export function useDesktopAlertSound(alertId: string | null, connectionScope: string | null) {
  const sound = useConfirmedAlertSound(alertId);
  const { enableSound } = sound;
  useEffect(() => { void enableSound(); }, [connectionScope, enableSound]);
  // Gọi trực tiếp từ nút Kết nối/Thử lại để resume có user activation,
  // không đợi API/ESP hoặc effect sau render. Không phát âm thanh thử.
  const prepareForConnection = useCallback(() => { void enableSound(true); }, [enableSound]);
  return { ...sound, prepareForConnection };
}

// Quyền thông báo hệ điều hành và quyền phát âm thanh trong trang là hai luồng riêng.
export function useAlertSound() {
  const [soundState, setSoundState] = useState<SoundState>('off');
  const [awaitingGesture, setAwaitingGesture] = useState(false);
  const context = useRef<AudioContext | null>(null);
  const wanted = useRef(false);
  const starting = useRef(false);
  const revision = useRef(0);
  const mounted = useRef(true);
  const cancelPending = useRef<(() => void) | null>(null);
  const detachState = useRef<(() => void) | null>(null);
  const voices = useRef(new Map<AudioBufferSourceNode, GainNode>());
  const alarmBuffer = useRef<AudioBuffer | null>(null);
  const activeAlarm = useRef<AudioBufferSourceNode | null>(null);

  const stopVoices = useCallback(() => {
    for (const [oscillator, gain] of voices.current) {
      oscillator.onended = null;
      try { oscillator.stop(); } catch { /* Nốt có thể đã kết thúc. */ }
      oscillator.disconnect();
      gain.disconnect();
    }
    voices.current.clear();
    activeAlarm.current = null;
  }, []);

  const release = useCallback(() => {
    wanted.current = false;
    starting.current = false;
    revision.current++;
    cancelPending.current?.();
    detachState.current?.();
    detachState.current = null;
    stopVoices();
    const previous = context.current;
    context.current = null;
    if (previous && previous.state !== 'closed') void previous.close().catch(() => {});
  }, [stopVoices]);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; release(); };
  }, [release]);

  const disableSound = useCallback(() => {
    release();
    if (mounted.current) { setAwaitingGesture(false); setSoundState('off'); }
  }, [release]);

  const scheduleChime = useCallback((ctx: AudioContext) => {
    const buffer = alarmBuffer.current;
    if (!buffer) throw Error('audio_not_loaded');
    const now = ctx.currentTime;
    const duration = buffer.duration;
    const gain = ctx.createGain();
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    activeAlarm.current = source;
    voices.current.set(source, gain);
    source.onended = () => {
      voices.current.delete(source);
      if (activeAlarm.current === source) activeAlarm.current = null;
      source.disconnect();
      gain.disconnect();
    };
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(1, now + 0.012);
    gain.gain.setValueAtTime(1, now + duration - 0.04);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + duration);
    source.connect(gain);
    gain.connect(ctx.destination);
    source.start(now);
    source.stop(now + duration);
  }, []);

  const playChime = useCallback(() => {
    const ctx = context.current;
    if (!wanted.current || starting.current || !ctx) return;
    if (ctx.state !== 'running') {
      if (mounted.current) { setAwaitingGesture(true); setSoundState('gesture'); }
      return;
    }
    try {
      // A repeat tick must never cut a phrase that is still playing.
      if (activeAlarm.current) return;
      stopVoices();
      scheduleChime(ctx);
    }
    catch {
      stopVoices();
      wanted.current = false;
      if (mounted.current) setSoundState('blocked');
    }
  }, [scheduleChime, stopVoices]);

  const enableSound = useCallback((retryPending = false) => {
    if (starting.current) {
      if (!retryPending || context.current?.state === 'running') return;
      // Recreate a suspended attempt directly within a real user gesture.
      release();
    }
    if (wanted.current && context.current?.state === 'running' && alarmBuffer.current) return;
    const AudioCtx = window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) { setSoundState('unsupported'); return; }
    const attempt = ++revision.current;
    wanted.current = true;
    starting.current = true;
    setSoundState('starting');
    const loading = new AbortController();
    const current = () => mounted.current && revision.current === attempt && wanted.current;
    let activationTimer: number | undefined;
    let loadingTimer: number | undefined;
    const cancel = () => {
      window.clearTimeout(activationTimer);
      window.clearTimeout(loadingTimer);
      loading.abort();
      if (cancelPending.current === cancel) cancelPending.current = null;
    };
    cancelPending.current = cancel;
    const fail = () => {
      if (!current()) return;
      release();
      setAwaitingGesture(false);
      setSoundState('blocked');
    };
    try {
      const ctx = context.current && context.current.state !== 'closed' ? context.current : new AudioCtx();
      context.current = ctx;
      detachState.current?.();
      const syncState = () => {
        if (!current() || context.current !== ctx) return;
        const running = ctx.state === 'running';
        setAwaitingGesture(!running);
        if (running) {
          window.clearTimeout(activationTimer);
          if (alarmBuffer.current) {
            starting.current = false;
            cancel();
            setSoundState('ready');
          } else setSoundState('starting');
        } else if (!starting.current) {
          stopVoices();
          setSoundState('gesture');
        }
      };
      ctx.addEventListener('statechange', syncState);
      detachState.current = () => ctx.removeEventListener('statechange', syncState);

      // Opening audio and downloading/decoding are independent. A suspended
      // resume promise is allowed to remain pending; it is not a file error.
      activationTimer = window.setTimeout(() => {
        if (!current() || ctx.state === 'running') return;
        setAwaitingGesture(true);
        setSoundState('gesture');
        // Keep the context, decoded clip and state listener: late activation
        // must update Monitor by itself, without a navigation click.
      }, 4000);
      const resumed = ctx.state === 'running' ? Promise.resolve() : ctx.resume();
      setAwaitingGesture(ctx.state !== 'running');
      void resumed.then(() => {
        if (!current()) return;
        syncState();
        if (ctx.state !== 'running') {
          setAwaitingGesture(true);
          setSoundState('gesture');
        }
      }, error => {
        if (!current()) return;
        const failure = error as { name?: string; message?: string } | null;
        if (failure?.name === 'NotAllowedError' || failure?.message === 'NotAllowedError') {
          setAwaitingGesture(true);
          setSoundState('gesture');
        } else fail();
      });
      if (alarmBuffer.current) { syncState(); return; }

      // The first uncached PWA load can take longer than audio activation.
      // Only a real file/decode failure (or its own deadline) reports an error.
      loadingTimer = window.setTimeout(fail, 15000);
      void (async () => {
        const response = await fetch(alarmUrl, { cache: 'force-cache', credentials: 'omit', signal: loading.signal });
        if (!response.ok) throw Error('audio_load_failed');
        const bytes = await response.arrayBuffer();
        if (!current()) return;
        const decoded = await ctx.decodeAudioData(bytes);
        if (!current()) return;
        if (!Number.isFinite(decoded.duration) || decoded.duration <= 0 || decoded.duration * 1000 > ALERT_REPEAT_MS - 250)
          throw Error('audio_duration_invalid');
        alarmBuffer.current = decoded;
        window.clearTimeout(loadingTimer);
        syncState();
      })().catch(fail);
    } catch { fail(); }
  }, [release, stopVoices]);

  const toggleSound = useCallback(() => {
    if (wanted.current && !starting.current && context.current?.state === 'running') disableSound();
    else void enableSound(true);
  }, [disableSound, enableSound]);

  return { soundState, soundArmed: soundState === 'ready', waitingForGesture: soundState === 'gesture' || (soundState === 'starting' && awaitingGesture),
    playChime, stopChime: stopVoices, toggleSound, disableSound, enableSound };
}
