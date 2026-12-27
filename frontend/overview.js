let weeklyChart, timelineChart, categoryChart;
let currentDays = 7;
const palette = [
  '#fc753d',
  '#f8b649',
  '#50b19f',
  '#6885df',
  '#a08cdd',
  '#ef7f80',
  '#6bafdc',
  '#aa947e',
  '#94b956',
  '#c275a0',
];
const css = (name) =>
  getComputedStyle(document.documentElement)
    .getPropertyValue('--' + name)
    .trim();
const hourLabel = (h) => String(h).padStart(2, '0') + ':00';

function axis(unit, max, step) {
  const ticks = { color: css('muted'), padding: 8, font: { size: 12 }, maxRotation: 0 };
  return {
    x: { border: { display: false }, grid: { display: false }, ticks: { ...ticks, maxTicksLimit: 7 } },
    y: {
      beginAtZero: true,
      max,
      border: { display: false, dash: [4, 4] },
      grid: { color: css('grid'), drawTicks: false },
      ticks: {
        ...ticks,
        stepSize: step,
        callback: (v) => (v === 0 ? '0' : v / (unit === 'h' ? 3600 : 60) + unit),
      },
    },
  };
}
function initCharts() {
  if (typeof Chart === 'undefined') return;
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.animation = false;
  Chart.defaults.maintainAspectRatio = false;
  Chart.defaults.plugins.legend.display = false;
  Object.assign(Chart.defaults.plugins.tooltip, {
    displayColors: false,
    padding: 11,
    cornerRadius: 9,
    backgroundColor: '#252937',
  });
  // Keep Chart.js's other callbacks (including the default item colors).
  Chart.defaults.plugins.tooltip.callbacks.label = (ctx) => fmtDuration(ctx.raw);
  const interaction = { mode: 'index', intersect: false };
  weeklyChart = new Chart($('chart-weekly'), {
    type: 'line',
    data: {
      labels: [],
      datasets: [
        {
          data: [],
          fill: true,
          cubicInterpolationMode: 'monotone',
          borderColor: css('accent'),
          borderWidth: 3,
          pointBackgroundColor: css('card-bg'),
          pointBorderWidth: 2.5,
          pointRadius: 4,
          pointHoverRadius: 6,
          pointHoverBorderWidth: 3,
          pointHitRadius: 10,
          backgroundColor: ({ chart }) => {
            const g = chart.ctx.createLinearGradient(0, 0, 0, chart.height || 210);
            g.addColorStop(0, '#ff783b52');
            g.addColorStop(0.95, '#ff9a4005');
            return g;
          },
        },
      ],
    },
    options: {
      interaction,
      scales: axis('h', 43200, 10800),
      layout: { padding: { right: 5, top: 3 } },
      onClick: (_, items) => {
        if (items.length) showDayDetail(weeklyChart.dates[items[0].index]);
      },
      plugins: {
        tooltip: { callbacks: { title: (items) => items[0]?.chart.dates?.[items[0].dataIndex] || '' } },
      },
    },
  });
  timelineChart = new Chart($('chart-timeline'), {
    type: 'bar',
    data: {
      labels: [],
      datasets: [
        {
          data: [],
          backgroundColor: css('accent'),
          borderRadius: 5,
          barPercentage: 0.86,
          categoryPercentage: 0.85,
        },
      ],
    },
    options: {
      interaction,
      scales: axis('m', 3600, 900),
      plugins: { tooltip: { callbacks: { afterLabel: (ctx) => ctx.chart.hourApps?.[ctx.dataIndex] || '' } } },
    },
  });
  initCategoryChart();
}
function updateChartTheme() {
  for (const c of [weeklyChart, timelineChart]) {
    if (!c) continue;
    for (const scale of ['x', 'y']) c.options.scales[scale].ticks.color = css('muted');
    c.options.scales.y.grid.color = css('grid');
    if (c === weeklyChart) {
      c.data.datasets[0].pointBackgroundColor = css('card-bg');
      c.data.datasets[0].borderColor = css('accent');
    } else c.data.datasets[0].backgroundColor = css('accent');
    c.update('none');
  }
  categoryChart?.update('none');
}
function resetOverview() {
  for (const id of ['today-active', 'today-idle', 'window-count', 'daily-average', 'peak-time']) set(id, '—');
  for (const id of ['top-apps', 'category-legend', 'category-count', 'trend-keys', 'hour-data']) set(id, '');
  for (const chart of [weeklyChart, timelineChart, categoryChart]) {
    if (!chart) continue;
    chart.data.labels = [];
    chart.data.datasets[0].data = [];
    chart.update('none');
  }
  categorySnapshot = undefined;
  $('expand-categories').hidden = true;
}

function loadSummary() {
  return read('时间摘要', '/stats/summary?date=' + selectedDate, (d) => {
    const seconds = d.total_seconds;
    set(
      'active-label',
      !seconds && !d.idle_seconds ? '暂无记录' : selectedDate === 'today' ? '今日活跃时长' : '当日活跃时长'
    );
    $('today-active').innerHTML =
      `${Math.floor(seconds / 3600)}<small>小时</small>${Math.floor(seconds / 60) % 60}<small>分</small>${seconds % 60}<small>秒</small>`;
    set('today-idle', brief(d.idle_seconds));
    set('window-count', d.window_count.toLocaleString() + ' 条');
    renderRanking('top-apps', d.top_processes.slice(0, 5));
  });
}
function trendScale(max) {
  const hours = Math.ceil(max / 3600);
  const step = [1, 2, 3, 4, 6].find((x) => hours <= x * 4) || Math.ceil(hours / 4);
  return { max: step * 4 * 3600, step: step * 3600 };
}
function loadDaily() {
  const { from, to } = rangeDates(currentDays);
  return read('活跃趋势', `/stats/daily?date_from=${from}&date_to=${to}`, ({ daily }) => {
    const values = daily.map((d) => d.total_seconds);
    const avg = values.reduce((a, b) => a + b, 0) / currentDays;
    $('daily-average').innerHTML = '日均活跃 <b>' + brief(avg) + '</b>';
    const buttons = $('trend-keys');
    if (!buttons.contains(document.activeElement)) {
      buttons.replaceChildren(
        ...daily.map((day) => {
          const b = document.createElement('button');
          b.textContent = day.date + ' · ' + fmtDuration(day.total_seconds);
          b.addEventListener('click', () => showDayDetail(day.date));
          return b;
        })
      );
    }
    buttons.classList.toggle('fallback', !weeklyChart);
    if (!weeklyChart) return;
    const scale = trendScale(Math.max(0, ...values));
    weeklyChart.options.scales.y.max = scale.max;
    weeklyChart.options.scales.y.ticks.stepSize = scale.step;
    weeklyChart.dates = daily.map((d) => d.date);
    weeklyChart.data.labels = daily.map((d) => d.date.slice(5).replace('-', '/'));
    Object.assign(weeklyChart.data.datasets[0], {
      data: values,
      pointRadius: currentDays === 7 ? 4 : currentDays === 14 ? 3 : 1.5,
    });
    weeklyChart.update();
  });
}
function changeDays(event) {
  const days = Number(event.target.dataset.days);
  if (![7, 14, 30].includes(days) || days === currentDays) return;
  currentDays = days;
  for (const b of $('days-select').children) b.setAttribute('aria-pressed', String(b === event.target));
  closeDayDetail();
  loadDaily();
}
function showDayDetail(date) {
  if (!date) return;
  $('day-detail').hidden = false;
  set('day-detail-title', date + ' · 应用排行');
  set('day-apps', '');
  set('day-detail-status', '正在读取…');
  return read(
    '单日明细',
    '/stats/processes?date=' + date + '&limit=10',
    (data) => {
      set('day-detail-status', '');
      renderRanking('day-apps', data.processes);
    },
    () => set('day-detail-status', '当天明细读取失败')
  );
}
function closeDayDetail() {
  requests.delete('单日明细');
  errors.delete('单日明细');
  $('day-detail').hidden = true;
}
function loadTimeline() {
  return read('时段分布', '/stats/timeline?date=' + selectedDate, ({ timeline }) => {
    const peak = timeline.reduce((best, h) => (h.active_seconds > best.active_seconds ? h : best), {
      active_seconds: 0,
    });
    $('peak-time').innerHTML = peak.active_seconds
      ? '活跃高峰 <b>' + hourLabel(peak.hour) + ' – ' + hourLabel(peak.hour + 1) + '</b>'
      : '当日暂无活跃记录';
    const rows = timeline.map(
      (h) =>
        hourLabel(h.hour) +
        ' · ' +
        fmtDuration(h.active_seconds) +
        (h.top_process ? ' · ' + processLabel(h.top_process) : '')
    );
    $('hour-data').innerHTML = rows.map(escapeHtml).join('<br>');
    $('hour-data').classList.toggle('fallback', !timelineChart);
    if (!timelineChart) return;
    timelineChart.data.labels = timeline.map((h) => hourLabel(h.hour));
    timelineChart.data.datasets[0].data = timeline.map((h) => h.active_seconds);
    timelineChart.hourApps = timeline.map((h) => (h.top_process ? processLabel(h.top_process) : ''));
    timelineChart.update();
  });
}
function loadOverview() {
  return Promise.all([loadSummary(), loadDaily(), loadTimeline(), loadCategories()]);
}
