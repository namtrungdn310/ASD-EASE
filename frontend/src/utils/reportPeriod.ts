export type ReportPeriod = { kind: 'day' | 'month'; value: string };
export type ReportFilter = ReportPeriod | { kind: 'all' };

export const REPORT_TIMEZONE = 'Asia/Ho_Chi_Minh';

export function todayReportDate(now = new Date()): string {
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone: REPORT_TIMEZONE,
    year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(now);
  const part = (type: string) => parts.find(p => p.type === type)!.value;
  return `${part('year')}-${part('month')}-${part('day')}`;
}

export function validReportPeriod(period: ReportPeriod): boolean {
  if (!(period.kind === 'day' ? /^\d{4}-\d{2}-\d{2}$/ : /^\d{4}-\d{2}$/).test(period.value)) return false;
  const date = new Date(`${period.value}${period.kind === 'month' ? '-01' : ''}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.getUTCFullYear() > 0 && date.getUTCFullYear() < 9999 &&
    date.toISOString().slice(0, period.kind === 'day' ? 10 : 7) === period.value;
}

export function shiftReportPeriod(period: ReportPeriod, step: number): string {
  const date = new Date(`${period.value}${period.kind === 'month' ? '-01' : ''}T00:00:00Z`);
  if (period.kind === 'day') date.setUTCDate(date.getUTCDate() + step);
  else date.setUTCMonth(date.getUTCMonth() + step);
  const value = date.toISOString().slice(0, period.kind === 'day' ? 10 : 7);
  return validReportPeriod({ ...period, value }) ? value : period.value;
}

export function reportPeriodLabel(period: ReportPeriod): string {
  const [year, month, day] = period.value.split('-');
  return period.kind === 'day' ? `${day}/${month}/${year}` : `${month}/${year}`;
}
