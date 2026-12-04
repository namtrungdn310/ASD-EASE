/** Human-readable elapsed time, never a wall-clock range. */
export function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds)) return '—';
  const total = Math.max(0, Math.round(seconds));
  if (total < 60) return `${total} giây`;
  const minutes = Math.floor(total / 60), remainder = total % 60;
  return remainder ? `${minutes} phút ${remainder} giây` : `${minutes} phút`;
}
