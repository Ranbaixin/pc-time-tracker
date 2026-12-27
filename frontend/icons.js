// Self-contained symbols. Only the fixed drawings below enter the SVG markup.
const paths = {
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  boxes: 'M3 4h18v16H3z M3 9h18 M9 9v11',
  history: 'M3 5v5h5 M3 10a9 9 0 1 1 1.2 7 M12 7v5l3 2',
  stars: 'M10 3Q11 11 18 12Q11 13 10 21Q9 13 2 12Q9 11 10 3Z M19 2v6m-3-3h6 M19 16v4m-2-2h4',
  settings:
    'M9.7 2h4.6l.7 2.7 2 .99 2.6-.73 2.3 4-2 2v2.1l2 2-2.3 4-2.6-.75-2 .99-.7 2.7H9.7L9 19.3l-2-1-2.6.75-2.3-4 2-2v-2.1l-2-2 2.3-4 2.6.75 2-1z M15.4 12a3.4 3.4 0 1 1-6.8 0 3.4 3.4 0 1 1 6.8 0',
  pulse: 'M1 12h5l3-9 5 18 3-9h6',
  monitor: 'M4 3.5h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-10a2 2 0 0 1 2-2 M12 18v3M8 21h8',
  database: 'M4 6c0-5 16-5 16 0S4 11 4 6v12c0 5 16 5 16 0V6 M4 12c0 5 16 5 16 0',
  moon: 'M21 14a9.5 9.5 0 0 1-11-11A9.2 9.2 0 1 0 21 14z',
  sun: 'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.6 1.6m12.8 12.8L20 20M20 4l-1.6 1.6M5.6 18.4 4 20',
  left: 'M15 6l-6 6 6 6',
  right: 'M9 6l6 6-6 6',
  refresh: 'M20 10a8.3 8.3 0 0 0-14-4L3 9M3 4v5h5 M4 14a8.3 8.3 0 0 0 14 4l3-3M21 20v-5h-5',
  calendar: 'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2Z M7.5 3v4m9-4v4M3 10h18',
  timer: 'M20.5 13.5a8.5 8.5 0 1 1-17 0 8.5 8.5 0 1 1 17 0 M10 2h4 M18.5 7.5l1.7-1.7M12 13.5l3-4',
  coffee: 'M3 8h14v6q0 4-4 4H7q-4 0-4-4Z M17 9h2a3 3 0 0 1 0 6h-2 M6 2v2m4-2v2m4-2v2 M3 21h15',
  windows: 'M3 4h18v16H3z M3 9h18 M6 6.5h.1m2.7 0h.1',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6',
  eyeOff: 'M3 3l18 18M10 5Q17 3 22 12l-3 4M6 6Q4 8 2 12q6 10 15 6 M10 10a3 3 0 0 0 4 4',
  eye: 'M2 12q10-15 20 0-10 15-20 0 M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  download: 'M12 3v12m-5-5 5 5 5-5M3 15v5h18v-5',
  globe: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2q-9 10 0 20 9-10 0-20',
};
function icon(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
}
const appNames = {
  msedge: 'Microsoft Edge',
  chrome: 'Google Chrome',
  explorer: '文件资源管理器',
  code: 'Visual Studio Code',
  notepad: '记事本',
  taskmgr: '任务管理器',
  weixin: '微信',
  wechat: '微信',
  powershell: 'PowerShell',
  firefox: 'Firefox',
};
function processLabel(name) {
  const raw = (name || '').replace(/\.exe$/i, '');
  return Object.hasOwn(appNames, raw.toLowerCase()) ? appNames[raw.toLowerCase()] : raw || '未知应用';
}

const appArt = {
  chatgpt: Array.from(
    { length: 6 },
    (_, i) =>
      `<path transform="rotate(${i * 60} 16 16)" fill="none" stroke="currentColor" stroke-width="1.95" stroke-linejoin="round" d="M11.5 18.6V8.5l5.2-3A7.5 7.5 0 0 1 28 12.8"/>`
  ).join(''),
  chrome:
    '<circle cx="16" cy="16" r="15" fill="#ffca28"/><path fill="#e94335" d="M3.05 8.4A15 15 0 0 1 29.4 9.25H16L10 19.5Z"/><path fill="#25a35a" d="M3.05 8.4A15 15 0 0 0 16 31l7-12-13 .5Z"/><circle cx="16" cy="16" r="6.45" fill="#4285f4" stroke="white" stroke-width="1.6"/>',
  msedge:
    '<path fill="#0a77c8" d="M1 17A15 15 0 0 0 29 23C16 29 4 14 16 10Q8 5 1 17"/> <path fill="#0ca8ef" d="M1 17C2 3 18 0 23 11L19 15C12 7 1 19 10 29Q1 25 1 17"/> <path fill="#05c4a4" d="M1 16C3 0 24-6 30 11C35 28 10 23 15 16C22 18 19 8 11 8C6 8 3 11 1 16Z"/><path fill="#0953a6" d="M15 13C10 18 19 26 29 23Q24 31 14 28C6 25 7 15 15 13"/>',
  explorer:
    '<path fill="#ffac12" d="M1 7Q1 5 3 5H14l4 3h11q2 0 2 2v16H1Z"/><path fill="#fff" d="M3 10h26v8H3Z"/><path fill="#ffd453" d="M1 11h13l3 2h14v12q0 2-2 2H3q-2 0-2-2Z"/><rect x="10" y="21" width="12" height="5" rx="1" fill="#2189d7"/>',
  code: '<path fill="#008be8" d="m1 10 4-4 19 15V11L5 26l-4-4L22 1l9 4v22l-9 4z"/><path fill="#0461a2" d="M22 1v30l9-4V5z"/>',
  antigravity:
    '<path fill="#4776f5" d="M1 26C9 22 8 5 16 5s7 17 15 21h-7c-6 0-6-12-8-12s-2 12-8 12Z"/><path fill="#ef5347" d="M10 10q6-10 12 0l-6 4Z"/><path fill="#f6b21d" d="M1 26q6-2 8-11l4 5q-1 7-12 6"/>',
  notepad:
    '<rect x="5" y="3" width="22" height="26" rx="3" fill="#439de6"/><path fill="#c7ebff" d="M7 8h18v19H7z"/><path stroke="#3984ba" stroke-width="1.4" d="M10 12h12m-12 4h12m-12 4h9"/>',
  github:
    '<circle cx="16" cy="16" r="15" fill="currentColor"/><path fill="var(--card-bg)" d="M11 25v-3Q3 19 7 12l-.2-5 5 2h8l5-2-.2 5Q29 19 21 22v6H11Z"/>',
  bilibili:
    '<path d="M10 3l5 5m7-5-5 5" fill="none" stroke="#fa739c" stroke-width="3"/><rect x="1" y="7" width="30" height="21" rx="6" fill="#fa739c"/><path stroke="white" stroke-width="3" d="M10 14v6m12-6v6"/>',
};
function appIcon(name, site = false) {
  const key = (name || '').toLowerCase().replace(/^www\.|\.exe$|\.com$/g, '');
  if (Object.hasOwn(appArt, key)) {
    return `<span class="app-icon" aria-hidden="true"><svg viewBox="0 0 32 32">${appArt[key]}</svg></span>`;
  }
  if (site) return '<span class="app-icon generic">' + icon('globe') + '</span>';
  const initial = Array.from(processLabel(name))[0].toUpperCase();
  return `<span aria-hidden="true" class="app-icon generic" style="--h:${(initial.codePointAt(0) * 47) % 360}">${escapeHtml(initial)}</span>`;
}
