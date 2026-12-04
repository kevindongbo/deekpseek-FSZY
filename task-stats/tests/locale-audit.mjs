// Static locale / hardcoded-copy audit for task-stats/client.js (read-only).
// Usage: <node> D:\deepseek工作\task-stats\tests\locale-audit.mjs
// Writes _locale-report.json next to this file.
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const src = fs.readFileSync(path.join(HERE, '..', 'client.js'), 'utf8')

const used = new Set()
for (const m of src.matchAll(/\bt\('([^']+)'\)/g)) used.add(m[1])

function block(name) {
  const start = src.indexOf('var ' + name + ' = {')
  const end = src.indexOf('\n  };', start)
  return { start, end, text: src.slice(start, end + 4) }
}
const zhBlock = block('ZH')
const enBlock = block('EN')
function pairs(text) {
  const out = {}
  for (const m of text.matchAll(/'([^']+)':\s*'([^']*)'/g)) out[m[1]] = m[2]
  return out
}
const zh = pairs(zhBlock.text)
const en = pairs(enBlock.text)
const usedArr = [...used].sort()

// placeholder tokens used vs declared
const placeholders = {}
for (const [k, v] of Object.entries(en)) {
  const tokens = [...v.matchAll(/\{(\w+)\}/g)].map((m) => m[1])
  if (tokens.length) placeholders[k] = tokens
}
const replacementCalls = [...src.matchAll(/\.replace\('\{(\w+)\}'/g)].map((m) => m[1])

// Hardcoded CJK string literals outside the two locale maps (comments ignored)
function stripComments(text) {
  return text.replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ' ')).replace(/(^|[^:])\/\/[^\n]*/g, '$1')
}
function cjkOutside() {
  const lines = src.split('\n')
  const lineOf = (idx) => src.slice(0, idx).split('\n').length
  const zhRange = [lineOf(zhBlock.start), lineOf(zhBlock.end)]
  const enRange = [lineOf(enBlock.start), lineOf(enBlock.end)]
  const hits = []
  lines.forEach((line, i) => {
    const lineNo = i + 1
    if ((lineNo >= zhRange[0] && lineNo <= zhRange[1]) || (lineNo >= enRange[0] && lineNo <= enRange[1])) return
    const code = stripComments(line)
    for (const m of code.matchAll(/(['"`])((?:(?!\1).)*[\u4e00-\u9fff](?:(?!\1).)*)\1/g)) {
      hits.push({ line: lineNo, literal: m[2], sourceLine: line.trim() })
    }
  })
  return hits
}

// Show how the trend x-label is derived from the REAL server labels:
// server returns e.g. "2026年11"; client does label.slice(5) + t('unit.monthSuffix')
// (zh "月" / en "") and must render "11月" / "11" without a doubled 月.
const suffix = { zh: zh['unit.monthSuffix'], en: en['unit.monthSuffix'] }
let serverLabels = []
try {
  const res = await fetch('http://127.0.0.1:61970/plugins/task-stats/api/overview', { signal: AbortSignal.timeout(30000) })
  const body = await res.json()
  serverLabels = (body.trend || []).map((t) => t.label).filter(Boolean)
} catch (error) {
  console.log('trend label fetch failed: ' + (error && error.message))
}
const labelDemo = serverLabels.map((serverLabel) => {
  const sliced = serverLabel.slice(5)
  const zhRendered = sliced + suffix.zh
  const enRendered = sliced + suffix.en
  return {
    serverLabel, sliced, zhRendered, enRendered,
    c1Bug: zhRendered.includes('月月') || /[\u4e00-\u9fff]/.test(enRendered),
  }
})
const c1Green = labelDemo.length > 0 && labelDemo.every((x) => !x.c1Bug) && serverLabels.every((l) => !l.endsWith('月'))

const report = {
  usedKeys: usedArr.length,
  zhKeys: Object.keys(zh).length,
  enKeys: Object.keys(en).length,
  missingInZh: usedArr.filter((k) => !(k in zh)),
  missingInEn: usedArr.filter((k) => !(k in en)),
  enIdenticalToZh: Object.keys(en).filter((k) => en[k] === zh[k]),
  enWithCjk: Object.keys(en).filter((k) => /[\u4e00-\u9fff]/.test(en[k])),
  zhOnlyKeys: Object.keys(zh).filter((k) => !(k in en)),
  enOnlyKeys: Object.keys(en).filter((k) => !(k in zh)),
  unusedKeys: Object.keys(zh).filter((k) => !used.has(k)),
  placeholderKeys: placeholders,
  replacementTokensUsed: [...new Set(replacementCalls)],
  hardcodedCjkOutsideLocale: cjkOutside(),
  trendLabelDemo: labelDemo,
  c1Green,
}
fs.writeFileSync(path.join(HERE, '_locale-report.json'), JSON.stringify(report, null, 1), 'utf8')
console.log('used=' + usedArr.length + ' zh=' + report.zhKeys + ' en=' + report.enKeys)
console.log('missingZh=' + JSON.stringify(report.missingInZh) + ' missingEn=' + JSON.stringify(report.missingInEn))
console.log('hardcodedCjk=' + JSON.stringify(report.hardcodedCjkOutsideLocale))
console.log('trendLabel=' + JSON.stringify(labelDemo))
console.log('C1-GREEN=' + c1Green)
