// The running FastAPI server serves a single HTML file on each request.
import { readFileSync, realpathSync, renameSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const source = (name) => readFileSync(new URL(name, import.meta.url), 'utf8').replace(/\r\n/g, '\n');
const scripts = ['icons', 'landscape', 'overview', 'categories', 'activity', 'reports', 'app'];

export function buildDashboard() {
  return source('index.html')
    .replace('<!-- styles -->', () => '<style>\n' + source('dashboard.css') + '</style>')
    .replace(
      '<!-- scripts -->',
      () =>
        '<script>\n' +
        scripts.map((name) => '// ── ' + name + ' ──\n' + source(name + '.js')).join('\n') +
        '</script>'
    );
}

// On Windows the project may be reached through a junction.
if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const output = new URL('../static/dashboard.html', import.meta.url);
  const temp = new URL('dashboard.html.tmp', output);
  writeFileSync(temp, buildDashboard());
  renameSync(temp, output);
}
