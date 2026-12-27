function renderReport(markdown) {
  const safe = escapeHtml(markdown || '');
  return safe
    .replace(/^### (.+)$/gm, '<h4 style="margin-top:12px;color:var(--text)">$1</h4>')
    .replace(/^## (.+)$/gm, '<h3 style="margin-top:14px;color:var(--text)">$1</h3>')
    .replace(/^# (.+)$/gm, '<h2 style="margin-top:14px;color:var(--text)">$1</h2>')
    .replace(/\*\*(.+?)\*\*/g, '<strong style="color:var(--text)">$1</strong>')
    .replace(/^[-*] (.+)$/gm, '• $1')
    .replace(/\n/g, '<br>');
}

const modelPreferenceKey = 'pc-time-tracker.ai-model';
let reportSelection = 0;
let aiAvailable = false;
let generatingReport = false;

function selectedReport() {
  return {
    range: $('ai-report-range').value,
    detail: $('ai-report-detail').value,
    model: $('ai-report-model').value,
  };
}

function changeReportModel() {
  try {
    localStorage.setItem(modelPreferenceKey, selectedReport().model);
  } catch {}
  loadAiReport();
}

async function aiRequest(path, options) {
  const response = await fetch(API + '/ai-report' + path, options);
  const json = await response.json();
  if (!response.ok) {
    throw new Error(typeof json.detail === 'string' ? json.detail : 'AI 请求失败');
  }
  return json;
}

function showReport(report) {
  const content = $('ai-report-content');
  const meta = $('ai-report-meta');
  content.classList.toggle('plain', !report);
  if (report) {
    content.innerHTML = renderReport(report.report_markdown);
    meta.textContent =
      report.model + ' · ' + report.generated_at + (report.payload_version === 1 ? ' · 历史报告' : '');
    showChatArea(report.id, report.payload_version === 1);
  } else {
    content.innerHTML =
      '<i data-icon>' +
      icon('stars') +
      '</i><b>暂无匹配的报告</b>' +
      (aiAvailable
        ? '可以先查看将发送的数据，再生成这份报告。'
        : '更换统计范围或模型，查看本地已保存的报告。');
    meta.textContent = '';
    hideChatArea();
  }
}

function updateGenerateButton() {
  const button = $('ai-generate');
  button.disabled = generatingReport || !aiAvailable;
  button.textContent = generatingReport ? '生成中…' : '生成报告';
}

async function loadAiReport() {
  const revision = ++reportSelection;
  const modelSelect = $('ai-report-model');
  const statusLabel = $('ai-report-status');
  statusLabel.textContent = '';
  $('ai-preview-button').disabled = true;
  $('ai-report-content').classList.add('plain');
  aiAvailable = false;
  updateGenerateButton();
  hideChatArea();
  $('ai-report-meta').textContent = '';
  $('ai-report-content').textContent = '正在读取报告…';
  $('ai-preview').style.display = 'none';
  try {
    const { data: status } = await aiRequest('/status');
    if (revision !== reportSelection) return;
    let preferred = modelSelect.value;
    if (!preferred) {
      try {
        preferred = localStorage.getItem(modelPreferenceKey);
      } catch {}
    }
    const archived = status.archived_models || [];
    const selectable = status.models.map((model) => new Option(model.label, model.id));
    const historical = archived.map((id) => new Option(id + '（历史）', id));
    modelSelect.replaceChildren(...selectable, ...historical);
    modelSelect.value = Array.from(modelSelect.options).some((option) => option.value === preferred)
      ? preferred
      : status.default_model;
    modelSelect.disabled = false;
    $('ai-preview-button').disabled = archived.includes(modelSelect.value);
    $('ai-disclosure').textContent =
      '生成报告会向 ' + status.endpoint + ' 发送汇总数据和清洗后的主要标题。标题可能包含项目名或文档名。';
    const { data: report } = await aiRequest('?' + new URLSearchParams(selectedReport()));
    if (revision !== reportSelection) return;
    aiAvailable = status.available && !archived.includes(modelSelect.value);
    statusLabel.textContent = archived.includes(modelSelect.value)
      ? '历史模型仅供查看'
      : status.available
        ? ''
        : '未配置 DEEPSEEK_API_KEY';
    showReport(report);
  } catch (error) {
    if (revision === reportSelection) {
      statusLabel.textContent = error.message;
      $('ai-report-content').textContent = '报告读取失败。';
    }
  } finally {
    updateGenerateButton();
  }
}

async function previewAiReport() {
  const revision = reportSelection;
  const { range, model } = selectedReport();
  if (!model || $('ai-preview-button').disabled) return;
  const details = $('ai-preview');
  const output = $('ai-preview-content');
  details.style.display = 'block';
  details.open = true;
  output.textContent = '正在准备预览…';
  try {
    const preview = await aiRequest('/preview?' + new URLSearchParams({ range, model }));
    if (revision !== reportSelection) return;
    output.textContent =
      '接口 ' +
      preview.endpoint +
      ' · 模型 ' +
      preview.model +
      '\n\n' +
      JSON.stringify(preview.data, null, 2);
  } catch (error) {
    if (revision === reportSelection) output.textContent = error.message;
  }
}

async function generateAiReport() {
  if (!aiAvailable || generatingReport) return;
  const revision = reportSelection;
  const status = $('ai-report-status');
  generatingReport = true;
  updateGenerateButton();
  status.textContent = '正在生成报告…';
  try {
    const { data: report } = await aiRequest('/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(selectedReport()),
    });
    if (revision !== reportSelection) return;
    showReport(report);
    status.textContent = report.cached ? '已使用相同数据的缓存' : '生成完成';
  } catch (error) {
    if (revision === reportSelection) status.textContent = error.message;
  } finally {
    generatingReport = false;
    updateGenerateButton();
  }
}

// ── Chat (inline, below report content) ──
let _chatReportId = null;
let chatRevision = 0;

function showChatArea(reportId, historical) {
  setChatClearConfirmation(false);
  chatRevision += 1;
  _chatReportId = reportId;
  const area = $('ai-chat-area');
  area.style.display = 'block';
  $('chat-messages').innerHTML = '';
  $('chat-input').value = '';
  $('chat-status').textContent = '';
  $('chat-input').disabled = historical || !aiAvailable;
  $('chat-send-btn').disabled = historical || !aiAvailable;
  $('chat-clear').disabled = false;
  if (historical) {
    $('chat-status').textContent = '历史报告未记录生成接口。生成新报告后可以追问。';
  }
  loadChatHistory();
}

function hideChatArea() {
  setChatClearConfirmation(false);
  chatRevision += 1;
  _chatReportId = null;
  $('ai-chat-area').style.display = 'none';
  $('chat-messages').innerHTML = '';
}

async function loadChatHistory() {
  if (!_chatReportId) return;
  const container = $('chat-messages');
  const revision = chatRevision;
  try {
    const res = await fetch(`${API}/ai-report/${_chatReportId}/chat`);
    const json = await res.json();
    if (revision !== chatRevision) return;
    if (!res.ok) throw new Error('读取失败');
    const messages = json.data?.messages || [];
    if (messages.length === 0) {
      container.innerHTML = '<div class="chat-empty">报告已生成，你可以继续向 AI 追问细节。</div>';
      return;
    }
    container.innerHTML = messages
      .map((m) => {
        const role = m.role === 'user' ? 'user' : 'assistant';
        return `<div class="chat-msg ${role}">${escapeHtml(m.content)}</div>`;
      })
      .join('');
    container.scrollTop = container.scrollHeight;
  } catch (e) {
    if (revision === chatRevision) container.innerHTML = '<div class="chat-empty">加载对话历史失败。</div>';
  }
}

async function sendChatMessage() {
  if (!_chatReportId) return;
  const input = $('chat-input');
  const message = input.value.trim();
  if (!message) return;

  const button = $('chat-send-btn');
  if (button.disabled) return;
  const revision = chatRevision;
  const status = $('chat-status');
  const container = $('chat-messages');

  if (container.querySelector('.chat-empty')) container.innerHTML = '';
  const userDiv = document.createElement('div');
  userDiv.className = 'chat-msg user';
  userDiv.textContent = message;
  container.appendChild(userDiv);
  container.scrollTop = container.scrollHeight;

  input.value = '';
  button.disabled = true;
  input.disabled = true;
  $('chat-clear').disabled = true;
  setChatClearConfirmation(false);
  status.textContent = 'AI 思考中...';

  try {
    const res = await fetch(`${API}/ai-report/${_chatReportId}/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message }),
    });
    const json = await res.json();
    if (!res.ok) throw new Error(json.detail || '发送失败');

    if (revision !== chatRevision) return;
    const replyDiv = document.createElement('div');
    replyDiv.className = 'chat-msg assistant';
    replyDiv.innerHTML = renderReport(json.data.assistant_reply);
    container.appendChild(replyDiv);
    container.scrollTop = container.scrollHeight;
    status.textContent = '';
  } catch (e) {
    if (revision === chatRevision) {
      userDiv.remove();
      input.value = message;
      status.textContent = e.message;
    }
  } finally {
    if (revision === chatRevision) {
      button.disabled = false;
      input.disabled = false;
      $('chat-clear').disabled = false;
      input.focus();
    }
  }
}

function setChatClearConfirmation(open) {
  $('chat-clear-confirm').hidden = !open;
}

async function clearChatHistory() {
  if (!_chatReportId || $('chat-clear-confirm').hidden) return;
  const revision = chatRevision;
  const button = $('chat-send-btn');
  if ($('chat-clear').disabled) return;
  const wasDisabled = button.disabled;
  $('chat-clear').disabled = true;
  button.disabled = true;
  setChatClearConfirmation(false);
  try {
    await aiRequest('/' + _chatReportId + '/chat', { method: 'DELETE' });
    if (revision !== chatRevision) return;
    $('chat-messages').innerHTML = '<div class="chat-empty">对话已清空。</div>';
    $('chat-status').textContent = '';
  } catch (error) {
    if (revision === chatRevision) $('chat-status').textContent = error.message;
  } finally {
    if (revision === chatRevision) {
      button.disabled = wasDisabled;
      $('chat-clear').disabled = false;
    }
  }
}

function bindReports() {
  on('ai-report-range', 'change', loadAiReport);
  on('ai-report-detail', 'change', loadAiReport);
  on('ai-report-model', 'change', changeReportModel);
  on('ai-preview-button', 'click', previewAiReport);
  on('ai-generate', 'click', generateAiReport);
  on('chat-send-btn', 'click', sendChatMessage);
  on('chat-input', 'keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      sendChatMessage();
    }
  });
  on('chat-clear', 'click', () => setChatClearConfirmation(true));
  on('confirm-clear', 'click', clearChatHistory);
  on('cancel-clear', 'click', () => setChatClearConfirmation(false));
}
