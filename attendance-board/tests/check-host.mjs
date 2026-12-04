import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

import { buildMatrix, buildShareRecords, readEnvFile } from '../index.js';

const check = (label, condition, detail) => {
  if (!condition) throw new Error('FAILED: ' + label + (detail ? ' — ' + detail : ''));
  console.log('ok   ' + label);
};

const tasks = [
  {
    user_id: 'u1',
    employee_name: '甲',
    day: 20261102,
    records: [
      {
        check_in_record: { check_time: '1793667600', is_field: false },
        check_in_result: 'Normal',
        check_out_record: { check_time: '1793698800', is_field: false },
        check_out_result: 'Normal',
      },
    ],
  },
  {
    user_id: 'u1',
    employee_name: '甲',
    day: 20261103,
    records: [
      {
        check_in_record: { check_time: '1793754000', is_field: false },
        check_in_result: 'Late',
        check_out_record: null,
        check_out_result: 'Lack',
      },
    ],
  },
  {
    user_id: 'u2',
    employee_name: '乙',
    day: 20261102,
    records: [
      {
        check_in_record: null,
        check_in_result: 'Lack',
        check_out_record: null,
        check_out_result: 'Lack',
      },
    ],
  },
];

const directory = new Map([
  ['u1', { name: '甲', department: '内容部门' }],
  ['u2', { name: '乙', department: '运营部门' }],
]);
const remedies = new Map([['u1|20261103', [{ workType: 2, time: '23:00' }]]]);
const approvals = new Map([['u2|20261102', {
  outs: [{ start: '2026-11-02 09:00:00', end: '2026-11-02 18:00:00' }],
  leaves: [],
  trips: [],
  overtime: [],
}], ['u1|20261102', {
  outs: [],
  leaves: [],
  trips: [],
  overtime: [{ start: '2026-11-02 18:00:00', end: '2026-11-02 21:00:00' }],
}]]);
const built = buildMatrix(tasks, { people: directory, remedies, approvals });
check('matrix has header rows plus one row per person', built.matrix.length === 4, String(built.matrix.length));
check('first header names the person column', built.matrix[0][0] === '姓名', String(built.matrix[0][0]));
check('first header carries the department column', built.matrix[0][1] === '部门', String(built.matrix[0][1]));
check('header carries the three block titles', built.matrix[0].includes('排班时间') && built.matrix[0].includes('打卡时间') && built.matrix[0].includes('每日考勤结果'));
check('second header lists the days three times', built.matrix[1].filter((cell) => cell === '2026-11-02').length === 3, JSON.stringify(built.matrix[1]));
check('punch cell keeps the clock time', built.matrix[2][4].includes('09:00'), built.matrix[2][4]);
check('status cell keeps result labels', built.matrix[2][6].includes('正常') && built.matrix[2][7].includes('缺卡'), JSON.stringify(built.matrix[2]));
check('department reaches the row', built.matrix[2][1] === '内容部门', String(built.matrix[2][1]));
check('approved remedy becomes a day token', built.matrix[2][7].includes('补卡下班(23:00)'), JSON.stringify(built.matrix[2]));
check('approved outing becomes a day token', built.matrix[3][6].includes('外出(09:00-18:00)'), JSON.stringify(built.matrix[3]));
check('approved overtime becomes a day token', built.matrix[2][6].includes('加班(18:00-21:00)'), JSON.stringify(built.matrix[2]));
check('meta counts remedies and outings', built.meta.remedies === 1 && built.meta.outings === 1, JSON.stringify(built.meta));
check('meta reports the covered range', built.meta.from === '2026-11-02' && built.meta.to === '2026-11-03', JSON.stringify(built.meta));

/* feed the produced matrix through the Client parser and model builder */
const source = fs.readFileSync(new URL('../client.js', import.meta.url), 'utf8');
const sandbox = {
  window: { __ModuleLoader__: { load: () => {} }, localStorage: { getItem: () => null, setItem: () => {} }, setTimeout: () => 0 },
  TextDecoder, DecompressionStream, Blob, Response, console,
  URL: { createObjectURL: () => 'blob:x', revokeObjectURL: () => {} },
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(source, sandbox, { filename: 'client.js' });
const api = sandbox.__attendanceBoard;

const model = api.buildModel(built.matrix, { startTime: '09:00', endTime: '18:00', minDailyHours: 4, deriveLate: false, today: '2026-12-31' });
check('client model reads people from the live matrix', model.people.length === 2, String(model.people.length));
const jia = model.people.find((person) => person.name === '甲');
check('late day recorded', jia.late === 1, String(jia.late));
check('missing clock-out recorded', jia.missing === 1, String(jia.missing));
check('punches parsed per day', jia.days[0].punches.length === 2, String(jia.days[0].punches.length));
check('department reaches the model', jia.department === '内容部门', jia.department);
check('approved remedy day counts as attendance', jia.presentDays === 2, String(jia.presentDays));
check('remedy counted on the person', jia.remedies === 1, String(jia.remedies));
check('overtime extends the worked hours', Math.round(jia.days[0].hours) === 12, String(jia.days[0].hours));

const yi = model.people.find((person) => person.name === '乙');
check('approved outing covers the day', yi.presentDays === 1, String(yi.presentDays));
check('outing hours counted', yi.days[0].hours >= 8.9, String(yi.days[0].hours));

const shareRow = buildShareRecords([
  {
    name: '甲',
    department: '内容部门',
    present: 9,
    absence: 1,
    hours: 54.2,
    rate: 0.9,
    missing: 2,
    remedies: 1,
    outing: 3,
    leave: 0.5,
  },
], '2026-10-18 ~ 2026-10-31')[0];
check('share record maps the person fields', shareRow['姓名'] === '甲' && shareRow['部门'] === '内容部门', JSON.stringify(shareRow));
check('share record formats rate as a percentage', shareRow['出勤率'] === '90%', shareRow['出勤率']);
check('share record keeps the range label', shareRow['统计区间'] === '2026-10-18 ~ 2026-10-31', shareRow['统计区间']);
check('share record clamps junk numbers', buildShareRecords([{ name: '乙', present: 'x', hours: NaN }], 'r')[0]['出勤天数'] === 0);

const envSample = 'A=1\n# comment\nB="two words"\nFEISHU_APP_ID=cli_x\n';
fs.mkdirSync(new URL('./tmp/', import.meta.url), { recursive: true });
const envPath = new URL('./tmp/env.sample', import.meta.url);
fs.writeFileSync(envPath, envSample);
const parsedEnv = await readEnvFile(envPath);
check('env file parser keeps quoted values', parsedEnv.B === 'two words', parsedEnv.B);
check('env file parser skips comments', parsedEnv['# comment'] === undefined);
fs.rmSync(new URL('./tmp/', import.meta.url), { recursive: true, force: true });

assert.ok(true);
console.log('\nall host checks passed');
