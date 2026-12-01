import assert from 'node:assert/strict'
import test from 'node:test'
import { financeRowsWithoutOtherDepartmentCopies, financeTaskAlignment, financeTaskMatchesDates, financeTaskMatchesPerson } from '../src/lib/finance-task-rows.ts'

test('Finance includes tasks active on any day of the selected interval', () => {
  const task = { startDateIso: '2026-11-23', dueDateIso: '2026-11-27' }
  assert.equal(financeTaskMatchesDates(task, '2026-11-25', '2026-11-25'), true)
  assert.equal(financeTaskMatchesDates(task, '2026-11-25', ''), true)
  assert.equal(financeTaskMatchesDates(task, '2026-11-29', '2026-11-27'), true)
  assert.equal(financeTaskMatchesDates(task, '2026-11-28', '2026-11-28'), false)
  assert.equal(financeTaskMatchesDates({ startDateIso: '', dueDateIso: '2026-11-25' }, '', '2026-11-25'), true)
})

test('Finance keeps BZ participants visible alongside all assigned people', () => {
  const labels = new Map([['finance', 'Haxhere Spahiu'], ['other', 'Gane Arifaj']])
  const alignment = financeTaskAlignment(['other'], { requires_alignment: true, alignment_user_ids: ['finance', 'other'], alignment_time: '11:50:00' }, labels)
  assert.deepEqual(alignment, { userIds: ['other', 'finance'], withLabel: 'GA, HS', time: '11:50' })
  assert.equal(financeTaskMatchesPerson({ assigneeIds: ['other'], alignment }, 'finance'), true)
  assert.equal(financeTaskMatchesPerson({ assigneeIds: ['other'], alignment }, 'other'), true)
  assert.equal(financeTaskMatchesPerson({ assigneeIds: ['other'], alignment }, 'unrelated'), false)
  assert.equal(financeTaskAlignment([], undefined, labels).withLabel, '')
})

test('Finance hides another department’s copy only when the viewer has the matching Finance occurrence', () => {
  const occurrence = { system_template_origin_id: 'weekly-bz', origin_run_at: '2026-11-30T08:00:00Z' }
  const alignment = { userIds: ['haxhere', 'gane'] }
  const haxhere = { task: { ...occurrence, department_id: 'finance', due_date: '2026-11-30' }, assigneeIds: ['haxhere'], alignment }
  const olsa = { task: { ...occurrence, department_id: 'pcm', due_date: '2026-12-01' }, assigneeIds: ['olsa'], alignment }
  const financeColleague = { ...haxhere, assigneeIds: ['other-finance-user'] }
  const otherWeek = { ...olsa, task: { ...olsa.task, origin_run_at: '2026-12-07T08:00:00Z' } }
  const otherTemplate = { ...olsa, task: { ...olsa.task, system_template_origin_id: 'other-bz' } }
  const sharedAssignment = { ...olsa, assigneeIds: ['olsa', 'haxhere'] }

  assert.deepEqual(
    financeRowsWithoutOtherDepartmentCopies([haxhere, financeColleague, olsa, otherWeek, otherTemplate, sharedAssignment], 'finance', 'haxhere'),
    [haxhere, financeColleague, otherWeek, otherTemplate, sharedAssignment],
  )
  assert.deepEqual(financeRowsWithoutOtherDepartmentCopies([financeColleague, olsa], 'finance', 'haxhere'), [financeColleague, olsa])
  assert.equal(financeTaskMatchesPerson(otherTemplate, 'haxhere'), true)
})
