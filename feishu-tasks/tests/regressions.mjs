/**
 * Regression checks for the defects found in the first review round.
 *
 *   node tests/regressions.mjs [origin]
 *
 * Covers: mutation only via POST, same-origin guards on writes, OAuth callback
 * URL consistency, app-identity default view aggregation, end-of-day range bound.
 * Creates and removes its own list + task.
 */
const origin = (process.argv[2] || 'http://127.0.0.1:61970').replace(/\/+$/, '')
const BASE = origin + '/plugins/feishu-tasks'
const FIXED_ORIGIN = origin

let failures = 0
function check(label, condition, detail) {
  if (condition) {
    console.log('  ok   ' + label)
    return true
  }
  failures += 1
  console.log('  FAIL ' + label + (detail === undefined ? '' : ' :: ' + JSON.stringify(detail).slice(0, 300)))
  return false
}

async function call(path, options = {}) {
  const response = await fetch(BASE + path, {
    headers: { 'Content-Type': 'application/json; charset=utf-8', ...(options.headers || {}) },
    redirect: 'manual',
    ...options,
  })
  const text = await response.text()
  let body = null
  try {
    body = JSON.parse(text)
  } catch {
    body = null
  }
  return { status: response.status, body, text, headers: response.headers }
}

const run = Date.now().toString(36)
let listGuid = ''
let taskGuid = ''

try {
  // 1. OAuth start must advertise the route that actually exists.
  const start = await call('/api/oauth/start')
  const location = start.headers.get('location') || ''
  check('oauth/start redirects', start.status === 302 && location.includes('authen'), start.status)
  const params = new URL(location).searchParams
  const redirectUri = params.get('redirect_uri') || ''
  check('redirect_uri points at /api/oauth/callback', redirectUri.endsWith('/plugins/feishu-tasks/api/oauth/callback'), redirectUri)
  const cb = await call('/api/oauth/callback?state=stale&code=nope')
  check('callback route exists (no 404)', cb.status === 200 && !/未知接口/.test(cb.text), { status: cb.status, text: cb.text.slice(0, 120) })

  // 2. State changes require POST.
  const list = await call('/api/list', { method: 'POST', body: JSON.stringify({ name: '回归检查-' + run }) })
  listGuid = (list.body && list.body.tasklist && list.body.tasklist.guid) || ''
  check('create list', list.status === 200 && !!listGuid, list.body)

  const task = await call('/api/tasks', {
    method: 'POST',
    body: JSON.stringify({ summary: '回归任务 ' + run, due: '2026-12-31', dueAllDay: true, tasklistGuid: listGuid }),
  })
  taskGuid = (task.body && task.body.task && task.body.task.guid) || ''
  check('create task', task.status === 200 && !!taskGuid, task.body)

  const getComplete = await call('/api/task/complete?guid=' + encodeURIComponent(taskGuid))
  check('GET complete rejected', getComplete.status === 405, getComplete.status)
  const afterGet = await call('/api/task?guid=' + encodeURIComponent(taskGuid))
  check('GET complete did not mutate', afterGet.body && afterGet.body.task && afterGet.body.task.done === false, afterGet.body && afterGet.body.task)

  // PATCH carrying assignees must work (member changes go through add/remove).
  const ASSIGNEE = process.env.FEISHU_TEST_ASSIGNEE || 'ou_3b9bfa7b1fa35a3cd11b2543241e0501'
  const assigned = await call('/api/task?guid=' + encodeURIComponent(taskGuid), {
    method: 'PATCH',
    body: JSON.stringify({ summary: '回归任务改名 ' + run, assignees: [ASSIGNEE] }),
  })
  check('PATCH with assignees succeeds', assigned.status === 200 && assigned.body.ok === true, assigned.body)
  check(
    'PATCH applied assignee',
    !!(assigned.body && assigned.body.task && (assigned.body.task.assignees || []).some((a) => a.id === ASSIGNEE)),
    assigned.body && assigned.body.task && assigned.body.task.assignees,
  )
  const unassigned = await call('/api/task?guid=' + encodeURIComponent(taskGuid), {
    method: 'PATCH',
    body: JSON.stringify({ assignees: [] }),
  })
  check(
    'PATCH clearing assignees succeeds',
    unassigned.status === 200 && (unassigned.body.task.assignees || []).length === 0,
    unassigned.body && unassigned.body.task && unassigned.body.task.assignees,
  )

  const getLogout = await call('/api/oauth/logout')
  check('GET logout rejected', getLogout.status === 405, getLogout.status)

  // 3. Cross-origin writes are refused.
  const evil = await call('/api/list', {
    method: 'POST',
    headers: { Origin: 'http://evil.example' },
    body: JSON.stringify({ name: '不该被创建-' + run }),
  })
  check('cross-origin list create refused', evil.status === 403, evil.status)
  const evilComplete = await call('/api/task/complete?guid=' + encodeURIComponent(taskGuid), {
    method: 'POST',
    headers: { Origin: 'http://evil.example' },
    body: JSON.stringify({ completed: true }),
  })
  check('cross-origin complete refused', evilComplete.status === 403, evilComplete.status)

  // 4. App identity: default "all tasks" view must aggregate visible lists.
  const all = await call('/api/tasks')
  check('default view aggregates lists', (all.body.tasks || []).some((t) => t.guid === taskGuid), { total: all.body && all.body.total })
  const stats = await call('/api/stats')
  check('stats without tasklist counts it', stats.body.overall && stats.body.overall.total >= 1, stats.body && stats.body.overall)

  // 5. The "to" bound includes the whole day.
  const today = new Date()
  const todayText = today.getFullYear() + '-' + String(today.getMonth() + 1).padStart(2, '0') + '-' + String(today.getDate()).padStart(2, '0')
  const bounded = await call('/api/tasks?from=' + todayText + '&to=' + todayText)
  check('to=today includes tasks created today', (bounded.body.tasks || []).some((t) => t.guid === taskGuid), { total: bounded.body && bounded.body.total })

  // 6. Completing still works through the proper method.
  const completed = await call('/api/task/complete?guid=' + encodeURIComponent(taskGuid), { method: 'POST', body: JSON.stringify({ completed: true }) })
  check('POST complete works', completed.status === 200 && completed.body.task.done === true, completed.body && completed.body.task)

  // 7. Per-person stats must count the completion (rate would otherwise stay 0).
  const scoped = await call('/api/stats?tasklist=' + encodeURIComponent(listGuid))
  const row = (scoped.body.rows || [])[0] || null
  check('stats row counts done', !!row && row.done === 1 && row.rate === 100, row)

  // 8. A write that lands while an aggregation is in flight must not be hidden
  //    by the stale snapshot it produces.
  const raceList = await call('/api/list', { method: 'POST', body: JSON.stringify({ name: '竞态检查-' + run }) })
  const raceGuid = (raceList.body && raceList.body.tasklist && raceList.body.tasklist.guid) || ''
  const seed = await call('/api/tasks', { method: 'POST', body: JSON.stringify({ summary: '竞态种子 ' + run, tasklistGuid: raceGuid }) })
  check('race list seeded', !!raceGuid && seed.status === 200, { raceGuid })
  // 先写一次让缓存失效，再让聚合在飞行中，然后插入一条新任务。
  await call('/api/tasks', { method: 'POST', body: JSON.stringify({ summary: '竞态预写 ' + run, tasklistGuid: raceGuid }) })
  const inFlight = call('/api/tasks')
  await new Promise((resolve) => setTimeout(resolve, 900))
  const late = await call('/api/tasks', { method: 'POST', body: JSON.stringify({ summary: '竞态后写 ' + run, tasklistGuid: raceGuid }) })
  const lateGuid = (late.body && late.body.task && late.body.task.guid) || ''
  await inFlight.catch(() => null)
  const fresh = await call('/api/tasks')
  check(
    'in-flight aggregation does not hide the new task',
    !!lateGuid && (fresh.body.tasks || []).some((t) => t.guid === lateGuid),
    { lateGuid, total: fresh.body && fresh.body.total },
  )
  if (raceGuid) {
    const removed = await call('/api/list?guid=' + encodeURIComponent(raceGuid), { method: 'DELETE' })
    check('race list cleaned', removed.status === 200, removed.body)
  }
} catch (error) {
  failures += 1
  console.log('  FAIL threw :: ' + (error && error.message))
} finally {
  if (taskGuid) {
    const removed = await call('/api/task?guid=' + encodeURIComponent(taskGuid), { method: 'DELETE' })
    check('delete task', removed.status === 200, removed.body)
  }
  if (listGuid) {
    const removed = await call('/api/list?guid=' + encodeURIComponent(listGuid), { method: 'DELETE' })
    check('delete list', removed.status === 200, removed.body)
    const lists = await call('/api/lists')
    check('cleanup left nothing', !((lists.body && lists.body.lists) || []).some((l) => l.guid === listGuid), lists.body && lists.body.lists)
  }
}

console.log(failures === 0 ? '\nREGRESSION PASS' : '\nREGRESSION FAIL (' + failures + ')')
process.exit(failures === 0 ? 0 : 1)
