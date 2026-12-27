import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';
import { buildDashboard } from '../frontend/build.mjs';

const html = readFileSync(new URL('../static/dashboard.html', import.meta.url), 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

function dashboard() {
  const nodes = new Map();
  const calls = [];
  const document = {
    documentElement: { dataset: {} },
    getElementById(id) {
      if (!nodes.has(id))
        nodes.set(id, {
          options: [],
          addEventListener() {},
          style: {},
          textContent: '',
          dataset: {},
          getBoundingClientRect: () => ({ width: 0, height: 0 }),
          querySelectorAll: () => [],
          setAttribute() {},
          classList: { add() {}, remove() {}, toggle() {} },
        });
      return nodes.get(id);
    },
    querySelectorAll() {
      return [];
    },
    addEventListener() {},
  };
  const sandbox = vm.createContext({
    document,
    console,
    setInterval() {},
    URLSearchParams,
    location: { hash: '' },
    window: { addEventListener() {}, scrollTo() {} },
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    ResizeObserver: class {
      observe() {}
    },
    fetch(url) {
      calls.push(url);
      return new Promise(() => {});
    },
  });
  vm.runInContext(script, sandbox);
  return { sandbox, calls };
}

test('format duration keeps seconds and permits over 24 hours', () => {
  const { sandbox } = dashboard();
  assert.equal(vm.runInContext('fmtDuration(0)', sandbox), '0小时0分钟0秒');
  assert.equal(vm.runInContext('fmtDuration(9)', sandbox), '0小时0分钟9秒');
  assert.equal(vm.runInContext('fmtDuration(3601)', sandbox), '1小时0分钟1秒');
  assert.equal(vm.runInContext('fmtDuration(93600)', sandbox), '26小时0分钟0秒');
});

test('missing chart script does not stop the dashboard from requesting local data', () => {
  assert.match(html, /src="\/assets\/chart\.umd\.js"/);
  const { sandbox, calls } = dashboard();
  vm.runInContext('init()', sandbox);
  assert.ok(calls.includes('/api/v1/stats/summary?date=today'));
  assert.equal(
    calls.some((url) => url.includes('ai-report')),
    false
  );
  vm.runInContext("location.hash = '#report'; navigate()", sandbox);
  assert.ok(calls.includes('/api/v1/ai-report/status'));
  assert.equal(
    calls.some((url) => url.includes('/generate')),
    false
  );
});

test('scene slices preserve the original category angle', () => {
  const { sandbox } = dashboard();
  const actual = vm.runInContext(
    'JSON.stringify(categorySceneSegments(1, 3, [{total_seconds: 30}, {total_seconds: 10}]))',
    sandbox
  );
  assert.deepEqual(JSON.parse(actual), [
    [1, 2.5],
    [2.5, 3],
  ]);
});

test('dashboard detail interactions use inline sections', () => {
  assert.ok(html.includes('id="category-details"'));
  assert.ok(html.includes('id="day-detail"'));
  assert.ok(!/<dialog\b|\.showModal\(|\bconfirm\s*\(|window\.open\s*\(/.test(html));
});

test('single-file dashboard matches its source modules and has unique IDs', () => {
  assert.equal(html.replace(/\r\n/g, '\n'), buildDashboard());
  const ids = Array.from(
    html
      .split('<body>')[1]
      .split('<script>')[0]
      .matchAll(/ id="([^"]+)"/g),
    (m) => m[1]
  );
  assert.equal(ids.length, new Set(ids).size);
  for (const match of script.matchAll(/\b(?:on|set)\('([\w-]+)'[,)]|\$\('([\w-]+)'\)/g)) {
    assert.ok(ids.includes(match[1] || match[2]), 'Missing element for ' + match[0]);
  }
});

test('calendar ranges include the selected day across leap day and year boundaries', () => {
  const { sandbox } = dashboard();
  vm.runInContext("selectedDate='2024-03-01'", sandbox);
  assert.equal(vm.runInContext('rangeDates(7).from', sandbox), '2024-02-24');
  assert.equal(vm.runInContext("rangeDates('all').to", sandbox), '2024-03-01');
  assert.equal(vm.runInContext("dayAt('2026-01-01',-1)", sandbox), '2025-12-31');
});

test('late results cannot overwrite a newer filter', async () => {
  const { sandbox } = dashboard();
  const pending = [];
  const rendered = [];
  sandbox.fetch = () =>
    new Promise((resolve) => pending.push((data) => resolve({ ok: true, json: async () => ({ data }) })));
  const oldResult = sandbox.read('排行', '/a', (data) => rendered.push(data));
  const newResult = sandbox.read('排行', '/b', (data) => rendered.push(data));
  pending[1]('new');
  await newResult;
  pending[0]('old');
  await oldResult;
  assert.deepEqual(rendered, ['new']);
});

test('activity distinguishes unobserved time, interrupted collection, ongoing and finished records', () => {
  const { sandbox } = dashboard();
  const row = { duration_seconds: null, observed_seconds: 90 };
  assert.equal(sandbox.activityDuration({ ...row, inferred_gap: true }), '未观测');
  assert.match(sandbox.activityDuration(row), /1分30秒.*中断/);
  assert.match(sandbox.activityDuration({ ...row, collection_live: true }), /1分30秒.*进行中/);
  assert.equal(sandbox.activityDuration({ duration_seconds: 0 }), '0秒');
});

test('application names, activity titles and reports are escaped, and title privacy hides search matches', () => {
  const { sandbox } = dashboard();
  const bad = '"><img src=x onerror=alert(1)>';
  sandbox.bad = bad;
  sandbox.renderRanking('top-apps', [{ process_name: bad, percentage: 18.2, total_seconds: 42 }]);
  const ranking = sandbox.document.getElementById('top-apps').innerHTML;
  assert.doesNotMatch(ranking, /<img/);
  assert.match(ranking, /18\.2%/);
  assert.doesNotMatch(sandbox.renderReport(bad), /<img/);
  vm.runInContext(
    "recent=[{start_time:'2026-01-01 12:12:12',process_name:'x',window_title:bad,duration_seconds:2}]; $('search').value=''; renderRecent()",
    sandbox
  );
  const table = sandbox.document.getElementById('recent-table');
  assert.doesNotMatch(table.innerHTML, /<img/);
  assert.match(table.innerHTML, /&lt;img/);
  sandbox.togglePrivacy();
  assert.doesNotMatch(table.innerHTML, /onerror/);
  vm.runInContext("$('search').value='onerror'; renderRecent()", sandbox);
  assert.match(table.innerHTML, /没有匹配/);
});
