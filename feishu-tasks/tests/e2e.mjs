/**
 * End-to-end check of the feishu-tasks Host API against a live DSH web server.
 *
 *   node tests/e2e.mjs [origin]
 *
 * Creates its own list + task, exercises read/update/complete/stats/delete,
 * then removes everything it created. Leaves no Feishu data behind unless a
 * step fails (the failure message names what stayed).
 */
const origin = (process.argv[2] || 'http://127.0.0.1:61970').replace(/\/+$/, '')
const BASE = origin + '/plugins/feishu-tasks/api/'
const ASSIGNEE = process.env.FEISHU_TEST_ASSIGNEE || 'ou_3b9bfa7b1fa35a3cd11b2543241e0501'

let failures = 0
function check(label, condition, detail) {
  if (condition) {
    console.log('  ok   ' + label)
    return
  }
  failures += 1
  console.log('  FAIL ' + label + (detail === undefined ? '' : ' :: ' + JSON.stringify(detail).slice(0, 400)))
}

async function call(path, options = {}) {
  const response = await fetch(BASE + path, {
    headers: { 'Content-Type': 'application/json; charset=utf-8' },
    ...options,
  })
  const body = await response.json().catch(() => null)
  if (!body) throw new Error('non-JSON response for ' + path + ' (HTTP ' + response.status + ')')
  return body
}

const run = Date.now().toString(36)
const due = new Date(Date.now() + 2 * 86400000)
const dueText = due.getFullYear() + '-' + String(due.getMonth() + 1).padStart(2, '0') + '-' + String(due.getDate()).padStart(2, '0')

let listGuid = ''
let taskGuid = ''
try {
  console.log('origin ' + origin + ', run ' + run)

  const health = await call('health')
  check('health ok', health.ok === true, health)
  check('health has identity', !!(health.identity && health.identity.mode), health.identity)

  const created = await call('list', { method: 'POST', body: JSON.stringify({ name: 'DSH接入验证-' + run }) })
  check('create list', created.ok === true && !!(created.tasklist && created.tasklist.guid), created)
  listGuid = (created.tasklist && created.tasklist.guid) || ''

  const lists = await call('lists')
  check('list appears', lists.ok === true && (lists.lists || []).some((l) => l.guid === listGuid), lists.lists)

  const task = await call('tasks', {
    method: 'POST',
    body: JSON.stringify({
      summary: 'E2E 验证任务 ' + run,
      description: '由 tests/e2e.mjs 创建，测完自动删除。',
      due: dueText,
      dueAllDay: true,
      assignees: [ASSIGNEE],
      tasklistGuid: listGuid,
    }),
  })
  check('create task', task.ok === true && !!(task.task && task.task.guid), task)
  taskGuid = (task.task && task.task.guid) || ''

  const read = await call('task?guid=' + encodeURIComponent(taskGuid))
  check('read task', read.ok === true && read.task.summary.includes(run), read.task)
  check('due date round-trips', read.task.dueText === dueText, { sent: dueText, got: read.task.dueText })
  check('assignee resolved', (read.task.assignees || []).some((a) => a.id === ASSIGNEE && a.name && a.name !== ASSIGNEE), read.task.assignees)

  const list = await call('tasks?tasklist=' + encodeURIComponent(listGuid))
  check('task in list', list.ok === true && (list.tasks || []).some((t) => t.guid === taskGuid), { total: list.total })

  const patched = await call('task?guid=' + encodeURIComponent(taskGuid), {
    method: 'PATCH',
    body: JSON.stringify({ summary: 'E2E 已改名 ' + run, description: '改过描述', due: dueText, dueAllDay: false }),
  })
  check('patch task', patched.ok === true && patched.task.summary === 'E2E 已改名 ' + run, patched.task)

  const doneBody = await call('task/complete?guid=' + encodeURIComponent(taskGuid), {
    method: 'POST',
    body: JSON.stringify({ completed: true }),
  })
  check('complete task', doneBody.ok === true && doneBody.task.done === true, doneBody.task)

  const stats = await call('stats?tasklist=' + encodeURIComponent(listGuid))
  check('stats ok', stats.ok === true && stats.overall && stats.overall.total >= 1, stats.overall)
  check('stats sees done', stats.overall && stats.overall.done >= 1, stats.overall)

  const doneList = await call('tasks?tasklist=' + encodeURIComponent(listGuid) + '&status=done')
  check('status=done filter', doneList.ok === true && (doneList.tasks || []).every((t) => t.done), doneList.total)

  const reopen = await call('task/complete?guid=' + encodeURIComponent(taskGuid), {
    method: 'POST',
    body: JSON.stringify({ completed: false }),
  })
  check('reopen task', reopen.ok === true && reopen.task.done === false, reopen.task)
} catch (error) {
  failures += 1
  console.log('  FAIL threw :: ' + (error && error.message))
} finally {
  if (taskGuid) {
    const removed = await call('task?guid=' + encodeURIComponent(taskGuid), { method: 'DELETE' }).catch((e) => ({ ok: false, error: { message: e.message } }))
    check('delete task', removed.ok === true, removed)
  }
  if (listGuid) {
    const removed = await call('list?guid=' + encodeURIComponent(listGuid), { method: 'DELETE' }).catch((e) => ({ ok: false, error: { message: e.message } }))
    check('delete list', removed.ok === true, removed)
    const rest = await call('lists').catch(() => ({ lists: [] }))
    check('cleanup left nothing', !(rest.lists || []).some((l) => l.guid === listGuid), rest.lists)
  }
}

console.log(failures === 0 ? '\nE2E PASS' : '\nE2E FAIL (' + failures + ')')
process.exit(failures === 0 ? 0 : 1)
