const reportId = new URLSearchParams(window.location.search).get('scan') || '';
const loading = document.querySelector('#report-loading');
const errorBox = document.querySelector('#report-error');
const content = document.querySelector('#report-content');

function escapeHtml(value) {
  const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' };
  return String(value ?? '').replace(/[&<>"']/g, (char) => entities[char]);
}

function toneClass(tone) { return ['danger', 'warning'].includes(tone) ? ' is-' + tone : ''; }
function labelValue(value) {
  const labels = {
    complete: '完整', incomplete: '不完整', conflicting: '存在冲突',
    offline_fixture: '离线样本', live: '在线取证',
    degraded: '规则决策', online: '模型辅助',
    suspect: '疑似风险', undetermined: '证据不足', not_triggered: '未触发',
  };
  return labels[value] || value;
}
function localTime(value) {
  try {
    return new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'medium' }).format(new Date(value));
  } catch {
    return value;
  }
}
function auditDetail(event) {
  if (event.event === 'tool_call') return (event.tool || '工具') + ' · ' + (event.result?.ok === false ? '未取得样本' : '完成');
  if (event.event === 'agent_handoff') return (event.agent || 'Agent') + ' · 交接完成';
  if (event.event === 'verify_result') return '证据状态 ' + event.evidence_status + ' · 复核分 ' + event.verified_score;
  if (event.event === 'model_decision') return event.fallback ? '模型规划降级至规则团队' : '模型 team_plan 已通过结构校验';
  if (event.event === 'feedback_retry') return '取证反馈重试 ' + event.loop + '/1';
  if (event.event === 'verdict') return '结论 ' + event.conclusion + ' · 深度 ' + event.depth;
  return event.event || '运行事件';
}

function render(report) {
  document.title = '域鉴报告 · ' + report.target;
  document.querySelector('#report-target').textContent = report.target;
  document.querySelector('#report-summary').textContent = report.overall.summary;
  document.querySelector('#report-overall').textContent = report.overall.value;
  document.querySelector('.overall').className = 'overall' + toneClass(report.overall.tone);
  document.querySelector('#report-generated').textContent = '报告 ' + report.report_id.slice(0, 10) + ' · ' + localTime(report.generated_at);

  const metrics = [
    ['初筛分', report.technical.screen_score],
    ['验证分', report.technical.heuristic_score],
    ['取证深度', report.technical.depth],
    ['证据状态', labelValue(report.technical.evidence_status)],
    ['反馈轮次', report.technical.self_loop_rounds + '/1'],
  ];
  document.querySelector('#report-metrics').innerHTML = metrics.map((item) =>
    '<div><span>' + escapeHtml(item[0]) + '</span><strong>' + escapeHtml(item[1]) + '</strong></div>').join('');

  document.querySelector('#report-assessment').innerHTML = report.assessment.map((item) =>
    '<div class="assessment-row' + toneClass(item.tone) + '">'
    + '<span>' + escapeHtml(item.title) + '</span><strong>' + escapeHtml(item.value) + '</strong>'
    + '<p>' + escapeHtml(item.basis) + '</p><p>' + escapeHtml(item.advice) + '</p></div>').join('');

  document.querySelector('#report-recommendations').innerHTML = report.recommendations.map((item) =>
    '<li>' + escapeHtml(item) + '</li>').join('');

  document.querySelector('#report-signals').innerHTML = report.signals.length ? report.signals.map((signal) =>
    '<tr><td>' + escapeHtml(signal.label) + '</td><td>' + escapeHtml(signal.weighted) + '</td>'
    + '<td class="' + (signal.verified ? 'is-verified' : 'is-unverified') + '">' + (signal.verified ? '通过' : '未通过') + '</td>'
    + '<td>' + escapeHtml(signal.judge) + '</td><td>' + escapeHtml(signal.evidence_ref) + '</td></tr>').join('')
    : '<tr><td colspan="5">当前没有生成可验证的风险信号。</td></tr>';

  document.querySelector('#report-evidence').innerHTML = report.evidence.map((item) =>
    '<div class="evidence-item"><strong>' + escapeHtml(item.id) + '</strong>'
    + '<div><p>' + escapeHtml(item.source_url) + '</p><p>' + escapeHtml(item.excerpt || '无文本摘要') + '</p></div>'
    + '<div class="evidence-meta"><span>' + escapeHtml(item.kind) + ' · ' + escapeHtml(item.note) + '</span><span>'
    + escapeHtml(localTime(item.fetched_at)) + '</span><span>SHA-256 ' + escapeHtml(item.sha256) + '</span></div></div>').join('');

  const agentText = report.agent.status === 'active' ? '模型规划与规则团队协同完成'
    : report.agent.status === 'fallback' ? (report.agent.message || '模型规划降级，规则团队完成')
      : '模型规划未启用，规则团队完成全部护栏流程';
  document.querySelector('#report-agent-summary').textContent = agentText;
  document.querySelector('#report-audit').innerHTML = report.audit.map((event, index) =>
    '<li><span>' + String(index + 1).padStart(2, '0') + '</span><strong>' + escapeHtml(event.event) + '</strong><p>'
    + escapeHtml(auditDetail(event)) + '</p></li>').join('');

  const method = [
    ['运行模式', labelValue(report.technical.run_mode)], ['决策模式', labelValue(report.technical.decision_mode)],
    ['规则版本', report.technical.rule_version], ['官方基准', report.technical.baseline_known ? report.technical.official : '未建立'],
    ['请求预算', report.technical.requests_used + ' / ' + report.technical.requests_limit],
    ['证据数量', report.evidence.length], ['信号数量', report.signals.length], ['报告 ID', report.report_id.slice(0, 12)],
  ];
  document.querySelector('#report-method').innerHTML = method.map((item) =>
    '<div><span>' + escapeHtml(item[0]) + '</span><strong>' + escapeHtml(item[1]) + '</strong></div>').join('');
  document.querySelector('#report-disclaimer').textContent = report.disclaimer
    + '。网站功能性和广告风险仅依据本次取得的页面样本，不代表持续监控结果。';
}

async function loadReport() {
  if (!/^[0-9a-f]{32}$/.test(reportId)) throw new Error('报告链接无效，请重新完成一次核验。');
  const response = await fetch('/api/reports/' + reportId);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || '报告读取失败。');
  render(data);
  loading.hidden = true;
  content.hidden = false;
}

loadReport().catch((error) => {
  loading.hidden = true;
  errorBox.hidden = false;
  errorBox.textContent = error.message;
});
