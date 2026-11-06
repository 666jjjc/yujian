const form = document.querySelector("#scan-form");
const candidatesField = document.querySelector("#candidate-domains");
const countLabel = document.querySelector("#candidate-count");
const submitButton = document.querySelector("#submit-scan");
const formError = document.querySelector("#form-error");
const emptyState = document.querySelector("#empty-state");
const loadingState = document.querySelector("#loading-state");
const resultContent = document.querySelector("#result-content");
let currentResult = null;
let selectedTarget = null;

const conclusionLabels = { suspect: "风险待复核", undetermined: "证据不足", not_triggered: "未触发" };
const evidenceLabels = { complete: "完整", incomplete: "不完整", conflicting: "冲突" };

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function domainsFromField() {
  return candidatesField.value.split(/[\n,，;；\s]+/).map((value) => value.trim()).filter(Boolean);
}

function updateCandidateCount() {
  countLabel.textContent = `${domainsFromField().length} 个域名`;
}

function showState(state) {
  emptyState.hidden = state !== "empty";
  loadingState.hidden = state !== "loading";
  resultContent.hidden = state !== "result";
}

function renderMetrics(summary) {
  const counts = summary.conclusions;
  const values = [["候选数量", summary.candidates], ["已取证", summary.requests_used],
    ["风险待复核", counts.suspect], ["证据不足", counts.undetermined]];
  document.querySelector("#metrics").innerHTML = values.map(([label, value]) =>
    `<div class="metric"><span>${label}</span><strong>${value}</strong></div>`).join("");
}

function renderTable(result) {
  const scoredByDomain = new Map(result.scored.map((row) => [row.domain, row]));
  document.querySelector("#results-body").innerHTML = result.verdicts.map((verdict) => {
    const scored = scoredByDomain.get(verdict.target);
    return `<tr data-target="${escapeHtml(verdict.target)}" class="${selectedTarget === verdict.target ? "selected" : ""}">
      <td class="domain-cell">${escapeHtml(verdict.target)}</td><td class="score">${scored.screen_score}</td>
      <td class="score">${verdict.heuristic_score}</td>
      <td><span class="pill pill-${verdict.evidence_status}">${evidenceLabels[verdict.evidence_status]}</span></td>
      <td><span class="pill pill-${verdict.conclusion}">${conclusionLabels[verdict.conclusion]}</span></td></tr>`;
  }).join("");
  document.querySelectorAll("#results-body tr").forEach((row) => {
    row.addEventListener("click", () => {
      selectedTarget = row.dataset.target;
      renderTable(currentResult);
      renderDetails(currentResult, selectedTarget);
    });
  });
}

function renderDetails(result, target) {
  const verdict = result.verdicts.find((item) => item.target === target);
  const evidence = new Map(result.evidence.map((item) => [item.id, item]));
  document.querySelector("#detail-title").textContent = target || "证据详情";
  if (!verdict) {
    document.querySelector("#signal-list").innerHTML = '<div class="detail-empty">没有可展示的证据。</div>';
    return;
  }
  document.querySelector("#detail-subtitle").textContent = `结论：${conclusionLabels[verdict.conclusion]} · ${evidenceLabels[verdict.evidence_status]}`;
  const verified = verdict.signals.filter((signal) => signal.verified).length;
  document.querySelector("#verified-count").textContent = `${verified}/${verdict.signals.length} 条信号已验证`;
  const signals = verdict.signals.map((signal) => {
    const record = evidence.get(signal.evidence_ref);
    return `<article class="signal-row ${signal.verified ? "" : "failed"}">
      <div class="signal-top"><span class="signal-name">${escapeHtml(signal.name)}</span>
      <span class="pill ${signal.verified ? "pill-complete" : "pill-conflicting"}">${signal.verified ? "已验证" : "未通过"}</span>
      <span class="signal-weight">权重 ${signal.weight} · 贡献 ${signal.weighted}</span></div>
      <p class="signal-judge">${escapeHtml(signal.judge)}${signal.verify_note ? ` · ${escapeHtml(signal.verify_note)}` : ""}</p>
      <div class="signal-ref">证据 ${escapeHtml(signal.evidence_ref)}${record ? ` · SHA-256 ${escapeHtml(record.sha256.slice(0, 16))}…` : ""}</div>
    </article>`;
  }).join("");
  document.querySelector("#signal-list").innerHTML = signals || '<div class="detail-empty">该候选没有可展示的风险信号。</div>';
  const evidenceIds = [...new Set(verdict.signals.map((signal) => signal.evidence_ref))];
  document.querySelector("#evidence-list").innerHTML = evidenceIds.map((id) => {
    const record = evidence.get(id);
    if (!record) return "";
    return `<details class="evidence-item"><summary>${escapeHtml(id)} · ${escapeHtml(record.note)} · SHA-256 ${escapeHtml(record.sha256.slice(0, 16))}…</summary><pre>${escapeHtml(record.content || "二进制证据未提供文本预览")}</pre></details>`;
  }).join("");
}

function renderAudit(records) {
  const labels = { tool_call: "工具调用", score_calc: "分数计算", verify_result: "独立验证", verdict: "结论" };
  document.querySelector("#audit-count").textContent = `${records.length} 条事件`;
  document.querySelector("#audit-list").innerHTML = records.map((record) =>
    `<span class="audit-event" title="${escapeHtml(record.ts)}">${String(record.seq).padStart(2, "0")} · ${labels[record.event] || escapeHtml(record.event)}</span>`).join("");
}

function renderResult(result) {
  currentResult = result;
  selectedTarget = result.verdicts[0]?.target ?? null;
  document.querySelector("#result-run-id").textContent = `运行 ${result.scan_id.slice(0, 12)}`;
  renderMetrics(result.summary);
  renderTable(result);
  renderDetails(result, selectedTarget);
  renderAudit(result.audit);
  showState("result");
}

candidatesField.addEventListener("input", updateCandidateCount);
document.querySelector("#load-sample").addEventListener("click", () => {
  document.querySelector("#brand-label").value = "example";
  document.querySelector("#official-domain").value = "example.com";
  candidatesField.value = "examp1e.com\nexample-download.com\nexample-shop.cn\nexample-soft.com\nunrelated-news.org\nexample.com";
  updateCandidateCount();
  formError.textContent = "";
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  formError.textContent = "";
  const domains = domainsFromField();
  if (!domains.length) {
    formError.textContent = "请至少填写一个候选域名。";
    return;
  }
  submitButton.disabled = true;
  showState("loading");
  try {
    const response = await fetch("/api/scans", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        brand_label: document.querySelector("#brand-label").value,
        official_domain: document.querySelector("#official-domain").value,
        candidates: domains,
      }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    renderResult(data);
  } catch (error) {
    formError.textContent = error.message || "请求失败，请检查服务状态。";
    showState(currentResult ? "result" : "empty");
  } finally {
    submitButton.disabled = false;
  }
});

fetch("/api/health").then((response) => {
  if (!response.ok) throw new Error("offline");
  document.querySelector("#connection-label").textContent = "服务已连接";
}).catch(() => {
  document.querySelector("#connection-label").textContent = "服务未连接";
  document.querySelector(".environment .status-dot").style.background = "#d77f76";
});

updateCandidateCount();
