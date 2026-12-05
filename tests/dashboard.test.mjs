import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const html = readFileSync(new URL('../static/dashboard.html', import.meta.url), 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

function dashboard() {
  const nodes = new Map();
  const calls = [];
  const document = {
    getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, {
        options: [], addEventListener() {}, style: {}, textContent: '',
        classList: { add() {}, remove() {} }
      });
      return nodes.get(id);
    },
    querySelectorAll() { return []; },
    addEventListener() {},
  };
  const sandbox = vm.createContext({
    document, console, setInterval() {}, URLSearchParams,
    fetch(url) { calls.push(url); return new Promise(() => {}); },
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
  assert.ok(calls.includes('/api/v1/ai-report/status'));
});
