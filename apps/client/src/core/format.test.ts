import { compassPoint, formatBytes, formatDuration, formatLat, formatLon, formatMeters } from './format';

describe('format', () => {
  it('formats coordinates with hemispheres', () => {
    expect(formatLat(-33.8568)).toBe('33.856800° S');
    expect(formatLon(151.2153)).toBe('151.215300° E');
  });
  it('formats distances', () => {
    expect(formatMeters(12.345)).toBe('12.3 m');
    expect(formatMeters(1530)).toBe('1.53 km');
    expect(formatMeters(null)).toBe('—');
  });
  it('names compass points', () => {
    expect(compassPoint(0)).toBe('N');
    expect(compassPoint(44)).toBe('NE');
    expect(compassPoint(-90)).toBe('W');
    expect(compassPoint(359)).toBe('N');
  });
  it('formats durations and sizes', () => {
    expect(formatDuration(75.4)).toBe('1:15');
    expect(formatBytes(3 * 1024 ** 2)).toBe('3.0 MB');
  });
});
