const API = '/api/v1';
const $ = (id) => document.getElementById(id);
const on = (id, event, handler) => $(id).addEventListener(event, handler);
const set = (id, value) => {
  $(id).textContent = value;
};
const views = ['overview', 'apps', 'activity', 'report', 'settings'];
let page = 'overview';
let selectedDate = 'today';
let lastDay = localDateStr(new Date());
const requests = new Map();
const errors = new Map();

function escapeHtml(value) {
  return String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]
  );
}
function fmtDuration(seconds) {
  const n = Number.isFinite(seconds) ? Math.max(0, Math.floor(seconds)) : 0;
  return Math.floor(n / 3600) + '小时' + (Math.floor(n / 60) % 60) + '分钟' + (n % 60) + '秒';
}
function brief(seconds) {
  const n = Math.max(0, Math.floor(seconds || 0));
  return (
    (n >= 3600 ? Math.floor(n / 3600) + '小时' : '') +
    (n >= 60 ? (Math.floor(n / 60) % 60) + '分' : '') +
    (n % 60) +
    '秒'
  );
}
function localDateStr(d) {
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, '0'),
    String(d.getDate()).padStart(2, '0'),
  ].join('-');
}
function dayAt(date, delta) {
  const d = new Date(date + 'T12:00:00');
  d.setDate(d.getDate() + delta);
  return localDateStr(d);
}
const endDate = () => (selectedDate === 'today' ? localDateStr(new Date()) : selectedDate);
function rangeDates(range) {
  const to = endDate();
  return { from: range === 'all' ? '2000-01-01' : dayAt(to, 1 - Number(range)), to };
}
function preference(key, fallback) {
  try {
    return localStorage.getItem('pc-time-tracker.' + key) || fallback;
  } catch {
    return fallback;
  }
}
function remember(key, value) {
  try {
    localStorage.setItem('pc-time-tracker.' + key, value);
  } catch {}
}
async function apiData(path, options) {
  const response = await fetch(API + path, options);
  const json = await response.json();
  if (!response.ok || json.data?.error) throw new Error(json.data?.error || json.detail || '请求失败');
  return json.data;
}
function showErrors() {
  $('notice').hidden = !errors.size;
  set('notice', errors.size ? [...errors.keys()].join('、') + '读取失败，请刷新重试。' : '');
}
// A late response must never overwrite a newer date, range or route.
async function read(key, path, render, fail) {
  const id = Symbol(key);
  requests.set(key, id);
  try {
    const data = await apiData(path);
    if (requests.get(key) !== id) return;
    render(data);
    errors.delete(key);
  } catch (error) {
    if (requests.get(key) !== id) return;
    errors.set(key, true);
    fail?.();
    console.error(key, error);
  } finally {
    if (requests.get(key) === id) {
      requests.delete(key);
      showErrors();
    }
  }
}
function applyTheme(mode) {
  const dark = mode === 'dark' || (mode === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  $('appearance').value = mode;
  $('theme').innerHTML = '<i data-icon>' + icon(dark ? 'sun' : 'moon') + '</i>';
  $('theme').title = dark ? '切换为浅色' : '切换为深色';
  if (page === 'overview') paintLandscape();
  updateChartTheme();
}
function chooseTheme(mode) {
  remember('theme', mode);
  applyTheme(mode);
}

function updateDate() {
  const today = localDateStr(new Date());
  const date = endDate();
  const d = new Date(date + 'T12:00:00');
  set(
    'date-text',
    d.toLocaleDateString('zh-CN', { year: 'numeric', month: 'long', day: 'numeric' }) +
      '  周' +
      '日一二三四五六'[d.getDay()]
  );
  $('date-select').value = date;
  $('date-select').max = today;
  $('date-select').min = '2000-01-01';
  $('prev-date').disabled = date <= $('date-select').min;
  $('next-date').disabled = date >= today;
  $('reset-date').hidden = date === today || !['overview', 'apps'].includes(page);
  set('active-label', date === today ? '今日活跃时长' : '当日活跃时长');
}
function chooseDate(value) {
  const today = localDateStr(new Date());
  if (!value || value < '2000-01-01' || value > today) return updateDate();
  selectedDate = value === today ? 'today' : value;
  updateDate();
  closeDayDetail();
  closeCategoryDetails();
  resetOverview();
  refreshPage();
}
function updateClock() {
  const now = new Date();
  set('clock', now.toLocaleTimeString('zh-CN', { hour12: false }));
  const today = localDateStr(now);
  if (lastDay !== today) {
    lastDay = today;
    chooseDate(endDate());
  }
}

function loadLive() {
  return Promise.all([
    read(
      '服务状态',
      '/status',
      (data) => {
        $('status-dot').className = 'dot ' + (data.tracker_running ? 'on' : 'off');
        set('status-text', data.tracker_running ? '追踪中' : '追踪已停止');
        set('tracker-health', $('status-text').textContent + ' · v' + data.app_version);
        set('version', 'v' + data.app_version);
        set('last-poll', data.last_poll_time || '暂无记录');
        set('poll-interval', data.poll_interval + ' 秒');
        set('poll-count', (data.total_polls || 0).toLocaleString() + ' 次');
        set('db-size', (data.database_size_bytes / 1048576).toFixed(1) + ' MB');
      },
      () => {
        $('status-dot').className = 'dot off';
        set('status-text', '连接中断');
        set('tracker-health', '连接中断');
      }
    ),
    read(
      '当前会话',
      '/sessions/current',
      (data) => {
        const label = !data?.collection_live
          ? '未观测'
          : data.active_window
            ? processLabel(data.active_window.process_name)
            : data.observation === 'idle'
              ? '空闲'
              : '无可记录窗口';
        const elapsed = data
          ? (data.collection_live ? '已运行 ' : '已记录 ') + brief(data.elapsed_seconds)
          : '暂无会话';
        set('session-window-short', label);
        $('session-window-short').title = label;
        set('session-elapsed-text', elapsed.replace('小时', '时'));
        set('session-info', label + ' · ' + elapsed);
      },
      () => {
        set('session-window-short', '未观测');
        set('session-elapsed-text', '');
        set('session-info', '未观测');
      }
    ),
  ]);
}
const switches = { 'browser-toggle': '/browser-integration', 'autostart-toggle': '/autostart' };
const changing = new Set();
function loadSettings() {
  const config = read('采集设置', '/config', (data) => {
    set('tracking-mode', data.tracker.tracking_mode === 'foreground' ? '前台窗口' : '交互模式');
    set('idle-threshold', brief(data.tracker.idle_threshold_seconds));
  });
  return Promise.all([
    config,
    ...Object.entries(switches).map(([id, path]) => {
      if (changing.has(id)) return;
      $(id).disabled = true;
      return read(id === 'browser-toggle' ? '浏览器同步' : '开机自启', path, (data) => {
        $(id).checked = data.enabled;
        $(id).disabled = false;
      });
    }),
  ]);
}
async function toggleSetting(id) {
  const input = $(id),
    enabled = input.checked;
  input.disabled = true;
  changing.add(id);
  set('setting-status', '保存中…');
  try {
    const result = await apiData(switches[id], {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled }),
    });
    input.checked = result.enabled;
    set('setting-status', result.message || '设置已保存');
  } catch {
    input.checked = !enabled;
    set('setting-status', '设置保存失败，请刷新核对当前状态。');
  } finally {
    changing.delete(id);
    input.disabled = false;
  }
}
async function doBackup() {
  $('backup').disabled = true;
  set('setting-status', '正在备份…');
  try {
    const result = await apiData('/backup', { method: 'POST' });
    set('setting-status', '已备份至 ' + result.path);
  } catch {
    set('setting-status', '备份失败，请检查本地数据库和存储空间。');
  } finally {
    $('backup').disabled = false;
  }
}
function refreshPage() {
  switch (page) {
    case 'overview':
      return loadOverview();
    case 'apps':
      return Promise.all([loadRanking('app'), loadRanking('site')]);
    case 'activity':
      return loadRecent();
    case 'settings':
      return loadSettings();
    case 'report':
      return loadAiReport();
  }
}
function navigate() {
  const hash = location.hash.slice(1);
  if (page === 'overview') closeDayDetail();
  page = views.includes(hash) ? hash : 'overview';
  for (const name of views) $(name).hidden = name !== page;
  for (const link of document.querySelectorAll('nav a')) {
    if (link.hash === '#' + page) {
      link.setAttribute('aria-current', 'page');
      set('page-title', link.textContent);
      document.title = link.textContent + ' · 时迹 | PC Time Tracker';
    } else link.removeAttribute('aria-current');
  }
  $('date-control').hidden = !['overview', 'apps'].includes(page);
  $('chart-unavailable').hidden =
    page !== 'overview' || Boolean(weeklyChart && timelineChart && categoryChart);
  updateDate();
  if (page === 'overview') paintLandscape();
  window.scrollTo(0, 0);
  requests.clear();
  errors.clear();
  showErrors();
  loadLive();
  if (page !== 'report' || !reportSelection) refreshPage();
}

function init() {
  document.querySelectorAll('[data-icon]').forEach((el) => {
    el.innerHTML = icon(el.dataset.icon);
  });
  applyTheme(preference('theme', 'auto'));
  try {
    initCharts();
  } catch (error) {
    console.error('charts', error);
  }
  new ResizeObserver(paintLandscape).observe($('landscape'));
  matchMedia('(prefers-color-scheme:dark)').addEventListener('change', () => {
    if ($('appearance').value === 'auto') applyTheme('auto');
  });
  on('theme', 'click', () =>
    chooseTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark')
  );
  on('appearance', 'change', (e) => chooseTheme(e.target.value));
  on('prev-date', 'click', () => chooseDate(dayAt(endDate(), -1)));
  on('next-date', 'click', () => chooseDate(dayAt(endDate(), 1)));
  on('date-select', 'change', (e) => chooseDate(e.target.value));
  on('reset-date', 'click', () => chooseDate(localDateStr(new Date())));
  on('refresh', 'click', async () => {
    const button = $('refresh');
    button.disabled = true;
    button.setAttribute('aria-busy', 'true');
    try {
      await Promise.all([refreshPage(), loadLive()]);
    } finally {
      button.disabled = false;
      button.removeAttribute('aria-busy');
    }
  });
  on('days-select', 'click', changeDays);
  on('close-day', 'click', closeDayDetail);
  on('close-category', 'click', closeCategoryDetails);
  on('expand-categories', 'click', toggleCategories);
  on('all-apps', 'click', () => {
    $('app-range').value = '1';
    selectRanking('app');
  });
  on('rank-switch', 'click', (event) => {
    if (event.target.dataset.list) selectRanking(event.target.dataset.list);
  });
  for (const type of ['app', 'site']) on(type + '-range', 'change', () => loadRanking(type));
  on('limit', 'change', loadRecent);
  on('search', 'input', renderRecent);
  on('privacy', 'click', togglePrivacy);
  on('backup', 'click', doBackup);
  for (const id of Object.keys(switches)) on(id, 'change', () => toggleSetting(id));
  bindReports();
  window.addEventListener('hashchange', navigate);
  navigate();
  updateClock();
  setInterval(updateClock, 1000);
  setInterval(() => {
    if (!document.hidden) loadLive();
  }, 5000);
  function poll() {
    if (
      !document.hidden &&
      (page === 'activity' || (selectedDate === 'today' && ['overview', 'apps'].includes(page)))
    )
      refreshPage();
  }
  setInterval(poll, 60000);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) {
      updateClock();
      loadLive();
      poll();
    }
  });
}
document.addEventListener('DOMContentLoaded', init);
