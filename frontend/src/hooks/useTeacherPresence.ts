import { useEffect } from 'react';
import { sendTeacherHeartbeat } from '../api/teacherPhones';

/** Activity means the authenticated phone page was visible, not just paired. */
export function useTeacherPresence(enabled: boolean) {
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    let timer: number | undefined, busy = false;
    const beat = async () => {
      window.clearTimeout(timer);
      if (controller.signal.aborted || busy) return;
      busy = true;
      try {
        if (!document.hidden) await sendTeacherHeartbeat(
          AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]));
      } catch { /* Presence never blocks measurements/alerts or signs the user in. */ }
      finally {
        busy = false;
        if (!controller.signal.aborted) timer = window.setTimeout(beat, 30000);
      }
    };
    const visible = () => { if (!document.hidden) void beat(); };
    document.addEventListener('visibilitychange', visible);
    void beat();
    return () => { controller.abort(); window.clearTimeout(timer); document.removeEventListener('visibilitychange', visible); };
  }, [enabled]);
}
