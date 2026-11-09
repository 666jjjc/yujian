const hero = document.querySelector(".hero");
const sky = document.querySelector("#sky");
const ctx = sky.getContext("2d");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const scanForm = document.querySelector("#scan-form");
const targetInput = document.querySelector("#target-url");
const submitButton = document.querySelector("#submit-scan");
const submitButtonLabel = submitButton.innerHTML;
const settingsDialog = document.querySelector("#settings-dialog");
const settingsForm = document.querySelector("#settings-form");
const settingsFeedback = document.querySelector("#settings-feedback");
const testAgentButton = document.querySelector("#test-agent-connection");
const settingsKey = "domain-review-settings";
const evidenceRows = document.querySelector("#evidence-rows");
const evidenceRecords = new Map();
const tamperedIds = new Set();
const agentNodes = [...document.querySelectorAll(".agent-node")];
const agentLive = document.querySelector("#agent-live");
const agentLiveCurrent = document.querySelector("#agent-live-current");
const agentLiveDetail = document.querySelector("#agent-live-detail");
const agentLiveTrack = document.querySelector("#agent-live-track");
const liveAgentItems = [...document.querySelectorAll("[data-live-agent]")];
const liveAgentOrder = ["retriever", "collector", "judge", "reporter"];
const liveAgentDefaults = {
  retriever: "等待域名任务", collector: "等待风险档位",
  judge: "等待证据链", reporter: "等待复核结论",
};
const liveAgentDetails = {
  retriever: "比较候选域名、官方域名与品牌词，计算相似度和风险档位",
  collector: "保存域名事实，按风险阈值读取页面样本并生成 SHA-256 指纹",
  judge: "独立复算风险信号，检查证据引用、完整性与护栏条件",
  reporter: "汇总分数、证据状态、审计事件和最终核验结论",
};
const starColors = [[236, 242, 249], [203, 221, 248], [240, 224, 200], [212, 224, 236]];
const constellationShape = [[.10, .74], [.12, .44], [.30, .32], [.40, .56], [.55, .62], [.70, .50], [.82, .34], [.93, .18]];
const constellationEdges = [[0, 1], [1, 2], [2, 3], [3, 0], [3, 4], [4, 5], [5, 6], [6, 7]];
let stars = [];
let galaxy = [];
let size = { width: 1, height: 1, dpr: 1 };
let exposure = .02;
let exposureTarget = .36;
let lit = 0;
let litTarget = 1;
let breach = 0;
let breachTarget = 0;
let scanMode = false;
let heroVisible = true;
let frameId = 0;
let animationStopped = false;
let pointer = { x: 0, y: 0, tx: 0, ty: 0 };
let shootingStar = null;
let nextMeteorAt = 0;
let scrollProgress = 0;
let scanTimer = 0;
let startedAt = 0;
let resultData = null;
let originalEvidence = [];

function randomGaussian() {
  const a = Math.max(Math.random(), Number.EPSILON);
  return Math.sqrt(-2 * Math.log(a)) * Math.cos(2 * Math.PI * Math.random());
}

function resizeSky() {
  const rect = hero.getBoundingClientRect();
  size.width = Math.max(1, rect.width);
  size.height = Math.max(1, rect.height);
  size.dpr = Math.min(window.devicePixelRatio || 1, 2);
  sky.width = Math.round(size.width * size.dpr);
  sky.height = Math.round(size.height * size.dpr);
  sky.style.width = `${size.width}px`;
  sky.style.height = `${size.height}px`;
  ctx.setTransform(size.dpr, 0, 0, size.dpr, 0, 0);

  const count = Math.max(110, Math.min(290, Math.round(size.width * size.height / 9200)));
  stars = Array.from({ length: count }, (_, i) => {
    const bright = Math.random() < .11;
    return { x: Math.random() * size.width, y: Math.random() * size.height * .88,
      r: bright ? 1.25 + Math.random() * .85 : .28 + Math.random() * .82,
      a: bright ? .65 + Math.random() * .34 : .13 + Math.random() * .41,
      s: .16 + Math.random() * .72, p: Math.random() * Math.PI * 2,
      color: starColors[i % starColors.length], bright };
  });
  galaxy = Array.from({ length: 145 }, () => {
    const t = Math.random();
    const x = size.width * (.20 + .75 * t);
    const y = size.height * (.56 - .48 * t);
    const dx = size.width * .75;
    const dy = -size.height * .48;
    const length = Math.hypot(dx, dy);
    const offset = randomGaussian() * (size.width < 640 ? 68 : 124);
    return { x: x - dy / length * offset, y: y + dx / length * offset,
      r: .15 + Math.random() * .55, a: .05 + Math.random() * .2, p: Math.random() * Math.PI * 2 };
  });
  paintSky(performance.now());
  if (!reducedMotion && !animationStopped) startSky();
}

function rgba(rgb, alpha) { return `rgba(${rgb.map((n) => Math.round(n)).join(",")},${alpha})`; }
function mixColor(from, to, amount) { return from.map((value, i) => value + (to[i] - value) * amount); }
function clamp01(value) { return Math.max(0, Math.min(1, value)); }

function constellationPoints() {
  const narrow = size.width < 640;
  const box = narrow ? { x0: .06, x1: .94, y0: .50, y1: .15 } : { x0: .05, x1: .96, y0: .63, y1: .11 };
  const px = pointer.x * 10;
  const py = pointer.y * 7;
  return constellationShape.map(([x, y]) => ({
    x: size.width * (box.x0 + (box.x1 - box.x0) * x) + px,
    y: size.height * (box.y0 + (box.y1 - box.y0) * y) + py,
  }));
}

function paintSky(now) {
  const { width, height } = size;
  ctx.clearRect(0, 0, width, height);
  const exp = .18 + .82 * exposure;
  const starShift = breach * .75;
  const baseStar = mixColor([201, 220, 255], [226, 142, 122], starShift);
  const glow = Math.max(1 - exposure * 2.4, 0);
  const horizon = ctx.createRadialGradient(width / 2, height * 1.02, 0, width / 2, height * 1.02, width * .85);
  horizon.addColorStop(0, `rgba(255,168,96,${.12 * glow})`);
  horizon.addColorStop(.42, `rgba(196,124,90,${.045 * glow})`);
  horizon.addColorStop(1, "rgba(196,124,90,0)");
  ctx.fillStyle = horizon;
  ctx.fillRect(0, 0, width, height);

  const red = ctx.createRadialGradient(width / 2, height, 0, width / 2, height, width * .8);
  red.addColorStop(0, `rgba(196,74,52,${.16 * breach})`);
  red.addColorStop(1, `rgba(140,54,42,${.07 * breach})`);
  ctx.fillStyle = red;
  ctx.fillRect(0, 0, width, height);

  for (const star of stars) {
    const twinkle = .58 + .42 * Math.sin(now * .001 * star.s + star.p);
    const color = star.bright ? mixColor(star.color, baseStar, .55) : star.color;
    const alpha = star.a * twinkle * exp * (1 - breach * .45);
    if (star.bright) {
      ctx.beginPath();
      ctx.fillStyle = rgba(color, alpha * .16);
      ctx.arc(star.x, star.y, star.r * 3.2, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.beginPath();
    ctx.fillStyle = rgba(color, alpha);
    ctx.arc(star.x, star.y, star.r, 0, Math.PI * 2);
    ctx.fill();
  }
  for (const point of galaxy) {
    const alpha = point.a * (.78 + .22 * Math.sin(now * .0003 + point.p)) * exp;
    ctx.beginPath();
    ctx.fillStyle = `rgba(188,207,232,${alpha})`;
    ctx.arc(point.x, point.y, point.r, 0, Math.PI * 2);
    ctx.fill();
  }
  drawConstellation(now, baseStar, exp);
  drawMeteor(now);
  if (breach < breachTarget) breach = Math.min(breachTarget, breach + .055);
  else if (breach > breachTarget) breach = Math.max(breachTarget, breach - .055);
  exposure += (exposureTarget - exposure) * .035;
  lit += (litTarget - lit) * .09;
  pointer.x += (pointer.tx - pointer.x) * .05;
  pointer.y += (pointer.ty - pointer.y) * .05;
}

function drawConstellation(now, baseStar, exp) {
  const pts = constellationPoints();
  const aFor = (index) => clamp01(lit - index);
  for (let i = 0; i < constellationEdges.length; i += 1) {
    const [from, to] = constellationEdges[i];
    const alpha = .05 + .26 * aFor(i);
    ctx.beginPath();
    ctx.moveTo(pts[from].x, pts[from].y);
    ctx.lineTo(pts[to].x, pts[to].y);
    ctx.lineWidth = 1;
    ctx.strokeStyle = `rgba(201,220,255,${alpha})`;
    ctx.stroke();
  }
  pts.forEach((point, i) => {
    const amount = aFor(i);
    const pulse = lit >= 8 ? 1 + .035 * Math.sin(now * .0012) : 1;
    const radius = 1.85 * pulse;
    const starColor = mixColor([236, 242, 249], [240, 182, 168], breach * .85);
    const halo = ctx.createRadialGradient(point.x, point.y, 1, point.x, point.y, 13);
    halo.addColorStop(0, rgba(starColor, .24 * amount * exp));
    halo.addColorStop(1, rgba(starColor, 0));
    ctx.fillStyle = halo;
    ctx.beginPath(); ctx.arc(point.x, point.y, 13, 0, Math.PI * 2); ctx.fill();
    ctx.beginPath();
    ctx.fillStyle = rgba(starColor, .18 + .82 * amount);
    ctx.arc(point.x, point.y, radius, 0, Math.PI * 2);
    ctx.fill();
  });
  const edgeIndex = Math.min(7, Math.floor(lit));
  const t = clamp01(lit - edgeIndex);
  const [startIndex, endIndex] = constellationEdges[edgeIndex];
  const start = pts[startIndex]; const end = pts[endIndex];
  ctx.beginPath();
  ctx.fillStyle = "rgba(250,252,255,.94)";
  ctx.arc(start.x + (end.x - start.x) * t, start.y + (end.y - start.y) * t, 1.9, 0, Math.PI * 2);
  ctx.fill();
}

function scheduleMeteor(now) {
  if (!nextMeteorAt) nextMeteorAt = now + 10000 + Math.random() * 9000;
  if (!shootingStar && now >= nextMeteorAt && breachTarget === 0) {
    shootingStar = { x: Math.random() * size.width * .65, y: Math.random() * size.height * .32, start: now, duration: 950 };
    nextMeteorAt = now + 10000 + Math.random() * 9000;
  }
}

function drawMeteor(now) {
  scheduleMeteor(now);
  if (!shootingStar || breachTarget > 0) { shootingStar = null; return; }
  const progress = (now - shootingStar.start) / shootingStar.duration;
  if (progress >= 1) { shootingStar = null; return; }
  const x = shootingStar.x + progress * size.width * .3;
  const y = shootingStar.y + progress * size.height * .26;
  const tail = .24;
  const gradient = ctx.createLinearGradient(x - size.width * tail * .3, y - size.height * tail * .26, x, y);
  gradient.addColorStop(0, "rgba(236,244,252,0)");
  gradient.addColorStop(1, `rgba(236,244,252,${.5 * (1 - progress)})`);
  ctx.beginPath(); ctx.moveTo(x - size.width * tail * .3, y - size.height * tail * .26); ctx.lineTo(x, y);
  ctx.strokeStyle = gradient; ctx.lineWidth = 1.1; ctx.stroke();
}

function skyFrame(now) {
  frameId = 0;
  if (animationStopped || !heroVisible || document.hidden) return;
  paintSky(now);
  frameId = requestAnimationFrame(skyFrame);
}

function startSky() {
  if (reducedMotion || animationStopped || !heroVisible || document.hidden || frameId) return;
  frameId = requestAnimationFrame(skyFrame);
}

function stopSky() {
  if (frameId) cancelAnimationFrame(frameId);
  frameId = 0;
}

function configureMotion() {
  if (reducedMotion) {
    exposure = exposureTarget = 1;
    lit = litTarget = 8;
    paintSky(performance.now());
    return;
  }
  const observer = new IntersectionObserver(([entry]) => {
    heroVisible = entry.isIntersecting;
    if (heroVisible) startSky(); else stopSky();
  }, { threshold: 0, rootMargin: "10% 0px 10% 0px" });
  observer.observe(hero);
}

function updateScrollState() {
  const heroHeight = hero.getBoundingClientRect().height;
  const progress = clamp01(window.scrollY / (heroHeight * .75));
  scrollProgress = progress;
  if (!scanMode) {
    exposureTarget = .36 + progress * .64;
    litTarget = 1 + progress * 6.6;
  }
}

function observeAgentRail() {
  const rail = document.querySelector("#agent-rail");
  const observer = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return;
    agentNodes.forEach((node, index) => window.setTimeout(() => node.classList.add("is-lit"), index * 250));
    document.querySelector("#rail-caption").textContent = "八个核验节点 · 逐项点亮";
    observer.disconnect();
  }, { threshold: .4 });
  observer.observe(rail);
}

function parseTarget(value) {
  const input = value.trim();
  let url;
  try {
    url = new URL(/^[a-z][a-z\d+.-]*:\/\//i.test(input) ? input : `https://${input}`);
  } catch {
    throw new Error("网址格式不正确，请粘贴完整的网站地址。例：https://example.com");
  }
  if (!["http:", "https:"].includes(url.protocol) || !url.hostname || url.username || url.password) {
    throw new Error("请使用以 http:// 或 https:// 开头的网站地址。");
  }
  return { url: url.href, domain: url.hostname.toLowerCase() };
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
}

function wait(ms) { return new Promise((resolve) => window.setTimeout(resolve, ms)); }

function resetLiveAgentActivity(show = false) {
  agentLive.classList.remove("is-visible", "is-error");
  agentLive.setAttribute("aria-hidden", show ? "false" : "true");
  agentLiveCurrent.textContent = "协作团队正在接收任务";
  agentLiveDetail.textContent = "任务进入有界编排流程";
  agentLiveTrack.style.setProperty("--agent-progress", "0%");
  liveAgentItems.forEach((item) => {
    item.classList.remove("is-active", "is-complete", "is-preparing", "is-refreshing");
    item.removeAttribute("aria-current");
    item.querySelector("span").textContent = liveAgentDefaults[item.dataset.liveAgent];
  });
  if (show) requestAnimationFrame(() => agentLive.classList.add("is-visible"));
}

async function updateLiveAgentActivity(event) {
  agentLive.classList.add("is-visible");
  agentLive.setAttribute("aria-hidden", "false");
  agentLiveCurrent.textContent = event.label;
  agentLiveDetail.textContent = event.detail || liveAgentDetails[event.agent] || "状态已写入本次运行轨迹";
  if (event.kind === "agent" || event.agent === "planner") {
    if (event.assignments) {
      liveAgentItems.forEach((item) => {
        const assignment = event.assignments[item.dataset.liveAgent];
        if (!assignment) return;
        item.classList.add("is-preparing");
        item.querySelector("span").textContent = assignment;
      });
    }
    await wait(reducedMotion ? 0 : 160);
    return;
  }
  const activeIndex = liveAgentOrder.indexOf(event.agent);
  if (activeIndex < 0) return;
  const finished = event.step === 7;
  const progress = finished ? 75 : activeIndex * 25;
  agentLiveTrack.style.setProperty("--agent-progress", `${progress}%`);
  liveAgentItems.forEach((item, index) => {
    const active = index === activeIndex && !finished;
    item.classList.remove("is-preparing");
    item.classList.toggle("is-active", active);
    item.classList.toggle("is-complete", finished || index < activeIndex);
    if (active) item.setAttribute("aria-current", "step");
    else item.removeAttribute("aria-current");
  });
  const activeItem = liveAgentItems[activeIndex];
  const task = activeItem.querySelector("span");
  task.textContent = event.label;
  activeItem.classList.remove("is-refreshing");
  void activeItem.offsetWidth;
  activeItem.classList.add("is-refreshing");
  await wait(reducedMotion ? 0 : 310);
}

function failLiveAgentActivity(message) {
  agentLive.classList.add("is-visible", "is-error");
  agentLive.setAttribute("aria-hidden", "false");
  agentLiveCurrent.textContent = message;
  agentLiveDetail.textContent = "当前步骤已停止，已保留此前完成的 Agent 轨迹";
  liveAgentItems.forEach((item) => item.classList.remove("is-active"));
}

function hideLiveAgentActivity() {
  agentLive.classList.remove("is-visible");
  agentLive.setAttribute("aria-hidden", "true");
}

function setText(selector, value) {
  const element = document.querySelector(selector);
  if (!element) throw new Error(`页面缺少必要元素：${selector}。请刷新后重试。`);
  element.textContent = value;
}

function loadSettings() {
  try {
    const saved = JSON.parse(localStorage.getItem(settingsKey) || "{}");
    if (saved.official_domain === "example.com" && saved.brand_label === "example") {
      saved.official_domain = "";
      saved.brand_label = "";
      localStorage.setItem(settingsKey, JSON.stringify(saved));
    }
    if (saved.official_domain) document.querySelector("#official-domain").value = saved.official_domain;
    if (saved.brand_label) document.querySelector("#brand-label").value = saved.brand_label;
    if (saved.api_key) document.querySelector("#api-key").value = saved.api_key;
    if (saved.api_base_url) document.querySelector("#api-base-url").value = saved.api_base_url;
    if (saved.model) document.querySelector("#model-name").value = saved.model;
    document.querySelector("#agent-enabled").checked = saved.agent_enabled === true;
  } catch {
    localStorage.removeItem(settingsKey);
  }
}

function readSettingsForm() {
  return {
    official_domain: document.querySelector("#official-domain").value.trim(),
    brand_label: document.querySelector("#brand-label").value.trim(),
    api_key: document.querySelector("#api-key").value.trim(),
    api_base_url: document.querySelector("#api-base-url").value.trim(),
    model: document.querySelector("#model-name").value.trim(),
    agent_enabled: document.querySelector("#agent-enabled").checked,
  };
}

function showSettingsFeedback(message, state = "") {
  settingsFeedback.textContent = message;
  settingsFeedback.dataset.state = state;
}

function agentEndpointHost(settings) {
  try { return new URL(settings.api_base_url).host; }
  catch { return "未知服务地址"; }
}

function validateAgentSettings(settings) {
  if (!settings.agent_enabled) return null;
  if (!settings.api_key) return { field: "#api-key", message: "启用 Agent 后必须填写 API Key。" };
  if (/\s/.test(settings.api_key)) return { field: "#api-key", message: "API Key 中不能包含空格或换行。" };
  if (!settings.model) return { field: "#model-name", message: "请填写模型名称，例如服务商提供的模型 ID。" };
  let endpoint;
  try { endpoint = new URL(settings.api_base_url); }
  catch { return { field: "#api-base-url", message: "API 地址格式不正确，请填写完整的 http(s) 地址。" }; }
  const local = ["localhost", "127.0.0.1", "::1"].includes(endpoint.hostname);
  if (!local && endpoint.protocol !== "https:") {
    return { field: "#api-base-url", message: "远程模型服务必须使用 HTTPS 地址。" };
  }
  if (local && !["http:", "https:"].includes(endpoint.protocol)) {
    return { field: "#api-base-url", message: "本机模型服务地址必须以 http:// 或 https:// 开头。" };
  }
  return null;
}

function saveSettings(settings = readSettingsForm()) {
  localStorage.setItem(settingsKey, JSON.stringify(settings));
  return settings;
}

async function testAgentConnection() {
  const settings = readSettingsForm();
  const error = validateAgentSettings({ ...settings, agent_enabled: true });
  if (error) {
    showSettingsFeedback(error.message, "error");
    document.querySelector(error.field).focus();
    return;
  }
  const endpointHost = agentEndpointHost(settings);
  testAgentButton.disabled = true;
  testAgentButton.textContent = "正在测试…";
  showSettingsFeedback("正在连接 " + endpointHost + "，首次回应最长可能需要 30 秒…");
  try {
    const response = await fetch("/api/agent/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        api_key: settings.api_key,
        api_base_url: settings.api_base_url,
        model: settings.model,
      }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "模型连接测试失败。");
    showSettingsFeedback(endpointHost + " 已回应 · " + result.latency_ms + " ms · " + result.model, "success");
  } catch (error) {
    const message = error instanceof TypeError
      ? "无法连接核验服务，请确认本地服务已启动。"
      : error.message || "模型连接测试失败。";
    showSettingsFeedback(endpointHost + " · " + message, "error");
  } finally {
    testAgentButton.disabled = false;
    testAgentButton.textContent = "测试模型连接";
  }
}

async function streamScan(payload, onProgress) {
  const response = await fetch("/api/scans/stream", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload) });
  if (!response.ok) {
    const body = await response.json();
    throw new Error(body.error || `HTTP ${response.status}`);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    const frames = buffer.split("\n\n");
    buffer = frames.pop();
    for (const frame of frames) {
      const line = frame.split("\n").find((part) => part.startsWith("data: "));
      if (!line) continue;
      const event = JSON.parse(line.slice(6));
      if (event.error) throw new Error(event.error);
      if (event.done) return event.result;
      if (event.kind === "agent") {
        await onProgress(event);
        continue;
      }
      await onProgress(event);
    }
    if (done) break;
  }
  throw new Error("核验连接中断，请重试");
}

function renderEvidence(records) {
  evidenceRecords.clear();
  tamperedIds.clear();
  originalEvidence = records.map((record) => ({ ...record }));
  records.forEach((record) => evidenceRecords.set(record.id, { ...record }));
  const button = document.querySelector("#tamper-evidence");
  const tamperTarget = records.find((record) => record.id === "ev_004") || records[0];
  button.textContent = tamperTarget ? `篡改 ${tamperTarget.id}` : "篡改证据";
  button.disabled = !tamperTarget;
  document.querySelector("#verify-chain").disabled = records.length === 0;
  const baseline = resultData?.summary?.baseline_known ? "已使用官方基准" : "未建立官方基准";
  document.querySelector("#evidence-context").textContent = records.length
    ? `${baseline} · ${records.length} 条证据`
    : "本次核验 · 暂无证据对象";
  evidenceRows.innerHTML = records.length ? records.map((record) => evidenceRow(record)).join("")
    : '<tr class="empty-row"><td colspan="5">本次没有生成可引用的证据对象。</td></tr>';
  document.querySelector("#chain-message").textContent = "";
  document.querySelector("#verdict-stamp").textContent = "核验完成";
  document.querySelector("#verdict-stamp").className = `verdict-stamp${resultData?.verdicts[0]?.conclusion === "suspect" ? " is-risk" : " is-clear"}`;
}

function evidenceRow(record) {
  const hash = record.sha256 || "";
  const shownHash = hash.length > 10 ? `${hash.slice(0, 4)}…${hash.slice(-4)}` : hash;
  const status = tamperedIds.has(record.id) ? "已篡改" : record.clientStatus || "待校验";
  const statusClass = tamperedIds.has(record.id) || record.clientStatus === "哈希不匹配" ? "is-tampered" : record.clientStatus === "一致" ? "is-valid" : "";
  return `<tr data-id="${escapeHtml(record.id)}" class="${statusClass}"><td>${escapeHtml(record.id)}</td><td>${escapeHtml(record.kind)}</td><td title="${escapeHtml(record.source_url)}">${escapeHtml(record.source_url)}</td><td class="hash-cell" title="${escapeHtml(hash)}">${escapeHtml(shownHash)}</td><td>${escapeHtml(status)}</td></tr>`;
}

function renderEvidenceRows() {
  const records = [...evidenceRecords.values()];
  evidenceRows.innerHTML = records.length ? records.map(evidenceRow).join("")
    : '<tr class="empty-row"><td colspan="5">本次没有生成可引用的证据对象。</td></tr>';
}

async function sha256(text) {
  const bytes = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

async function verifyEvidence(showProgress = true) {
  const records = [...evidenceRecords.values()];
  if (!records.length) return { valid: 0, invalid: 0 };
  const rows = [...evidenceRows.querySelectorAll("tr[data-id]")];
  let valid = 0;
  let invalid = 0;
  for (let index = 0; index < records.length; index += 1) {
    const record = records[index];
    const row = rows[index];
    row.classList.remove("is-valid", "is-invalid", "is-checking", "is-tampered");
    if (showProgress) {
      row.classList.add("is-checking");
      await wait(210);
    }
    const text = tamperedIds.has(record.id) ? `${record.content || ""}#` : record.content || "";
    const matches = record.kind !== "text" || await sha256(text) === record.sha256;
    record.clientStatus = matches ? "一致" : "哈希不匹配";
    row.classList.remove("is-checking");
    row.classList.add(matches ? "is-valid" : "is-invalid");
    row.lastElementChild.textContent = record.clientStatus;
    if (matches) valid += 1; else invalid += 1;
  }
  const message = document.querySelector("#chain-message");
  if (invalid) {
    const failed = records.findIndex((record) => record.clientStatus !== "一致") + 1;
    message.textContent = `链条中断：第 ${failed} 条指纹不匹配。`;
  } else {
    message.textContent = `证据指纹一致：${valid} / ${records.length}。`;
  }
  return { valid, invalid };
}

function resetEvidence() {
  tamperedIds.clear();
  evidenceRecords.clear();
  originalEvidence.forEach((record) => evidenceRecords.set(record.id, { ...record, clientStatus: undefined }));
  renderEvidenceRows();
  document.querySelector("#chain-message").textContent = "证据状态已重置。";
}

function showResult(result) {
  resultData = result;
  const verdict = result.verdicts[0];
  renderEvidence(result.evidence);
  document.querySelector("#verdict-stamp").textContent = verdict.conclusion === "suspect" ? "疑似风险" : verdict.conclusion === "undetermined" ? "证据不足" : "未触发";
  document.querySelector("#verdict-stamp").className = `verdict-stamp${verdict.conclusion === "suspect" ? " is-risk" : " is-clear"}`;
  const memberNames = { retriever: "检索", collector: "取证", judge: "判定", reporter: "报告" };
  const members = new Set(result.agent?.status === "active"
    ? result.agent.team_plan.members : Object.keys(memberNames));
  const fallbackMessage = result.agent?.message || "模型规划未完成";
  document.querySelector("#team-status").textContent = result.agent?.status === "active"
    ? `模型建议 ${[...members].map((member) => memberNames[member]).join(" / ")} · 四类规则角色全量执行`
    : result.agent?.status === "fallback" ? fallbackMessage + " · 规则团队执行" : "本地规则团队执行 · 模型规划未启用";
  document.querySelectorAll(".agent-profile").forEach((profile) => {
    profile.classList.add("is-selected");
  });
  document.querySelector("#budget-used").textContent = result.summary.requests_used;
  renderAudit(result.audit || []);
  const retryCount = verdict.self_loop_rounds;
  document.querySelector("#feedback-state").textContent = retryCount
    ? `本次触发反馈重试 ${retryCount}/1 · ${verdict.evidence_status === "complete" ? "证据复核通过" : "证据仍不完整，结论保持审慎"}`
    : verdict.evidence_status === "complete" ? "首轮证据复核完成 · 未触发重试"
      : "证据不足 · 未触发重试（取证档位或预算限制）";
  document.querySelector("#rail-caption").textContent = result.agent?.status === "active"
    ? `模型建议 ${result.agent.team_plan.members.map((member) => memberNames[member]).join(" / ")} · 四类规则角色均已执行`
    : result.agent?.status === "fallback" ? fallbackMessage + " · 本地规则团队完成核验" : "本地规则团队完成核验";
}

function renderAudit(events) {
  const labels = {
    model_decision: "规划决策",
    agent_handoff: "Agent 交接",
    tool_call: "工具调用",
    score_calc: "风险评分",
    verify_result: "证据复核",
    feedback_retry: "反馈重试",
    verdict: "结论收敛",
  };
  const details = (event) => {
    if (event.event === "tool_call") return `${event.tool} · ${event.result?.ok === false ? "未取得样本" : "完成"}`;
    if (event.event === "verify_result") return `证据${event.evidence_status} · 复核分 ${event.verified_score}`;
    if (event.event === "verdict") return `${event.conclusion} · 深度 ${event.depth}`;
    if (event.event === "feedback_retry") return `${event.action} · ${event.loop}/1`;
    if (event.event === "model_decision") return event.fallback ? "规划降级至规则团队" : `team_plan · ${event.model}`;
    if (event.event === "agent_handoff") {
      const names = { retriever: "检索", collector: "取证", judge: "判定", reporter: "报告" };
      return `${names[event.agent] || event.agent} · ${event.output?.evidence_status || event.output?.conclusion || "交接完成"}`;
    }
    return event.tool || event.rule_version || event.event;
  };
  const list = document.querySelector("#audit-events");
  document.querySelector("#audit-count").textContent = `${events.length} 条事件`;
  list.innerHTML = events.length ? events.map((event, index) =>
    `<li><span class="audit-index">${String(index + 1).padStart(2, "0")}</span><strong>${labels[event.event] || "运行事件"}</strong><span>${escapeHtml(details(event))}</span></li>`
  ).join("") : '<li class="audit-empty">本次没有产生审计事件。</li>';
}

async function submitScan() {
  let target;
  try { target = parseTarget(targetInput.value); }
  catch (error) { targetInput.setCustomValidity(error.message); targetInput.reportValidity(); return; }
  targetInput.setCustomValidity("");
  const officialDomain = document.querySelector("#official-domain").value.trim();
  const brandLabel = document.querySelector("#brand-label").value.trim();
  const savedSettings = JSON.parse(localStorage.getItem(settingsKey) || "{}");
  const settingsError = validateAgentSettings(savedSettings);
  if (settingsError) {
    showSettingsFeedback(settingsError.message, "error");
    settingsDialog.showModal();
    document.querySelector(settingsError.field).focus();
    return;
  }
  submitButton.disabled = true;
  submitButton.textContent = "正在核验…";
  document.querySelector("#step-label").dataset.error = "false";
  scanMode = true;
  document.body.classList.remove("breach");
  breachTarget = 0;
  lit = 0; litTarget = 0;
  exposureTarget = .36;
  resetLiveAgentActivity(true);
  document.querySelector("#progress-fill").style.width = "0%";
  document.querySelector("#elapsed-time").textContent = "0.0s";
  document.querySelector("#veil").classList.remove("is-visible");
  startedAt = performance.now();
  window.clearInterval(scanTimer);
  scanTimer = window.setInterval(() => {
    document.querySelector("#elapsed-time").textContent = `${((performance.now() - startedAt) / 1000).toFixed(1)}s`;
  }, 100);
  window.scrollTo({ top: 0, behavior: reducedMotion ? "auto" : "smooth" });
  try {
    const result = await streamScan({
      official_domain: officialDomain,
      brand_label: brandLabel,
      candidates: [target.domain],
      agent_enabled: savedSettings.agent_enabled === true,
      ...(savedSettings.agent_enabled ? {
        api_key: savedSettings.api_key,
        api_base_url: savedSettings.api_base_url,
        model: savedSettings.model,
      } : {}),
    }, async (event) => {
      if (event.kind === "agent") {
        setText("#step-label", event.label);
        document.querySelector("#team-status").textContent = event.label;
        await updateLiveAgentActivity(event);
        return;
      }
      const step = Math.min(8, event.step + 1);
      setText("#step-label", `第 ${step} 步 / 8 · ${event.label}`);
      if (event.label.includes("重试")) document.querySelector("#feedback-state").textContent = event.label;
      document.querySelector("#progress-fill").style.width = `${step / 8 * 100}%`;
      litTarget = step;
      exposureTarget = .36 + step / 8 * .55;
      agentNodes.forEach((node, index) => node.classList.toggle("is-lit", index < step));
      await updateLiveAgentActivity(event);
    });
    showResult(result);
    document.querySelector("#step-label").dataset.error = "false";
    const verdict = result.verdicts[0];
    if (verdict.conclusion === "suspect") {
      breachTarget = 1;
      shootingStar = null;
      document.body.classList.add("breach");
    }
    clearInterval(scanTimer);
    scanMode = false;
    exposureTarget = verdict.conclusion === "suspect" ? .72 : .91;
    litTarget = 8;
    await verifyEvidence(false);
    await wait(reducedMotion ? 0 : 520);
    openVerdictOverlay(result);
    hideLiveAgentActivity();
  } catch (error) {
    clearInterval(scanTimer);
    scanMode = false;
    const message = error instanceof TypeError
      ? "核验服务暂时连不上，请确认服务已启动后重试。"
      : error.message || "这次核验没有完成，请稍后重试。";
    setText("#step-label", message);
    document.querySelector("#step-label").dataset.error = "true";
    document.querySelector("#progress-fill").style.width = "0%";
    failLiveAgentActivity(message);
  } finally {
    submitButton.disabled = false;
    submitButton.innerHTML = submitButtonLabel;
  }
}

function openVerdictOverlay(result) {
  const verdict = result.verdicts[0];
  const signals = verdict.signals.length;
  const veil = document.querySelector("#veil");
  const risky = verdict.conclusion === "suspect";
  veil.classList.toggle("is-safe", !risky);
  document.querySelector("#overlay-kicker").textContent = risky ? "SCAN REVIEW · RISK SIGNALS" : "SCAN REVIEW · COMPLETE";
  document.querySelector("#overlay-title").textContent = risky
    ? "发现需复核的风险信号。"
    : verdict.conclusion === "undetermined" ? "证据不足，暂不能判断。" : "未发现明确风险信号。";
  const baselineNote = verdict.baseline_known ? "" : "未建立官方基准，仅完成独立风险分析；";
  document.querySelector("#overlay-summary").textContent = risky
    ? `${verdict.target} · ${signals} 条风险信号，需人工复核。`
    : verdict.conclusion === "undetermined" ? `${verdict.target} · ${baselineNote}仍建议人工复核域名与页面来源。`
      : `${verdict.target} · 初筛未达到深度取证门槛，仍建议核对文件名与域名。`;
  document.querySelector("#overlay-evidence-count").textContent = result.evidence.length;
  const verified = [...evidenceRecords.values()].filter((record) => record.clientStatus === "一致").length;
  document.querySelector("#overlay-verified-count").textContent = `${verified}/${evidenceRecords.size}`;
  document.querySelector("#overlay-rounds").textContent = verdict.self_loop_rounds;
  const assessment = result.assessment || [];
  document.querySelector("#overlay-assessment").innerHTML = assessment.map((item) => {
    const tone = ["danger", "warning"].includes(item.tone) ? " is-" + item.tone : "";
    return '<div class="' + tone.trim() + '">'
      + '<span>' + escapeHtml(item.title) + '</span>'
      + '<strong>' + escapeHtml(item.value) + '</strong>'
      + '<small>' + escapeHtml(item.advice) + '</small></div>';
  }).join("");
  document.querySelector("#open-full-report").href = result.report_url || "#";
  veil.classList.add("is-visible");
  veil.setAttribute("aria-hidden", "false");
}

function closeRiskOverlay() {
  const veil = document.querySelector("#veil");
  veil.classList.remove("is-visible");
  veil.classList.remove("is-safe");
  veil.setAttribute("aria-hidden", "true");
}

function resetScan() {
  closeRiskOverlay();
  document.body.classList.remove("breach");
  breachTarget = 0;
  scanMode = false;
  exposureTarget = .36;
  litTarget = 1;
  resetLiveAgentActivity(false);
  document.querySelector("#progress-fill").style.width = "0%";
  document.querySelector("#step-label").textContent = "离线演示 · 不访问目标网站";
  document.querySelector("#elapsed-time").textContent = "0.0s";
  targetInput.value = "";
  document.querySelector("#verdict-stamp").textContent = "等待核验";
  document.querySelector("#verdict-stamp").className = "verdict-stamp";
  document.querySelector("#evidence-context").textContent = "离线演示数据 · 暂无证据";
  document.querySelector("#verify-chain").disabled = true;
  document.querySelector("#tamper-evidence").disabled = true;
  document.querySelector("#tamper-evidence").textContent = "篡改证据";
  evidenceRecords.clear(); tamperedIds.clear(); originalEvidence = []; resultData = null;
  evidenceRows.innerHTML = '<tr class="empty-row"><td colspan="5">粘贴网址并完成核验后，证据会出现在这里。</td></tr>';
  document.querySelector("#chain-message").textContent = "";
  agentNodes.forEach((node) => node.classList.remove("is-lit"));
  document.querySelector("#rail-caption").textContent = "等待一次核验";
  document.querySelector("#top").scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth" });
  window.setTimeout(() => targetInput.focus(), 350);
}

scanForm.addEventListener("submit", (event) => { event.preventDefault(); submitScan(); });
document.querySelector("#open-settings").addEventListener("click", () => settingsDialog.showModal());
document.querySelector("#close-settings").addEventListener("click", () => settingsDialog.close());
document.querySelector("#dismiss-settings").addEventListener("click", () => settingsDialog.close());
settingsDialog.addEventListener("close", () => {
  if (!localStorage.getItem(settingsKey)) saveSettings();
});
settingsForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const settings = readSettingsForm();
  const error = validateAgentSettings(settings);
  if (error) {
    showSettingsFeedback(error.message, "error");
    document.querySelector(error.field).focus();
    return;
  }
  saveSettings(settings);
  if (settings.api_key && !settings.agent_enabled) {
    showSettingsFeedback("API Key 已保存，但 Agent 开关未开启，核验时不会调用模型。", "warning");
    setText("#step-label", "API Key 已保存 · Agent 尚未启用");
    return;
  }
  showSettingsFeedback(settings.agent_enabled
    ? "配置已保存，下一次核验会调用规划 Agent。"
    : "设置已保存，本次使用本地规则 Agent。", "success");
  setText("#step-label", settings.agent_enabled ? "Agent 配置已保存" : "设置已保存");
  settingsDialog.close();
  targetInput.focus();
});
settingsForm.addEventListener("input", () => showSettingsFeedback(""));
testAgentButton.addEventListener("click", testAgentConnection);
targetInput.addEventListener("input", () => targetInput.setCustomValidity(""));
document.querySelector("#sample-link").addEventListener("click", () => {
  document.querySelector("#official-domain").value = "example.com";
  document.querySelector("#brand-label").value = "example";
  saveSettings();
  targetInput.value = "https://example-download.com/";
  scanForm.requestSubmit();
});
document.querySelector("#verify-chain").addEventListener("click", () => verifyEvidence(true));
document.querySelector("#tamper-evidence").addEventListener("click", () => {
  const record = evidenceRecords.get("ev_004") || evidenceRecords.values().next().value;
  if (!record) return;
  tamperedIds.add(record.id);
  record.clientStatus = "已篡改";
  renderEvidenceRows();
  document.querySelector("#chain-message").textContent = `已改动 ${record.id} 一个字符（仅本页演示，源证据未更改）。`;
});
document.querySelector("#reset-evidence").addEventListener("click", resetEvidence);
document.querySelector("#view-evidence").addEventListener("click", () => {
  closeRiskOverlay();
  document.querySelector("#evidence").scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth" });
});
document.querySelector("#scan-another").addEventListener("click", resetScan);
document.querySelector("#veil").addEventListener("click", (event) => {
  if (event.target.id === "veil") closeRiskOverlay();
});
document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeRiskOverlay(); });

document.querySelector("#official-domain").addEventListener("input", (event) => {
  const brand = document.querySelector("#brand-label");
  const value = event.target.value.trim().toLowerCase();
  if (value && !brand.dataset.edited) brand.value = value.split(".")[0];
});
document.querySelector("#brand-label").addEventListener("input", (event) => { event.target.dataset.edited = "true"; });

const railObserver = new IntersectionObserver(([entry], observer) => {
  if (!entry.isIntersecting) return;
  agentNodes.forEach((node, index) => window.setTimeout(() => node.classList.add("is-lit"), index * 250));
  document.querySelector("#rail-caption").textContent = "八个核验节点 · 逐项点亮";
  observer.disconnect();
}, { threshold: .35 });
railObserver.observe(document.querySelector("#agent-rail"));

if (!reducedMotion) {
  const riseTitles = [...document.querySelectorAll(".hero h1, .problem-section h2, .closing-section h2")];
  document.documentElement.classList.add("motion-ready");
  const riseObserver = new IntersectionObserver((entries, observer) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      entry.target.classList.add("is-risen");
      observer.unobserve(entry.target);
    });
  }, { threshold: .35 });
  riseTitles.forEach((title) => { title.classList.add("rise-title"); riseObserver.observe(title); });
}

window.addEventListener("pointermove", (event) => {
  pointer.tx = (event.clientX / Math.max(window.innerWidth, 1) - .5) * 2;
  pointer.ty = (event.clientY / Math.max(window.innerHeight, 1) - .5) * 2;
}, { passive: true });
window.addEventListener("scroll", updateScrollState, { passive: true });
document.addEventListener("visibilitychange", () => { if (document.hidden) stopSky(); else startSky(); });
document.querySelector("#veil").addEventListener("transitionend", (event) => {
  if (event.propertyName === "opacity" && document.querySelector("#veil").classList.contains("is-visible")) document.querySelector("#view-evidence").focus();
});
window.addEventListener("beforeunload", () => { animationStopped = true; stopSky(); });

let resizeTimer;
window.addEventListener("resize", () => {
  window.clearTimeout(resizeTimer);
  resizeTimer = window.setTimeout(resizeSky, 180);
});

fetch("/api/health").then((response) => {
  if (!response.ok) throw new Error("offline");
  document.querySelector(".nav-cta").setAttribute("aria-label", "本地核验服务已连接，开始核验");
}).catch(() => {
  setText("#step-label", "API 未连接");
});

resizeSky();
configureMotion();
updateScrollState();
loadSettings();
if (!localStorage.getItem(settingsKey)) settingsDialog.showModal();
