import assert from 'node:assert/strict'
import { test } from 'node:test'
import { currentTimeAnnotation } from '../../../vendor/qvac-harness/lib/prompt.ts'
import { frozenClock, localIso } from '../clock.ts'

test('the frozen clock stamps the world date at its time of day, every time', () => {
  const clock = frozenClock('2027-03-15', '18:30:00')
  assert.equal(clock.now(), clock.now())
  assert.equal(clock.today, '2027-03-15')
  assert.match(currentTimeAnnotation(new Date(clock.now())), /^\[Current local time: Monday 2027-03-15 18:30:00 \(UTC[+-]\d\d:\d\d\)\]$/)
  assert.match(localIso(clock.at), /^2027-03-15T18:30:00[+-]\d\d:\d\d$/)
})

test('w000 is stamped as before: Thursday 2026-12-03 at 10:00', () => {
  const clock = frozenClock('2026-12-03', '10:00:00')
  assert.match(currentTimeAnnotation(new Date(clock.now())), /^\[Current local time: Thursday 2026-12-03 10:00:00 /)
})

test('a bad date or time is refused', () => {
  assert.throws(() => frozenClock('Dec 3', '10:00:00'), /not a date/)
  assert.throws(() => frozenClock('2026-12-03', 'noon'), /not a date and time: 2026-12-03Tnoon/)
})
