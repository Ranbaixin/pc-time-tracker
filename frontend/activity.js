function renderRanking(id, rows, site = false) {
  const full = id === 'app-list' || id === 'site-list';
  const target = $(id);
  if (!rows.length) {
    target.innerHTML =
      '<div class="empty">' + (site ? '所选范围暂无站点记录' : '所选范围暂无应用记录') + '</div>';
    return;
  }
  target.innerHTML = rows
    .map((row, i) => {
      const raw = site ? row.name : row.process_name;
      const name = site ? raw : processLabel(raw);
      const share = Math.min(100, Math.max(0, Number(row.percentage) || 0));
      const amount = site ? row.visits + ' 条站点记录' : row.window_count + ' 条窗口记录';
      return `<div class="rank" title="${escapeHtml(raw)} · ${fmtDuration(row.total_seconds)}">
      ${appIcon(raw, site)}
      <div class="rank-info">
        <div class="rank-line"><span class="app-name">${escapeHtml(name)}</span><span class="duration">${brief(row.total_seconds)}</span></div>
        <div class="track"><b style="width:${share}%;--bar:${palette[i % palette.length]}"></b></div>
        ${full ? '<small>' + escapeHtml(amount) + '</small>' : ''}
      </div>
      <span class="percent">${share.toFixed(1)}%</span>
    </div>`;
    })
    .join('');
}
function selectRanking(type) {
  $('rank-panels').dataset.list = type;
  for (const button of $('rank-switch').children) {
    button.setAttribute('aria-pressed', String(button.dataset.list === type));
  }
}
function loadRanking(type) {
  const site = type === 'site';
  const range = $(type + '-range').value;
  const { from, to } = rangeDates(range);
  const path = site ? 'sites' : 'processes';
  const period =
    (range === 'all' ? '截至 ' + to : range === '1' ? to : from + ' 至 ' + to) + ' · 最多显示 50 项';
  if ($(type + '-period').textContent !== period) set(type + '-list', '正在读取…');
  set(type + '-period', period);
  return read(
    site ? '访问站点' : '应用排行',
    `/stats/${path}?date_from=${from}&date_to=${to}&limit=50`,
    (data) => renderRanking(type + '-list', data[path], site),
    () => set(type + '-list', '读取失败')
  );
}

let recent = [];
let privateTitles = preference('hide-titles', 'no') === 'yes';
function togglePrivacy() {
  privateTitles = !privateTitles;
  remember('hide-titles', privateTitles ? 'yes' : 'no');
  if (privateTitles) $('search').value = '';
  renderRecent();
}
function loadRecent() {
  return read('活动记录', '/activity/recent?limit=' + $('limit').value, (data) => {
    recent = data.activities;
    renderRecent();
  });
}
function activityDuration(a) {
  if (a.inferred_gap) return '未观测';
  if (a.duration_seconds !== null) return brief(a.duration_seconds);
  return (
    brief(a.observed_seconds) +
    (a.collection_live ? '<small class="ongoing">进行中</small>' : '<small>采集已中断</small>')
  );
}
function renderRecent() {
  const query = $('search').value.trim().toLowerCase();
  $('search').placeholder = privateTitles ? '搜索应用' : '搜索应用或窗口标题';
  $('privacy').setAttribute('aria-pressed', String(privateTitles));
  $('privacy').innerHTML =
    '<i data-icon>' +
    icon(privateTitles ? 'eye' : 'eyeOff') +
    '</i>' +
    (privateTitles ? '显示标题' : '隐藏标题');
  const result = recent.filter((a) =>
    [a.process_name, processLabel(a.process_name), privateTitles ? '' : a.window_title].some((field) =>
      field?.toLowerCase().includes(query)
    )
  );
  set('result-count', `显示 ${result.length} / ${recent.length} 条记录`);
  const target = $('recent-table');
  if (!result.length) {
    target.innerHTML = '<div class="empty">' + (query ? '没有匹配的活动' : '暂无活动记录') + '</div>';
    return;
  }
  target.innerHTML = `<table class="activity-table"><thead><tr>
    <th>开始时间</th><th>应用</th><th>窗口标题</th><th>持续时间</th></tr></thead>
    <tbody>${result
      .map((a) => {
        const [day, time] = a.start_time.split(/[ T]/);
        return `<tr>
        <td>${escapeHtml(time)}<small>${escapeHtml(day)}</small></td>
        <td title="${escapeHtml(a.process_name)}"><span class="process">${appIcon(a.process_name)}<span class="process-label">${escapeHtml(processLabel(a.process_name))}</span></span></td>
        <td class="title">${privateTitles ? '••••••' : escapeHtml(a.window_title || '—')}</td>
        <td>${activityDuration(a)}</td></tr>`;
      })
      .join('')}</tbody></table>`;
}
