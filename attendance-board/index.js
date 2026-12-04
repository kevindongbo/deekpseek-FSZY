/**
 * Host half of the attendance board bundle.
 *
 * Serves one same-origin JSON endpoint that pulls attendance from the Feishu
 * open platform (考勤 user_tasks + 通讯录) and returns it in the same
 * two-header-row layout the Client parser already understands, so the panel
 * reuses exactly one computation path for files and live data.
 *
 * Credentials come from FEISHU_APP_ID / FEISHU_APP_SECRET, or from an env file
 * (FEISHU_ATTENDANCE_ENV, defaulting to the existing Feishu bot project).
 */
import { readFile } from 'node:fs/promises'

export const inject = ['webServer']

const SYNC_PATH = '/plugins/attendance-board/sync'
const DEFAULT_ENV_FILE = 'D:\\deepseek工作\\feishu-deepseek-bot\\.env'
const DEFAULT_BASE = 'https://open.feishu.cn/open-apis'

const RESULT_LABELS = {
  Normal: '正常',
  Lack: '缺卡',
  Todo: '尚未打卡',
  NoNeedCheck: '无需打卡',
  Early: '早退',
  Late: '迟到',
  SeriousLate: '严重迟到',
  Absenteeism: '旷工',
  OnBusiness: '出差',
  Out: '外出',
  NotSigned: '未打卡',
}

function labelOf(code) {
  if (!code) return ''
  return RESULT_LABELS[code] || String(code)
}

/** Parse a dotenv file into a plain object; missing file returns {}. */
export async function readEnvFile(file) {
  let text
  try {
    text = await readFile(file, 'utf8')
  } catch {
    return {}
  }
  const values = {}
  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.trim()
    if (!line || line.startsWith('#') || !line.includes('=')) continue
    const index = line.indexOf('=')
    const key = line.slice(0, index).trim()
    let value = line.slice(index + 1).trim()
    if ((value.startsWith('"') && value.endsWith('"')) || (value.startsWith("'") && value.endsWith("'"))) {
      value = value.slice(1, -1)
    }
    if (key) values[key] = value
  }
  return values
}

async function loadCredentials() {
  const direct = {
    appId: process.env.FEISHU_APP_ID || '',
    appSecret: process.env.FEISHU_APP_SECRET || '',
    bitableAppToken:
      process.env.FEISHU_ATTENDANCE_BITABLE_APP_TOKEN || process.env.BITABLE_APP_TOKEN || '',
    envFile: '',
  }
  if (direct.appId && direct.appSecret) return direct
  const file = process.env.FEISHU_ATTENDANCE_ENV || DEFAULT_ENV_FILE
  const env = await readEnvFile(file)
  return {
    appId: env.FEISHU_APP_ID || '',
    appSecret: env.FEISHU_APP_SECRET || '',
    bitableAppToken: env.FEISHU_ATTENDANCE_BITABLE_APP_TOKEN || env.BITABLE_APP_TOKEN || '',
    envFile: file,
  }
}

function apiBase() {
  return process.env.FEISHU_OPEN_BASE || DEFAULT_BASE
}

async function requestJson(url, init) {
  let lastError = null
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      const response = await fetch(url, init)
      let body = null
      try {
        body = await response.json()
      } catch {
        /* non-JSON body */
      }
      if (!body) throw new Error('飞书接口返回了非 JSON 响应（HTTP ' + response.status + '）')
      return body
    } catch (error) {
      lastError = error
      const message = String((error && error.message) || error)
      const retryable =
        /fetch failed|ECONNRESET|ETIMEDOUT|ENOTFOUND|EAI_AGAIN|socket hang up|network|aborted/i.test(message) ||
        (error && (error.name === 'TimeoutError' || error.name === 'AbortError'))
      if (!retryable || attempt === 2) break
      await new Promise((resolve) => setTimeout(resolve, 400 * (attempt + 1)))
    }
  }
  const message = String((lastError && lastError.message) || lastError)
  if (/fetch failed|ECONNRESET|ETIMEDOUT|ENOTFOUND|EAI_AGAIN|socket hang up|network|aborted/i.test(message)) {
    const error = new Error('连接飞书失败（网络异常），请检查网络后重试')
    error.network = true
    throw error
  }
  throw lastError
}

async function feishu(token, path, init = {}) {
  const body = await requestJson(apiBase() + path, {
    ...init,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      Authorization: 'Bearer ' + token,
      ...(init.headers || {}),
    },
    signal: AbortSignal.timeout(20000),
  })
  if (body.code !== 0) {
    const error = new Error(body.msg || '飞书接口调用失败')
    error.feishuCode = body.code
    error.logId = body.error && body.error.log_id
    error.denied = body.code === 99991672 || body.code === 99991663 || body.code === 99991679
    throw error
  }
  return body.data || {}
}

async function tenantToken(appId, appSecret) {
  const body = await requestJson(apiBase() + '/auth/v3/tenant_access_token/internal', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json; charset=utf-8' },
    body: JSON.stringify({ app_id: appId, app_secret: appSecret }),
    signal: AbortSignal.timeout(15000),
  })
  if (!body || body.code !== 0 || !body.tenant_access_token) {
    const error = new Error((body && body.msg) || '获取 tenant_access_token 失败')
    error.feishuCode = body && body.code
    throw error
  }
  return body.tenant_access_token
}

function chunks(items, size) {
  const out = []
  for (let index = 0; index < items.length; index += size) out.push(items.slice(index, index + size))
  return out
}

function toDayNumber(iso) {
  return Number(String(iso).replace(/-/g, ''))
}

function dayIso(dayNumber) {
  const text = String(dayNumber)
  return text.slice(0, 4) + '-' + text.slice(4, 6) + '-' + text.slice(6, 8)
}

function clockText(timestamp) {
  const seconds = Number(timestamp)
  if (!Number.isFinite(seconds) || seconds <= 0) return ''
  const date = new Date(seconds * 1000)
  const hours = String(date.getHours()).padStart(2, '0')
  const minutes = String(date.getMinutes()).padStart(2, '0')
  return hours + ':' + minutes
}

function recordText(record, resultCode) {
  const label = labelOf(resultCode)
  if (!label) return ''
  const time = record ? clockText(record.check_time) : ''
  return label + '(' + (time || '-') + ')'
}

/**
 * Turn Feishu user_task results plus approved remedies and approvals into the
 * report layout: row 1 name/department + block titles, row 2 dates, then rows.
 *
 * options.approvals: Map "userId|day" -> { outs, leaves, trips } of { start, end }
 * options.remedies:  Map "userId|day" -> [{ workType: 1|2, time: 'HH:MM' }]
 */
export function buildMatrix(tasks, options = {}) {
  const approvals = options.approvals || new Map()
  const remedies = options.remedies || new Map()

  const dateSet = new Set()
  for (const task of tasks) {
    if (task && task.day) {
      for (const _record of task.records || []) dateSet.add(task.day)
    }
  }
  for (const key of approvals.keys()) dateSet.add(Number(key.split('|')[1]))
  for (const key of remedies.keys()) dateSet.add(Number(key.split('|')[1]))
  const days = Array.from(dateSet).sort((a, b) => a - b)

  const people = new Map()
  const directory = options.people || new Map()

  const bucketOf = (userId, name, day) => {
    const known = directory.get(userId) || {}
    if (!people.has(userId)) {
      people.set(userId, {
        name: known.name || name || userId,
        department: known.department || '',
        days: new Map(),
      })
    }
    const person = people.get(userId)
    if (!person.days.has(day)) person.days.set(day, { punches: [], shifts: [], shift: '' })
    return person.days.get(day)
  }

  for (const task of tasks) {
    if (!task || !task.day) continue
    const userId = task.user_id || task.employee_name
    const bucket = bucketOf(userId, task.employee_name, task.day)
    for (const record of task.records || []) {
      const shiftTokens = []
      const shiftIn = clockText(record.check_in_shift_time)
      const shiftOut = clockText(record.check_out_shift_time)
      if (!bucket.shift && shiftIn && shiftOut && shiftIn !== shiftOut) {
        bucket.shift = shiftIn + '-' + shiftOut
      }
      const inTime = record.check_in_record ? clockText(record.check_in_record.check_time) : ''
      const outTime = record.check_out_record ? clockText(record.check_out_record.check_time) : ''
      if (inTime) bucket.punches.push({ time: inTime, field: !!record.check_in_record.is_field })
      if (outTime) bucket.punches.push({ time: outTime, field: !!record.check_out_record.is_field })
      const inToken = recordText(record.check_in_record, record.check_in_result)
      const outToken = recordText(record.check_out_record, record.check_out_result)
      if (inToken) shiftTokens.push(inToken)
      if (outToken) shiftTokens.push(outToken)
      if (shiftTokens.length) bucket.shifts.push(shiftTokens.join(','))
    }
  }

  const clock = (value) => {
    const match = /(\d{1,2}):(\d{2})/.exec(String(value || ''))
    return match ? String(match[1]).padStart(2, '0') + ':' + match[2] : ''
  }
  const range = (item) => {
    const start = clock(item.start)
    const end = clock(item.end)
    if (!start || !end) return ''
    return start + '-' + end
  }

  const dayNumber = (value) => {
    const match = /(\d{4})-(\d{2})-(\d{2})/.exec(String(value || ''))
    return match ? Number(match[1] + match[2] + match[3]) : 0
  }

  // Feishu repeats one approval on every date it covers. Keep it on its start
  // date only, so a two-day leave is not counted twice.
  for (const [key, record] of approvals) {
    const parts = key.split('|')
    const person = people.get(parts[0])
    const bucket = person && person.days.get(Number(parts[1]))
    if (!bucket) continue
    for (const out of record.outs || []) {
      if (dayNumber(out.start) && dayNumber(out.start) !== Number(parts[1])) continue
      const label = range(out)
      if (label) bucket.shifts.push('外出(' + label + ')')
    }
    for (const trip of record.trips || []) {
      if (dayNumber(trip.start) && dayNumber(trip.start) !== Number(parts[1])) continue
      const label = range(trip)
      if (label) bucket.shifts.push('出差(' + label + ')')
    }
    for (const overtime of record.overtime || []) {
      if (dayNumber(overtime.start) && dayNumber(overtime.start) !== Number(parts[1])) continue
      const label = range(overtime)
      if (label) bucket.shifts.push('加班(' + label + ')')
    }
    for (const leave of record.leaves || []) {
      if (dayNumber(leave.start) && dayNumber(leave.start) !== Number(parts[1])) continue
      const name = (leave.i18n_names && (leave.i18n_names.ch || leave.i18n_names.en)) || '请假'
      const interval = Number(leave.interval) || 0
      let days = 1
      if (interval > 0) {
        days = leave.unit === 3 ? interval / 86400 : interval / 28800
        days = Math.max(0.5, Math.round(days * 2) / 2)
      }
      bucket.shifts.push(name + '(' + days + '天)')
    }
  }

  for (const [key, list] of remedies) {
    const parts = key.split('|')
    const person = people.get(parts[0])
    const bucket = person && person.days.get(Number(parts[1]))
    if (!bucket) continue
    for (const remedy of list) {
      if (!remedy.time) continue
      const label = remedy.workType === 1 ? '补卡上班' : '补卡下班'
      bucket.shifts.push(label + '(' + remedy.time + ')')
    }
  }

  const punchColumns = days.length
  const offset = 2
  const width = offset + punchColumns * 3
  const header1 = new Array(width).fill('')
  header1[0] = '姓名'
  header1[1] = '部门'
  header1[offset] = '排班时间'
  header1[offset + punchColumns] = '打卡时间'
  header1[offset + punchColumns * 2] = '每日考勤结果'
  const header2 = new Array(width).fill('')
  header2[0] = ''
  header2[1] = ''
  days.forEach((day, index) => {
    header2[offset + index] = dayIso(day)
    header2[offset + punchColumns + index] = dayIso(day)
    header2[offset + punchColumns * 2 + index] = dayIso(day)
  })

  const rows = [header1, header2]
  for (const person of people.values()) {
    const row = new Array(width).fill('')
    row[0] = person.name
    row[1] = person.department
    days.forEach((day, index) => {
      const bucket = person.days.get(day)
      if (!bucket) return
      const times = bucket.punches.map((punch) => punch.time + (punch.field ? '外勤' : ''))
      row[offset + index] = bucket.shift || '-'
      row[offset + punchColumns + index] = times.length ? times.join(',') : '-'
      row[offset + punchColumns * 2 + index] = bucket.shifts.length ? bucket.shifts.join(';') : '-'
    })
    rows.push(row)
  }

  let remedyCount = 0
  for (const list of remedies.values()) remedyCount += list.length
  let outingCount = 0
  let leaveCount = 0
  let overtimeCount = 0
  for (const record of approvals.values()) {
    outingCount += (record.outs || []).length + (record.trips || []).length
    leaveCount += (record.leaves || []).length
    overtimeCount += (record.overtime || []).length
  }

  return {
    matrix: rows,
    meta: {
      days: days.map(dayIso),
      people: people.size,
      remedies: remedyCount,
      outings: outingCount,
      leaves: leaveCount,
      overtime: overtimeCount,
      from: days.length ? dayIso(days[0]) : options.from || '',
      to: days.length ? dayIso(days[days.length - 1]) : options.to || '',
    },
  }
}

export async function pullAttendance(from, to) {
  const credentials = await loadCredentials()
  if (!credentials.appId || !credentials.appSecret) {
    throw new Error('没有找到飞书应用凭证（FEISHU_APP_ID / FEISHU_APP_SECRET，或 FEISHU_ATTENDANCE_ENV 指向的 .env）')
  }
  const token = await tenantToken(credentials.appId, credentials.appSecret)

  // `/contact/v3/scopes` is the authoritative list of people this app may see.
  // `find_by_department` also returns colleagues outside the app's availability
  // scope (they have no usable records), so the roster stays scopes-only.
  const openIdSet = new Set()
  let pageToken = ''
  do {
    const query = '?page_size=50' + (pageToken ? '&page_token=' + encodeURIComponent(pageToken) : '')
    const scopes = await feishu(token, '/contact/v3/scopes' + query)
    for (const id of scopes.user_ids || []) openIdSet.add(id)
    pageToken = scopes.has_more ? scopes.page_token || '' : ''
  } while (pageToken)

  const openIds = Array.from(openIdSet)

  const directory = []
  const seenUsers = new Set()
  for (const chunk of chunks(openIds, 50)) {
    const query = '?user_id_type=open_id&user_ids=' + chunk.map(encodeURIComponent).join('&user_ids=')
    const data = await feishu(token, '/contact/v3/users/batch' + query)
    for (const user of data.items || []) {
      if (!user.open_id || seenUsers.has(user.open_id)) continue
      seenUsers.add(user.open_id)
      directory.push({
        openId: user.open_id,
        userId: user.user_id,
        name: user.name,
        departmentIds: user.department_ids || [],
      })
    }
  }

  const departmentIds = []
  for (const user of directory) {
    for (const id of user.departmentIds) {
      if (id !== '0' && !departmentIds.includes(id)) departmentIds.push(id)
    }
  }
  const departmentNames = new Map()
  for (const chunk of chunks(departmentIds, 50)) {
    const query =
      '?department_id_type=open_department_id&department_ids=' +
      chunk.map(encodeURIComponent).join('&department_ids=')
    const data = await feishu(token, '/contact/v3/departments/batch' + query)
    for (const department of data.items || []) {
      if (department.open_department_id && department.name) {
        departmentNames.set(department.open_department_id, department.name)
      }
    }
  }
  const peopleDirectory = new Map()
  for (const user of directory) {
    const names = user.departmentIds.map((id) => departmentNames.get(id)).filter(Boolean)
    if (!user.userId) continue
    peopleDirectory.set(user.userId, { name: user.name, department: names.join(' / ') })
  }

  const userIds = directory.map((user) => user.userId).filter(Boolean)
  if (!userIds.length) throw new Error('通讯录里没有可用的成员（需要通讯录权限）')

  const tasks = []
  for (const chunk of chunks(userIds, 50)) {
    const data = await feishu(
      token,
      '/attendance/v1/user_tasks/query?employee_type=employee_id',
      {
        method: 'POST',
        body: JSON.stringify({
          user_ids: chunk,
          check_date_from: toDayNumber(from),
          check_date_to: toDayNumber(to),
          need_overtime_result: false,
        }),
      },
    )
    for (const task of data.user_task_results || []) tasks.push(task)
  }

  // Approved 补卡 (status 2) — Feishu already folds them into the punch records,
  // but we surface them so the panel can show why a day counts.
  const remedies = new Map()
  const rangeStart = Math.floor(new Date(from + 'T00:00:00+08:00').getTime() / 1000)
  const rangeEnd = Math.floor(new Date(to + 'T23:59:59+08:00').getTime() / 1000)
  for (const chunk of chunks(userIds, 50)) {
    const data = await feishu(
      token,
      '/attendance/v1/user_task_remedys/query?employee_type=employee_id',
      {
        method: 'POST',
        body: JSON.stringify({
          user_ids: chunk,
          check_time_from: String(rangeStart),
          check_time_to: String(rangeEnd),
          check_date_type: 'PeriodTime',
          status: 2,
        }),
      },
    )
    for (const remedy of data.user_remedys || []) {
      const key = remedy.user_id + '|' + remedy.remedy_date
      if (!remedies.has(key)) remedies.set(key, [])
      remedies.get(key).push({
        workType: remedy.work_type,
        time: clockText(remedy.time) || clockText(remedy.remedy_time),
      })
    }
  }

  // Approved 外出 / 出差 / 请假 stay outside the punch records, so they need to
  // reach the panel as their own statements.
  const approvals = new Map()
  for (const chunk of chunks(userIds, 50)) {
    const data = await feishu(
      token,
      '/attendance/v1/user_approvals/query?employee_type=employee_id',
      {
        method: 'POST',
        body: JSON.stringify({
          user_ids: chunk,
          check_date_from: toDayNumber(from),
          check_date_to: toDayNumber(to),
          check_date_type: 'PeriodTime',
        }),
      },
    )
    for (const record of data.user_approvals || []) {
      const key = record.user_id + '|' + Number(record.date)
      const current = approvals.get(key) || { outs: [], leaves: [], trips: [], overtime: [] }
      if (!current.overtime) current.overtime = []
      for (const out of record.outs || []) current.outs.push({ start: out.start_time, end: out.end_time })
      for (const trip of record.trips || []) current.trips.push({ start: trip.start_time, end: trip.end_time })
      for (const overtime of record.overtime_works || []) {
        current.overtime.push({ start: overtime.start_time, end: overtime.end_time })
      }
      for (const leave of record.leaves || []) {
        current.leaves.push({ start: leave.start_time, end: leave.end_time, i18n_names: leave.i18n_names })
      }
      approvals.set(key, current)
    }
  }

  const built = buildMatrix(tasks, {
    from,
    to,
    people: peopleDirectory,
    remedies,
    approvals,
  })
  return {
    ...built,
    meta: {
      ...built.meta,
      people: directory.length,
      pulledAt: new Date().toISOString(),
    },
  }
}

function respond(res, status, payload) {
  const body = JSON.stringify(payload)
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    'Content-Length': Buffer.byteLength(body),
  })
  res.end(body)
}

/* ------------------------------------------------------------ share to Bitable */

const PUBLISH_PATH = '/plugins/attendance-board/publish'
const SHARE_TABLE_NAME = '考勤统计'

const SHARE_FIELDS = [
  { field_name: '姓名', type: 1 },
  { field_name: '部门', type: 1 },
  { field_name: '统计区间', type: 1 },
  { field_name: '出勤天数', type: 2 },
  { field_name: '缺勤天数', type: 2 },
  { field_name: '工时', type: 2 },
  { field_name: '出勤率', type: 1 },
  { field_name: '缺卡', type: 2 },
  { field_name: '补卡', type: 2 },
  { field_name: '外出', type: 2 },
  { field_name: '请假', type: 2 },
  { field_name: '更新时间', type: 1 },
]

let cachedDomain = ''
let cachedTableId = ''

function shareNumber(value) {
  const number = Number(value)
  if (!Number.isFinite(number)) return 0
  return Math.max(0, Math.min(100000, Math.round(number * 10) / 10))
}

export function buildShareRecords(rows, rangeLabel) {
  return rows.map((row) => {
    const rate = row.rate == null || !Number.isFinite(Number(row.rate)) ? '' : Math.round(Number(row.rate) * 100) + '%'
    return {
      姓名: String(row.name || '').slice(0, 120),
      部门: String(row.department || '').slice(0, 120),
      统计区间: rangeLabel,
      出勤天数: shareNumber(row.present),
      缺勤天数: shareNumber(row.absence),
      工时: shareNumber(row.hours),
      出勤率: rate,
      缺卡: shareNumber(row.missing),
      补卡: shareNumber(row.remedies),
      外出: shareNumber(row.outing),
      请假: shareNumber(row.leave),
      更新时间: new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 16).replace('T', ' '),
    }
  })
}

async function tenantDomain(token) {
  if (cachedDomain) return cachedDomain
  try {
    const data = await feishu(token, '/tenant/v2/tenant/query')
    const domain = data && data.tenant && data.tenant.domain
    if (domain) cachedDomain = domain
  } catch {
    /* the link is a convenience, not a requirement */
  }
  return cachedDomain
}

async function ensureShareTable(token, appToken) {
  if (cachedTableId) return cachedTableId
  let pageToken = ''
  do {
    const query = '?page_size=100' + (pageToken ? '&page_token=' + encodeURIComponent(pageToken) : '')
    const data = await feishu(token, '/bitable/v1/apps/' + appToken + '/tables' + query)
    for (const table of data.items || []) {
      if (table.name === SHARE_TABLE_NAME) {
        cachedTableId = table.table_id
        return cachedTableId
      }
    }
    pageToken = data.has_more ? data.page_token || '' : ''
  } while (pageToken)
  const created = await feishu(token, '/bitable/v1/apps/' + appToken + '/tables', {
    method: 'POST',
    body: JSON.stringify({
      table: { name: SHARE_TABLE_NAME, default_view_name: '表格', fields: SHARE_FIELDS },
    }),
  })
  cachedTableId = created.table_id
  return cachedTableId
}

async function clearShareRecords(token, appToken, tableId) {
  const ids = []
  let pageToken = ''
  do {
    const query = '?page_size=500' + (pageToken ? '&page_token=' + encodeURIComponent(pageToken) : '')
    const data = await feishu(token, '/bitable/v1/apps/' + appToken + '/tables/' + tableId + '/records' + query)
    for (const item of data.items || []) ids.push(item.record_id)
    pageToken = data.has_more ? data.page_token || '' : ''
  } while (pageToken)
  for (const chunk of chunks(ids, 500)) {
    await feishu(token, '/bitable/v1/apps/' + appToken + '/tables/' + tableId + '/records/batch_delete', {
      method: 'POST',
      body: JSON.stringify({ records: chunk }),
    })
  }
}

async function writeShareRecords(token, appToken, tableId, fieldsList) {
  for (const chunk of chunks(fieldsList, 500)) {
    await feishu(token, '/bitable/v1/apps/' + appToken + '/tables/' + tableId + '/records/batch_create', {
      method: 'POST',
      body: JSON.stringify({ records: chunk.map((fields) => ({ fields })) }),
    })
  }
}

async function publishBoard(from, to, rangeLabel, rows) {
  const credentials = await loadCredentials()
  if (!credentials.bitableAppToken) {
    throw new Error('没有配置多维表格 app_token（BITABLE_APP_TOKEN 或 FEISHU_ATTENDANCE_BITABLE_APP_TOKEN）')
  }
  const token = await tenantToken(credentials.appId, credentials.appSecret)
  const tableId = await ensureShareTable(token, credentials.bitableAppToken)
  const fieldsList = buildShareRecords(rows, rangeLabel)
  await clearShareRecords(token, credentials.bitableAppToken, tableId)
  await writeShareRecords(token, credentials.bitableAppToken, tableId, fieldsList)
  const domain = await tenantDomain(token)
  return {
    count: fieldsList.length,
    tableId,
    appToken: credentials.bitableAppToken,
    url: domain ? 'https://' + domain + '/base/' + credentials.bitableAppToken + '?table=' + tableId : '',
    rangeLabel,
  }
}

async function handlePublish(req, res) {
  if (req.method !== 'POST') {
    respond(res, 405, { ok: false, error: { code: 'method', message: '只接受 POST' } })
    return
  }
  const origin = req.headers.origin
  const host = req.headers.host
  if (origin && host && origin !== 'http://' + host && origin !== 'https://' + host) {
    respond(res, 403, { ok: false, error: { code: 'origin', message: '来源不匹配' } })
    return
  }
  let raw = ''
  for await (const chunk of req) {
    raw += chunk
    if (raw.length > 512 * 1024) {
      respond(res, 413, { ok: false, error: { code: 'body', message: '请求体过大' } })
      return
    }
  }
  let payload = {}
  try {
    payload = raw ? JSON.parse(raw.replace(/^\uFEFF/, '')) : {}
  } catch {
    respond(res, 400, { ok: false, error: { code: 'json', message: '请求体不是合法 JSON' } })
    return
  }
  const rows = Array.isArray(payload.rows) ? payload.rows : []
  if (!rows.length || rows.length > 500) {
    respond(res, 400, { ok: false, error: { code: 'rows', message: '没有可发布的人员数据' } })
    return
  }
  const rangeLabel = String(payload.rangeLabel || '').slice(0, 80)
  try {
    const result = await publishBoard(payload.from, payload.to, rangeLabel, rows)
    respond(res, 200, { ok: true, ...result })
  } catch (error) {
    respond(res, 200, {
      ok: false,
      error: {
        code: error && error.feishuCode ? String(error.feishuCode) : 'publish',
        message: (error && error.message) || String(error),
        logId: (error && error.logId) || undefined,
        denied: !!(error && error.denied),
        network: !!(error && error.network),
      },
    })
  }
}

async function handleSync(req, res) {
  if (req.method !== 'POST') {
    respond(res, 405, { ok: false, error: { code: 'method', message: '只接受 POST' } })
    return
  }
  const origin = req.headers.origin
  const host = req.headers.host
  if (origin && host && origin !== 'http://' + host && origin !== 'https://' + host) {
    respond(res, 403, { ok: false, error: { code: 'origin', message: '来源不匹配' } })
    return
  }
  let raw = ''
  for await (const chunk of req) {
    raw += chunk
    if (raw.length > 64 * 1024) {
      respond(res, 413, { ok: false, error: { code: 'body', message: '请求体过大' } })
      return
    }
  }
  let payload = {}
  try {
    payload = raw ? JSON.parse(raw.replace(/^\uFEFF/, '')) : {}
  } catch {
    respond(res, 400, { ok: false, error: { code: 'json', message: '请求体不是合法 JSON' } })
    return
  }
  const iso = /^\d{4}-\d{2}-\d{2}$/
  if (!iso.test(payload.from || '') || !iso.test(payload.to || '') || payload.from > payload.to) {
    respond(res, 400, { ok: false, error: { code: 'range', message: '请提供有效的起止日期（YYYY-MM-DD）' } })
    return
  }
  try {
    const result = await pullAttendance(payload.from, payload.to)
    respond(res, 200, {
      ok: true,
      matrix: result.matrix,
      meta: result.meta,
    })
  } catch (error) {
    respond(res, 200, {
      ok: false,
      error: {
        code: error && error.feishuCode ? String(error.feishuCode) : 'feishu',
        message: (error && error.message) || String(error),
        logId: (error && error.logId) || undefined,
        denied: !!(error && error.denied),
        network: !!(error && error.network),
      },
    })
  }
}

export function apply(ctx) {
  ctx.effect(
    () =>
      ctx.webServer.register({
        kind: 'exact',
        path: SYNC_PATH,
        handler: handleSync,
      }),
    'attendance-sync-route',
  )
  ctx.effect(
    () =>
      ctx.webServer.register({
        kind: 'exact',
        path: PUBLISH_PATH,
        handler: handlePublish,
      }),
    'attendance-publish-route',
  )
}
