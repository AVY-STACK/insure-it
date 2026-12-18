import { describe, expect, it } from 'vitest';
import {
  formatDate,
  formatDateTime,
  formatInr,
  formatInrShort,
  formatNumber,
  groupIndian,
} from './format';

describe('Indian number grouping', () => {
  it('groups in lakhs and crores', () => {
    expect(groupIndian('1200000000')).toBe('1,20,00,00,000');
    expect(groupIndian('100000')).toBe('1,00,000');
    expect(groupIndian('999')).toBe('999');
    expect(groupIndian('1000')).toBe('1,000');
  });
  it('formats numbers without float drift', () => {
    expect(formatNumber('1200000000.5')).toBe('1,20,00,00,000.5');
    expect(formatNumber(1234567)).toBe('12,34,567');
  });
});

describe('formatInr', () => {
  it('shows rupees with grouping and paise only when not zero', () => {
    expect(formatInr('12000000.00')).toBe('₹1,20,00,000');
    expect(formatInr('1500.5')).toBe('₹1,500.50');
    expect(formatInr(0)).toBe('₹0');
    expect(formatInr('-2500')).toBe('-₹2,500');
  });
  it('shows Not set for no value, never a dash', () => {
    expect(formatInr(null)).toBe('Not set');
    expect(formatInr(undefined)).toBe('Not set');
    expect(formatInr('')).toBe('Not set');
  });
});

describe('formatInrShort', () => {
  it('uses Cr from one crore and L from one lakh', () => {
    expect(formatInrShort(12000000)).toBe('₹1.2 Cr');
    expect(formatInrShort('10000000')).toBe('₹1 Cr');
    expect(formatInrShort(1250000)).toBe('₹12.5 L');
    expect(formatInrShort(123456789)).toBe('₹12.35 Cr');
  });
  it('falls back to the full figure below a lakh', () => {
    expect(formatInrShort(99999)).toBe('₹99,999');
    expect(formatInrShort(null)).toBe('Not set');
  });
});

describe('dates in IST', () => {
  it('formats a calendar date without shifting the day', () => {
    expect(formatDate('2026-12-18')).toBe('18 Dec 2026');
    expect(formatDate('2026-01-01')).toBe('1 Jan 2026');
  });
  it('converts an instant to IST', () => {
    // 10:35 UTC is 16:05 IST.
    expect(formatDateTime('2026-12-18T10:35:00Z')).toBe('18 Dec 2026, 4:05 pm IST');
    // 20:00 UTC on the 18th is already the 19th in India.
    expect(formatDate('2026-12-18T20:00:00Z')).toBe('19 Dec 2026');
  });
  it('shows Not set for missing or invalid input', () => {
    expect(formatDate(null)).toBe('Not set');
    expect(formatDateTime('nonsense')).toBe('Not set');
  });
});
