export function localTime(value: unknown, options?: Intl.DateTimeFormatOptions): string {
  const normalized = typeof value === 'number' ? (value < 1e12 ? value * 1000 : value) : typeof value === 'string' ? value : NaN
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? 'Recent' : date.toLocaleTimeString(undefined, options)
}
