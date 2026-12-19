const IST = 'Asia/Kolkata';
const NOT_SET = 'Not set';

function parts(value: string | number): { negative: boolean; whole: string; frac: string } {
  const text = String(value).trim();
  const negative = text.startsWith('-');
  const [wholeRaw = '0', fracRaw = ''] = text.replace(/^[-+]/, '').split('.');
  return { negative, whole: wholeRaw.replace(/^0+(?=\d)/, '') || '0', frac: fracRaw };
}

/** 12000000000 -> 1,20,00,00,000 (Indian grouping). Works on strings, so money never passes through a float. */
export function groupIndian(whole: string): string {
  if (whole.length <= 3) return whole;
  const head = whole.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',');
  return `${head},${whole.slice(-3)}`;
}

/** "₹1,20,00,000", paise only when not zero. */
export function formatInr(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return NOT_SET;
  const { negative, whole, frac } = parts(value);
  const trimmed = frac.replace(/0+$/, '');
  const body = groupIndian(whole) + (trimmed ? `.${trimmed.padEnd(2, '0').slice(0, 2)}` : '');
  return `${negative && /[1-9]/.test(whole + frac) ? '-' : ''}₹${body}`;
}

/** Card form: "₹1.2 Cr", "₹12.5 L", otherwise the full figure. Up to 2 decimals. */
export function formatInrShort(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return NOT_SET;
  const n = Number(value);
  if (!Number.isFinite(n)) return NOT_SET;
  const abs = Math.abs(n);
  const sign = n < 0 ? '-' : '';
  const trim = (x: number): string => String(Math.round(x * 100) / 100);
  if (abs >= 1e7) return `${sign}₹${trim(abs / 1e7)} Cr`;
  if (abs >= 1e5) return `${sign}₹${trim(abs / 1e5)} L`;
  return formatInr(value);
}

export function formatNumber(value: number | string): string {
  const { negative, whole, frac } = parts(value);
  return `${negative ? '-' : ''}${groupIndian(whole)}${frac ? `.${frac}` : ''}`;
}

function istParts(date: Date): Record<string, string> {
  const out: Record<string, string> = {};
  for (const p of new Intl.DateTimeFormat('en-GB', {
    timeZone: IST,
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  }).formatToParts(date)) {
    out[p.type] = p.value;
  }
  return out;
}

function toDate(value: string | Date | null | undefined): Date | null {
  if (value === null || value === undefined || value === '') return null;
  // A bare date (2026-12-18) is a calendar day, not an instant: pin it to noon IST so no zone shifts it.
  const date =
    typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)
      ? new Date(`${value}T12:00:00+05:30`)
      : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** "18 Dec 2026" in IST. */
export function formatDate(value: string | Date | null | undefined): string {
  const date = toDate(value);
  if (!date) return NOT_SET;
  const p = istParts(date);
  return `${p.day ?? ''} ${p.month ?? ''} ${p.year ?? ''}`;
}

/** "18 Dec 2026, 4:05 pm IST". */
export function formatDateTime(value: string | Date | null | undefined): string {
  const date = toDate(value);
  if (!date) return NOT_SET;
  const p = istParts(date);
  return `${p.day ?? ''} ${p.month ?? ''} ${p.year ?? ''}, ${p.hour ?? ''}:${p.minute ?? ''} ${(p.dayPeriod ?? '').toLowerCase()} IST`;
}

/** Today's calendar date in India, as YYYY-MM-DD. */
export function todayIst(now: Date = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: IST }).format(now);
}

/** A <input type="datetime-local"> value (read as India time) to an ISO instant. */
export function istLocalToIso(local: string): string {
  return new Date(`${local}:00+05:30`).toISOString();
}
