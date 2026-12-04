import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync(new URL('../client.js', import.meta.url), 'utf8');

const captured = {};
const sandbox = {
  window: {
    __ModuleLoader__: {
      load: (definition) => { captured.definition = definition; },
    },
    localStorage: { getItem: () => null, setItem: () => {} },
    setTimeout: () => 0,
  },
  TextDecoder,
  DecompressionStream,
  Blob,
  Response,
  console,
  URL: { createObjectURL: () => 'blob:x', revokeObjectURL: () => {} },
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(source, sandbox, { filename: 'client.js' });

const api = sandbox.__attendanceBoard;
if (!api) throw new Error('module did not expose its API');
if (!captured.definition || captured.definition.id !== '@local/attendance-board') {
  throw new Error('module did not register itself with the loader');
}

const check = (label, condition, detail) => {
  if (!condition) throw new Error('FAILED: ' + label + (detail ? ' — ' + detail : ''));
  console.log('ok   ' + label);
};

/* xlsx fixture in the Feishu monthly-summary layout */
const fixture = new URL('./fixtures/sample.xlsx', import.meta.url);
const bytes = new Uint8Array(fs.readFileSync(fixture));
const parsed = await api.parseXlsx(bytes);
check('xlsx parsed to a sheet matrix', parsed.matrix.length === 5, 'rows=' + parsed.matrix.length);
check('group header row preserved', parsed.matrix[0][0] === '姓名', JSON.stringify(parsed.matrix[0].slice(0, 2)));

const model = api.buildModel(parsed.matrix, { startTime: '09:00', endTime: '18:00', deriveLate: false, today: '2026-12-31' });
check('people counted', model.people.length === 3, String(model.people.length));
check('unique dates merged from both blocks', model.dates.length === 4, JSON.stringify(model.dates.map((d) => d.monthDay)));
check('report order kept', model.people[0].name === '甲', model.people[0].name);
check('workdays computed', model.workdays === 3, String(model.workdays));

const byName = Object.fromEntries(model.people.map((p) => [p.name, p]));
const jia = byName['甲'];
check('missing punch counted per token', jia.missing === 1, String(jia.missing));
check('not-clocked day counted separately', jia.notClocked === 1, String(jia.notClocked));
check('only days reaching the minimum hours count as attendance', jia.presentDays === 2, String(jia.presentDays));
check('weekend attendance stays out of the rate numerator', jia.presentWorkdays === 1, String(jia.presentWorkdays));
check('short days tracked', jia.shortDays === 0, String(jia.shortDays));
check('absence days use workday attendance', jia.absenceDays === 2, String(jia.absenceDays));
check('rate never exceeds 100%', model.people.every((p) => p.rate == null || p.rate <= 1));
check('expected hours read from report', jia.expectedHours === 43.8, String(jia.expectedHours));
check('actual hours read from report', jia.actualHours === 10.8, String(jia.actualHours));
check('issue days aggregated', jia.abnormalDays === 2, String(jia.abnormalDays));

const yi = byName['乙'];
check('missing first punch only', yi.missing === 1 && yi.notClocked === 0, yi.missing + '/' + yi.notClocked);

const bing = byName['丙'];
check('specific half-day leave wins over the summary token', bing.leaveDays === 0.5, String(bing.leaveDays));
check('missing punches across days', bing.missing === 5, String(bing.missing));
check('a lone punch is below the minimum and not attendance', bing.presentDays === 0, String(bing.presentDays));
check('report work-day total kept alongside derived days', bing.workDaysReport === 2, String(bing.workDaysReport));

const totalMissing = model.stats.missing;
check('aggregate missing', totalMissing === model.people.reduce((sum, p) => sum + p.missing, 0), String(totalMissing));
check('abnormal people counted', model.stats.abnormalPeople === model.people.filter((p) => p.abnormalDays > 0).length, String(model.stats.abnormalPeople));
check('every rate is finite', model.people.every((p) => p.rate == null || Number.isFinite(p.rate)));
check('every generated day has a token list', model.people.every((p) => p.days.every((d) => Array.isArray(d.tokens))));

/* derived late/early on a punch-only report */
const punchOnly = [
  ['姓名', '2026-11-02', '2026-11-03'],
  ['甲', '08:50,18:10', '09:40,17:20'],
  ['乙', '09:00,12:00', ''],
];
const derived = api.buildModel(punchOnly, { startTime: '09:00', endTime: '18:00', minDailyHours: 4, deriveLate: true, today: '2026-12-31' });
check('punch-only report builds', derived.people.length === 2, String(derived.people.length));
check('late detected from punch', derived.people[0].late === 1, String(derived.people[0].late));
check('early detected from punch', derived.people[0].early === 1, String(derived.people[0].early));
check('a three-hour day is below the minimum', derived.people[1].presentDays === 0, String(derived.people[1].presentDays));

/* csv path */
const csv = '姓名,应出勤时长(小时),实际出勤时长(小时),2026-11-01,2026-11-02\n丙,16,8,09:00,09:05\n';
const csvParsed = api.parseDelimited(csv);
const csvModel = api.buildModel(csvParsed.matrix, { startTime: '09:00', endTime: '18:00', deriveLate: true, today: '2026-12-31' });
check('csv report builds', csvModel.people.length === 1 && csvModel.dates.length === 2, JSON.stringify(csvModel.dates.length));

/* an approved make-up punch and an approved outing both rescue the day */
const applied = [
  ['姓名', '2026-11-02', '2026-11-03', '2026-11-02', '2026-11-03'],
  ['甲', '09:00', '-', '正常(09:00),缺卡(-)', '补卡下班(23:00)'],
];
const appliedModel = api.buildModel(applied, { minDailyHours: 4, today: '2026-12-31' });
const jia2 = appliedModel.people[0];
check('make-up punch day counts as attendance', jia2.presentDays === 1, String(jia2.presentDays));
check('make-up punch counted', jia2.remedies === 1, String(jia2.remedies));

const outingReport = [
  ['姓名', '2026-11-02'],
  ['乙', '外出(09:00-18:00)'],
];
const outingModel = api.buildModel(outingReport, { minDailyHours: 4, today: '2026-12-31' });
const yi2 = outingModel.people[0];
check('approved outing counts as attendance', yi2.presentDays === 1, String(yi2.presentDays));
check('outing interval becomes worked hours', Math.round(yi2.days[0].hours) === 9, String(yi2.days[0].hours));

/* overtime and outing intervals merge with the punch window */
const overtimeReport = [
  ['姓名', '2026-11-02', '2026-11-02'],
  ['甲', '09:00,17:00', '加班(17:00-21:00)'],
];
const overtimeModel = api.buildModel(overtimeReport, { minDailyHours: 4, today: '2026-12-31' });
check('overtime extends worked hours', Math.round(overtimeModel.people[0].days[0].hours) === 12, String(overtimeModel.people[0].days[0].hours));

const overlapReport = [
  ['姓名', '2026-11-02', '2026-11-02'],
  ['乙', '09:00,18:00', '外出(14:00-21:00)'],
];
const overlapModel = api.buildModel(overlapReport, { minDailyHours: 4, today: '2026-12-31' });
check('overlapping outing is not double counted', Math.round(overlapModel.people[0].days[0].hours) === 12, String(overlapModel.people[0].days[0].hours));

/* the roster decides workdays; Sunday starts at the configured time */
const scheduleReport = [
  ['姓名', '排班时间', '', '打卡时间', '', '每日考勤结果', ''],
  ['', '2026-11-01', '2026-11-08', '2026-11-01', '2026-11-08', '2026-11-01', '2026-11-08'],
  ['甲', '09:00-23:57', '09:00-23:57', '14:05,22:10', '14:10,22:05', '正常(14:05),正常(22:10)', '正常(14:10),正常(22:05)'],
];
const scheduleModel = api.buildModel(scheduleReport, { today: '2026-12-31', sundayStart: '14:00' });
const schedulePerson = scheduleModel.people[0];
check('roster days become workdays (including Sundays)', schedulePerson.workdays === 2, String(schedulePerson.workdays));
check('Sunday shift starts at the configured time', schedulePerson.days[0].shiftStart === 14 * 60, String(schedulePerson.days[0].shiftStart));
check('both Sundays count as attendance', schedulePerson.presentWorkdays === 2, String(schedulePerson.presentWorkdays));
check('scheduled days produce a 100% rate', schedulePerson.rate === 1, String(schedulePerson.rate));

const restReport = [
  ['姓名', '排班时间', '', '打卡时间', '', '每日考勤结果', ''],
  ['', '2026-11-07', '2026-11-08', '2026-11-07', '2026-11-08', '2026-11-07', '2026-11-08'],
  ['乙', '04:00-04:00', '09:00-23:57', '-', '14:00,22:00', '无需打卡(-),无需打卡(-)', '正常(14:00),正常(22:00)'],
];
const restModel = api.buildModel(restReport, { today: '2026-12-31' });
check('a zero-length shift is a rest day', restModel.people[0].workdays === 1, String(restModel.people[0].workdays));

/* a clock-out after midnight is credited only up to the cutoff */
const crossDayReport = [
  ['姓名', '2026-11-02'],
  ['甲', '20:10,02:30'],
];
const crossDayModel = api.buildModel(crossDayReport, { today: '2026-12-31', crossDayEnd: '01:00' });
check('cross-day punch is clamped at the cutoff', Math.round(crossDayModel.people[0].days[0].hours * 10) / 10 === 4.8, String(crossDayModel.people[0].days[0].hours));
check('cross-day punch is flagged as an anomaly', crossDayModel.people[0].abnormalDays === 1 && crossDayModel.people[0].crossDayDays === 1, String(crossDayModel.people[0].abnormalDays));
const crossDayLater = api.buildModel(crossDayReport, { today: '2026-12-31', crossDayEnd: '03:00' });
check('a later cutoff credits more hours', Math.round(crossDayLater.people[0].days[0].hours * 10) / 10 === 6.3, String(crossDayLater.people[0].days[0].hours));

const scheduled = [
  ['姓名', '2026-11-03', '2026-11-20'],
  ['甲', '09:00,18:00', '-'],
];
const scheduledModel = api.buildModel(scheduled, { minDailyHours: 4, today: '2026-11-10' });
check('future days are dropped from the board', scheduledModel.dates.length === 1, String(scheduledModel.dates.length));
check('future days do not create absences', scheduledModel.people[0].absenceDays === 0, String(scheduledModel.people[0].absenceDays));
check('future days do not appear in the detail', scheduledModel.people[0].days.length === 1, String(scheduledModel.people[0].days.length));

let futureOnly = '';
try {
  api.buildModel([['姓名', '2026-12-01'], ['甲', '09:00']], { today: '2026-11-10' });
} catch (err) {
  futureOnly = err.message;
}
check('a fully future range reports a clear code', futureOnly === 'ATT_FUTURE_ONLY', futureOnly);

/* malformed inputs produce named errors */
let noDateError = '';
try {
  api.buildModel([['姓名', '备注'], ['丁', 'x']], {});
} catch (err) {
  noDateError = err.message;
}
check('missing date columns report a clear code', noDateError === 'ATT_NO_DATES', noDateError);

let noNameError = '';
try {
  api.buildModel([['A', 'B'], ['1', '2']], {});
} catch (err) {
  noNameError = err.message;
}
check('missing name column reports a clear code', noNameError === 'ATT_NO_NAME', noNameError);

console.log('\n--- summary ---');
console.log('people', model.people.length, '| days', model.dates.length, '| missing', model.stats.missing,
  '| notClocked', model.stats.notClocked, '| leave', model.stats.leaveDays, '| avgRate', Math.round(model.stats.avgRate * 100) + '%');
for (const person of model.people) {
  console.log(
    person.name.padEnd(8, '　'),
    'present=' + person.presentDays,
    'hours=' + person.actualHours + '/' + person.expectedHours,
    'rate=' + (person.rate == null ? '—' : Math.round(person.rate * 100) + '%'),
    'missing=' + person.missing,
    'notClocked=' + person.notClocked,
    'leave=' + person.leaveDays,
    'outing=' + person.outing,
    'abnormalDays=' + person.abnormalDays,
  );
}
console.log('\nall checks passed');
