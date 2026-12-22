// Run with: node --test frontend/tests/analytics-provenance.test.mjs (Node 24 strips the TypeScript types).
import assert from 'node:assert/strict'
import test from 'node:test'
import { provenanceBadge } from '../src/features/analytics/provenance.ts'

test('synthetic only, mixed and real-only evidence get the right badge', () => {
  assert.equal(provenanceBadge(['synthetic']), 'Synthetic demo data')
  assert.equal(provenanceBadge(['module3', 'synthetic']), 'Mixed: practice + synthetic data')
  assert.equal(provenanceBadge(['module3']), null)
  assert.equal(provenanceBadge([]), null)
})
