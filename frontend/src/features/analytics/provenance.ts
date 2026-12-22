/** Badge text for the evidence sources behind the analytics, or null when every source is real. */
export function provenanceBadge(provenance: readonly string[]): string | null {
  if (!provenance.includes('synthetic')) return null
  return provenance.some(source => source !== 'synthetic') ? 'Mixed: practice + synthetic data' : 'Synthetic demo data'
}
