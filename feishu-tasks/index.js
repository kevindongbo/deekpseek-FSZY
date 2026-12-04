/**
 * Host half of the Feishu task board bundle.
 *
 * Speaks the Feishu Task v2 REST API (清单 / 任务 / 成员) and exposes one
 * same-origin JSON surface under /plugins/feishu-tasks/api/ for the panel.
 *
 * Two identities are supported:
 *   - app   : tenant_access_token, sees tasklists the app owns or was added to
 *   - user  : user_access_token obtained through OAuth, sees the authorizer's
 *             own tasklists and tasks
 * The user token wins whenever it is stored, so "授权"升级后再刷新即可看到个人清单。
 *
 * Credentials: FEISHU_APP_ID / FEISHU_APP_SECRET, otherwise the existing bot
 * project's .env (FEISHU_TASKS_ENV overrides the path).
 */
import { readFile, writeFile, rename } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { randomBytes } from 'node:crypto'

export const inject = ['webServer']

const ROUTE = '/plugins/feishu-tasks/'
const DEFAULT_ENV = 'D:\\deepseek工作\\feishu-deepseek-bot\\.env'
const DEFAULT_BASE = 'https://open.feishu.cn/open-apis'
const HERE = path.dirname(fileURLToPath(import.meta.url))
const STATE_FILE = process.env.FEISHU_TASKS_STATE || path.join(HERE, '.state.json')

const DAY_MS = 86400000
const MAX_BODY = 256 * 1024

/* ------------------------------------------------------------------ errors */

class FeishuError extends Error {
  constructor(code, message, apiPath, logId) {
    super(message || '飞书接口调用失败')
    this.code = code
    this.apiPath = apiPath || ''
    this.logId = logId || ''
    this.denied = code === 99991672 || code === 99991663 || code === 99991679 || code === 1770029
  }
}

function hintFor(error) {
  const code = Number(error && error.code)
  if (code === 99991672 || code === 1770029) {
    return '应用缺少任务权限：开放平台 → 权限管理，开通 task:task:read / task:task:write / task:tasklist:read / task:tasklist:write，然后重新发布版本。'
  }
  if (code === 99991663) {
    return '访问令牌无效或过期：面板里点「重新授权」，或检查应用凭证。'
  }
  if (code === 1254004 || code === 1254030 || code === 1770002) {
    return '任务接口参数不被接受：确认清单 GUID 属于当前身份，且任务未被移入回收站。'
  }
  return ''
}

/* -------------------------------------------------------------- credentials */

function parseDotenv(text) {
  const values = {}
  for (const rawLine of String(text).split(/\r?\n/)) {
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

let credCache = { at: 0, value: null }

async function credentials() {
  if (credCache.value && Date.now() - credCache.at < 60000) return credCache.value
  let appId = process.env.FEISHU_APP_ID || ''
  let appSecret = process.env.FEISHU_APP_SECRET || ''
  let envFile = ''
  if (!appId || !appSecret) {
    envFile = process.env.FEISHU_TASKS_ENV || DEFAULT_ENV
    let env = {}
    try {
      env = parseDotenv(await readFile(envFile, 'utf8'))
    } catch {
      env = {}
    }
    appId = appId || env.FEISHU_APP_ID || ''
    appSecret = appSecret || env.FEISHU_APP_SECRET || ''
  }
  const value = { appId, appSecret, envFile }
  credCache = { at: Date.now(), value }
  return value
}

/* ------------------------------------------------------------------- state */

let state = { user: null }
let stateLoaded = false
let stateChain = Promise.resolve()

async function loadState() {
  if (stateLoaded) return state
  stateLoaded = true
  try {
    const raw = JSON.parse(await readFile(STATE_FILE, 'utf8'))
    if (raw && raw.user && raw.user.refreshToken) state.user = raw.user
  } catch {
    /* first run */
  }
  return state
}

function saveState() {
  stateChain = stateChain.then(async () => {
    const tmp = STATE_FILE + '.tmp'
    await writeFile(tmp, JSON.stringify(state, null, 2), 'utf8')
    await rename(tmp, STATE_FILE)
  }).catch(() => {})
  return stateChain
}

/* --------------------------------------------------------------- http core */

function apiBase() {
  return process.env.FEISHU_OPEN_BASE || DEFAULT_BASE
}

function queryString(params) {
  const parts = []
  for (const [key, value] of Object.entries(params || {})) {
    if (value === undefined || value === null || value === '') continue
    parts.push(encodeURIComponent(key) + '=' + encodeURIComponent(String(value)))
  }
  return parts.length ? '?' + parts.join('&') : ''
}

async function rawRequest(apiPath, { token, method = 'GET', body, query, auth = true } = {}) {
  const response = await fetch(apiBase() + apiPath + queryString(query), {
    method,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      ...(auth && token ? { Authorization: 'Bearer ' + token } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(25000),
  })
  let payload = null
  try {
    payload = await response.json()
  } catch {
    /* non-JSON */
  }
  if (!payload) throw new FeishuError(-1, '飞书接口返回了非 JSON 响应（HTTP ' + response.status + '）', apiPath)
  return payload
}

async function apiCall(apiPath, options = {}) {
  const payload = await rawRequest(apiPath, options)
  const code = payload.code === undefined ? 0 : Number(payload.code)
  if (code !== 0) {
    const error = (payload.error || {})
    throw new FeishuError(code, payload.msg, apiPath, error.log_id)
  }
  return payload.data || {}
}

/* ------------------------------------------------------------------ tokens */

let tenantTok = { token: '', expireAt: 0 }

async function tenantToken() {
  if (tenantTok.token && Date.now() < tenantTok.expireAt - 120000) return tenantTok.token
  const { appId, appSecret } = await credentials()
  if (!appId || !appSecret) throw new FeishuError(-1, '没有飞书应用凭证（FEISHU_APP_ID / FEISHU_APP_SECRET）', '/auth')
  const payload = await rawRequest('/auth/v3/tenant_access_token/internal', {
    auth: false,
    method: 'POST',
    body: { app_id: appId, app_secret: appSecret },
  })
  if (Number(payload.code) !== 0 || !payload.tenant_access_token) {
    throw new FeishuError(Number(payload.code) || -1, payload.msg || '获取 tenant_access_token 失败', '/auth')
  }
  tenantTok = {
    token: payload.tenant_access_token,
    expireAt: Date.now() + (Number(payload.expire) || 7200) * 1000,
  }
  return tenantTok.token
}

async function oauthToken(body) {
  const { appId, appSecret } = await credentials()
  const payload = await rawRequest('/authen/v2/oauth/token', {
    auth: false,
    method: 'POST',
    body: { ...body, client_id: appId, client_secret: appSecret },
  })
  if (Number(payload.code || 0) !== 0 || !payload.access_token) {
    throw new FeishuError(Number(payload.code) || -1, payload.error_description || payload.msg || '用户授权失败', '/authen')
  }
  return payload
}

function storeUserToken(payload, profile) {
  const now = Date.now()
  state.user = {
    accessToken: payload.access_token,
    refreshToken: payload.refresh_token || (state.user && state.user.refreshToken) || '',
    accessExpireAt: now + (Number(payload.expires_in) || 7200) * 1000 - 120000,
    refreshExpireAt: now + (Number(payload.refresh_token_expires_in) || 2592000) * 1000,
    scope: payload.scope || '',
    name: (profile && (profile.name || profile.en_name)) || (state.user && state.user.name) || '',
    openId: (profile && profile.open_id) || (state.user && state.user.openId) || '',
    avatar: (profile && (profile.avatar_url || profile.avatar_big)) || (state.user && state.user.avatar) || '',
  }
  return saveState()
}

async function userAccessToken() {
  await loadState()
  const user = state.user
  if (!user || !user.refreshToken) return ''
  if (user.accessToken && Date.now() < user.accessExpireAt) return user.accessToken
  if (user.refreshExpireAt && Date.now() > user.refreshExpireAt) {
    state.user = null
    await saveState()
    return ''
  }
  try {
    const payload = await oauthToken({ grant_type: 'refresh_token', refresh_token: user.refreshToken })
    await storeUserToken(payload, null)
    return state.user.accessToken
  } catch {
    state.user = null
    await saveState()
    return ''
  }
}

async function authed() {
  const token = await userAccessToken()
  if (token) return { token, mode: 'user' }
  return { token: await tenantToken(), mode: 'app' }
}

/* ------------------------------------------------------------ name lookup */

const nameCache = new Map() // open_id -> {name, at}
const NAME_TTL = 6 * 3600 * 1000

async function resolveNames(ids) {
  const wanted = [...new Set((ids || []).filter((id) => typeof id === 'string' && id.startsWith('ou_')))]
  const missing = wanted.filter((id) => {
    const hit = nameCache.get(id)
    return !hit || Date.now() - hit.at > NAME_TTL
  })
  if (!missing.length) {
    return Object.fromEntries(wanted.map((id) => [id, (nameCache.get(id) || {}).name || id]))
  }
  try {
    const { token } = await authed()
    for (let i = 0; i < missing.length; i += 50) {
      const chunk = missing.slice(i, i + 50)
      const data = await apiCall('/contact/v3/users/batch', {
        token,
        query: { user_ids: chunk.join(','), user_id_type: 'open_id' },
      })
      for (const item of data.items || []) {
        const id = item.open_id || item.user_id
        if (!id) continue
        nameCache.set(id, { name: item.name || item.en_name || id, at: Date.now() })
      }
    }
  } catch {
    /* 通讯录读不到就退回 open_id，不影响任务本身 */
  }
  return Object.fromEntries(wanted.map((id) => [id, (nameCache.get(id) || {}).name || id]))
}

/* -------------------------------------------------------------- task reads */

async function listTasklists() {
  const { token, mode } = await authed()
  const items = []
  let pageToken = ''
  for (let guard = 0; guard < 20; guard += 1) {
    const data = await apiCall('/task/v2/tasklists', {
      token,
      query: { page_size: 100, page_token: pageToken || undefined, user_id_type: 'open_id' },
    })
    items.push(...(data.items || []))
    if (!data.has_more || !data.page_token) break
    pageToken = data.page_token
  }
  return { items, mode }
}

async function tasksOfList(guid, { completed } = {}) {
  const { token } = await authed()
  const items = []
  let pageToken = ''
  for (let guard = 0; guard < 20; guard += 1) {
    const data = await apiCall('/task/v2/tasklists/' + encodeURIComponent(guid) + '/tasks', {
      token,
      query: {
        page_size: 100,
        page_token: pageToken || undefined,
        user_id_type: 'open_id',
        completed,
      },
    })
    items.push(...(data.items || []))
    if (!data.has_more || !data.page_token) break
    pageToken = data.page_token
  }
  return items
}

async function allTasks({ completed } = {}) {
  const { token, mode } = await authed()
  const items = []
  let pageToken = ''
  for (let guard = 0; guard < 20; guard += 1) {
    const data = await apiCall('/task/v2/tasks', {
      token,
      query: { page_size: 100, page_token: pageToken || undefined, user_id_type: 'open_id', completed },
    })
    items.push(...(data.items || []))
    if (!data.has_more || !data.page_token) break
    pageToken = data.page_token
  }
  return { items, mode }
}

/**
 * The panel's default "all tasks" view. Under the app identity /task/v2/tasks
 * only lists the app's own tasks, so the visible lists are aggregated instead.
 * The aggregation costs one API call per list, and the panel asks for tasks and
 * stats in the same refresh — one short-lived single-flight cache serves both.
 */
const AGG_TTL = 6000
let aggCache = { at: 0, mode: '', items: [], lists: [] }
let aggPending = null
// 写操作或身份切换都让 generation 前进；仍在飞行中的聚合结果会被丢弃，避免
// 「刷新 2~3 秒期间又新建了任务」时被旧快照挡住最多 6 秒。
let aggGen = 0

function invalidateAggregate() {
  aggGen += 1
  aggPending = null
  aggCache = { at: 0, mode: '', items: [], lists: [] }
}

async function visibleTaskItems() {
  if (aggCache.at && Date.now() - aggCache.at < AGG_TTL) return aggCache
  if (aggPending) return aggPending
  const gen = aggGen
  aggPending = (async () => {
    const visible = await listTasklists()
    const direct = await allTasks()
    const items = direct.items
    if (!items.length && visible.mode === 'app') {
      const seen = new Set()
      for (const list of visible.items) {
        const part = await tasksOfList(list.guid).catch(() => [])
        for (const task of part) {
          if (!task || !task.guid || seen.has(task.guid)) continue
          seen.add(task.guid)
          items.push(task)
        }
      }
    }
    if (gen !== aggGen) {
      aggPending = null
      return visibleTaskItems()
    }
    aggCache = { at: Date.now(), mode: visible.mode, items, lists: visible.items }
    aggPending = null
    return aggCache
  })().catch((error) => {
    aggPending = null
    throw error
  })
  return aggPending
}

const detailCache = new Map() // guid -> {task, at, listGuid}
const DETAIL_TTL = 90000

async function taskDetail(guid, { fresh = false } = {}) {
  const hit = detailCache.get(guid)
  if (!fresh && hit && Date.now() - hit.at < DETAIL_TTL) return hit.task
  const { token } = await authed()
  const data = await apiCall('/task/v2/tasks/' + encodeURIComponent(guid), {
    token,
    query: { user_id_type: 'open_id' },
  })
  const task = data.task || {}
  detailCache.set(guid, { task, at: Date.now() })
  // 长时间运行时别让缓存无限长：超上限就丢最旧的条目（Map 保持插入顺序）。
  if (detailCache.size > 600) {
    for (const key of detailCache.keys()) {
      if (detailCache.size <= 500) break
      detailCache.delete(key)
    }
  }
  return task
}

async function hydrate(items, { fresh = false, limit = 400 } = {}) {
  const slice = items.slice(0, limit)
  const out = []
  for (let i = 0; i < slice.length; i += 6) {
    const chunk = slice.slice(i, i + 6)
    const tasks = await Promise.all(chunk.map((item) => taskDetail(item.guid, { fresh }).catch(() => null)))
    for (let j = 0; j < chunk.length; j += 1) {
      if (tasks[j]) out.push({ ...chunk[j], ...tasks[j] })
    }
  }
  return out
}

/* --------------------------------------------------------------- normalize */

function toMs(value) {
  const n = Number(value)
  return Number.isFinite(n) && n > 0 ? n : 0
}

function pad2(n) {
  return n < 10 ? '0' + n : String(n)
}

/** Local calendar date of an instant (the browser-side display convention). */
function localDayText(ms) {
  const d = new Date(ms)
  return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate())
}

function deadlineOf(due) {
  if (!due) return 0
  const at = toMs(due.timestamp)
  if (!at) return 0
  if (due.is_all_day) {
    // Feishu normalizes an all-day due to that date's UTC midnight.
    const d = new Date(at)
    return new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), 23, 59, 59, 999).getTime()
  }
  return at
}

function dueDateText(due) {
  if (!due) return ''
  const d = new Date(due.at)
  if (due.allDay) {
    return d.getUTCFullYear() + '-' + pad2(d.getUTCMonth() + 1) + '-' + pad2(d.getUTCDate())
  }
  return localDayText(due.at)
}

/** 'YYYY-MM-DD' -> task due timestamp: UTC midnight for all-day, else 18:00 local. */
function dueMs(text, allDay) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(text || '').slice(0, 10))
  if (!match) return 0
  const [year, month, day] = [Number(match[1]), Number(match[2]) - 1, Number(match[3])]
  return allDay ? Date.UTC(year, month, day) : new Date(year, month, day, 18, 0, 0, 0).getTime()
}

function normalize(task, extra = {}) {
  const completedAt = toMs(task.completed_at)
  const createdAt = toMs(task.created_at)
  const due = task.due && toMs(task.due.timestamp) ? { at: toMs(task.due.timestamp), allDay: !!task.due.is_all_day } : null
  const deadline = due ? deadlineOf(task.due) : 0
  const now = Date.now()
  const overdue = !completedAt && deadline > 0 && now > deadline
  const members = (task.members || []).filter((m) => m && m.role === 'assignee')
  return {
    guid: task.guid || '',
    summary: task.summary || '',
    description: task.description || '',
    done: !!completedAt,
    completedAt,
    createdAt,
    dueAt: due ? due.at : 0,
    dueText: due ? dueDateText(due) : '',
    dueAllDay: due ? due.allDay : false,
    deadline,
    overdue,
    lateDays: completedAt && deadline ? Math.round(((completedAt - deadline) / DAY_MS) * 10) / 10 : 0,
    assignees: members.map((m) => ({ id: m.id, type: m.type || 'user', name: m.name || (m.type === 'app' ? '应用' : m.id) })),
    listGuids: (task.tasklists || []).map((l) => l.tasklist_guid).filter(Boolean),
    url: task.url || '',
    updatedAt: toMs(task.updated_at),
    ...extra,
  }
}

function attachNames(tasks, names) {
  for (const task of tasks) {
    task.assignees = (task.assignees || []).map((a) => ({ ...a, name: names[a.id] || a.name || a.id }))
    task.assigneeNames = task.assignees.map((a) => a.name)
  }
  return tasks
}

/* ------------------------------------------------------------------ write */

async function createTask(input) {
  const { token } = await authed()
  const body = { summary: String(input.summary || '').trim() }
  if (!body.summary) throw new FeishuError(-1, '任务标题不能为空', '/task/v2/tasks')
  if (input.description) body.description = String(input.description)
  const due = input.dueAt ? Number(input.dueAt) : 0
  if (due) body.due = { timestamp: String(due), is_all_day: !!input.dueAllDay }
  const assignees = (input.assignees || []).filter((id) => typeof id === 'string' && id)
  if (assignees.length) body.members = assignees.map((id) => ({ id, type: 'user', role: 'assignee' }))
  if (input.tasklistGuid) body.tasklists = [{ tasklist_guid: input.tasklistGuid }]
  const data = await apiCall('/task/v2/tasks', {
    token,
    method: 'POST',
    body,
    query: { user_id_type: 'open_id' },
  })
  if (data.task && data.task.guid) detailCache.delete(data.task.guid)
  return data.task || {}
}

/**
 * Task v2 PATCH does not accept `members` in update_fields (the API rejects the
 * whole request), so assignees are changed through add_members / remove_members.
 * Diff first: re-adding an existing member makes Feishu fail the call.
 */
async function syncTaskMembers(token, guid, current, targetIds) {
  const assignees = (current.members || []).filter((m) => m && m.role === 'assignee')
  const currentIds = new Set(assignees.map((m) => m.id))
  const target = new Set((targetIds || []).filter((id) => typeof id === 'string' && id))
  const toAdd = [...target].filter((id) => !currentIds.has(id))
  const toRemove = [...currentIds].filter((id) => !target.has(id))
  if (toAdd.length) {
    await apiCall('/task/v2/tasks/' + encodeURIComponent(guid) + '/add_members', {
      token,
      method: 'POST',
      body: { members: toAdd.map((id) => ({ id, type: 'user', role: 'assignee' })) },
      query: { user_id_type: 'open_id' },
    })
  }
  if (toRemove.length) {
    await apiCall('/task/v2/tasks/' + encodeURIComponent(guid) + '/remove_members', {
      token,
      method: 'POST',
      body: { members: toRemove.map((id) => ({ id, type: 'user', role: 'assignee' })) },
      query: { user_id_type: 'open_id' },
    })
  }
  return { added: toAdd.length, removed: toRemove.length }
}

async function updateTask(guid, patch) {
  const { token } = await authed()
  const current = await taskDetail(guid, { fresh: true })
  const task = {}
  const fields = []
  if (typeof patch.summary === 'string' && patch.summary.trim()) {
    task.summary = patch.summary.trim()
    fields.push('summary')
  }
  if (typeof patch.description === 'string') {
    task.description = patch.description
    fields.push('description')
  }
  if (patch.dueAt !== undefined) {
    const at = Number(patch.dueAt) || 0
    task.due = at ? { timestamp: String(at), is_all_day: !!patch.dueAllDay } : { timestamp: '0', is_all_day: !!patch.dueAllDay }
    fields.push('due')
  }
  if (patch.completed !== undefined) {
    task.completed_at = patch.completed ? String(Date.now()) : '0'
    fields.push('completed_at')
  }

  const touchedMembers = Array.isArray(patch.assignees)
  if (touchedMembers) await syncTaskMembers(token, guid, current, patch.assignees)

  if (fields.length) {
    await apiCall('/task/v2/tasks/' + encodeURIComponent(guid), {
      token,
      method: 'PATCH',
      body: { task, update_fields: fields },
      query: { user_id_type: 'open_id' },
    })
  }
  detailCache.delete(guid)
  if (!fields.length && !touchedMembers) return current
  return taskDetail(guid, { fresh: true })
}

async function deleteTask(guid) {
  const { token } = await authed()
  await apiCall('/task/v2/tasks/' + encodeURIComponent(guid), { token, method: 'DELETE' })
  detailCache.delete(guid)
  return { guid }
}

async function createTasklist(name) {
  const { token } = await authed()
  const data = await apiCall('/task/v2/tasklists', {
    token,
    method: 'POST',
    body: { name: String(name || '').trim() || '新清单' },
  })
  return data.tasklist || {}
}

async function updateTasklist(guid, name) {
  const { token } = await authed()
  const data = await apiCall('/task/v2/tasklists/' + encodeURIComponent(guid), {
    token,
    method: 'PATCH',
    body: { tasklist: { name: String(name || '').trim() }, update_fields: ['name'] },
  })
  return data.tasklist || {}
}

async function deleteTasklist(guid) {
  const { token } = await authed()
  await apiCall('/task/v2/tasklists/' + encodeURIComponent(guid), { token, method: 'DELETE' })
  return { guid }
}

async function addMembers(guid, openIds) {
  const { token } = await authed()
  const members = (openIds || []).filter(Boolean).map((id) => ({ id, type: 'user', role: 'editor' }))
  const data = await apiCall('/task/v2/tasklists/' + encodeURIComponent(guid) + '/add_members', {
    token,
    method: 'POST',
    body: { members },
  })
  return data.tasklist || {}
}

/* ------------------------------------------------------------------ stats */

function statsOf(tasks, { from, to } = {}) {
  const people = new Map()
  let total = 0
  let done = 0
  let onTime = 0
  let late = 0
  let overdue = 0
  let doing = 0
  for (const task of tasks) {
    const anchor = task.completedAt || task.createdAt
    if (from && anchor && anchor < from) continue
    if (to && anchor && anchor > to) continue
    if (!anchor && (from || to)) continue
    total += 1
    let status
    if (task.done) {
      status = task.lateDays > 0 ? 'late' : 'onTime'
      done += 1
      if (status === 'late') late += 1
      else onTime += 1
    } else if (task.overdue) {
      status = 'overdue'
      overdue += 1
    } else {
      status = 'doing'
      doing += 1
    }
    const assignees = task.assignees && task.assignees.length ? task.assignees : [{ id: '(none)', name: '未指派' }]
    for (const person of assignees) {
      const key = person.id || '(none)'
      const row = people.get(key) || {
        id: key,
        name: person.name || key,
        total: 0,
        done: 0,
        onTime: 0,
        late: 0,
        overdue: 0,
        doing: 0,
      }
      row.name = person.name || row.name
      row.total += 1
      row[status] += 1
      if (task.done) row.done += 1
      people.set(key, row)
    }
  }
  const rows = [...people.values()].sort((a, b) => b.total - a.total || a.name.localeCompare(b.name, 'zh-Hans-CN'))
  for (const row of rows) {
    row.rate = row.total ? Math.round((row.done / row.total) * 100) : 0
    row.onTimeRate = row.done ? Math.round((row.onTime / row.done) * 100) : 0
  }
  return {
    overall: {
      total,
      done,
      onTime,
      late,
      overdue,
      doing,
      rate: total ? Math.round((done / total) * 100) : 0,
      onTimeRate: done ? Math.round((onTime / done) * 100) : 0,
    },
    rows,
  }
}

/* ------------------------------------------------------------------ routes */

function json(res, status, payload) {
  const body = JSON.stringify(payload)
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    'Content-Length': Buffer.byteLength(body),
  })
  res.end(body)
}

function fail(res, error) {
  json(res, 200, {
    ok: false,
    error: {
      code: error && error.code !== undefined ? String(error.code) : 'internal',
      message: (error && error.message) || String(error),
      logId: (error && error.logId) || undefined,
      denied: !!(error && error.denied),
      hint: hintFor(error),
    },
  })
}

async function readBody(req) {
  let raw = ''
  for await (const chunk of req) {
    raw += chunk
    if (raw.length > MAX_BODY) throw new FeishuError(-1, '请求体过大', req.url)
  }
  if (!raw) return {}
  try {
    return JSON.parse(raw.replace(/^\uFEFF/, ''))
  } catch {
    throw new FeishuError(-1, '请求体不是合法 JSON', req.url)
  }
}

function sameOrigin(req) {
  const origin = req.headers.origin
  const host = req.headers.host
  if (!origin || !host) return true
  return origin === 'http://' + host || origin === 'https://' + host
}

function msOfDay(value, endOfDay) {
  if (!value) return 0
  const text = String(value).slice(0, 10)
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text)
  if (!match) return 0
  // End of the day must include 23:59:59.999 — a truncated minute drops the
  // last minute of tasks created or completed on the "to" date.
  const date = endOfDay
    ? new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]), 23, 59, 59, 999)
    : new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]), 0, 0, 0, 0)
  return date.getTime()
}

function originOf(req) {
  const proto = req.headers['x-forwarded-proto'] || 'http'
  return proto + '://' + (req.headers.host || '127.0.0.1')
}

/** OAuth 回调必须和登记在开发者后台的重定向 URL 完全一致。 */
const CALLBACK_SUFFIX = 'api/oauth/callback'
const CALLBACK_PATH = ROUTE + CALLBACK_SUFFIX

const pendingStates = new Map() // state -> expiresAt

async function handleHealth(req) {
  const { appId, envFile } = await credentials()
  await loadState()
  const redirectUri = originOf(req) + CALLBACK_PATH
  let lists = []
  let identity = { mode: 'app', name: '应用身份' }
  let warning = ''
  try {
    const token = await userAccessToken()
    if (token) identity = { mode: 'user', name: state.user.name || '个人身份', openId: state.user.openId, avatar: state.user.avatar }
    const result = await listTasklists()
    lists = result.items.map((item) => ({
      guid: item.guid,
      name: item.name || '(未命名清单)',
      owner: item.owner ? item.owner.type : '',
      memberCount: (item.members || []).length,
      updatedAt: toMs(item.updated_at),
    }))
    if (result.mode === 'user') identity.mode = 'user'
  } catch (error) {
    warning = (error && error.message) || String(error)
  }
  return {
    ok: true,
    identity,
    appId,
    envFile,
    stateFile: STATE_FILE,
    redirectPath: redirectUri,
    scopes: 'task:task:read task:task:write task:tasklist:read task:tasklist:write',
    canOauth: true,
    lists,
    warning,
  }
}

async function handleLists(req, res, url, rest) {
  if (req.method === 'GET') {
    const { items, mode } = await listTasklists()
    const lists = items.map((item) => ({
      guid: item.guid,
      name: item.name || '(未命名清单)',
      owner: item.owner ? { id: item.owner.id, type: item.owner.type, role: item.owner.role } : null,
      memberCount: (item.members || []).length,
      updatedAt: toMs(item.updated_at),
      createdAt: toMs(item.created_at),
    }))
    return json(res, 200, { ok: true, mode, lists })
  }
  if (req.method === 'POST') {
    if (!sameOrigin(req)) return json(res, 403, { ok: false, error: { code: 'origin', message: '来源不匹配' } })
    const body = await readBody(req)
    const tasklist = await createTasklist(body.name)
    return json(res, 200, { ok: true, tasklist: { guid: tasklist.guid, name: tasklist.name } })
  }
  return json(res, 405, { ok: false, error: { code: 'method', message: '不支持的方法' } })
}

async function handleTasks(req, res, url) {
  if (req.method === 'GET') {
    const params = url.searchParams
    const tasklist = params.get('tasklist') || ''
    const status = params.get('status') || 'all'
    const keyword = (params.get('q') || '').trim().toLowerCase()
    const assignee = params.get('assignee') || ''
    const fresh = params.get('fresh') === '1'
    const limit = Math.min(Number(params.get('limit')) || 300, 800)
    const from = msOfDay(params.get('from'), false)
    const to = msOfDay(params.get('to'), true)

    let items = []
    let mode
    let listNames = {}
    if (tasklist) {
      const visible = await listTasklists()
      mode = visible.mode
      listNames = Object.fromEntries(visible.items.map((l) => [l.guid, l.name]))
      items = await tasksOfList(tasklist)
    } else {
      const agg = await visibleTaskItems()
      items = agg.items
      mode = agg.mode
      listNames = Object.fromEntries(agg.lists.map((l) => [l.guid, l.name]))
    }

    if (status === 'done') items = items.filter((t) => toMs(t.completed_at))
    else if (status === 'todo') items = items.filter((t) => !toMs(t.completed_at))

    let hydrated = await hydrate(items, { fresh, limit })
    let tasks = hydrated.map((task) => normalize(task))

    const names = await resolveNames(tasks.flatMap((t) => t.assignees.map((a) => a.id)))
    tasks = attachNames(tasks, names)

    tasks = tasks.map((task) => ({
      ...task,
      listNames: task.listGuids.map((guid) => listNames[guid]).filter(Boolean),
    }))

    if (keyword) {
      tasks = tasks.filter((task) => (task.summary + ' ' + task.description).toLowerCase().includes(keyword))
    }
    if (assignee) {
      tasks = tasks.filter((task) => task.assignees.some((a) => a.id === assignee))
    }
    if (status === 'overdue') tasks = tasks.filter((task) => task.overdue)
    if (from) tasks = tasks.filter((task) => (task.completedAt || task.createdAt || 0) >= from)
    if (to) tasks = tasks.filter((task) => (task.completedAt || task.createdAt || 0) <= to)

    tasks.sort((a, b) => {
      if (a.done !== b.done) return a.done ? 1 : -1
      if (a.overdue !== b.overdue) return a.overdue ? -1 : 1
      const aDue = a.deadline || Number.MAX_SAFE_INTEGER
      const bDue = b.deadline || Number.MAX_SAFE_INTEGER
      if (aDue !== bDue) return aDue - bDue
      return b.createdAt - a.createdAt
    })

    return json(res, 200, {
      ok: true,
      mode,
      total: tasks.length,
      truncated: items.length > limit,
      tasks,
    })
  }

  if (req.method === 'POST') {
    if (!sameOrigin(req)) return json(res, 403, { ok: false, error: { code: 'origin', message: '来源不匹配' } })
    const body = await readBody(req)
    const task = await createTask({
      summary: body.summary,
      description: body.description,
      dueAt: body.dueAt || dueMs(body.due, Boolean(body.dueAllDay)),
      dueAllDay: Boolean(body.dueAllDay),
      assignees: body.assignees,
      tasklistGuid: body.tasklistGuid,
    })
    return json(res, 200, { ok: true, task: normalize(task) })
  }

  return json(res, 405, { ok: false, error: { code: 'method', message: '不支持的方法' } })
}

async function handleTaskItem(req, res, guid, action) {
  if (action === 'complete') {
    if (req.method !== 'POST') return json(res, 405, { ok: false, error: { code: 'method', message: '完成后请用 POST' } })
    if (!sameOrigin(req)) return json(res, 403, { ok: false, error: { code: 'origin', message: '来源不匹配' } })
    const body = await readBody(req)
    const task = await updateTask(guid, { completed: body.completed !== false })
    const names = await resolveNames((task.members || []).map((m) => m.id))
    return json(res, 200, { ok: true, task: attachNames([normalize(task)], names)[0] })
  }
  if (req.method === 'GET') {
    const task = normalize(await taskDetail(guid, { fresh: true }))
    const names = await resolveNames(task.assignees.map((a) => a.id))
    return json(res, 200, { ok: true, task: attachNames([task], names)[0] })
  }
  if (req.method === 'PATCH') {
    if (!sameOrigin(req)) return json(res, 403, { ok: false, error: { code: 'origin', message: '来源不匹配' } })
    const body = await readBody(req)
    const patch = {}
    if (typeof body.summary === 'string') patch.summary = body.summary
    if (typeof body.description === 'string') patch.description = body.description
    if (body.dueAt !== undefined) patch.dueAt = Number(body.dueAt) || 0
    if (body.due !== undefined) {
      patch.dueAt = dueMs(body.due, Boolean(body.dueAllDay))
      patch.dueAllDay = Boolean(body.dueAllDay)
    }
    if (body.assignees !== undefined) patch.assignees = body.assignees
    if (body.completed !== undefined) patch.completed = Boolean(body.completed)
    const task = await updateTask(guid, patch)
    const names = await resolveNames((task.members || []).map((m) => m.id))
    return json(res, 200, { ok: true, task: attachNames([normalize(task)], names)[0] })
  }
  if (req.method === 'DELETE') {
    if (!sameOrigin(req)) return json(res, 403, { ok: false, error: { code: 'origin', message: '来源不匹配' } })
    await deleteTask(guid)
    return json(res, 200, { ok: true })
  }
  return json(res, 405, { ok: false, error: { code: 'method', message: '不支持的方法' } })
}

async function handleStats(req, res, url) {
  const tasklist = url.searchParams.get('tasklist') || ''
  const from = msOfDay(url.searchParams.get('from'), false)
  const to = msOfDay(url.searchParams.get('to'), true)
  let items
  if (tasklist) {
    items = await tasksOfList(tasklist)
  } else {
    items = (await visibleTaskItems()).items
  }
  const hydrated = await hydrate(items, { limit: 500 })
  const tasks = hydrated.map((task) => normalize(task))
  const names = await resolveNames(tasks.flatMap((t) => t.assignees.map((a) => a.id)))
  attachNames(tasks, names)
  return json(res, 200, { ok: true, sampled: items.length > hydrated.length, ...statsOf(tasks, { from, to }) })
}

async function handleUsers(req, res, url) {
  const ids = (url.searchParams.get('ids') || '').split(',').map((s) => s.trim()).filter(Boolean)
  const keyword = (url.searchParams.get('q') || '').trim()
  if (ids.length) {
    const names = await resolveNames(ids)
    return json(res, 200, { ok: true, users: ids.map((id) => ({ id, name: names[id] || id })) })
  }
  if (!keyword) return json(res, 200, { ok: true, users: [] })
  const { token, mode } = await authed()
  if (mode !== 'user') {
    return json(res, 200, { ok: true, users: [], note: '按姓名搜索需要个人授权；应用身份只能显示已解析的 open_id。' })
  }
  const data = await apiCall('/search/v1/user', {
    token,
    query: { query: keyword, page_size: 10, page_token: undefined },
  })
  const users = (data.users || []).map((u) => ({ id: u.open_id, name: u.name || u.open_id, avatar: u.avatar_url || '' }))
  return json(res, 200, { ok: true, users })
}

async function handleOauthStart(req, res) {
  const { appId } = await credentials()
  const redirect = originOf(req) + CALLBACK_PATH
  const stateValue = randomBytes(12).toString('hex')
  const now = Date.now()
  for (const [key, expiresAt] of pendingStates) {
    if (expiresAt <= now) pendingStates.delete(key)
  }
  pendingStates.set(stateValue, now + 10 * 60000)
  const url =
    'https://accounts.feishu.cn/open-apis/authen/v1/authorize?' +
    queryString({
      client_id: appId,
      redirect_uri: redirect,
      code_challenge_method: undefined,
      scope: 'task:task:read task:task:write task:tasklist:read task:tasklist:write contact:user.base:readonly',
      state: stateValue,
    }).slice(1)
  res.writeHead(302, { Location: url, 'Cache-Control': 'no-store' })
  res.end()
}

async function handleOauthCallback(req, res, url) {
  const code = url.searchParams.get('code') || ''
  const stateValue = url.searchParams.get('state') || ''
  const expires = pendingStates.get(stateValue)
  pendingStates.delete(stateValue)
  if (!code || !expires || Date.now() > expires) {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' })
    res.end('<meta charset="utf-8"><p>授权回调缺少有效的 code / state，请回面板重新点「个人授权」。</p>')
    return
  }
  try {
    const payload = await oauthToken({
      grant_type: 'authorization_code',
      code,
      redirect_uri: originOf(req) + CALLBACK_PATH,
    })
    let profile = null
    try {
      const info = await apiCall('/authen/v1/user_info', { token: payload.access_token })
      profile = info
    } catch {
      profile = null
    }
    await storeUserToken(payload, profile)
    // 身份从应用切到个人，聚合缓存里的旧视图必须作废。
    invalidateAggregate()
    res.writeHead(302, { Location: '/?_panel=feishu-tasks', 'Cache-Control': 'no-store' })
    res.end()
  } catch (error) {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' })
    res.end(
      '<meta charset="utf-8"><p>授权失败：' +
        String((error && error.message) || error).replace(/[<>]/g, '') +
        '</p><p>检查开发者后台「安全设置 → 重定向 URL」是否加了 ' +
        originOf(req) +
        CALLBACK_PATH +
        '</p>',
    )
  }
}

async function handleLogout(req, res) {
  if (req.method !== 'POST') return json(res, 405, { ok: false, error: { code: 'method', message: '登出请用 POST' } })
  if (!sameOrigin(req)) return json(res, 403, { ok: false, error: { code: 'origin', message: '来源不匹配' } })
  await loadState()
  state.user = null
  await saveState()
  detailCache.clear()
  return json(res, 200, { ok: true })
}

async function handleListItem(req, res, guid) {
  if (!guid) return json(res, 400, { ok: false, error: { code: 'guid', message: '缺少清单 guid' } })
  if (!sameOrigin(req)) return json(res, 403, { ok: false, error: { code: 'origin', message: '来源不匹配' } })
  if (req.method === 'PATCH') {
    const body = await readBody(req)
    const tasklist = await updateTasklist(guid, body.name)
    return json(res, 200, { ok: true, tasklist: { guid: tasklist.guid, name: tasklist.name } })
  }
  if (req.method === 'DELETE') {
    await deleteTasklist(guid)
    return json(res, 200, { ok: true })
  }
  return json(res, 405, { ok: false, error: { code: 'method', message: '不支持的方法' } })
}

async function handleListMembers(req, res, guid) {
  if (!guid) return json(res, 400, { ok: false, error: { code: 'guid', message: '缺少清单 guid' } })
  if (!sameOrigin(req)) return json(res, 403, { ok: false, error: { code: 'origin', message: '来源不匹配' } })
  const body = await readBody(req)
  const tasklist = await addMembers(guid, body.openIds || [])
  return json(res, 200, { ok: true, tasklist: { guid: tasklist.guid, name: tasklist.name } })
}

/* --------------------------------------------------------------- dispatcher */

/**
 * One prefix route covers every /api path. The prefix must NOT carry a
 * trailing slash: the web server matches `pathname === prefix || startsWith(prefix + '/')`,
 * so a trailing-slash prefix would only ever match itself.
 */
const ROUTE_PREFIX = ROUTE.replace(/\/+$/, '')

export function apply(ctx) {
  const logError = async (error) => {
    if (process.env.FEISHU_TASKS_DEBUG !== '1') return
    try {
      const { appendFileSync } = await import('node:fs')
      appendFileSync(
        path.join(HERE, '.error.log'),
        new Date().toISOString() + ' ' + (error && error.stack ? error.stack : String(error)) + '\n',
      )
    } catch {
      /* logging must never mask the response */
    }
  }

  const dispatch = async (req, res) => {
    const url = new URL(req.url || '/', 'http://localhost')
    const pathname = url.pathname.replace(/\/+$/, '')
    const guid = url.searchParams.get('guid') || ''
    // 任何写请求都先让聚合缓存失效，避免刚建/改完还看到旧列表。
    if (req.method !== 'GET') invalidateAggregate()
    try {
      if (pathname === ROUTE_PREFIX) {
        json(res, 200, { ok: true, service: 'feishu-tasks' })
        return
      }
      if (pathname === ROUTE + 'api/health') return json(res, 200, await handleHealth(req))
      if (pathname === ROUTE + 'api/oauth/start') return handleOauthStart(req, res)
      if (pathname === ROUTE + 'api/oauth/callback' || pathname === ROUTE + 'oauth/callback') {
        return handleOauthCallback(req, res, url)
      }
      if (pathname === ROUTE + 'api/oauth/logout') return handleLogout(req, res)
      if (pathname === ROUTE + 'api/lists') return handleLists(req, res)
      if (pathname === ROUTE + 'api/list') {
        if (req.method === 'POST') return handleLists(req, res)
        return handleListItem(req, res, guid)
      }
      if (pathname === ROUTE + 'api/list/members') return handleListMembers(req, res, guid)
      if (pathname === ROUTE + 'api/tasks') return handleTasks(req, res, url)
      if (pathname === ROUTE + 'api/task') return handleTaskItem(req, res, guid, '')
      if (pathname === ROUTE + 'api/task/complete') return handleTaskItem(req, res, guid, 'complete')
      if (pathname === ROUTE + 'api/stats') return handleStats(req, res, url)
      if (pathname === ROUTE + 'api/users') return handleUsers(req, res, url)
      json(res, 404, { ok: false, error: { code: 'not-found', message: '未知接口：' + pathname } })
    } catch (error) {
      await logError(error)
      fail(res, error)
    }
  }

  // Any error escaping dispatch (including one thrown while writing the error
  // response) still has to produce a JSON body instead of the carrier's bare 400.
  const handler = (req, res) => {
    dispatch(req, res).catch(async (error) => {
      await logError(error)
      try {
        if (!res.headersSent) {
          json(res, 200, { ok: false, error: { code: 'internal', message: String((error && error.message) || error) } })
        } else {
          res.end()
        }
      } catch {
        try {
          res.destroy()
        } catch {
          /* socket already gone */
        }
      }
    })
  }

  ctx.effect(
    () => ctx.webServer.register({ kind: 'prefix', path: ROUTE_PREFIX, handler }),
    'feishu-tasks-routes',
  )
}
