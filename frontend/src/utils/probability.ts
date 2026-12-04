const percentNumber = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 1 });

/** Keep displayed percentages below the same policy boundary as the source. */
export function formatProbability(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value) || value < 0 || value > 1) return '—';
  return `${percentNumber.format(Math.floor(value * 1000) / 10)}%`;
}
