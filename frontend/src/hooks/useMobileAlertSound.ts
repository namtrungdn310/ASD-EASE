import { useCallback, useEffect, useRef } from 'react';
import { useAlertSound } from './useAlertSound';

/** Notification setup defaults audio on; a deliberate mute wins until leaving. */
export function useMobileAlertSound(notificationsReady: boolean) {
  const sound = useAlertSound();
  const muted = useRef(false);
  const wanted = useRef(false);
  const lastTouchAt = useRef(Number.NEGATIVE_INFINITY);
  const lastRestoreAt = useRef(Number.NEGATIVE_INFINITY);
  const { enableSound, disableSound, soundArmed, soundState, waitingForGesture } = sound;
  const prepareSound = useCallback(() => {
    if (muted.current) return;
    wanted.current = true;
    void enableSound(true);
  }, [enableSound]);

  useEffect(() => {
    if (notificationsReady && !muted.current) {
      wanted.current = true;
      void enableSound();
    }
  }, [notificationsReady, enableSound]);

  // Returning to the PWA must not depend on navigating to Reports/Settings.
  // Retry only the existing default-on intent; never undo a deliberate mute.
  useEffect(() => {
    if (soundState === 'unsupported') return;
    const restore = () => {
      if (document.hidden || !wanted.current || muted.current) return;
      const now = performance.now();
      if (now - lastRestoreAt.current < 250) return;
      lastRestoreAt.current = now;
      void enableSound(true);
    };
    window.addEventListener('pageshow', restore);
    window.addEventListener('focus', restore);
    window.addEventListener('online', restore);
    document.addEventListener('visibilitychange', restore);
    return () => {
      window.removeEventListener('pageshow', restore);
      window.removeEventListener('focus', restore);
      window.removeEventListener('online', restore);
      document.removeEventListener('visibilitychange', restore);
    };
  }, [soundArmed, soundState, enableSound]);

  // iOS may suspend audio on reopening. Retry at the next real tap, silently.
  useEffect(() => {
    if (soundState === 'unsupported') return;
    const resume = (event: Event) => {
      // Dedicated controls handle their own click. Do not start an automatic
      // retry before their handler and then cancel/restart it in the same tap.
      const target = event.target as Element | null;
      if (target?.closest?.('[data-alert-sound-control]')) return;
      if (!wanted.current || muted.current) return;
      // Monitor contains read-only cards: an iOS touch need not produce the
      // same click as a navigation link. Unlock directly on touch completion.
      const now = performance.now();
      if (event.type === 'click' && now - lastTouchAt.current < 700 &&
          !waitingForGesture && soundState !== 'blocked') return;
      if (event.type === 'touchend') {
        if ((event as TouchEvent).touches?.length) return;
        lastTouchAt.current = now;
      }
      void enableSound(true);
    };
    window.addEventListener('touchend', resume, { capture: true, passive: true });
    window.addEventListener('click', resume, { capture: true });
    window.addEventListener('keydown', resume, { capture: true });
    return () => {
      window.removeEventListener('touchend', resume, { capture: true });
      window.removeEventListener('click', resume, { capture: true });
      window.removeEventListener('keydown', resume, { capture: true });
    };
  }, [soundArmed, soundState, waitingForGesture, enableSound]);

  const toggleSound = useCallback(() => {
    if (soundArmed) {
      muted.current = true; wanted.current = false; disableSound();
    } else {
      muted.current = false; wanted.current = true; void enableSound(true);
    }
  }, [soundArmed, enableSound, disableSound]);
  const resetSound = useCallback(() => {
    wanted.current = false; muted.current = false; disableSound();
  }, [disableSound]);
  return { ...sound, toggleSound, prepareSound, disableSound: resetSound };
}
