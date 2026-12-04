/**
 * 校验 task-stats 的逾期口径与四象限分组不变量。
 *   node tests/verify-overdue.mjs [origin]
 *
 * 不依赖 Python：直接读插件 API，检查
 *   - 四组互斥、并集 = total
 *   - ownDone = overdueDone + onTimeDone
 *   - ownLate = overdueDone 里 lateDone 的条数
 *   - ownOverdue = overdueOpen 条数
 *   - 逾期率 = round((ownLate + ownOverdue) / total * 1000) / 10
 *   - 公司：done = onTime + lateDone；overdue = lateDone + overdueTodo
 *   - 已完成的“按时”任务，其完成日期不晚于截止日期
 */
const origin = (process.argv[2] || 'http://127.0.0.1:61380').replace(/\/+$/, '')
const BASE = origin + '/plugins/task-stats/api'
const FROM = process.env.FROM || '2026-11-01'
const TO = process.env.TO || '2026-11-17'

let failures = 0
function check(label, ok, detail) {
  if (ok) return true
  failures += 1
  console.log('  FAIL ' + label + (detail === undefined ? '' : ' :: ' + JSON.stringify(detail).slice(0, 400)))
  return false
}
const get = (path) => fetch(BASE + path).then((r) => r.json())
const round1 = (n) => Math.round(n * 10) / 10

const overview = await get(`/overview?from=${FROM}&to=${TO}`)
if (!overview.ok) {
  console.log('overview failed:', overview)
  process.exit(1)
}
const company = overview.company
console.log(`窗口 ${FROM} ~ ${TO}：${company.total} 条，已完成 ${company.done}，按时 ${company.onTime}，逾期完成 ${company.lateDone}，未完成逾期 ${company.overdueTodo}`)
check('company done = onTime + lateDone', company.done === company.onTime + company.lateDone, company)
check('company overdue = lateDone + overdueTodo', company.overdue === company.lateDone + company.overdueTodo, company)
check('company overdueRate', Math.abs(company.overdueRate - round1((company.overdue / company.total) * 100)) < 0.11, company.overdueRate)

let checked = 0
for (const person of overview.people) {
  const data = await get(`/person?id=${encodeURIComponent(person.id)}&from=${FROM}&to=${TO}`)
  const g = data.groups || {}
  const sizes = ['overdueOpen', 'overdueDone', 'onTimeOpen', 'onTimeDone'].map((k) => (g[k] || []).length)
  const sum = sizes.reduce((a, b) => a + b, 0)
  const ids = new Set()
  let dup = 0
  for (const key of ['overdueOpen', 'overdueDone', 'onTimeOpen', 'onTimeDone']) {
    for (const task of g[key] || []) {
      if (ids.has(task.id)) dup += 1
      ids.add(task.id)
    }
  }
  const lateDoneInGroup = (g.overdueDone || []).filter((t) => t.lateDone).length
  // 个人逾期只算「本人未完成」；逾期完成不计入（飞书没有每人完成时间）
  const expectedRate = person.total ? round1((person.ownOverdue / person.total) * 100) : 0
  check(`${person.name} 四组不重复`, dup === 0, dup)
  check(`${person.name} 四组并集 = total`, sum === data.totals.total && sum === person.total, { sum, totals: data.totals.total, row: person.total })
  check(`${person.name} ownDone = overdueDone + onTimeDone`, person.ownDone === lateDoneInGroup + (g.onTimeDone || []).length, { ownDone: person.ownDone, lateDoneInGroup, onTimeDone: (g.onTimeDone || []).length })
  check(`${person.name} ownLate = overdueDone 里 lateDone 数`, person.ownLate === lateDoneInGroup, { ownLate: person.ownLate, lateDoneInGroup })
  check(`${person.name} ownOverdue = overdueOpen 数`, person.ownOverdue === (g.overdueOpen || []).length, { ownOverdue: person.ownOverdue, open: (g.overdueOpen || []).length })
  check(`${person.name} 逾期率`, Math.abs(person.ownOverdueRate - expectedRate) < 0.11, { got: person.ownOverdueRate, expectedRate })
  check(`${person.name} 被拖累 = overdueDone - ownLate`, (person.ownBlocked || 0) === (g.overdueDone || []).length - lateDoneInGroup, { blocked: person.ownBlocked })
  // 按时完成的完成日期不应晚于截止日期
  for (const task of g.onTimeDone || []) {
    if (task.dueText && task.completedText && task.completedText > task.dueText) {
      check(`${person.name} 按时任务日期`, false, { title: task.title, due: task.dueText, completed: task.completedText })
    }
  }
  checked += 1
}
console.log(`逐人校验：${checked} 人`)

// 排序检查
const sample = await get(`/person?id=${encodeURIComponent(overview.people[0].id)}&from=${FROM}&to=${TO}`)
const asc = (arr, key) => arr.every((x, i) => i === 0 || (arr[i - 1][key] || 0) <= (x[key] || 0))
check('逾期组按截止升序', asc(sample.groups.overdueDone, 'due') && asc(sample.groups.overdueOpen, 'due'))
const desc = (arr) => arr.every((x, i) => i === 0 || (arr[i - 1].completed || 0) >= (x.completed || 0))
check('已完成组按完成时间倒序', desc(sample.groups.onTimeDone))

console.log(failures === 0 ? '\nOVERDUE VERIFY PASS' : `\nOVERDUE VERIFY FAIL (${failures})`)
process.exit(failures === 0 ? 0 : 1)
