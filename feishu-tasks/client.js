/**
 * Feishu task board — Client module.
 *
 * A left-sidebar panel that reads and writes Feishu Tasks through the Host half
 * (/plugins/feishu-tasks/api). Plain JavaScript, React comes from the module table.
 */
var __feishuTasks = (function () {
  'use strict';

  var NS = 'feishuTasks';
  var PREFIX = 'dsh-ft';
  var ROUTE = '/plugins/feishu-tasks/';
  var React = null;

  /* ---------------------------------------------------------------- locale */

  var ZH = {
    'meta.title': '飞书任务',
    'meta.description': '在侧边栏读写飞书任务：清单、任务、负责人、截止与完成情况。',
    'panel.title': '任务',
    'panel.subtitle': '读写飞书任务中心：清单、任务、负责人与逾期情况。',
    'action.refresh': '刷新',
    'action.create': '新建任务',
    'action.save': '保存',
    'action.cancel': '取消',
    'action.delete': '删除',
    'action.complete': '标记完成',
    'action.reopen': '重新打开',
    'action.newList': '新建清单',
    'action.rename': '重命名',
    'action.removeList': '删除清单',
    'action.authorize': '个人授权',
    'action.logout': '退出个人身份',
    'action.close': '关闭',
    'action.retry': '重试',
    'identity.app': '应用身份',
    'identity.user': '个人身份',
    'identity.hint.app': '现在看到的是应用可见的清单。做「个人授权」后能读到你自己的全部清单与任务。',
    'identity.hint.user': '已用个人身份读写，看到的就是你本人的任务中心。',
    'filter.all': '全部',
    'filter.todo': '进行中',
    'filter.overdue': '逾期',
    'filter.done': '已完成',
    'filter.search': '搜索任务标题',
    'filter.assignee': '全部负责人',
    'filter.range': '按时间筛选',
    'stat.total': '任务总数',
    'stat.doing': '进行中',
    'stat.overdue': '逾期未完成',
    'stat.done': '已完成',
    'stat.rate': '完成率',
    'col.list': '清单',
    'col.assignee': '负责人',
    'col.due': '截止',
    'col.status': '状态',
    'status.todo': '进行中',
    'status.done': '已完成',
    'status.overdue': '已逾期',
    'status.late': '逾期完成',
    'status.none': '未指派',
    'due.none': '无截止',
    'due.today': '今天',
    'due.tomorrow': '明天',
    'due.allDay': '全天',
    'list.all': '全部任务',
    'list.empty': '没有清单',
    'empty.title': '还没有任务',
    'empty.noList': '应用身份还看不到任何清单：点「个人授权」读你个人全部清单，或在飞书任务里把本应用加成清单成员；也可以先建一个清单。',
    'empty.desc': '换个筛选条件，或者新建一个任务。',
    'empty.listTitle': '这个清单还没有任务',
    'empty.listDesc': '在右上角「新建任务」里把任务放到这个清单。',
    'drawer.new': '新建任务',
    'drawer.detail': '任务详情',
    'field.summary': '标题',
    'field.summary.ph': '要做什么',
    'field.description': '描述',
    'field.description.ph': '补充背景、验收标准（可空）',
    'field.due': '截止时间',
    'field.dueAllDay': '全天',
    'field.assignee': '负责人',
    'field.assignee.ph': '输入 open_id（ou_ 开头）后回车添加',
    'field.list': '所属清单',
    'field.members': '已有成员',
    'field.none': '未指派',
    'hint.noList': '先建一个清单，任务才有地方放。',
    'hint.loading': '读取中…',
    'hint.saving': '保存中…',
    'hint.created': '任务已创建',
    'hint.saved': '已保存',
    'hint.deleted': '任务已删除',
    'hint.completed': '已标记完成',
    'hint.reopened': '已重新打开',
    'hint.listCreated': '清单已创建',
    'hint.listDeleted': '清单已删除',
    'hint.truncated': '任务太多，只显示了前一部分。',
    'error.title': '读不到任务',
    'error.permission': '缺少任务权限：在开放平台开通 task:task:read / task:task:write 后重新发布应用。',
    'error.oauth': '个人授权还没配置：开发者后台「安全设置 → 重定向 URL」里加上下面的回调地址。',
    'error.unknown': '接口返回了错误',
    'setup.title': '个人授权需要先配置回调地址',
    'setup.redirect': '重定向 URL',
    'setup.steps': '开放平台 → 你的应用 → 安全设置 → 重定向 URL，把上面的地址加进去；再去权限管理确认 task 相关权限。',
    'stats.people': '按人统计',
    'stats.peopleEmpty': '这段时间没有可统计的任务。',
    'stats.person': '负责人',
    'stats.rate': '完成率',
    'stats.onTime': '按时率',
    'delete.confirm': '删除这个任务？删除后飞书里也看不到了。',
    'deleteList.confirm': '删除这个清单？清单里的任务会一起删除。',
  };

  var EN = {
    'meta.title': 'Feishu Tasks',
    'meta.description': 'Read and write Feishu Tasks from the sidebar: lists, tasks, assignees, due dates and completion.',
    'panel.title': 'Tasks',
    'panel.subtitle': 'Read and write Feishu Tasks: lists, tasks, assignees and overdue items.',
    'action.refresh': 'Refresh',
    'action.create': 'New task',
    'action.save': 'Save',
    'action.cancel': 'Cancel',
    'action.delete': 'Delete',
    'action.complete': 'Mark done',
    'action.reopen': 'Reopen',
    'action.newList': 'New list',
    'action.rename': 'Rename',
    'action.removeList': 'Delete list',
    'action.authorize': 'Sign in',
    'action.logout': 'Sign out',
    'action.close': 'Close',
    'action.retry': 'Retry',
    'identity.app': 'App identity',
    'identity.user': 'Personal identity',
    'identity.hint.app': 'Showing tasklists the app can see. Sign in to read your own lists and tasks.',
    'identity.hint.user': 'Reading and writing as you.',
    'filter.all': 'All',
    'filter.todo': 'Open',
    'filter.overdue': 'Overdue',
    'filter.done': 'Done',
    'filter.search': 'Search task titles',
    'filter.assignee': 'Any assignee',
    'filter.range': 'Date range',
    'stat.total': 'Total',
    'stat.doing': 'Open',
    'stat.overdue': 'Overdue',
    'stat.done': 'Done',
    'stat.rate': 'Completion',
    'col.list': 'List',
    'col.assignee': 'Assignee',
    'col.due': 'Due',
    'col.status': 'Status',
    'status.todo': 'Open',
    'status.done': 'Done',
    'status.overdue': 'Overdue',
    'status.late': 'Done late',
    'status.none': 'Unassigned',
    'due.none': 'No due date',
    'due.today': 'Today',
    'due.tomorrow': 'Tomorrow',
    'due.allDay': 'All day',
    'list.all': 'All tasks',
    'list.empty': 'No lists',
    'empty.title': 'No tasks yet',
    'empty.noList': 'The app identity sees no tasklists yet: sign in to read your own lists, add this app as a list member in Feishu, or create a list here.',
    'empty.desc': 'Change the filters or create a task.',
    'empty.listTitle': 'This list is empty',
    'empty.listDesc': 'Use “New task” to put something in this list.',
    'drawer.new': 'New task',
    'drawer.detail': 'Task detail',
    'field.summary': 'Title',
    'field.summary.ph': 'What needs doing',
    'field.description': 'Description',
    'field.description.ph': 'Background or acceptance criteria (optional)',
    'field.due': 'Due',
    'field.dueAllDay': 'All day',
    'field.assignee': 'Assignee',
    'field.assignee.ph': 'Type an open_id (ou_…) and press Enter',
    'field.list': 'List',
    'field.members': 'Known people',
    'field.none': 'Unassigned',
    'hint.noList': 'Create a list first so tasks have a home.',
    'hint.loading': 'Loading…',
    'hint.saving': 'Saving…',
    'hint.created': 'Task created',
    'hint.saved': 'Saved',
    'hint.deleted': 'Task deleted',
    'hint.completed': 'Marked done',
    'hint.reopened': 'Reopened',
    'hint.listCreated': 'List created',
    'hint.listDeleted': 'List deleted',
    'hint.truncated': 'Too many tasks — only the first batch is shown.',
    'error.title': 'Cannot load tasks',
    'error.permission': 'Missing task scopes: enable task:task:read / task:task:write and release the app version.',
    'error.oauth': 'Personal sign-in needs a redirect URL registered in the developer console.',
    'error.unknown': 'The API returned an error',
    'setup.title': 'Register this redirect URL first',
    'setup.redirect': 'Redirect URL',
    'setup.steps': 'Developer console → your app → Security → Redirect URLs, add the address above; check the task scopes too.',
    'stats.people': 'Per person',
    'stats.peopleEmpty': 'Nothing to count in this range.',
    'stats.person': 'Assignee',
    'stats.rate': 'Done',
    'stats.onTime': 'On time',
    'delete.confirm': 'Delete this task? It disappears in Feishu too.',
    'deleteList.confirm': 'Delete this list? Its tasks are deleted with it.',
  };

  /* ------------------------------------------------------------------- css */

  function css() {
    var p = '.' + PREFIX;
    return [
      p + '-root{height:100%;min-height:100%;display:flex;overflow:hidden;background:var(--dsw-alias-bg-base);color:var(--dsw-alias-label-primary);font-size:13px;line-height:1.5;}',
      p + '-side{width:206px;flex:none;border-right:1px solid var(--dsw-alias-border-l1);display:flex;flex-direction:column;padding:12px 10px;gap:6px;overflow:auto;}',
      p + '-side-head{display:flex;align-items:center;justify-content:space-between;gap:6px;padding:0 4px 4px;font-size:11.5px;color:var(--dsw-alias-label-secondary);}',
      p + '-listitem{display:flex;align-items:center;gap:8px;height:32px;padding:0 9px;border-radius:8px;border:1px solid transparent;background:transparent;color:var(--dsw-alias-label-primary);font:inherit;font-size:12.5px;cursor:pointer;text-align:left;width:100%;}',
      p + '-listitem:hover{background:var(--dsw-alias-bg-layer-2);}',
      p + '-listitem.is-active{background:color-mix(in srgb,var(--dsw-alias-brand-primary) 10%,var(--dsw-alias-bg-layer-1));border-color:color-mix(in srgb,var(--dsw-alias-brand-primary) 32%,var(--dsw-alias-border-l1));color:var(--dsw-alias-brand-primary);}',
      p + '-listitem .' + PREFIX + '-listname{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
      p + '-main{flex:1;min-width:0;display:flex;overflow:hidden;}',
      p + '-col{flex:1;min-width:0;display:flex;flex-direction:column;overflow:hidden;}',
      p + '-head{display:flex;align-items:flex-start;gap:10px;padding:14px 18px 12px;border-bottom:1px solid var(--dsw-alias-border-l1);}',
      p + '-brand{width:36px;height:36px;border-radius:11px;flex:none;display:flex;align-items:center;justify-content:center;background:color-mix(in srgb,var(--dsw-alias-brand-primary) 12%,transparent);color:var(--dsw-alias-brand-primary);}',
      p + '-title{margin:0;font-size:15px;font-weight:600;}',
      p + '-subtitle{margin:2px 0 0;font-size:12px;color:var(--dsw-alias-label-secondary);}',
      p + '-head-actions{margin-left:auto;display:flex;align-items:center;gap:8px;flex-wrap:wrap;justify-content:flex-end;}',
      p + '-btn{display:inline-flex;align-items:center;gap:6px;height:30px;padding:0 11px;border-radius:8px;border:1px solid var(--dsw-alias-border-l1);background:var(--dsw-alias-bg-layer-1);color:var(--dsw-alias-label-primary);font:inherit;font-size:12.5px;cursor:pointer;transition:background .12s ease,border-color .12s ease;}',
      p + '-btn:hover:not(:disabled){background:var(--dsw-alias-bg-layer-2);border-color:var(--dsw-alias-border-l2);}',
      p + '-btn:disabled{opacity:.55;cursor:not-allowed;}',
      p + '-btn:focus-visible{outline:2px solid color-mix(in srgb,var(--dsw-alias-brand-primary) 55%,transparent);outline-offset:1px;}',
      p + '-btn.is-primary{color:var(--dsw-alias-brand-primary);border-color:color-mix(in srgb,var(--dsw-alias-brand-primary) 42%,var(--dsw-alias-border-l1));background:color-mix(in srgb,var(--dsw-alias-brand-primary) 9%,var(--dsw-alias-bg-layer-1));}',
      p + '-btn.is-danger{color:var(--dsw-alias-state-error-primary);border-color:color-mix(in srgb,var(--dsw-alias-state-error-primary) 38%,var(--dsw-alias-border-l1));}',
      p + '-chip{display:inline-flex;align-items:center;gap:5px;height:24px;padding:0 9px;border-radius:999px;border:1px solid var(--dsw-alias-border-l1);background:var(--dsw-alias-bg-layer-2);font-size:11.5px;color:var(--dsw-alias-label-secondary);}',
      p + '-chip.is-user{color:var(--dsw-alias-brand-primary);border-color:color-mix(in srgb,var(--dsw-alias-brand-primary) 34%,var(--dsw-alias-border-l1));background:color-mix(in srgb,var(--dsw-alias-brand-primary) 9%,transparent);}',
      p + '-body{flex:1;min-height:0;overflow:auto;padding:14px 18px 22px;}',
      p + '-stats{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:9px;margin-bottom:12px;}',
      p + '-stat{border:1px solid var(--dsw-alias-border-l1);background:var(--dsw-alias-bg-layer-1);border-radius:11px;padding:8px 10px;}',
      p + '-stat-label{font-size:11px;color:var(--dsw-alias-label-secondary);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}',
      p + '-stat-value{font-size:19px;font-weight:600;font-variant-numeric:tabular-nums;margin-top:1px;}',
      p + '-stat-value.is-bad{color:var(--dsw-alias-state-error-primary);}',
      p + '-stat-value.is-good{color:var(--dsw-alias-state-success-primary);}',
      p + '-toolbar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px;}',
      p + '-seg{display:inline-flex;padding:2px;border-radius:9px;background:var(--dsw-alias-bg-layer-2);border:1px solid var(--dsw-alias-border-l1);}',
      p + '-seg button{height:26px;padding:0 10px;border:none;border-radius:7px;background:transparent;color:var(--dsw-alias-label-secondary);font:inherit;font-size:12px;cursor:pointer;}',
      p + '-seg button.is-active{background:var(--dsw-alias-bg-base);color:var(--dsw-alias-label-primary);box-shadow:0 1px 2px rgba(0,0,0,.08);}',
      p + '-input{height:30px;padding:0 9px;border-radius:7px;border:1px solid var(--dsw-alias-border-l1);background:var(--dsw-alias-bg-base);color:var(--dsw-alias-label-primary);font:inherit;font-size:12.5px;min-width:0;box-sizing:border-box;}',
      p + '-input:focus-visible{outline:2px solid color-mix(in srgb,var(--dsw-alias-brand-primary) 45%,transparent);outline-offset:0;border-color:var(--dsw-alias-brand-primary);}',
      p + '-search{width:190px;padding-left:28px;background-image:none;}',
      p + '-searchwrap{position:relative;display:inline-flex;align-items:center;}',
      p + '-searchwrap svg{position:absolute;left:8px;color:var(--dsw-alias-label-secondary);pointer-events:none;}',
      p + '-task{display:flex;align-items:flex-start;gap:10px;padding:10px 12px;border:1px solid var(--dsw-alias-border-l1);background:var(--dsw-alias-bg-layer-1);border-radius:10px;margin-bottom:7px;cursor:pointer;transition:border-color .12s ease,background .12s ease;}',
      p + '-task:hover{border-color:var(--dsw-alias-border-l2);}',
      p + '-task.is-active{border-color:color-mix(in srgb,var(--dsw-alias-brand-primary) 48%,var(--dsw-alias-border-l1));background:color-mix(in srgb,var(--dsw-alias-brand-primary) 5%,var(--dsw-alias-bg-layer-1));}',
      p + '-check{width:17px;height:17px;flex:none;margin-top:2px;border-radius:50%;border:1.5px solid var(--dsw-alias-border-l2);background:transparent;display:flex;align-items:center;justify-content:center;cursor:pointer;padding:0;color:transparent;}',
      p + '-check:hover{border-color:var(--dsw-alias-brand-primary);color:color-mix(in srgb,var(--dsw-alias-brand-primary) 55%,transparent);}',
      p + '-check.is-done{background:var(--dsw-alias-state-success-primary);border-color:var(--dsw-alias-state-success-primary);color:var(--dsw-alias-bg-base);}',
      p + '-task-main{flex:1;min-width:0;}',
      p + '-task-title{font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
      p + '-task.is-done .' + PREFIX + '-task-title{color:var(--dsw-alias-label-secondary);text-decoration:line-through;}',
      p + '-task-meta{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:3px;font-size:11px;color:var(--dsw-alias-label-secondary);}',
      p + '-meta-inline{display:flex;align-items:center;gap:4px;}',
      p + '-tag{display:inline-flex;align-items:center;height:18px;padding:0 6px;border-radius:5px;font-size:10.5px;background:color-mix(in srgb,var(--dsw-alias-label-secondary) 11%,transparent);color:var(--dsw-alias-label-secondary);}',
      p + '-tag.is-overdue{background:color-mix(in srgb,var(--dsw-alias-state-error-primary) 13%,transparent);color:var(--dsw-alias-state-error-primary);}',
      p + '-tag.is-today{background:color-mix(in srgb,var(--dsw-alias-state-warn-primary) 14%,transparent);color:var(--dsw-alias-state-warn-primary);}',
      p + '-tag.is-done{background:color-mix(in srgb,var(--dsw-alias-state-success-primary) 12%,transparent);color:var(--dsw-alias-state-success-primary);}',
      p + '-task-right{flex:none;display:flex;align-items:center;gap:6px;font-size:11px;color:var(--dsw-alias-label-secondary);}',
      p + '-empty{border:1px dashed var(--dsw-alias-border-l2);border-radius:12px;padding:38px 20px;text-align:center;color:var(--dsw-alias-label-secondary);font-size:12.5px;}',
      p + '-empty b{display:block;color:var(--dsw-alias-label-primary);font-size:13px;margin-bottom:3px;}',
      p + '-error{border:1px solid color-mix(in srgb,var(--dsw-alias-state-error-primary) 40%,var(--dsw-alias-border-l1));background:color-mix(in srgb,var(--dsw-alias-state-error-primary) 7%,var(--dsw-alias-bg-layer-1));border-radius:11px;padding:12px 14px;margin-bottom:12px;}',
      p + '-error-title{font-size:12.5px;font-weight:500;color:var(--dsw-alias-state-error-primary);margin-bottom:3px;}',
      p + '-error-detail{font-size:12px;color:var(--dsw-alias-label-secondary);word-break:break-word;}',
      p + '-drawer{width:342px;flex:none;border-left:1px solid var(--dsw-alias-border-l1);display:flex;flex-direction:column;overflow:auto;padding:14px;gap:11px;background:var(--dsw-alias-bg-layer-1);}',
      p + '-drawer-head{display:flex;align-items:center;gap:8px;}',
      p + '-drawer-title{font-size:13px;font-weight:600;}',
      p + '-field{display:flex;flex-direction:column;gap:5px;}',
      p + '-field label{font-size:11.5px;color:var(--dsw-alias-label-secondary);}',
      p + '-textarea{min-height:76px;padding:7px 9px;border-radius:7px;border:1px solid var(--dsw-alias-border-l1);background:var(--dsw-alias-bg-base);color:var(--dsw-alias-label-primary);font:inherit;font-size:12.5px;resize:vertical;box-sizing:border-box;width:100%;}',
      p + '-textarea:focus-visible{outline:2px solid color-mix(in srgb,var(--dsw-alias-brand-primary) 45%,transparent);border-color:var(--dsw-alias-brand-primary);}',
      p + '-row{display:flex;align-items:center;gap:8px;}',
      p + '-row .' + PREFIX + '-input{flex:1;}',
      p + '-people{display:flex;flex-wrap:wrap;gap:5px;}',
      p + '-person{display:inline-flex;align-items:center;gap:5px;height:22px;padding:0 7px;border-radius:999px;background:color-mix(in srgb,var(--dsw-alias-brand-primary) 10%,transparent);color:var(--dsw-alias-brand-primary);font-size:11px;}',
      p + '-person button{border:none;background:transparent;color:inherit;cursor:pointer;padding:0;font-size:12px;line-height:1;}',
      p + '-foot{display:flex;align-items:center;gap:8px;margin-top:2px;}',
      p + '-foot .' + PREFIX + '-spacer{flex:1;}',
      p + '-msg{font-size:11.5px;color:var(--dsw-alias-label-secondary);}',
      p + '-msg.is-bad{color:var(--dsw-alias-state-error-primary);}',
      p + '-note{font-size:11.5px;color:var(--dsw-alias-label-secondary);background:var(--dsw-alias-bg-layer-2);border:1px solid var(--dsw-alias-border-l1);border-radius:9px;padding:8px 10px;line-height:1.5;}',
      p + '-note code{font-size:11px;word-break:break-all;color:var(--dsw-alias-label-primary);}',
      p + '-peopletable{width:100%;border-collapse:collapse;font-size:12px;}',
      p + '-peopletable th{text-align:left;font-weight:500;color:var(--dsw-alias-label-secondary);font-size:11px;padding:4px 6px;border-bottom:1px solid var(--dsw-alias-border-l1);}',
      p + '-peopletable td{padding:5px 6px;border-bottom:1px solid var(--dsw-alias-border-l1);}',
      p + '-peopletable td.num{text-align:right;font-variant-numeric:tabular-nums;}',
      p + '-scroll{max-height:210px;overflow:auto;}',
    ].join('\n');
  }

  /* ------------------------------------------------------------------- api */

  function request(path, options) {
    var init = options || {};
    init.headers = Object.assign({ 'Content-Type': 'application/json; charset=utf-8' }, init.headers || {});
    return fetch(ROUTE + path, init)
      .then(function (response) {
        return response.json().catch(function () {
          return { ok: false, error: { message: 'HTTP ' + response.status } };
        });
      })
      .then(function (body) {
        if (!body || body.ok === false) {
          var error = new Error((body && body.error && body.error.message) || 'request failed');
          error.detail = (body && body.error) || {};
          throw error;
        }
        return body;
      });
  }

  function getQuery(params) {
    var parts = [];
    Object.keys(params).forEach(function (key) {
      var value = params[key];
      if (value === undefined || value === null || value === '') return;
      parts.push(encodeURIComponent(key) + '=' + encodeURIComponent(String(value)));
    });
    return parts.length ? '?' + parts.join('&') : '';
  }

  /* ----------------------------------------------------------------- dates */

  function pad(n) {
    return n < 10 ? '0' + n : String(n);
  }

  function isoDay(ms) {
    var d = new Date(ms);
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }

  function dayStart(text) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(text || '').slice(0, 10));
    if (!m) return 0;
    return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), 0, 0, 0, 0).getTime();
  }

  function startOfToday() {
    var d = new Date();
    return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  }

  function dayLabel(ms, t) {
    if (!ms) return t('due.none');
    var diff = Math.round((new Date(ms).setHours(0, 0, 0, 0) - startOfToday()) / 86400000);
    if (diff === 0) return t('due.today');
    if (diff === 1) return t('due.tomorrow');
    var d = new Date(ms);
    var sameYear = d.getFullYear() === new Date().getFullYear();
    return (sameYear ? '' : d.getFullYear() + '-') + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }

  /* ----------------------------------------------------------------- icons */

  /** 侧边栏按组件渲染图标、传的是 { size } 对象；面板内部传数字。两种都接受。 */
  function iconSize(props, fallback) {
    if (typeof props === 'number') return props;
    if (props && typeof props.size === 'number' && props.size > 0) return props.size;
    return fallback;
  }

  function svg(size, children, viewBox) {
    // Slot owners call components with a props object ({ size, active }), while
    // in-page call sites pass a plain number. Normalize both, and pin the size
    // inline so a host stylesheet cannot stretch the icon.
    var resolved = size && typeof size === 'object' ? size.size : size;
    if (typeof resolved !== 'number' || !isFinite(resolved) || resolved <= 0) resolved = 18;
    return React.createElement(
      'svg',
      {
        width: resolved,
        height: resolved,
        viewBox: viewBox || '0 0 24 24',
        fill: 'none',
        stroke: 'currentColor',
        strokeWidth: 1.7,
        strokeLinecap: 'round',
        strokeLinejoin: 'round',
        'aria-hidden': 'true',
        style: {
          width: resolved + 'px',
          height: resolved + 'px',
          maxWidth: resolved + 'px',
          maxHeight: resolved + 'px',
          display: 'block',
          flex: 'none',
        },
      },
      children,
    );
  }

  function CheckIcon(props) { return svg(iconSize(props, 16), React.createElement('path', { d: 'M4 12.5l5 5L20 6.5' }));
  }
  function PlusIcon(props) { return svg(iconSize(props, 16), [React.createElement('path', { key: 'a', d: 'M12 5v14' }), React.createElement('path', { key: 'b', d: 'M5 12h14' })]);
  }
  function RefreshIcon(props) { return svg(iconSize(props, 15), React.createElement('path', { d: 'M20 11a8 8 0 1 0-2.6 6.4M20 5v6h-6' }));
  }
  function SearchIcon(props) { return svg(iconSize(props, 13), [React.createElement('circle', { key: 'c', cx: 11, cy: 11, r: 6.5 }), React.createElement('path', { key: 'l', d: 'M16 16l4 4' })]);
  }
  function CalendarIcon(props) { return svg(iconSize(props, 20), [
      React.createElement('rect', { key: 'r', x: 3.5, y: 5, width: 17, height: 15.5, rx: 2.5 }),
      React.createElement('path', { key: 'l1', d: 'M8 3v4M16 3v4M3.5 10h17' }),
    ]);
  }
  function TrashIcon(props) { return svg(iconSize(props, 15), React.createElement('path', { d: 'M4 7h16M9.5 7V5h5v2M6.5 7l1 13h9l1-13' }));
  }
  function UserIcon(props) { return svg(iconSize(props, 14), [React.createElement('circle', { key: 'c', cx: 12, cy: 8, r: 3.6 }), React.createElement('path', { key: 'p', d: 'M4.8 20c.7-3.6 3.6-5.6 7.2-5.6s6.5 2 7.2 5.6' })]);
  }
  function ListIcon(props) { return svg(iconSize(props, 15), React.createElement('path', { d: 'M8 6h12M8 12h12M8 18h12M3.5 6h.01M3.5 12h.01M3.5 18h.01' }));
  }
  function ClockIcon(props) { return svg(iconSize(props, 13), [React.createElement('circle', { key: 'c', cx: 12, cy: 12, r: 8 }), React.createElement('path', { key: 'p', d: 'M12 8v4.5l3 2' })]);
  }

  /* ------------------------------------------------------------------ page */

  function createPage(t, locale) {
    var h = React.createElement;
    var useState = React.useState;
    var useEffect = React.useEffect;
    var useMemo = React.useMemo;

    function useLocaleTick() {
      var pair = useState(0);
      useEffect(function () {
        var unsubscribe = null;
        try {
          unsubscribe = locale.subscribe(function () {
            pair[1](function (n) {
              return n + 1;
            });
          });
        } catch {
          /* locale without subscribe */
        }
        return function () {
          if (typeof unsubscribe === 'function') unsubscribe();
        };
      }, []);
    }

    function StatusTag(props) {
      var task = props.task;
      if (task.done) {
        if (task.lateDays > 0) {
          return h('span', { className: PREFIX + '-tag is-overdue' }, t('status.late') + ' +' + task.lateDays + 'd');
        }
        return h('span', { className: PREFIX + '-tag is-done' }, t('status.done'));
      }
      if (task.overdue) return h('span', { className: PREFIX + '-tag is-overdue' }, t('status.overdue'));
      return h('span', { className: PREFIX + '-tag' }, t('status.todo'));
    }

    function DueChip(props) {
      var task = props.task;
      if (!task.deadline) return h('span', { className: PREFIX + '-tag' }, t('due.none'));
      var isToday = new Date(task.deadline).setHours(0, 0, 0, 0) === startOfToday();
      var cls = PREFIX + '-tag' + (task.overdue ? ' is-overdue' : isToday ? ' is-today' : '');
      return h('span', { className: cls }, dayLabel(task.deadline, t) + (task.dueAllDay ? ' · ' + t('due.allDay') : ''));
    }

    function TaskRow(props) {
      var task = props.task;
      return h(
        'div',
        {
          className: PREFIX + '-task' + (task.done ? ' is-done' : '') + (props.active ? ' is-active' : ''),
          onClick: function () {
            props.onSelect(task);
          },
          role: 'button',
          tabIndex: 0,
          onKeyDown: function (event) {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault();
              props.onSelect(task);
            }
          },
        },
        h(
          'button',
          {
            className: PREFIX + '-check' + (task.done ? ' is-done' : ''),
            title: task.done ? t('action.reopen') : t('action.complete'),
            'aria-label': task.done ? t('action.reopen') : t('action.complete'),
            onClick: function (event) {
              event.stopPropagation();
              props.onToggle(task);
            },
          },
          task.done ? h(CheckIcon, { size: 11 }) : null,
        ),
        h(
          'div',
          { className: PREFIX + '-task-main' },
          h('div', { className: PREFIX + '-task-title' }, task.summary || '(无标题)'),
          h(
            'div',
            { className: PREFIX + '-task-meta' },
            h(DueChip, { task: task }),
            task.listNames && task.listNames.length
              ? h('span', { className: PREFIX + '-meta-inline' }, h(ListIcon, { size: 11 }), ' ' + task.listNames.join(' / '))
              : null,
            task.assignees && task.assignees.length
              ? h(
                  'span',
                  { className: PREFIX + '-meta-inline' },
                  h(UserIcon, { size: 11 }),
                  ' ' + task.assignees.map(function (a) { return a.name; }).join('、'),
                )
              : h('span', null, t('status.none')),
          ),
        ),
        h('div', { className: PREFIX + '-task-right' }, h(StatusTag, { task: task })),
      );
    }

    function PersonPicker(props) {
      var searchPair = useState([]);
      var results = searchPair[0];
      var setResults = searchPair[1];
      var queryPair = useState('');
      var query = queryPair[0];
      var setQuery = queryPair[1];
      var add = props.onAdd;
      var known = props.known || [];

      useEffect(function () {
        var q = query.trim();
        if (!q) {
          setResults([]);
          return undefined;
        }
        var timer = setTimeout(function () {
          request('api/users?q=' + encodeURIComponent(q))
            .then(function (body) {
              setResults(body.users || []);
            })
            .catch(function () {
              setResults([]);
            });
        }, 260);
        return function () {
          clearTimeout(timer);
        };
      }, [query]);

      function submit(event) {
        if (event.key !== 'Enter') return;
        event.preventDefault();
        var value = query.trim();
        if (!value) return;
        if (results.length) {
          add(results[0].id);
        } else if (/^ou_/.test(value)) {
          add(value);
        }
        setQuery('');
        setResults([]);
      }

      return h(
        'div',
        { className: PREFIX + '-field' },
        h('label', null, t('field.assignee')),
        h(
          'div',
          { className: PREFIX + '-people' },
          (props.value || []).map(function (id) {
            return h(
              'span',
              { className: PREFIX + '-person', key: id },
              id,
              h(
                'button',
                {
                  type: 'button',
                  title: t('action.delete'),
                  onClick: function () {
                    props.onRemove(id);
                  },
                },
                '×',
              ),
            );
          }),
        ),
        h('input', {
          className: PREFIX + '-input',
          placeholder: t('field.assignee.ph'),
          value: query,
          onChange: function (event) {
            setQuery(event.target.value);
          },
          onKeyDown: submit,
        }),
        known.length
          ? h(
              'div',
              { className: PREFIX + '-people' },
              known
                .filter(function (person) {
                  return (props.value || []).indexOf(person.id) < 0;
                })
                .slice(0, 8)
                .map(function (person) {
                  return h(
                    'button',
                    {
                      type: 'button',
                      className: PREFIX + '-tag',
                      key: person.id,
                      style: { cursor: 'pointer' },
                      onClick: function () {
                        add(person.id);
                      },
                    },
                    person.name || person.id,
                  );
                }),
            )
          : null,
        results.length
          ? h(
              'div',
              { className: PREFIX + '-people' },
              results.map(function (user) {
                return h(
                  'button',
                  {
                    type: 'button',
                    className: PREFIX + '-tag',
                    key: user.id,
                    style: { cursor: 'pointer' },
                    onClick: function () {
                      add(user.id);
                      setQuery('');
                      setResults([]);
                    },
                  },
                  user.name || user.id,
                );
              }),
            )
          : null,
      );
    }

    function Drawer(props) {
      var draftPair = useState(props.draft);
      var draft = draftPair[0];
      var setDraft = draftPair[1];
      var busyPair = useState(false);
      var busy = busyPair[0];
      var setBusy = busyPair[1];

      useEffect(function () {
        setDraft(props.draft);
      }, [props.draft]);

      function update(patch) {
        setDraft(function (prev) {
          return Object.assign({}, prev, patch);
        });
      }

      var isEdit = props.mode === 'edit';

      function submit() {
        if (!draft.summary || !draft.summary.trim() || busy) return;
        setBusy(true);
        var payload = {
          summary: draft.summary.trim(),
          description: draft.description || '',
          assignees: draft.assignees || [],
        };
        // 只改标题/描述时不要顺手把截止时间重写一遍：非全天任务会被压成当天 18:00。
        if (!isEdit || draft.dueDirty) {
          payload.due = draft.due || '';
          payload.dueAllDay = !!draft.dueAllDay;
        }
        var call = isEdit
          ? request('api/task?guid=' + encodeURIComponent(draft.guid), { method: 'PATCH', body: JSON.stringify(payload) })
          : request('api/tasks', {
              method: 'POST',
              body: JSON.stringify(Object.assign(payload, { tasklistGuid: draft.tasklistGuid || '' })),
            });
        call
          .then(function () {
            setBusy(false);
            props.onSaved(isEdit ? 'hint.saved' : 'hint.created');
          })
          .catch(function (error) {
            setBusy(false);
            props.onError(error);
          });
      }

      var known = props.known || [];

      return h(
        'aside',
        { className: PREFIX + '-drawer' },
        h(
          'div',
          { className: PREFIX + '-drawer-head' },
          h('div', { className: PREFIX + '-drawer-title' }, isEdit ? t('drawer.detail') : t('drawer.new')),
          h('div', { style: { flex: 1 } }),
          h(
            'button',
            {
              className: PREFIX + '-btn',
              onClick: props.onClose,
              type: 'button',
            },
            t('action.close'),
          ),
        ),
        h(
          'div',
          { className: PREFIX + '-field' },
          h('label', null, t('field.summary')),
          h('input', {
            className: PREFIX + '-input',
            placeholder: t('field.summary.ph'),
            value: draft.summary || '',
            autoFocus: true,
            onChange: function (event) {
              update({ summary: event.target.value });
            },
            onKeyDown: function (event) {
              if (event.key === 'Enter') submit();
            },
          }),
        ),
        h(
          'div',
          { className: PREFIX + '-field' },
          h('label', null, t('field.description')),
          h('textarea', {
            className: PREFIX + '-textarea',
            placeholder: t('field.description.ph'),
            value: draft.description || '',
            onChange: function (event) {
              update({ description: event.target.value });
            },
          }),
        ),
        h(
          'div',
          { className: PREFIX + '-field' },
          h('label', null, t('field.due')),
          h(
            'div',
            { className: PREFIX + '-row' },
            h('input', {
              className: PREFIX + '-input',
              type: 'date',
              value: draft.due || '',
              onChange: function (event) {
                update({ due: event.target.value, dueDirty: true });
              },
            }),
            h(
              'button',
              {
                type: 'button',
                className: PREFIX + '-btn' + (draft.dueAllDay ? ' is-primary' : ''),
                onClick: function () {
                  update({ dueAllDay: !draft.dueAllDay, dueDirty: true });
                },
              },
              t('field.dueAllDay'),
            ),
          ),
        ),
        h(PersonPicker, {
          value: draft.assignees || [],
          known: known,
          onAdd: function (id) {
            update({ assignees: (draft.assignees || []).concat([id]) });
          },
          onRemove: function (id) {
            update({
              assignees: (draft.assignees || []).filter(function (item) {
                return item !== id;
              }),
            });
          },
        }),
        props.lists && props.lists.length && !isEdit
          ? h(
              'div',
              { className: PREFIX + '-field' },
              h('label', null, t('field.list')),
              h(
                'select',
                {
                  className: PREFIX + '-input',
                  value: draft.tasklistGuid || '',
                  onChange: function (event) {
                    update({ tasklistGuid: event.target.value });
                  },
                },
                props.lists.map(function (list) {
                  return h('option', { key: list.guid, value: list.guid }, list.name);
                }),
              ),
            )
          : null,
        h(
          'div',
          { className: PREFIX + '-foot' },
          h(
            'button',
            {
              className: PREFIX + '-btn is-primary',
              disabled: busy || !(draft.summary || '').trim(),
              onClick: submit,
              type: 'button',
            },
            busy ? t('hint.saving') : t('action.save'),
          ),
          h('div', { className: PREFIX + '-spacer' }),
          isEdit
            ? h(
                'button',
                {
                  className: PREFIX + '-btn',
                  type: 'button',
                  onClick: function () {
                    props.onToggle(draft);
                  },
                },
                draft.done ? t('action.reopen') : t('action.complete'),
              )
            : null,
          isEdit
            ? h(
                'button',
                {
                  className: PREFIX + '-btn is-danger',
                  type: 'button',
                  onClick: function () {
                    if (window.confirm(t('delete.confirm'))) props.onDelete(draft);
                  },
                },
                t('action.delete'),
              )
            : null,
        ),
        isEdit && draft.url
          ? h(
              'a',
              { className: PREFIX + '-note', href: draft.url, target: '_blank', rel: 'noreferrer' },
              draft.url,
            )
          : null,
      );
    }

    function PeopleTable(props) {
      var rows = props.rows || [];
      if (!rows.length) return h('div', { className: PREFIX + '-note' }, t('stats.peopleEmpty'));
      return h(
        'div',
        { className: PREFIX + '-scroll' },
        h(
          'table',
          { className: PREFIX + '-peopletable' },
          h(
            'thead',
            null,
            h(
              'tr',
              null,
              h('th', null, t('stats.person')),
              h('th', { className: 'num' }, t('stat.total')),
              h('th', { className: 'num' }, t('stat.done')),
              h('th', { className: 'num' }, t('stat.overdue')),
              h('th', { className: 'num' }, t('stats.rate')),
              h('th', { className: 'num' }, t('stats.onTime')),
            ),
          ),
          h(
            'tbody',
            null,
            rows.map(function (row) {
              return h(
                'tr',
                { key: row.id },
                h('td', null, row.name),
                h('td', { className: 'num' }, row.total),
                h('td', { className: 'num' }, row.done),
                h('td', { className: 'num' }, row.overdue),
                h('td', { className: 'num' }, row.rate + '%'),
                h('td', { className: 'num' }, row.done ? (row.onTimeRate || 0) + '%' : '—'),
              );
            }),
          ),
        ),
      );
    }

    function TaskPage() {
      useLocaleTick();
      var healthPair = useState(null);
      var health = healthPair[0];
      var setHealth = healthPair[1];
      var listsPair = useState([]);
      var lists = listsPair[0];
      var setLists = listsPair[1];
      var listPair = useState('');
      var listGuid = listPair[0];
      var setListGuid = listPair[1];
      var statusPair = useState('all');
      var status = statusPair[0];
      var setStatus = statusPair[1];
      var searchPair = useState('');
      var search = searchPair[0];
      var setSearch = searchPair[1];
      var queryPair = useState('');
      var query = queryPair[0];
      var setQuery = queryPair[1];
      var assigneePair = useState('');
      var assignee = assigneePair[0];
      var setAssignee = assigneePair[1];
      var fromPair = useState('');
      var from = fromPair[0];
      var setFrom = fromPair[1];
      var toPair = useState('');
      var to = toPair[0];
      var setTo = toPair[1];
      var tasksPair = useState([]);
      var tasks = tasksPair[0];
      var setTasks = tasksPair[1];
      var statsPair = useState(null);
      var stats = statsPair[0];
      var setStats = statsPair[1];
      var loadingPair = useState(false);
      var loading = loadingPair[0];
      var setLoading = loadingPair[1];
      var errorPair = useState(null);
      var error = errorPair[0];
      var setError = errorPair[1];
      var messagePair = useState('');
      var message = messagePair[0];
      var setMessage = messagePair[1];
      var drawerPair = useState(null);
      var drawer = drawerPair[0];
      var setDrawer = drawerPair[1];
      var truncatedPair = useState(false);
      var truncated = truncatedPair[0];
      var setTruncated = truncatedPair[1];
      var tickPair = useState(0);
      var tick = tickPair[0];
      var setTick = tickPair[1];

      useEffect(function () {
        var timer = setTimeout(function () {
          setQuery(search.trim());
        }, 280);
        return function () {
          clearTimeout(timer);
        };
      }, [search]);

      useEffect(function () {
        setLoading(true);
        setError(null);
        var params = getQuery({
          tasklist: listGuid,
          status: status,
          q: query,
          assignee: assignee,
          from: from,
          to: to,
          limit: 400,
        });
        Promise.all([
          request('api/health'),
          request('api/lists'),
          request('api/tasks' + params),
          request('api/stats' + getQuery({ tasklist: listGuid, from: from, to: to })),
        ])
          .then(function (result) {
            setHealth(result[0]);
            setLists(result[1].lists || []);
            setTasks(result[2].tasks || []);
            setTruncated(!!result[2].truncated);
            setStats(result[3]);
            setLoading(false);
          })
          .catch(function (err) {
            setLoading(false);
            setError(err);
          });
      }, [listGuid, status, query, assignee, from, to, tick]);

      var known = useMemo(
        function () {
          var seen = {};
          var people = [];
          tasks.forEach(function (task) {
            (task.assignees || []).forEach(function (person) {
              if (!person.id || seen[person.id] || person.type === 'app') return;
              seen[person.id] = true;
              people.push({ id: person.id, name: person.name });
            });
          });
          return people;
        },
        [tasks],
      );

      function reload(note) {
        if (note) setMessage(note);
        setTick(function (n) {
          return n + 1;
        });
      }

      function toggleTask(task) {
        request('api/task/complete?guid=' + encodeURIComponent(task.guid), {
          method: 'POST',
          body: JSON.stringify({ completed: !task.done }),
        })
          .then(function () {
            reload(task.done ? 'hint.reopened' : 'hint.completed');
            if (drawer && drawer.guid === task.guid) setDrawer(null);
          })
          .catch(function (err) {
            setError(err);
          });
      }

      function openTask(task) {
        setDrawer({
          mode: 'edit',
          draft: {
            guid: task.guid,
            summary: task.summary,
            description: task.description,
            due: task.dueText || '',
            dueAllDay: task.dueAllDay,
            dueDirty: false,
            assignees: (task.assignees || []).filter(function (a) { return a.type !== 'app'; }).map(function (a) { return a.id; }),
            done: task.done,
            url: task.url,
          },
        });
      }

      function openCreate() {
        setDrawer({
          mode: 'create',
          draft: {
            summary: '',
            description: '',
            due: isoDay(Date.now()),
            dueAllDay: true,
            assignees: [],
            tasklistGuid: listGuid || (lists[0] && lists[0].guid) || '',
          },
        });
      }

      function deleteTask(draft) {
        request('api/task?guid=' + encodeURIComponent(draft.guid), { method: 'DELETE' })
          .then(function () {
            setDrawer(null);
            reload('hint.deleted');
          })
          .catch(function (err) {
            setError(err);
          });
      }

      function createList() {
        var name = window.prompt(t('action.newList'), '');
        if (!name || !name.trim()) return;
        request('api/list', { method: 'POST', body: JSON.stringify({ name: name.trim() }) })
          .then(function (body) {
            setListGuid(body.tasklist.guid);
            reload('hint.listCreated');
          })
          .catch(function (err) {
            setError(err);
          });
      }

      function removeList() {
        if (!listGuid) return;
        if (!window.confirm(t('deleteList.confirm'))) return;
        request('api/list?guid=' + encodeURIComponent(listGuid), { method: 'DELETE' })
          .then(function () {
            setListGuid('');
            setDrawer(null);
            reload('hint.listDeleted');
          })
          .catch(function (err) {
            setError(err);
          });
      }

      function authorize() {
        window.open(ROUTE + 'api/oauth/start', '_blank', 'width=520,height=680');
      }

      function logout() {
        request('api/oauth/logout', { method: 'POST', body: '{}' })
          .then(function () {
            reload('');
          })
          .catch(function (err) {
            setError(err);
          });
      }

      var overall = (stats && stats.overall) || { total: 0, doing: 0, overdue: 0, done: 0, rate: 0 };
      var identity = (health && health.identity) || { mode: 'app', name: t('identity.app') };
      var isUser = identity.mode === 'user';
      var activeList = lists.filter(function (item) {
        return item.guid === listGuid;
      })[0];

      return h(
        'div',
        { className: PREFIX + '-root' },
        h('style', null, css()),
        h(
          'div',
          { className: PREFIX + '-side' },
          h(
            'div',
            { className: PREFIX + '-side-head' },
            h('span', null, t('col.list')),
            h(
              'button',
              {
                className: PREFIX + '-btn',
                style: { height: 22, padding: '0 7px', fontSize: 11 },
                onClick: createList,
                title: t('action.newList'),
                type: 'button',
              },
              '+',
            ),
          ),
          h(
            'button',
            {
              className: PREFIX + '-listitem' + (listGuid ? '' : ' is-active'),
              onClick: function () {
                setListGuid('');
              },
              type: 'button',
            },
            h(ListIcon, { size: 13 }),
            h('span', { className: PREFIX + '-listname' }, t('list.all')),
          ),
          lists.map(function (item) {
            return h(
              'button',
              {
                className: PREFIX + '-listitem' + (item.guid === listGuid ? ' is-active' : ''),
                key: item.guid,
                onClick: function () {
                  setListGuid(item.guid);
                },
                onDoubleClick: function () {
                  setListGuid(item.guid);
                },
                title: item.name,
                type: 'button',
              },
              h('span', { className: PREFIX + '-listname' }, item.name),
            );
          }),
          lists.length
            ? h(
                'div',
                { style: { display: 'flex', gap: 6, padding: '4px 2px' } },
                listGuid
                  ? h(
                      'button',
                      { className: PREFIX + '-btn', type: 'button', style: { height: 26, fontSize: 11.5 }, onClick: removeList },
                      t('action.removeList'),
                    )
                  : null,
              )
            : h('div', { className: PREFIX + '-note', style: { marginTop: 4 } }, t('list.empty')),
        ),
        h(
          'div',
          { className: PREFIX + '-main' },
          h(
            'div',
            { className: PREFIX + '-col' },
            h(
              'div',
              { className: PREFIX + '-head' },
              h('div', { className: PREFIX + '-brand' }, h(CalendarIcon, { size: 20 })),
              h(
                'div',
                { style: { minWidth: 0 } },
                h('h1', { className: PREFIX + '-title' }, t('panel.title')),
                h('p', { className: PREFIX + '-subtitle' }, t('panel.subtitle')),
              ),
              h(
                'div',
                { className: PREFIX + '-head-actions' },
                h(
                  'span',
                  { className: PREFIX + '-chip' + (isUser ? ' is-user' : '') , title: isUser ? t('identity.hint.user') : t('identity.hint.app') },
                  h(UserIcon, { size: 12 }),
                  isUser ? identity.name : t('identity.app'),
                ),
                isUser
                  ? h('button', { className: PREFIX + '-btn', type: 'button', onClick: logout }, t('action.logout'))
                  : h('button', { className: PREFIX + '-btn', type: 'button', onClick: authorize }, t('action.authorize')),
                h(
                  'button',
                  { className: PREFIX + '-btn', type: 'button', onClick: function () { reload(''); }, disabled: loading },
                  h(RefreshIcon, { size: 14 }),
                  t('action.refresh'),
                ),
                h(
                  'button',
                  { className: PREFIX + '-btn is-primary', type: 'button', onClick: openCreate, disabled: !lists.length },
                  h(PlusIcon, { size: 14 }),
                  t('action.create'),
                ),
              ),
            ),
            h(
              'div',
              { className: PREFIX + '-body' },
              !isUser && health
                ? h('div', { className: PREFIX + '-note', style: { marginBottom: 10 } }, t('identity.hint.app'))
                : null,
              error
                ? h(
                    'div',
                    { className: PREFIX + '-error' },
                    h('div', { className: PREFIX + '-error-title' }, (error.detail && error.detail.denied ? t('error.permission') : t('error.title'))),
                    h(
                      'div',
                      { className: PREFIX + '-error-detail' },
                      (error.detail && error.detail.message) || error.message,
                      error.detail && error.detail.hint ? ' — ' + error.detail.hint : '',
                    ),
                    h(
                      'button',
                      {
                        className: PREFIX + '-btn',
                        style: { marginTop: 8 },
                        type: 'button',
                        onClick: function () {
                          reload('');
                        },
                      },
                      t('action.retry'),
                    ),
                  )
                : null,
              !error && health && !isUser
                ? h(
                    'details',
                    { className: PREFIX + '-note', style: { marginBottom: 10 } },
                    h('summary', { style: { cursor: 'pointer' } }, t('setup.title')),
                    h('div', { style: { marginTop: 6 } }, t('setup.redirect') + '：', h('code', null, health.redirectPath || '')),
                    h('div', { style: { marginTop: 4 } }, t('setup.steps')),
                  )
                : null,
              h(
                'div',
                { className: PREFIX + '-stats' },
                h('div', { className: PREFIX + '-stat' }, h('div', { className: PREFIX + '-stat-label' }, t('stat.total')), h('div', { className: PREFIX + '-stat-value' }, overall.total)),
                h('div', { className: PREFIX + '-stat' }, h('div', { className: PREFIX + '-stat-label' }, t('stat.doing')), h('div', { className: PREFIX + '-stat-value' }, overall.doing)),
                h('div', { className: PREFIX + '-stat' }, h('div', { className: PREFIX + '-stat-label' }, t('stat.overdue')), h('div', { className: PREFIX + '-stat-value' + (overall.overdue ? ' is-bad' : '') }, overall.overdue)),
                h('div', { className: PREFIX + '-stat' }, h('div', { className: PREFIX + '-stat-label' }, t('stat.done')), h('div', { className: PREFIX + '-stat-value is-good' }, overall.done)),
                h('div', { className: PREFIX + '-stat' }, h('div', { className: PREFIX + '-stat-label' }, t('stat.rate')), h('div', { className: PREFIX + '-stat-value' }, overall.rate + '%')),
              ),
              h(
                'div',
                { className: PREFIX + '-toolbar' },
                h(
                  'div',
                  { className: PREFIX + '-seg' },
                  [
                    ['all', 'filter.all'],
                    ['todo', 'filter.todo'],
                    ['overdue', 'filter.overdue'],
                    ['done', 'filter.done'],
                  ].map(function (pair) {
                    return h(
                      'button',
                      {
                        key: pair[0],
                        type: 'button',
                        className: status === pair[0] ? 'is-active' : '',
                        onClick: function () {
                          setStatus(pair[0]);
                        },
                      },
                      t(pair[1]),
                    );
                  }),
                ),
                h(
                  'span',
                  { className: PREFIX + '-searchwrap' },
                  h(SearchIcon, { size: 13 }),
                  h('input', {
                    className: PREFIX + '-input ' + PREFIX + '-search',
                    placeholder: t('filter.search'),
                    value: search,
                    onChange: function (event) {
                      setSearch(event.target.value);
                    },
                  }),
                ),
                h('input', {
                  className: PREFIX + '-input',
                  type: 'date',
                  style: { width: 132 },
                  value: from,
                  onChange: function (event) {
                    setFrom(event.target.value);
                  },
                  title: t('filter.range'),
                }),
                h('input', {
                  className: PREFIX + '-input',
                  type: 'date',
                  style: { width: 132 },
                  value: to,
                  onChange: function (event) {
                    setTo(event.target.value);
                  },
                }),
                message ? h('span', { className: PREFIX + '-msg' }, t(message)) : null,
                loading ? h('span', { className: PREFIX + '-msg' }, t('hint.loading')) : null,
              ),
              truncated ? h('div', { className: PREFIX + '-note', style: { marginBottom: 8 } }, t('hint.truncated')) : null,
              tasks.length
                ? h(
                    'div',
                    null,
                    tasks.map(function (task) {
                      return h(TaskRow, {
                        key: task.guid,
                        task: task,
                        active: drawer && drawer.mode === 'edit' && drawer.draft.guid === task.guid,
                        onSelect: openTask,
                        onToggle: toggleTask,
                      });
                    }),
                  )
                : h(
                    'div',
                    { className: PREFIX + '-empty' },
                    h('b', null, activeList ? t('empty.listTitle') : t('empty.title')),
                    activeList ? t('empty.listDesc') : lists.length ? t('empty.desc') : t('empty.noList'),
                    !lists.length
                      ? h(
                          'button',
                          { className: PREFIX + '-btn is-primary', style: { marginTop: 10 }, type: 'button', onClick: createList },
                          t('action.newList'),
                        )
                      : null,
                  ),
              h(
                'div',
                { style: { marginTop: 16 } },
                h('div', { style: { fontSize: 12, fontWeight: 500, marginBottom: 6 } }, t('stats.people')),
                h(PeopleTable, { rows: (stats && stats.rows) || [] }),
              ),
            ),
          ),
          drawer
            ? h(Drawer, {
                mode: drawer.mode,
                draft: drawer.draft,
                lists: lists,
                known: known,
                onClose: function () {
                  setDrawer(null);
                },
                onSaved: function (note) {
                  setDrawer(null);
                  reload(note);
                },
                onError: function (err) {
                  setError(err);
                },
                onToggle: function (draft) {
                  request('api/task/complete?guid=' + encodeURIComponent(draft.guid), {
                    method: 'POST',
                    body: JSON.stringify({ completed: !draft.done }),
                  })
                    .then(function () {
                      setDrawer(null);
                      reload(draft.done ? 'hint.reopened' : 'hint.completed');
                    })
                    .catch(function (err) {
                      setError(err);
                    });
                },
                onDelete: deleteTask,
              })
            : null,
        ),
      );
    }

    function createBoundary() {
      function Boundary(props) {
        return h('div', { className: PREFIX + '-root' }, props.children);
      }
      return Boundary;
    }

    function Guarded() {
      return h(TaskPage, null);
    }

    return Guarded;
  }

  /* ------------------------------------------------------ module factory */

  function createPlugin(require) {
    React = require('react');

    return {
      inject: ['slots', 'locale'],
      apply: function (ctx) {
        var locale = ctx.locale;
        var t = locale.bind(NS);
        var Page = createPage(t, locale);

        ctx.effect(function () {
          return locale.register(NS, 'zh', ZH);
        }, 'feishu-tasks-locale-zh');
        ctx.effect(function () {
          return locale.register(NS, 'zh-CN', ZH);
        }, 'feishu-tasks-locale-zh-cn');
        ctx.effect(function () {
          return locale.register(NS, 'en', EN);
        }, 'feishu-tasks-locale-en');

        ctx.effect(function () {
          return ctx.slots.inject('sidebar.panellist', function () {
            return ctx.slots.register(
              {
                name: 'sidebar.panellist',
                id: 'feishu-tasks',
                order: 30,
                label: function () {
                  return t('panel.title');
                },
              },
              CalendarIcon,
            );
          });
        }, 'feishu-tasks-sidebar');

        ctx.effect(function () {
          return ctx.slots.inject('main', function () {
            return ctx.slots.register(
              {
                name: 'main',
                key: 'feishu-tasks',
                order: 30,
              },
              Page,
            );
          });
        }, 'feishu-tasks-main');
      },
    };
  }

  window.__ModuleLoader__.load({
    id: '@local/feishu-tasks',
    factory: createPlugin,
  });

  return { ZH: ZH, EN: EN };
})();
