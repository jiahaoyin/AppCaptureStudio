const $ = (s) => document.querySelector(s);
const content = $("#content"),
  modal = $("#modal"),
  mb = $("#modal-body");
const preview = $("#image-preview");
const previewImage = $("#preview-image");
const previewStatus = $("#preview-status");
const previewSelection = $("#preview-select");
let previewItems = [],
  previewIndex = 0;
const names = {
  overview: "工作台",
  fusion: "平台生产",
  projects: "应用与任务",
  agent: "应用对话",
  assets: "交付中心",
  env: "设备与配置",
};
const words = {
  queued: "排队中",
  running: "执行中",
  waiting: "等待重试",
  ready: "包已就绪",
  attention: "待处理",
  review: "待审核",
  rejected: "已打回",
  delivered: "已交付",
  failed: "失败",
  cancelling: "正在取消",
  cancelled: "已取消",
  unstarted: "未开始",
  device: "在线",
  offline: "离线",
  unauthorized: "待授权",
};
const lines = {
  overview: "M3 3h7v8H3z M14 3h7v5h-7z M3 15h7v6H3z M14 12h7v9h-7z",
  fusion: "M3 5h8v6H3z M13 13h8v6h-8z M7 11v5h6 M17 13V8h-6",
  projects: "M3 7V5h6l2 2h10v13H3z",
  jobs: "M8 6h13 M8 12h13 M8 18h13 M3 6h1 M3 12h1 M3 18h1",
  agent: "M4 5h16v12H9l-5 4V5z M8 9h8 M8 13h6",
  assets: "M3 8l9-5 9 5v10l-9 4-9-4z M3 8l9 4 9-4 M12 12v10",
  env: "M6 2h12v20H6z M10 18h4",
  capture:
    "M4 9V4h5 M15 4h5v5 M20 15v5h-5 M9 20H4v-5 M8 12a4 4 0 1 0 8 0a4 4 0 1 0-8 0",
  plus: "M12 5v14 M5 12h14",
  arrow: "M4 12h15 M13 6l6 6-6 6",
  back: "M20 12H5 M11 6l-6 6 6 6",
  download: "M12 3v12 M7 10l5 5 5-5 M4 16v4h16v-4",
  external: "M13 4h7v7 M20 4l-9 9 M10 4H4v16h16v-6",
  clock: "M12 3a9 9 0 1 0 .1 0 M12 7v5l3 2",
};
const icon = (k) =>
  `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${lines[k]}"/></svg>`;
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const path = (id, file) =>
  `/api/jobs/${encodeURIComponent(id)}/file/${encodeURIComponent(file)}`;
const tag = (s) => `<span class="tag ${esc(s)}">${esc(words[s] || s)}</span>`;
const button = (action, label, style = "") =>
  `<button class="${style}" data-act="${esc(action)}">${label}</button>`;
function actionLink(href, label, { glyph, style = "", external = false, id = "" } = {}) {
  return `<a class="btn${style ? ` ${style}` : ""}" href="${esc(href)}"${external ? ' target="_blank" rel="noopener"' : ""}${id ? ` id="${esc(id)}"` : ""}>${glyph ? icon(glyph) : ""}<span>${esc(label)}</span></a>`;
}
const backToProjects = () =>
  actionLink("#" + detailListSection, "返回" + names[detailListSection], { glyph: "back", style: "quiet" });
const archiveFiles = [
  ["capture.apk", "截图 APK"],
  ["product_profile.json", "产品画像"],
  ["capture_plan.json", "截图配方"],
  ["build_attestation.json", "构建证明"],
];
const empty = (s) => `<div class="empty">${esc(s)}</div>`;
const field = (title, html, hint = "") =>
  `<label class="field"><span>${title}</span>${html}${hint ? `<small>${hint}</small>` : ""}</label>`;
const input = (id, value = "", extra = "") =>
  `<input id="${id}" value="${esc(value)}" ${extra}>`;
function head(title, cta = "", meta = "") {
  $("#page-actions").innerHTML = meta ? "" : cta;
  document.title = `${title} · Android Capture Studio`;
  if (meta)
    return `<div class="page-head"><div><h1>${title}</h1><p>${meta}</p></div>${cta}</div>`;
  return `<h1 class="sr-only">${title}</h1>`;
}
let state = { projects: [], jobs: [] },
  env = { devices: [], tools: {} },
  detail,
  editKey,
  renderId = 0;
let selected = new Set(),
  toastTimer,
  refreshing = false;
let fullRefreshes = 0;
let captureAppReady = false;
let stateLoaded = false;
let jobsByProject = new Map();
let stateRead = null;
let environmentRead = null;
let environmentLoaded = false;
const route = () => location.hash.slice(1) || "overview";
const nav = () => {
  const section = route().split("/")[0];
  return section === "jobs" ? "projects" : section;
};
const activeJob = (j) =>
  j && ["queued", "running", "waiting", "cancelling"].includes(j.state);
const cancelButton = (j) =>
  j && ["queued", "waiting", "running"].includes(j.state)
    ? button("cancel-job:" + j.id, "取消任务", "link")
    : "";
const latestJob = (jobs) =>
  jobs.find((j) => j.state === "running") ||
  jobs.find(activeJob) ||
  jobs.find((j) => j.state !== "cancelled") ||
  jobs[0];
const jobTime = (value) =>
  value ? new Date(value).toLocaleString("zh-CN", { hour12: false }) : "";
const projectJobs = (id) => jobsByProject.get(id) || [];
const openProject = (id) => {
  location.hash = "projects/" + id;
};

const pageSizes = [20, 50, 100];
const listStorageKey = "capture-studio:list-views:v1";
const statusGroups = [
  ["", "全部", null],
  ["active", "处理中", ["queued", "running", "waiting", "cancelling"]],
  ["issues", "需处理", ["attention", "failed", "rejected"]],
  ["review", "待审核", ["review"]],
  ["delivered", "已交付", ["delivered"]],
  ["unstarted", "未开始", ["unstarted"]],
];
const listViews = readListViews();
let detailListSection = "projects";
try {
  const saved = sessionStorage.getItem("capture-studio:detail-list");
  if (listViews[saved]) detailListSection = saved;
} catch { /* Use the application list when browser storage is unavailable. */ }
const renderedHTML = new WeakMap();
function updateHTML(element, html) {
  if (renderedHTML.get(element) === html) return;
  element.innerHTML = html;
  renderedHTML.set(element, html);
}
function readListViews() {
  let saved = {};
  try {
    const value = JSON.parse(sessionStorage.getItem(listStorageKey));
    if (value && typeof value === "object") saved = value;
  } catch { /* A disabled or unavailable browser store uses in-memory state. */ }
  return Object.fromEntries(["projects", "fusion", "assets"].map((section) => {
    const value = saved[section] || {};
    const statuses = new Set([...statusGroups.map(([key]) => key), ...Object.keys(words)]);
    return [section, {
      search: typeof value.search === "string" ? value.search : "",
      status: statuses.has(value.status) ? value.status : "",
      batch: typeof value.batch === "string" ? value.batch : "",
      page: Number.isSafeInteger(value.page) && value.page > 0 ? value.page : 1,
      pageSize: pageSizes.includes(value.pageSize) ? value.pageSize : 20,
      sort: value.sort === "name" ? "name" : "activity",
      scroll: Number.isFinite(value.scroll) && value.scroll > 0 ? value.scroll : 0,
    }];
  }));
}
function saveListViews() {
  try { sessionStorage.setItem(listStorageKey, JSON.stringify(listViews)); }
  catch { /* Keep filters usable when browser storage is disabled. */ }
}
function matchesStatus(job, status) {
  const group = statusGroups.find(([key]) => key === status);
  const current = job?.state || "unstarted";
  return group ? !group[2] || group[2].includes(current) : current === status;
}
function statusOptions(value) {
  const options = [
    ...statusGroups.map(([key, label]) => [key, label]),
    ...Object.entries(words).filter(([key]) => !["device", "offline", "unauthorized", "review", "delivered", "unstarted"].includes(key)),
  ];
  return options.map(([key, label]) =>
    `<option value="${key}"${key === value ? " selected" : ""}>${label}</option>`,
  ).join("");
}
function listControls(section, placeholder) {
  const view = listViews[section];
  return `<div class="list-toolbar">
    <input class="search" id="${section === "fusion" ? "fusionSearch" : "search"}" type="search" aria-label="${placeholder}" placeholder="${placeholder}" value="${esc(view.search)}">
    ${section !== "assets" ? `<label class="list-select">状态<select data-list-status="${section}">${statusOptions(view.status)}</select></label>` : ""}
    <label class="list-select">排序<select data-list-sort="${section}"><option value="activity"${view.sort === "activity" ? " selected" : ""}>最近处理优先</option><option value="name"${view.sort === "name" ? " selected" : ""}>应用名称 A–Z</option></select></label>
  </div>${section !== "assets" ? `<div class="status-filters" data-list-statuses="${section}" aria-label="生产状态筛选"></div>` : ""}`;
}
function activityNumber(job) {
  return Date.parse(job?.updated_at || job?.created || "") || 0;
}
function projectListEntry(project) {
  const jobs = projectJobs(project.id);
  const activity = jobs.reduce((recent, job) =>
    activityNumber(job) > activityNumber(recent) ||
    activityNumber(job) === activityNumber(recent) && (job.event_seq || 0) > (recent?.event_seq || 0)
      ? job : recent, null);
  return { project, job: latestJob(jobs), activity, name: project.name, id: project.id };
}
function activityCell(job) {
  const value = job?.updated_at || job?.created;
  return `<time class="list-time" aria-label="最近处理${value ? ` ${esc(jobTime(value))}` : "，尚未开始"}"${value ? ` datetime="${esc(value)}" title="最近处理 · ${esc(jobTime(value))}"` : ""}>${value ? esc(new Date(value).toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false })) : "—"}</time>`;
}
function pagination(section, total) {
  const view = listViews[section];
  const pages = Math.max(1, Math.ceil(total / view.pageSize));
  const visible = [...new Set([1, view.page - 1, view.page, view.page + 1, pages])]
    .filter((page) => page >= 1 && page <= pages).sort((a, b) => a - b);
  const pageButton = (page, label, disabled = false) =>
    `<button type="button" data-act="listPage:${section}/${page}"${disabled ? " disabled" : ""}${String(page) === label && page === view.page ? ' aria-current="page"' : ""} aria-label="${/^\d+$/.test(label) ? `第 ${page} 页` : label}">${label}</button>`;
  return `<div class="pagination-summary" role="status">共 ${total} 项${total ? ` · ${((view.page - 1) * view.pageSize) + 1}–${Math.min(view.page * view.pageSize, total)} 项` : ""}</div>
    <div class="pagination-controls"><label class="list-select">每页<select data-list-size="${section}" aria-label="每页条数">${pageSizes.map((size) => `<option value="${size}"${size === view.pageSize ? " selected" : ""}>${size} 条</option>`).join("")}</select></label>
    <nav class="page-buttons" aria-label="${names[section]}分页">${pageButton(view.page - 1, "上一页", view.page === 1)}${visible.map((page, index) => `${index && page - visible[index - 1] > 1 ? '<span class="page-gap" aria-hidden="true">…</span>' : ""}${pageButton(page, String(page))}`).join("")}${pageButton(view.page + 1, "下一页", view.page === pages)}</nav></div>`;
}
function renderCollection(section, entries, row, message) {
  const view = listViews[section];
  const rows = entries.filter((entry) => section === "assets" || matchesStatus(entry.job, view.status));
  rows.sort((a, b) => (view.sort === "activity" &&
    (activityNumber(b.activity) - activityNumber(a.activity) || (b.activity?.event_seq || 0) - (a.activity?.event_seq || 0))) ||
    a.name.localeCompare(b.name, "zh-CN", { numeric: true }) || a.id.localeCompare(b.id));
  const page = Math.min(view.page, Math.max(1, Math.ceil(rows.length / view.pageSize)));
  if (page !== view.page) { view.page = page; saveListViews(); }
  const visible = rows.slice((view.page - 1) * view.pageSize, view.page * view.pageSize);
  updateHTML($(section === "fusion" ? "#fusionRows" : "#rows"), visible.map(row).join("") || empty(message));
  const statuses = $(`[data-list-statuses="${section}"]`);
  if (statuses) updateHTML(statuses, statusGroups.map(([key, label]) =>
    `<button type="button" class="status-filter${key ? ` ${key}` : ""}" data-act="listStatus:${section}/${key}" aria-pressed="${view.status === key}"><span>${label}</span><span class="status-count">${entries.filter((entry) => matchesStatus(entry.job, key)).length}</span></button>`,
  ).join(""));
  for (const element of document.querySelectorAll(`[data-list-pagination="${section}"]`))
    updateHTML(element, pagination(section, rows.length));
  const status = $(`[data-list-status="${section}"]`);
  if (status && status.value !== view.status) status.value = view.status;
  return visible;
}
function updateListView(section, values, { resetPage = true, scroll = false } = {}) {
  const view = listViews[section];
  Object.assign(view, values);
  if (resetPage) view.page = 1;
  if (scroll) view.scroll = 0;
  saveListViews();
  if (section === "fusion") fusionRows(view.search);
  else renderList();
  if (scroll) window.scrollTo({ top: 0, behavior: "instant" });
}
function restoreListScroll() {
  const view = route();
  const section = view === "jobs" ? "projects" : view;
  requestAnimationFrame(() => {
    if (view === route()) window.scrollTo({ top: listViews[section]?.scroll || 0, behavior: "instant" });
  });
}

function toast(msg) {
  $("#toast").textContent = msg;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("#toast").textContent = ""), 6500);
}
async function api(url, data, method = "POST") {
  const r = await fetch(
    url,
    data === undefined
      ? { cache: "no-store" }
      : {
          method,
          headers: { "Content-Type": "application/json", "X-Studio": "local" },
          body: JSON.stringify(data),
        },
  );
  if (!r.ok) {
    const obj = await r.json().catch(() => ({ detail: r.statusText }));
    throw Error(
      typeof obj.detail === "string"
        ? obj.detail
        : obj.detail
            .map((v) => `${v.loc.slice(1).join(" / ")} · ${v.msg}`)
            .join("\n"),
    );
  }
  return r.json();
}
function dialog(title, body) {
  $("#modal-title").textContent = title;
  mb.innerHTML = body + '<p class="error" role="alert" id="form-error"></p>';
  modal.showModal();
}
function availableDevices() {
  const profiles = env.avds?.profiles || [];
  const knownSerials = new Set(profiles.flatMap((profile) => [...profile.serials, ...(profile.instances || [])]));
  return [
    ...profiles.map((a) => [
      "avd:" + a.name,
      `${a.name} · ${a.serials.length ? "在线" : a.starting ? "等待连接" : "启动窗口"}`,
    ]),
    ...env.devices
      .filter((d) => d.state === "device" && !knownSerials.has(d.serial))
      .map((d) => [d.serial, `${d.model} · ${d.serial}`]),
  ];
}
function deviceOptions(chosen, { requireDevice = false } = {}) {
  const profile = (env.avds?.profiles || []).find((item) => item.serials.includes(chosen));
  const pick = profile ? "avd:" + profile.name :
    chosen ?? (env.settings?.default_avd ? "avd:" + env.settings.default_avd : "");
  const options = [
    ["", requireDevice ? "请选择采集设备" : "仅准备截图包"],
    ...availableDevices(),
  ];
  return options
    .map(
      ([value, label]) =>
        `<option value="${esc(value)}" ${pick === value ? "selected" : ""}>${esc(label)}</option>`,
    )
    .join("");
}
function batchDeviceFields(id) {
  const options = availableDevices();
  if (options.length < 2) {
    return field("采集设备", `<select id="${id}">${deviceOptions()}</select>`,
      "同一设备上的应用依次采集。");
  }
  const defaultDevice = "avd:" + env.settings?.default_avd;
  return `<fieldset class="batch-devices"><legend>采集设备</legend>
    <p class="hint">选多台时按顺序分配应用。全部留空则仅准备截图包。</p>
    ${options.map(([value, label]) =>
      `<label class="check"><input type="checkbox" name="${id}" value="${esc(value)}"${value === defaultDevice ? " checked" : ""}><span>${esc(label)}</span></label>`
    ).join("")}</fieldset>`;
}
function selectedBatchDevices(id) {
  const select = document.getElementById(id);
  return select ? { serial: select.value } : { serials: vals(id) };
}
function deviceList() {
  return (
    env.devices
      .map(
        (d) =>
          `<div class="device"><span class="tile">${icon("env")}</span><div class="grow"><strong>${esc(d.model)}</strong><small class="mono">${esc(d.serial)}</small></div>${tag(d.state)}</div>`,
      )
      .join("") ||
    empty(env.error || "暂无设备。可连接 USB 调试手机或启动模拟器。")
  );
}
function jobRow(j) {
  return `<div class="row"><span class="tile">${icon("capture")}</span><div class="grow"><strong>${esc(j.name)}</strong><small>${esc(j.id)}</small></div>${tag(j.state)}${cancelButton(j)}${button("job:" + j.id, "查看", "link")}</div>`;
}
function projectRow(p, job, activity) {
  const meta = [
    p.fusion_id ? "平台模型" : p.mode === "apk" ? "APK" : "Flutter",
    p.source,
  ]
    .filter(Boolean)
    .join(" · ");
  const progress = job
    ? `${tag(job.state)}<small title="${esc(job.note)}">${esc(job.note)}</small>`
    : tag("unstarted");
  return `<div class="row application-row collection-row" data-project="${esc(p.id)}">
    <span class="tile">${icon(p.fusion_id ? "fusion" : "projects")}</span>
    <div class="grow"><a class="record-link" href="#projects/${esc(p.id)}">${esc(p.name)}</a><small title="${esc(meta)}">${esc(meta)}</small></div>
    <div class="project-progress">${progress}</div>
    <div class="collection-footer">${activityCell(activity)}
    <div class="actions">${cancelButton(job)}${button("projectDetail:" + p.id, "查看详情", "link")}</div></div></div>`;
}

function projectContext(p, job) {
  const jobs = projectJobs(p.id);
  const configAction = p.fusion_id ? "bind:" + p.fusion_id : "edit:" + p.id;
  const values = [
    ["输入", p.source],
    [
      "构建环境",
      p.sdk || (p.mode === "source" ? "Flutter 自动检测" : "已有 APK"),
    ],
    ["配置来源", p.fusion_id ? "白包应用 · 平台模型" : "本地项目"],
    [
      "配方",
      p.recipe ? `${p.recipe.targets.length} 个功能页面` : "平台模型生成",
    ],
    ["指定设备", job?.serial || "构建后选择"],
  ];
  if (job?.package) values.push(["设备安装包名", job.package]);
  if (job?.platform?.package_name)
    values.push(["平台上线包名", job.platform.package_name]);
  if (job?.commit) values.push(["任务源码提交", job.commit]);
  return `<section class="card project-context"><div class="section-head"><h2>应用配置</h2><div class="actions">
    ${p.fusion_id ? actionLink("#agent/" + p.id, "应用对话") : ""}${button(configAction, "编辑配置")}${button("launch:" + p.id, "新建任务", "primary")}</div></div>
    <dl class="project-fields">${values.map(([label, value]) => `<div><dt>${label}</dt><dd>${esc(value || "—")}</dd></div>`).join("")}</dl>
    <details ${jobs.length < 2 ? "" : 'class="project-history"'}><summary>任务历史 · ${jobs.length} 次</summary>
    ${jobs.map((j) => `<div class="row"><div class="grow"><a class="record-link" href="#jobs/${esc(j.id)}"${j.id === job?.id ? ' aria-current="page"' : ""}>${esc(jobTime(j.created))}</a><small>${esc(j.id)} · ${esc(j.note)}</small></div>${tag(j.state)}${j.id === job?.id ? "" : cancelButton(j)}</div>`).join("") || empty("这个应用还没有生产任务")}</details></section>`;
}

const stages = [
  ["queue", "排队"],
  ["analysis", "分析"],
  ["resources", "准备资源"],
  ["build", "构建"],
  ["device", "启动应用"],
  ["capture", "采集"],
  ["review", "审核"],
  ["delivery", "交付"],
];
const stageName = (key) =>
  stages.find(([stage]) => stage === key)?.[1] || "任务";
function progressPanel(j) {
  const events = j.events || [];
  const current = events.at(-1);
  const { recovery, feishu } = j;
  const previousValidation = /validation errors? for Recipe/i.test(
    j.note || "",
  );
  const message = previousValidation
    ? "截图方案未通过校验。模型返回了多个页面就绪标记，这批次可以重新分析。"
    : j.note;
  const startupIssue = ["attention", "failed"].includes(j.state) && j.startup_issue &&
    !message?.includes(j.startup_issue) ? j.startup_issue : null;
  const retry =
    j.state === "waiting" && recovery?.retry_at
      ? `<div class="actions recovery-actions"><small>最早 ${esc(jobTime(recovery.retry_at))} 继续</small>${button("op:auto", "立即重试")}</div>`
      : "";
  const continueCapture =
    j.state === "ready" && j.built
      ? `<div class="actions section-gap">${button("op:auto", "选择设备并继续采集", "primary")}</div>`
      : "";
  const notification = {
    queued: "已交给 LogoGen 飞书机器人",
    sent: "飞书已发送",
    pending: "飞书通知待重试",
    failed: "飞书通知提交失败",
    disabled: "主站飞书通知未启用",
  }[feishu?.status];
  const decision = { hold: "已选择暂缓", retry: "飞书已授权重试" }[
    feishu?.decision
  ];
  const timeline = events
    .map(
      (e) =>
        `<li><time datetime="${esc(e.at)}">${esc(jobTime(e.at))}</time><span class="stage-label">${stageName(e.stage)}</span><span>${esc(e.message)}</span></li>`,
    )
    .join("");
  const attemptStart = events.findLastIndex((e) => e.state === "queued");
  const attemptStages = new Set(
    events.slice(Math.max(0, attemptStart)).map((e) => e.stage),
  );
  const phase = stages
    .map(([key, label]) => {
      const active = key === current?.stage;
      const style = active
        ? ["failed", "attention", "rejected"].includes(j.state)
          ? "problem"
          : "current"
        : attemptStages.has(key)
          ? "visited"
          : "";
      return `<li class="${style}" ${active ? 'aria-current="step"' : ""}>${label}</li>`;
    })
    .join("");
  return `<section class="card progress-card"><div class="section-head"><h2>生产进度</h2></div>
    <ol class="production-stages" aria-label="生产阶段">${phase}</ol>
    <div class="note" role="status">${j.queue_position ? `队列第 ${j.queue_position} 位 · ` : ""}${esc(message)}${retry}</div>
    ${startupIssue ? `<p class="hint">首启验收现场 · ${esc(startupIssue)}</p>` : ""}
    ${continueCapture}
    ${notification ? `<p class="hint">${esc([notification, decision].filter(Boolean).join(" · "))}</p>` : ""}
    <details id="production-events" open><summary>生产日志${events.length ? ` · ${events.length} 条` : ""}</summary>
    ${timeline ? `<ol class="production-log">${timeline}</ol>` : empty("该历史批次仅保存了最后一次状态。")}</details>
    ${j.has_build_log ? `<details id="build-output"><summary>Flutter / Gradle 输出</summary><pre class="build-output">${esc(j.build_log)}</pre><div class="actions section-gap">${actionLink(path(j.id, "build.log"), "下载完整构建日志", { glyph: "download" })}</div></details>` : ""}
    </section>`;
}
function dashboard(latest) {
  const hero = latest
    ? `<div class="kicker">最近生产任务</div><h2>${esc(latest.name)}</h2><p>${esc(words[latest.state])} · ${latest.shots.length} / ${latest.targets.length} 个功能已采集</p>${button("job:" + latest.id, `查看本次产出 ${icon("arrow")}`, "accent")}`
    : `<div class="kicker">采集流水线</div><h2>接入第一个应用</h2><p>从本地仓库或 APK 开始，配置截图目标。</p>${button("project", `接入应用 ${icon("arrow")}`, "accent")}`;
  const films =
    (latest?.shots || [])
      .slice(0, 4)
      .map(
        (s) =>
          `<img class="strip" src="${path(latest.id, s.file)}" alt="${esc(s.title)}">`,
      )
      .join("") || '<i class="strip blank"></i>'.repeat(3);
  const counts = [
    ["projects", "已接入应用", state.projects.length],
    ["jobs", "进行中", state.jobs.filter(activeJob).length],
    [
      "capture",
      "待审核任务",
      state.jobs.filter((j) => j.state === "review").length,
    ],
    [
      "assets",
      "已交付批次",
      state.jobs.filter((j) => j.state === "delivered").length,
    ],
  ];
  content.innerHTML =
    head("生产总览", button("batch", icon("plus") + "新建任务", "primary")) +
    `<section class="hero"><div class="hero-copy">${hero}</div><div class="film">${films}</div></section>
 <div class="stats">${counts.map(([k, label, n]) => `<div class="stat"><span>${label}</span>${icon(k)}<b>${String(n).padStart(2, "0")}</b></div>`).join("")}</div>
 <div class="split"><section class="card"><div class="section-head"><h2>近期任务</h2>${actionLink("#projects", "全部应用与任务", { glyph: "arrow", style: "quiet" })}</div>${state.jobs.slice(0, 4).map(jobRow).join("") || empty("尚未创建任务")}</section>
 <section class="card"><div class="section-head"><h2>连接设备</h2>${button("refresh", "刷新", "link")}</div><div id="overviewDevices">${deviceList()}</div></section></div>`;
}
function renderList() {
  const container = $("#rows");
  if (!container) return;
  const section = nav();
  const query = listViews[section].search.toLowerCase().trim();
  if (section === "assets") {
    updateHTML(container, state.jobs.filter((job) => job.state === "delivered" &&
      `${job.name} ${job.id}`.toLowerCase().includes(query)).map(jobRow).join("") ||
      empty("通过审核的素材包会出现在这里。"));
    return;
  }
  const entries = state.projects.filter((project) =>
    `${project.name} ${project.id} ${project.source} ${projectJobs(project.id).map((job) => job.id).join(" ")}`
      .toLowerCase().includes(query)).map(projectListEntry);
  renderCollection(section, entries, ({ project, job, activity }) =>
    projectRow(project, job, activity), "暂无匹配记录");
}
function listPage(section) {
  const projects = section === "projects";
  const actions = projects
    ? button("project", "接入应用") +
      button("batch", icon("plus") + "新建任务", "primary")
    : "";
  const tools = projects
    ? `<div class="actions collection-tools">${button("importlist", "批量导入项目")}<input type="file" hidden id="project-file" accept=".json">${button("exportlist", "导出项目配置")}</div>`
    : "";
  content.innerHTML =
    head(names[section], actions) +
    (projects
      ? `<section class="card collection">${listControls(section, "搜索应用或任务编号")}${tools}<div class="pagination" data-list-pagination="${section}"></div><div id="rows"></div><div class="pagination pagination-bottom" data-list-pagination="${section}"></div></section>`
      : `<section class="card"><div class="filters"><input class="search" id="search" type="search" aria-label="搜索应用或批次" placeholder="搜索应用或批次" value="${esc(listViews.assets.search)}"></div><div id="rows"></div></section>`);
  renderList();
}
function environment() {
  content.innerHTML =
    head("设备与配置", button("refresh", "刷新环境")) +
    `<div class="split"><section class="card"><h2>ADB 设备</h2>${deviceList()}</section><section class="card"><h2>本地工具链</h2>${Object.entries(
      env.tools,
    )
      .map(
        ([n, p]) =>
          `<div class="row"><div class="grow"><strong>${esc(n)}</strong><small>${esc(p || "未找到，请设置 PATH 后重启")}</small></div></div>`,
      )
      .join("")}</section></div>
 <section class="card section-gap"><div class="section-head"><h2>产物目录</h2><small>可用 ${esc(env.free_gb)} GiB</small></div><div class="path">${esc(env.data)}</div>
 ${[
   ["workspaces/", "隔离构建工作区"],
   ["cache/", "已校验的 Debug APK"],
   ["runs/项目ID/批次/bundle/", "截图包、产品画像、截图计划和构建证明"],
   ["runs/项目ID/批次/raw/", "原始候选图，包括补拍版本"],
   ["runs/项目ID/批次/delivery/", "审核通过的截图和交付清单"],
 ]
   .map(
     ([a, b]) =>
       `<div class="row"><div class="grow"><strong>${b}</strong><small class="mono">${a}</small></div></div>`,
   )
   .join(
     "",
   )}<p class="hint">可通过 APPCAPTURE_DATA 设置数据根目录。</p></section>`;
  const avds = env.avds?.profiles || [];
  content.insertAdjacentHTML(
    "beforeend",
    `<section class="card section-gap"><div class="section-head"><h2>Android 虚拟设备</h2>${button("avdConfig", "启动配置")}</div>${avds.map((a) => {
      const offline = (a.instances || []).filter((serial) => !a.serials.includes(serial));
      const status = [a.serials.length ? a.serials.join("、") + " 在线" : "",
        offline.length ? offline.join("、") + " 未连接 ADB" : a.starting ? "等待 ADB 连接" : ""];
      return `<div class="row"><div class="grow"><strong>${esc(a.name)}</strong><small>${esc(status.filter(Boolean).join(" · ") || "已关机")}</small></div>${env.settings?.default_avd === a.name ? '<span class="tag">默认设备</span>' : ""}${button("startAvd:" + a.name, a.serials.length || a.starting ? "检查就绪" : "启动窗口", "link")}</div>`;
    }).join("") || empty(env.avds?.error || "未发现本地 AVD")}<small class="mono">${esc(env.avds?.executable || "")}</small></section>`,
  );
  content.insertAdjacentHTML(
    "beforeend",
    `<section class="card section-gap"><div class="section-head"><h2>飞书通知</h2>${actionLink("http://127.0.0.1:12345/#/dispatch", "打开主站通知设置", { glyph: "external", external: true })}</div><p class="hint" id="feishu-status" role="status">正在读取主站通知配置…</p></section>`,
  );
  content.insertAdjacentHTML("beforeend",
    `<section class="card section-gap"><div class="section-head"><h2>设备应用清理</h2>${button("scanCleanup", "扫描可卸载应用")}</div>
    <p class="hint">交付后次日 09:00 按设备发送飞书提醒。也可在这里选择应用卸载。</p>
    <div id="cleanup-records" aria-live="polite"></div></section>`);
  loadCleanupRecords().catch((error) => {
    const records = $("#cleanup-records");
    if (records) records.textContent = error.message;
  });
  const status = $("#feishu-status");
  api("/api/notifications/feishu")
    .then((cfg) => {
      status.textContent = cfg.message;
    })
    .catch((error) => {
      status.textContent = error.message;
    });
}

const cleanupSnapshot = new WeakMap();
async function loadCleanupRecords() {
  const records = $("#cleanup-records");
  if (!records) return;
  const data = await api("/api/cleanup");
  if (!records.isConnected || modal.open) return;
  const snapshot = JSON.stringify(data);
  if (cleanupSnapshot.get(records) === snapshot) return;
  const { groups, records: items } = data;
  records.innerHTML = groups.length ? groups.map((group) => `<section class="cleanup-device">
      <div class="section-head"><h3>${esc(group.name)} <small>${esc(group.serial === group.name ? "" : group.serial)}</small></h3>
      ${group.apps.filter((item) => item.can_uninstall).length > 1
        ? button(`cleanupDevice:${group.apps.find((item) => item.can_uninstall).id}`, "选择卸载", "link") : ""}</div>
      <p class="hint">${esc(cleanupAvailability(group.availability))} · ${group.apps.length} 个应用</p>
      ${group.apps.map((item) => `<div class="row"><div class="grow"><strong>${esc(item.name)}</strong>
        <small>${esc(item.package)} · ${esc(item.note || cleanupStatus(item))}</small></div>
        ${item.can_uninstall ? button(`cleanupApp:${item.id}`, "卸载", "link") : ""}</div>`).join("")}</section>`).join("")
      : empty("暂无待清理应用");
  const history = items.filter((item) => !["scheduled", "pending", "approved"].includes(item.state));
  if (history.length) records.insertAdjacentHTML("beforeend", `<details class="section-gap"><summary>历史清理记录</summary>
      ${history.map((item) => `<div class="row"><div class="grow"><strong>${esc(item.name)}</strong>
        <small>${esc(item.target?.replace(/^avd:/, "") || item.serial)} · ${esc(item.note || cleanupStatus(item))}</small></div></div>`).join("")}</details>`);
  cleanupSnapshot.set(records, snapshot);
}

function cleanupStatus(item) {
  return { historical: "可手动扫描", scheduled: `计划 ${jobTime(item.due * 1000)}`,
    pending: ["sent", "group:sent"].includes(item.notified) ? "飞书待确认" : "等待清理确认",
    approved: "已授权，等待设备", done: "已清理", blocked: "待处理", kept: "已保留" }[item.state] || item.state;
}
function cleanupAvailability(value) {
  return { online: "设备在线", startable: "授权后启动模拟器", offline: "等待设备连接",
    conflict: "同名实例冲突", mismatch: "需核对设备身份", unknown: "暂无法读取设备" }[value] || value;
}
function cleanupDialog(items) {
  const rows = items.map((item) => `<label class="row check">
    <input type="checkbox" name="cleanup-id" value="${esc(item.id)}"${items.length === 1 ? " checked" : ""}>
    <span class="grow"><strong>${esc(item.name)}</strong><small>${esc(item.package)} · ${esc(item.target?.replace(/^avd:/, "") || item.serial)}</small></span></label>`).join("");
  dialog("确认卸载设备应用", items.length
    ? `<form id="cleanup-form"><p class="hint">卸载会移除设备上的应用及其本机数据。</p>${rows}
      <div class="actions dialog-actions"><button class="primary">确认卸载所选应用</button></div></form>`
    : empty("在线设备没有找到可清理的已交付应用"));
}
function jobPage(j, project) {
  detail = j;
  const busy = activeJob(j),
    done = j.state === "delivered";
  const gallery = j.shots
    .map(
      (s) =>
        `<div class="shot">${previewThumbnail(path(j.id, s.file), s.title, done ? "" : s.file)}<label class="check">${done ? "" : `<input type="checkbox" name="shot" value="${esc(s.file)}" ${selected.has(s.file) ? "checked" : ""}>`}${esc(s.title)}</label><small>${s.width} × ${s.height}</small></div>`,
    )
    .join("");
  const reviewable = ["review", "attention"].includes(j.state);
  const canRetake = j.built && j.serial && !busy && !done;
  const reviewActions = [
    reviewable && j.shots.length >= 4 && button("deliver", "确认选图并交付", "primary"),
    reviewable && j.shots.length > 0 && button("screenshot-review:reject", "打回截图"),
    canRetake && j.targets.length > 0 && button("screenshot-review:revise", "调整计划并重拍"),
    canRetake && j.targets.length > 0 && button("screenshot-review:retake", "按原计划重拍", "quiet"),
  ].filter(Boolean).join("");
  const previous = (j.previous_shots || []).map((s) =>
    `<div class="shot">${previewThumbnail(path(j.id, s.file), s.title)}<small>${esc(s.title)}</small></div>`).join("");
  content.innerHTML =
    head(
      esc(j.name),
      tag(j.state),
      `批次 ${esc(j.id)} · ${esc(j.commit?.slice(0, 9) || "APK 输入")}`,
    ) +
    `<div class="actions detail-actions">${backToProjects()}${cancelButton(j)}${done ? actionLink(path(j.id, "store-assets.zip"), "下载素材包", { glyph: "download", style: "primary" }) : ""}</div>
 <div id="live-progress" class="section-gap">${progressPanel(j)}</div>
 ${project ? `<div class="section-gap">${projectContext(project, j)}</div>` : ""}
 <section class="card section-gap"><div class="section-head"><h2>截图审核</h2>${j.targets.length ? `<span>${j.shots.length} / ${j.targets.length} 个功能</span>` : ""}</div>
 ${gallery ? `<div class="gallery">${gallery}</div>` : empty(j.state === "rejected" ? "本批截图已打回，可以调整计划或按原计划重拍。" : "候选图将在采集后显示。")}
 ${j.screenshot_review?.note ? `<p class="hint section-gap">审核意见 · ${esc(j.screenshot_review.note)}</p>` : ""}
 ${reviewActions ? `<div class="actions section-gap">${reviewActions}</div>` : ""}
 ${previous ? `<details id="previous-shots"><summary>查看上一轮截图</summary><div class="gallery">${previous}</div></details>` : ""}</section>
 <div class="split section-gap"><section class="card"><h2>截图计划</h2><p class="hint">${esc(j.summary)}</p>
 ${j.targets.map((t) => `<div class="row"><div class="grow"><strong>${esc(t.title)}</strong><small>${esc(t.evidence || "人工指定目标")}</small></div>${!done && !busy && j.built && j.state !== "rejected" ? button("op:" + t.id, "补拍", "link") : ""}</div>`).join("")}
 ${!done && !busy && j.state !== "rejected" ? `<div class="actions">${["review", "ready"].includes(j.state) && j.built ? "" : button("op:auto", j.state === "cancelled" ? "重新排队" : j.built ? "继续采集" : "重试任务")}${j.built ? button("op:install", "安装并手动采集") : ""}</div>` : ""}</section>
 <section class="card"><h2>本地归档</h2><p class="hint">任务目录</p><div class="path">${esc(j.path)}</div>${j.dirty ? '<p class="hint">构建使用 Git HEAD，排队时工作区有未提交修改。</p>' : ""}${j.built ? `<div class="actions section-gap">${archiveFiles.map(([file, label]) => actionLink(path(j.id, file), label, { glyph: "download" })).join("")}</div>` : ""}</section></div>`;
  if (j.source_images?.length) {
    const previews = j.source_images
      .map((n) => {
        const url =
          "/api/jobs/" +
          encodeURIComponent(j.id) +
          "/source-image/" +
          encodeURIComponent(n);
        return `<div class="shot">${previewThumbnail(url, n)}<small class="mono">${esc(n)}</small></div>`;
      })
      .join("");
    content.insertAdjacentHTML(
      "beforeend",
      `<section class="card section-gap"><h2>输入原图</h2><div class="gallery">${previews}</div></section>`,
    );
  }

  if (j.platform) {
    const a = j.analysis,
      h = j.handoff;
    const model = a
      ? `<h3>${esc(a.model)}</h3><p>${esc(a.profile.positioning)}</p><p class="hint">${esc(a.document_source)} · ${esc(a.commit.slice(0, 10))}</p><details><summary>功能与源码依据</summary>${a.profile.features.map((f) => `<div class="row"><div class="grow"><strong>${esc(f.name)}</strong><small>${esc(f.evidence)}</small></div></div>`).join("")}</details><h3>演示数据与临时注入</h3><p>${esc(a.injection.reason)}</p>${(a.injection.resources || []).map((r) => `<p class="path">${esc(r.kind)} · ${esc(r.name)}</p>`).join("")}`
      : '<p class="hint">模型分析成功后显示画像、源码依据和注入清单。</p>';
    content.insertAdjacentHTML(
      "beforeend",
      `<section class="card section-gap"><div class="section-head"><h2>平台生产记录</h2><small>${esc(j.platform.app_name)} · ${esc(j.platform.code || j.platform.feishu_record_id)}${j.whitepack_batch ? " · " + esc(j.whitepack_batch) : ""}</small></div>${model}${(j.assets?.images || []).map((im) => `<p class="hint">${esc(im.name)} · ${esc(im.provider)} / ${esc(im.model)}</p>`).join("")}<h3 class="section-gap">平台入库</h3><p class="hint">${esc(h?.status === "verified" ? "已回读校验 " + h.verified_images + " 张截图" : h?.status === "conflict" ? "已归档，等待确认是否替换 LogoGen 截图。" : h?.message || "审核选图后写入 LogoGen 应用素材目录。")}</p>${h?.directory ? `<div class="path">${esc(h.directory)}</div>` : ""}${done && h?.status !== "verified" ? button("sync", h?.status === "conflict" ? "处理截图冲突" : "重试平台入库") : ""}</section>`,
    );
  }
}
function screenshotReviewDialog(job, decision) {
  const revise = decision === "revise";
  const useModel = Boolean(job.platform && job.analysis);
  const title = { reject: "打回截图", revise: "调整计划并重拍", retake: "按原计划重拍" }[decision];
  const hint = decision === "reject" ? "打回会撤下本轮候选图。你仍可在上一轮截图中查看。"
    : revise && useModel ? "填写调整要求让模型修订计划，或直接编辑配方。提交后重新拍摄全部目标。"
      : "提交后重新拍摄全部目标。上一轮截图仍可查看。";
  const recipeField = field("截图配方 JSON", `<textarea class="json" id="review-recipe" ${useModel ? "" : "required"}>${esc(JSON.stringify(job.recipe, null, 2))}</textarea>`);
  let fields = "";
  if (decision !== "retake") {
    const note = revise && job.state === "rejected" ? job.screenshot_review?.note : "";
    fields = field(revise && useModel ? "给模型的调整要求" : "审核意见（可选）",
      `<textarea id="review-note" maxlength="2000" rows="3" autofocus${revise && useModel ? ' placeholder="例如：把第 4 张换成历史页"' : ""}>${esc(note)}</textarea>`);
  }
  if (revise) fields += useModel ? `<details><summary>手动编辑截图配方</summary>${recipeField}</details>` : recipeField;
  dialog(title, `<form id="screenshot-review-form"><p class="hint">${hint}</p>${fields}
    <div class="actions dialog-actions"><button type="button" class="quiet" data-act="keep-screenshots">取消</button>
    <button type="submit" class="primary">${title}</button></div></form>`);
  const form = $("#screenshot-review-form");
  form.dataset.job = job.id;
  form.dataset.decision = decision;
  form.dataset.event = job.events.at(-1)?.seq || "";
  form.dataset.recipe = JSON.stringify(job.recipe);
}
function previewThumbnail(url, title, file = "") {
  return `<button type="button" class="preview-trigger" data-preview-url="${esc(url)}" data-preview-title="${esc(title)}"
    data-preview-file="${esc(file)}" aria-haspopup="dialog" aria-label="查看 ${esc(title)} 大图">
    <img loading="lazy" src="${esc(url)}" alt="">
  </button>`;
}

function showPreviewImage() {
  const { previewUrl, previewTitle, previewFile } = previewItems[previewIndex];
  $("#preview-title").textContent = previewTitle;
  $("#preview-position").textContent =
    `${previewIndex + 1} / ${previewItems.length}`;
  $("#preview-selection").hidden = !previewFile;
  previewSelection.checked = selected.has(previewFile);
  previewImage.alt = previewTitle;
  previewImage.hidden = true;
  previewStatus.hidden = false;
  previewStatus.textContent = "正在加载图片…";
  previewImage.src = previewUrl;
  if (previewImage.complete && previewImage.naturalWidth) {
    previewImage.hidden = false;
    previewStatus.hidden = true;
  }
}

function movePreview(offset) {
  if (previewItems.length < 2) return;
  previewIndex =
    (previewIndex + offset + previewItems.length) % previewItems.length;
  showPreviewImage();
}

function showDeliveryResult(job, handoff) {
  if (handoff?.status !== "conflict") {
    toast(
      handoff?.status === "verified" ? "截图已交付到 LogoGen" : "素材包已归档",
    );
    return;
  }
  dialog(
    "替换现有截图？",
    `
    <form id="replace-screenshots" data-job="${esc(job)}" data-confirmation="${esc(handoff.confirmation)}">
      <div class="path">${esc(handoff.directory)}</div>
      <p>已找到 ${handoff.existing.length} 张现有截图。本次交付将替换为选中的 ${handoff.count} 张。</p>
      <ul class="conflict-files">${handoff.existing.map((file) => `<li>${esc(file.split("/").at(-1))}</li>`).join("")}</ul>
      <div class="actions dialog-actions">
        <button type="button" data-act="keep-screenshots">保留原图</button>
        <button type="submit" class="primary">确认替换</button>
      </div>
    </form>`,
  );
}

content.addEventListener("click", (event) => {
  const trigger = event.target.closest(".preview-trigger");
  if (!trigger) return;
  const buttons = [
    ...trigger.closest(".gallery").querySelectorAll(".preview-trigger"),
  ];
  previewItems = buttons.map((button) => button.dataset);
  previewIndex = buttons.indexOf(trigger);
  preview.querySelector(".preview-prev").hidden = buttons.length === 1;
  preview.querySelector(".preview-next").hidden = buttons.length === 1;
  showPreviewImage();
  trigger.focus({ preventScroll: true });
  preview.showModal();
});

previewImage.onload = () => {
  previewImage.hidden = false;
  previewStatus.hidden = true;
};
previewImage.onerror = () => {
  previewImage.hidden = true;
  previewStatus.hidden = false;
  previewStatus.textContent = "图片加载失败";
};
preview.querySelector(".preview-prev").onclick = () => movePreview(-1);
preview.querySelector(".preview-next").onclick = () => movePreview(1);
preview.querySelector(".preview-close").onclick = () => preview.close();
let pressedOnShade = false;
const isShade = (target) => !target.closest("button, img, .preview-caption");
preview.addEventListener("pointerdown", (event) => {
  pressedOnShade = isShade(event.target);
});
preview.addEventListener("click", (event) => {
  if (pressedOnShade && isShade(event.target)) preview.close();
  pressedOnShade = false;
});
preview.addEventListener("keydown", (event) => {
  const offset = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[
    event.key
  ];
  if (offset !== -1 && offset !== 1) return;
  event.preventDefault();
  movePreview(offset);
});
previewSelection.addEventListener("change", () => {
  const { previewFile } = previewItems[previewIndex];
  const checkbox = content.querySelector(
    `input[name="shot"][value="${CSS.escape(previewFile)}"]`,
  );
  if (checkbox) checkbox.checked = previewSelection.checked;
  selected = new Set(vals("shot"));
});

function renderJob(j, project, poll) {
  const controls = ["production-events", "build-output", "previous-shots"];
  const open = controls.map((id) => $("#" + id)?.open);
  const log = $(".production-log");
  const tail = $(".build-output");
  const same = detail?.id === j.id;
  const followsLatest =
    !log || log.scrollHeight - log.scrollTop - log.clientHeight < 8;
  const rendered = (data) => {
    const { events, note, build_log, recovery, feishu, ...rest } = data;
    return JSON.stringify(rest);
  };
  if (poll && same && $("#live-progress") && rendered(detail) === rendered(j)) {
    if (JSON.stringify(detail) === JSON.stringify(j)) return;
    $("#live-progress").innerHTML = progressPanel(j);
    detail = j;
  } else jobPage(j, project);
  if (same) {
    controls.forEach((id, i) => {
      if (open[i] !== undefined && $("#" + id)) $("#" + id).open = open[i];
    });
    if (log && $(".production-log"))
      $(".production-log").scrollTop = log.scrollTop;
    if (tail && $(".build-output"))
      $(".build-output").scrollTop = tail.scrollTop;
  }
  if (followsLatest && $(".production-log"))
    $(".production-log").scrollTop = $(".production-log").scrollHeight;
}
function loadEnvironment() {
  if (!environmentRead) {
    environmentRead = api("/api/environment").then((next) => {
      env = next;
      environmentLoaded = true;
    }).finally(() => { environmentRead = null; });
  }
  return environmentRead;
}
function loadState(reuse) {
  if (!stateRead || !reuse) {
    const request = api("/api/state").finally(() => {
      if (stateRead === request) stateRead = null;
    });
    stateRead = request;
  }
  return stateRead;
}
function updateNavigation() {
  const links = document.querySelector("nav");
  if (!links.firstElementChild)
    links.innerHTML = Object.entries(names)
      .map(([k, label]) => `<a href="#${k}">${icon(k)}${label}</a>`)
      .join("");
  const current = "#" + nav();
  for (const link of links.children) {
    if (link.hash === current) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}
async function refresh(poll = false, navigating = false) {
  if (poll && fullRefreshes) return;
  if (!poll) fullRefreshes++;
  try {
    await renderRoute(poll, navigating);
  } finally {
    if (!poll) fullRefreshes--;
  }
}
async function renderRoute(poll, navigating) {
  const id = ++renderId;
  const view = route();
  const [section, key] = view.split("/");
  const current = () => id === renderId && view === route();
  if (section === "agent") {
    updateNavigation();
    await renderAgent(key, current, navigating);
    if (current()) announceCaptureReady();
    return;
  }
  const list = !key && ["projects", "jobs", "assets"].includes(section);
  if (navigating) {
    updateNavigation();
    if (section === "fusion") fusionPage();
    else if (list && stateLoaded) listPage(nav());
    else if (section === "env" && environmentLoaded) environment();
    else if (section === "overview" && stateLoaded) dashboard(overviewJob);
    else content.innerHTML = head(names[nav()] || "任务详情") +
      '<p class="hint" role="status">正在加载…</p>';
  }

  if (!poll && (section === "env" || section === "overview" || !environmentLoaded)) {
    const reading = loadEnvironment();
    if (section === "env") {
      await reading;
      if (current()) {
        environment();
        announceCaptureReady();
      }
      return;
    }
    if (section === "overview") reading.then(() => {
      const devices = $("#overviewDevices");
      if (view === route() && devices) devices.innerHTML = deviceList();
    }).catch(() => {});
  }
  if (section === "fusion" && (refreshCatalog || Date.now() >= nextFusionRefresh)) {
    const force = refreshCatalog;
    refreshCatalog = false;
    const reading = refreshFusionData(force);
    if (force) await reading;
  }
  const next = await loadState(poll || navigating);
  if (!current() || (poll && preview.open)) return;
  const changed = !stateLoaded ||
    JSON.stringify(state.jobs) !== JSON.stringify(next.jobs) ||
    JSON.stringify(state.projects) !== JSON.stringify(next.projects);
  if (changed) {
    state = next;
    stateLoaded = true;
    jobsByProject = new Map();
    for (const job of state.jobs) {
      if (!jobsByProject.has(job.project)) jobsByProject.set(job.project, []);
      jobsByProject.get(job.project).push(job);
    }
  }
  const project =
    section === "projects" && key
      ? next.projects.find((p) => p.id === key)
      : null;
  const recentJob = next.jobs.find((job) => job.state !== "cancelled") || next.jobs[0];
  const jobId =
    section === "jobs"
      ? key
      : project
        ? latestJob(projectJobs(key))?.id
        : view === "overview"
          ? recentJob?.id
          : null;
  if (section === "fusion") {
    if ($("#fusionRows") && (changed || !poll)) fusionRows($("#fusionSearch").value);
    return;
  }
  if (list) {
    if (!$("#rows") || !poll && !navigating) listPage(nav());
    else if (changed) renderList();
    announceCaptureReady();
    return;
  }
  if (section === "overview" && (changed || !poll)) dashboard(overviewJob?.id === jobId ? overviewJob : null);
  const job = jobId && (section !== "overview" || !poll || changed || activeJob(recentJob))
    ? await api("/api/jobs/" + encodeURIComponent(jobId))
    : null;
  if (!current() || (poll && preview.open)) return;
  if (job && key) {
    if (detail?.id && detail.id !== job.id) selected.clear();
    renderJob(
      job,
      project || state.projects.find((p) => p.id === job.project),
      poll,
    );
  } else if (project) {
    if (!poll || changed)
      content.innerHTML =
        head(esc(project.name), "", "应用详情") +
        `<div class="actions detail-actions">${backToProjects()}</div><div class="section-gap">` +
        projectContext(project) +
        "</div>";
  } else if (section === "overview" && job && JSON.stringify(overviewJob) !== JSON.stringify(job)) {
    overviewJob = job;
    dashboard(job);
  }
  if (id === renderId && view === route()) announceCaptureReady();
}
let overviewJob = null;
let agentView;
const agentEndpoint = (project) => "/api/agent/" + encodeURIComponent(project);
function setAgentReply(element, text, markdown) {
  if (markdown && window.renderAgentMarkdown) window.renderAgentMarkdown(element, text);
  else element.textContent = text;
}

function showAgentEvents(panel, events, prepend = false) {
  const list = panel.querySelector(".agent-events");
  const wasAtEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 24;
  const height = list.scrollHeight;
  for (const item of prepend ? [...events].reverse() : events) {
    if (item.kind === "phase") {
      if (!prepend) {
        panel.dataset.agentPhase = item.title;
        const status = panel.querySelector("#agent-status");
        if (status) status.textContent = item.title + "…";
      }
      continue;
    }
    const row = document.createElement("li");
    row.className = "agent-event agent-" + item.kind;
    if (["user", "assistant", "delta"].includes(item.kind)) {
      if (!prepend && item.kind === "assistant") panel.dataset.agentPhase = "";
      const bubble = item.kind === "user" ? null : list.querySelector(`[data-reply="${CSS.escape(item.turn)}"]`);
      if (bubble) {
        const message = bubble.querySelector("loquix-message-item");
        const body = bubble.querySelector(".agent-message-body");
        if (item.kind === "delta") {
          if (message.getAttribute("status") === "streaming") body.textContent += item.content;
        } else {
          setAgentReply(body, item.content, true);
          body.parentElement.removeAttribute("streaming");
          message.setAttribute("status", "complete");
        }
        continue;
      }
      const user = item.kind === "user";
      const streaming = item.kind === "delta";
      if (!user) row.dataset.reply = item.turn;
      row.innerHTML = `<loquix-message-item sender="${user ? "user" : "assistant"}"
          status="${streaming ? "streaming" : "complete"}"
          model="${user ? "你" : "截图智能体"}" timestamp="${esc(jobTime(item.at))}">
        <loquix-message-content${streaming ? ' streaming streaming-cursor="caret"' : ""}><div class="agent-message-body"></div></loquix-message-content>
        </loquix-message-item>`;
      setAgentReply(row.querySelector(".agent-message-body"), item.content, item.kind === "assistant");
      if (prepend) list.prepend(row); else list.append(row);
      continue;
    }
    if (item.kind === "tool") {
      row.innerHTML = `<loquix-tool-call status="success" name="${esc(item.title)}"></loquix-tool-call>`;
    }
    if (item.kind === "error" && item.turn) {
      if (!prepend && !item.job) panel.dataset.agentPhase = "";
      const reply = list.querySelector(`[data-reply="${CSS.escape(item.turn)}"] loquix-message-item`);
      reply?.setAttribute("status", "error");
      reply?.querySelector("loquix-message-content")?.removeAttribute("streaming");
    }
    row.insertAdjacentHTML("beforeend", `${item.kind === "tool" ? "" : `<div class="agent-event-head"><strong>${esc(item.title)}</strong><time datetime="${esc(item.at)}">${esc(jobTime(item.at))}</time></div>`}
      ${item.job ? `<a class="record-link" href="#jobs/${esc(item.job)}">查看本次任务</a>` : ""}
      ${item.job && (item.kind === "incident" || item.title === "已附加失败截图") ? `<details><summary>失败截图</summary><img class="agent-frame" loading="lazy" src="${agentEndpoint(panel.dataset.project)}/jobs/${encodeURIComponent(item.job)}/frame" alt="设备失败时的画面"></details>` : ""}
      ${item.content ? `<div class="agent-text">${esc(item.content)}</div>` : ""}
      ${["request", "response", "tool"].includes(item.kind) ? `<details data-event="${item.id}"><summary>查看详情</summary><pre class="agent-payload">正在读取…</pre></details>` : ""}`);
    if (item.turn && ["request", "response", "tool"].includes(item.kind)) {
      let group = list.querySelector(`[data-trace-turn="${CSS.escape(item.turn)}"]`);
      if (!group) {
        group = document.createElement("li");
        group.className = "agent-event agent-trace";
        group.dataset.traceTurn = item.turn;
        group.innerHTML = "<details><summary><span>处理记录</span></summary><ol></ol></details>";
        if (prepend) list.prepend(group);
        else list.append(group);
      }
      const entries = group.querySelector("ol");
      if (prepend) entries.prepend(row);
      else entries.append(row);
      const count = entries.children.length;
      group.querySelector("summary span").textContent = `处理记录 · ${count} 项`;
    } else if (prepend) list.prepend(row);
    else list.append(row);
    const disclosure = row.querySelector("details[data-event]");
    if (disclosure) disclosure.addEventListener("toggle", async () => {
      if (!disclosure.open || disclosure.dataset.loaded) return;
      const target = disclosure.querySelector("pre");
      try {
        const response = await api(`${agentEndpoint(panel.dataset.project)}/events/${item.id}`);
        try { target.textContent = JSON.stringify(JSON.parse(response.content), null, 2); }
        catch { target.textContent = response.content; }
        disclosure.dataset.loaded = "true";
      } catch (ex) { target.textContent = ex.message; }
    });
  }
  if (prepend) list.scrollTop += list.scrollHeight - height;
  else if (wasAtEnd) list.scrollTop = list.scrollHeight;
}

async function renderAgent(key, current, navigating) {
  if (!stateLoaded || navigating) {
    const next = await loadState(true);
    if (!current()) return;
    state = next;
    stateLoaded = true;
    jobsByProject = new Map();
    for (const job of state.jobs) {
      if (!jobsByProject.has(job.project)) jobsByProject.set(job.project, []);
      jobsByProject.get(job.project).push(job);
    }
  }
  const project = state.projects.find((p) => p.id === key && p.fusion_id);
  const projects = state.projects.filter((p) => p.fusion_id);
  const sidebar = `<aside class="agent-sidebar" aria-label="应用会话"><label for="agent-search">应用会话</label>
    <input id="agent-search" type="search" placeholder="搜索应用">
    <div class="agent-projects">${projects.map((p) => `<a href="#agent/${esc(p.id)}" ${p.id === key ? 'aria-current="page"' : ""}>${esc(p.name)}</a>`).join("")}</div></aside>`;
  if (!key || !project) {
    agentView?.stream?.close();
    content.innerHTML = head("应用对话") + `<section class="card agent-layout">${sidebar}
      <div class="agent-empty">${empty(projects.length ? "选择一个应用查看对话。" : "绑定白包应用后即可开启对话。")}</div></section>`;
    return;
  }
  let panel = $("#agent-panel");
  if (panel?.dataset.project !== key) {
    agentView?.stream?.close();
    content.innerHTML = head("应用对话") +
      `<section class="agent-layout">${sidebar}
      <section class="card section-gap agent-panel" id="agent-panel" data-project="${esc(key)}">
        <header class="agent-thread-head"><h2>${esc(project.name)}</h2>${actionLink("#projects/" + key, "应用任务", {style: "quiet"})}</header>
        <details class="agent-capabilities"><summary>平台技能与证据</summary><p class="hint"></p></details>
        <button type="button" class="quiet" id="agent-older" hidden>加载更早记录</button>
        <ol class="agent-events" aria-label="应用对话记录"></ol>
        <p id="agent-status" class="hint" role="status">正在读取对话…</p>
        <div id="agent-form" hidden>
          <loquix-chat-composer variant="contained" max-length="4000" placeholder="询问失败原因，或补充生产要求">
            <label slot="footer" class="check"><input type="checkbox" name="guidance"> 用于后续生产与回修</label>
          </loquix-chat-composer>
          <button type="button" class="quiet" id="agent-resend" hidden>重发消息</button>
        </div>
      </section></section>`;
    panel = $("#agent-panel");
    agentView = { first: 0, last: 0, sending: false, requestId: "" };
    panel.querySelector("loquix-chat-composer").addEventListener("loquix-submit", (event) =>
      sendAgentMessage(panel, event.detail.content));
    panel.querySelector("#agent-resend").onclick = () => sendAgentMessage(panel, agentView.draft);
    panel.querySelector("#agent-older").onclick = async (event) => {
      const control = event.currentTarget;
      const view = agentView;
      control.disabled = true;
      try {
        const page = await api(`${agentEndpoint(key)}?before=${view.first}`);
        if (!panel.isConnected) return;
        showAgentEvents(panel, page.events, true);
        view.first = page.events[0]?.id || view.first;
        control.hidden = !page.more;
      } catch (ex) {
        if (panel.isConnected) panel.querySelector("#agent-status").textContent = ex.message;
      } finally { control.disabled = false; }
    };
  }
  const view = agentView;
  const status = panel.querySelector("#agent-status");
  if (view.stream) return;
  const cursor = view.last;
  try {
    const data = await api(`${agentEndpoint(key)}?after=${cursor}`);
    if (!current() || !panel.isConnected || agentView !== view || view.last !== cursor) return;
    if (!cursor) {
      view.first = data.events[0]?.id || 0;
      panel.querySelector("#agent-older").hidden = !data.more;
    }
    showAgentEvents(panel, data.events);
    view.last = data.events.at(-1)?.id || view.last;
    panel.querySelector(".agent-capabilities p").textContent =
      `技能 · ${data.skills.join("、")}。证据 · ${data.tools.join("、")}。`;
    panel.querySelector("#agent-form").hidden = !data.can_send;
    panel.querySelector("loquix-chat-composer").submitDisabled = Boolean(data.pending);
    status.textContent = data.pending ? `${panel.dataset.agentPhase || "智能体正在处理"}…`
      : !view.last ? "暂无对话。生产开始后，模型请求和校验结果会出现在这里。" : "";
    const stream = new EventSource(`${agentEndpoint(key)}/stream?after=${view.last || 0}`);
    view.stream = stream;
    stream.onopen = () => {
      if (panel.isConnected && !panel.dataset.agentPhase) status.textContent = "";
    };
    stream.onmessage = (event) => {
      if (!panel.isConnected) { stream.close(); return; }
      const item = JSON.parse(event.data);
      if (item.id <= view.last) return;
      showAgentEvents(panel, [item]);
      view.first ||= item.id;
      view.last = item.id;
    };
    stream.addEventListener("pending", (event) => {
      if (!panel.isConnected) { stream.close(); return; }
      panel.querySelector("loquix-chat-composer").submitDisabled = view.sending || Number(event.data) > 0;
      status.textContent = Number(event.data) > 0 ? `${panel.dataset.agentPhase || "智能体正在处理"}…` : "";
    });
    stream.onerror = () => { if (panel.isConnected) status.textContent = "正在重连对话…"; };
  } catch (ex) { if (current()) status.textContent = ex.message; }
}

document.addEventListener("input", (event) => {
  if (event.target.id !== "agent-search") return;
  const query = event.target.value.trim().toLocaleLowerCase();
  for (const link of document.querySelectorAll(".agent-projects a")) {
    link.hidden = !link.textContent.toLocaleLowerCase().includes(query);
  }
});

function announceCaptureReady() {
  if (captureAppReady) return;
  captureAppReady = true;
  window.dispatchEvent(new Event("capture-app-ready"));
}
const blankRecipe = () => ({
  summary: "",
  setup: [],
  targets: Array.from({ length: 4 }, (_, i) => ({
    id: "view-" + (i + 1),
    title: "",
    evidence: "",
    ready: "",
    steps: [],
  })),
});
const FUSION_REFRESH_MS = 30_000;
let platformCatalog = null,
  nextFusionRefresh = 0,
  fusionRead = null,
  materialRead = null,
  catalogError = "",
  materialError = false;
let materialStatuses = null;
let refreshCatalog = false;
const selectedPlatform = new Set();
function fusionPage() {
  if (platformCatalog || catalogError) showFusion();
  else
    content.innerHTML =
      head("平台生产") +
      '<section class="card" id="fusionLoading" role="status">正在读取白包应用…</section>';
}

function refreshFusionData(force = false) {
  nextFusionRefresh = Date.now() + FUSION_REFRESH_MS;
  if (!materialRead) {
    materialRead = api("/api/fusion/material-status").then((data) => {
      materialStatuses = data;
      materialError = false;
    }, () => {
      materialError = true;
    }).then(() => {
      if (nav() === "fusion" && $("#fusionRows")) showFusion();
    }).finally(() => { materialRead = null; });
  }
  if (!fusionRead || force) {
    const reading = api("/api/fusion" + (force ? "?fresh=true" : "")).then((data) => {
      if (fusionRead !== reading) return;
      platformCatalog = {
        ...data,
        channels: data.channels || platformCatalog?.channels || [],
        images: data.images || platformCatalog?.images || null,
      };
      catalogError = data.batch_sync_error || "";
    }, (error) => {
      if (fusionRead !== reading) return;
      catalogError = error.message;
    }).then(() => {
      if (fusionRead === reading && nav() === "fusion") showFusion();
    }).finally(() => {
      if (fusionRead === reading) fusionRead = null;
    });
    fusionRead = reading;
  }
  return fusionRead;
}

function batchOptions(scopes) {
  const groups = new Map();
  for (const scope of scopes) {
    if (!groups.has(scope.group)) groups.set(scope.group, []);
    groups.get(scope.group).push(scope);
  }
  return [...groups].map(([group, entries]) =>
    `<optgroup label="${esc(group)}">${entries.map((item) =>
      `<option value="${esc(item.id)}">${esc(item.name)} · ${item.count}</option>`,
    ).join("")}</optgroup>`,
  ).join("");
}

function selectedBatchLabel() {
  const scope = platformCatalog?.batch_scopes?.find((item) => item.id === listViews.fusion.batch);
  return scope ? `${scope.group} / ${scope.name}` : "所有白包批次";
}

function showFusion() {
  if (!platformCatalog) {
    content.innerHTML =
      head("平台生产") +
      `<section class="card"><p class="error" role="alert">${esc(catalogError)}</p>${button("reloadFusion", "重新连接")}</section>`;
    return;
  }
  const c = platformCatalog;
  const opening = !$("#fusionRows");
  if (opening) {
    content.innerHTML =
      head("平台生产", button("reloadFusion", "刷新平台")) +
      `<section class="card model-panel"><h2>平台模型</h2><div class="models" id="fusionModels"></div></section><section class="card collection section-gap"><div class="section-head"><h2>白包应用</h2><small id="fusionSummary" role="status"></small></div><div class="filters"><select id="whiteBatch" aria-label="筛选白包批次"></select>${button("manageBatches", "批次管理")}</div>${listControls("fusion", "搜索应用、编号或包名")}<div class="actions collection-tools">${button("selectMatches", "选择全部筛选结果")}${button("batchFusion", "接入所选")}${button("runSelected", "所选加入生产队列", "primary")}<small id="fusionChosen"></small></div><div class="pagination" data-list-pagination="fusion"></div><div id="fusionRows"></div><div class="pagination pagination-bottom" data-list-pagination="fusion"></div></section>`;
  }
  const scopes = c.batch_scopes || [];
  if (!catalogError) {
    if (listViews.fusion.batch && !scopes.some((b) => b.id === listViews.fusion.batch)) {
      listViews.fusion.batch = "";
      listViews.fusion.page = 1;
      saveListViews();
      selectedPlatform.clear();
    }
    const validRecords = new Set(
      c.rows
        .filter(
          (r) =>
            r.feishu_record_id &&
            r.feishu_duplicate_count <= 1 &&
            (!listViews.fusion.batch || (r.batch_ids || []).includes(listViews.fusion.batch)),
        )
        .map((r) => r.feishu_record_id),
    );
    for (const record of selectedPlatform)
      if (!validRecords.has(record)) selectedPlatform.delete(record);
  }
  const source =
    catalogError
      ? "批次同步失败，显示上次数据"
      : c.stale
        ? "缓存快照"
        : "本地快照";
  const summary = [
    `${c.rows.length} 条`,
    source,
    c.built_at,
    c.batch_synced_at && `批次同步于 ${jobTime(c.batch_synced_at)}`,
    c.batch_warning,
    c.upstream_sync,
    c.settings_error,
    materialError ? "素材状态更新失败" : "",
  ]
    .filter(Boolean)
    .join(" · ");
  if ($("#fusionSummary").textContent !== summary)
    $("#fusionSummary").textContent = summary;
  updateHTML(
    $("#fusionModels"),
    c.images
      ? `${c.channels.map((m) => `<div class="row"><div class="grow"><strong>${esc(m.label)}</strong><small>${esc(m.key)}</small></div><code>${esc(m.model)}</code>${tag(m.ready ? "device" : "offline")}</div>`).join("")}<div class="row"><div class="grow"><strong>工具原图 · 纯文生图</strong><small>${c.images.selected ? "工作站指定渠道" : "跟随平台纯文生图渠道"} · ${esc(c.images.active?.provider || "未配置")}</small></div><code>${esc(c.images.active?.model || "未配置")}</code>${button("imageConfig", "配置生图模型", "link")}</div>`
      : empty(c.settings_error || "暂时无法读取平台模型配置"),
  );
  const batch = $("#whiteBatch");
  updateHTML(
    batch,
    `<option value="">所有白包批次</option>${batchOptions(scopes)}`,
  );
  if (batch.value !== listViews.fusion.batch) batch.value = listViews.fusion.batch;
  fusionRows($("#fusionSearch").value);
  if (opening) restoreListScroll();
  announceCaptureReady();
}
function fusionEntries(q) {
  const projects = new Map(state.projects.map((project) => [project.fusion_id, project]));
  return platformCatalog.rows.filter(
    (r) =>
      (!listViews.fusion.batch || (r.batch_ids || []).includes(listViews.fusion.batch)) &&
      [r.app_name, r.code, r.package_name]
        .join(" ")
        .toLowerCase()
        .includes(q.trim().toLowerCase()),
  ).map((record) => {
    const project = record.feishu_record_id && record.feishu_duplicate_count <= 1
      ? projects.get(record.feishu_record_id) : null;
    return { ...(project ? projectListEntry(project) : {}), record,
      name: record.app_name || "", id: record.feishu_record_id || record.code || record.app_name || "" };
  });
}
function matchingFusion(q) {
  return fusionEntries(q).filter((entry) => matchesStatus(entry.job, listViews.fusion.status))
    .map((entry) => entry.record);
}
function materialBadge(name) {
  const row = materialStatuses?.[name.replace(/\s+/g, "").toLowerCase()];
  let label = "待处理",
    style = "";
  if (!materialStatuses) label = materialError ? "素材状态暂不可读" : "正在读取素材状态";
  else if (row?.status === "ambiguous") label = "素材待消歧";
  else if (row?.has_icon === false) {
    label = "缺 logo";
    style = "attention";
  } else if (row?.status === "complete") {
    label = "完整";
    style = "delivered";
  } else if (row?.status === "partial") {
    label = `缺图 ${row.problems.length}`;
    style = "attention";
  }
  return `<span class="tag ${style}" aria-label="LogoGen 素材：${esc(label)}" title="${esc(row?.problems?.join("、") || "LogoGen 素材")} ">${label}</span>`;
}
function fusionRows(q) {
  const container = $("#fusionRows");
  if (!container || !platformCatalog) return;
  const focusedChoice =
    container.contains(document.activeElement) &&
    document.activeElement.classList.contains("fusion-choice")
      ? document.activeElement.value
      : "";
  renderCollection("fusion", fusionEntries(q), ({ record: r, project, job, activity }) => {
        const record = r.feishu_record_id;
        const actionable = record && r.feishu_duplicate_count <= 1;
        const name = project
          ? `<a class="record-link" href="#projects/${esc(project.id)}">${esc(r.app_name)}</a>`
          : `<strong>${esc(r.app_name)}</strong>`;
        const operation = project
          ? button("projectDetail:" + project.id, "查看详情", "link")
          : actionable
            ? button("bind:" + record, "接入生产", "link")
            : "待消歧";
        const meta = [r.code, r.package_name, r.development_batch, ...(r.batches || [])].filter(Boolean).join(" · ") || "平台白包记录";
        return `<div class="row application-row collection-row" ${project ? `data-project="${esc(project.id)}"` : actionable ? `data-fusion-record="${esc(record)}"` : ""}>
      ${actionable ? `<input type="checkbox" class="fusion-choice" aria-label="选择 ${esc(r.app_name)}" value="${esc(record)}">` : '<span aria-hidden="true"></span>'}
      <div class="grow"><div class="application-title">${name}${materialBadge(r.app_name)}</div>
      <small title="${esc(meta)}">${esc(meta)}</small></div>
      <div class="project-progress">${job ? `${tag(job.state)}<small title="${esc(job.note)}">${esc(job.note)}</small>` : tag("unstarted")}</div><div class="collection-footer">${activityCell(activity)}<div class="actions">${cancelButton(job)}${operation}</div></div></div>`;
      }, "暂无匹配的白包应用");
  for (const checkbox of container.querySelectorAll(".fusion-choice"))
    checkbox.checked = selectedPlatform.has(checkbox.value);
  if (focusedChoice && !container.contains(document.activeElement))
    container
      .querySelector(`.fusion-choice[value="${CSS.escape(focusedChoice)}"]`)
      ?.focus({ preventScroll: true });
  const summary = "已选 " + selectedPlatform.size + " 项";
  if ($("#fusionChosen").textContent !== summary)
    $("#fusionChosen").textContent = summary;
}
async function bindingForm(record) {
  if (!environmentLoaded) {
    const view = route();
    await loadEnvironment();
    if (view !== route() || modal.open) return;
  }
  const project = state.projects.find((p) => p.fusion_id === record),
    row = platformCatalog?.rows.find((r) => r.feishu_record_id === record);
  dialog(
    esc(row?.app_name || project?.name || "平台应用"),
    `<form id="binding-form" data-record="${esc(record)}">${field("本地 Flutter 目录", input("fusionSource", project?.source_override, 'placeholder="优先使用平台绑定的仓库"'), "仅在平台路径缺失或仓库含多个应用时填写。")}${env.flutter_version ? `<p class="hint">构建使用 Flutter ${esc(env.flutter_version)}。</p>` : ""}${field("本次设备", `<select id="fusionSerial">${deviceOptions()}</select>`)}<div class="actions dialog-actions"><button type="submit" data-mode="save">仅保存配置</button><button type="submit" class="primary" data-mode="run">分析并开始生产</button></div></form>`,
  );
}
function projectForm(p) {
  editKey = p?.id || "";
  dialog(
    editKey ? "编辑应用配置" : "接入应用",
    `<form id="project-form"><div class="form-grid">${field("应用名称", input("pname", p?.name, 'required maxlength="100"'))}${field("输入类型", `<select id="pmode"><option value="source">Flutter 源码仓库</option><option value="apk" ${p?.mode === "apk" ? "selected" : ""}>现有 APK</option></select>`)}</div>
 ${field("本地来源路径", input("psource", p?.source, 'required placeholder="D:\\Apps\\MyApp"'), "源码目录应包含 pubspec.yaml。构建使用排队时的 Git HEAD。")}
 ${env.flutter_version ? `<p class="source-only hint">构建使用 Flutter ${esc(env.flutter_version)}。</p>` : ""}
 ${field("截图目标", '<textarea id="ptitles" required placeholder="每行一个不同的功能名称，共 4～5 行">' + esc(p?.recipe.targets.map((t) => t.title).join("\n")) + "</textarea>")}
 <div class="actions"><span class="source-only">${button("inspect", "从源码提取候选")}</span>${button("loadrecipe", "导入配方 JSON")}<input hidden type="file" id="recipe-file" accept=".json"></div><p class="hint" id="inspect-note"></p>
 <details id="advanced"><summary>产品画像、自动采集与演示数据</summary>${field("产品摘要", '<textarea id="psummary">' + esc(p?.recipe.summary) + "</textarea>")}
 ${field("演示素材目录（可选）", input("pdemo", p?.demo, 'placeholder="本地图片或音频目录"'), "Debug 包可通过适配器读取这些文件。")}
 ${field("本地产品说明（可选）", input("pdoc", p?.document, 'placeholder=".md 或 .txt"'))}<div class="source-only">${field("演示数据适配器（可选）", input("padapter", p?.adapter, 'placeholder="含 prepareCapture() 的本地 .dart 文件"'))}</div>
 ${field("采集配方 JSON", '<textarea class="json" id="precipe">' + esc(JSON.stringify(p?.recipe || blankRecipe(), null, 2)) + "</textarea>", "配置步骤与页面就绪文字后可自动采集。仅填写目标名称时，进入手动补拍。")}</details>
 <div class="actions dialog-actions"><button type="submit" class="primary">保存应用</button></div></form>`,
  );
  toggleSource();
}
function toggleSource() {
  document
    .querySelectorAll(".source-only")
    .forEach((el) => (el.hidden = $("#pmode").value !== "source"));
}
function applyRecipe(r) {
  $("#precipe").value = JSON.stringify(r, null, 2);
  $("#ptitles").value = r.targets.map((t) => t.title).join("\n");
  $("#psummary").value = r.summary || "";
}
function batchForm(projectId = "") {
  if (!state.projects.length) {
    projectForm();
    return;
  }
  dialog(
    "新建生产任务",
    `<form id="batch-form"><h3>选择应用</h3>${state.projects
      .filter((p) => !projectId || p.id === projectId)
      .map(
        (p) =>
          `<label class="row check"><input type="checkbox" name="project" value="${p.id}" ${projectId || state.projects.length === 1 ? "checked" : ""}><span>${esc(p.name)}</span></label>`,
      )
      .join("")}
 ${batchDeviceFields("serial")}
 <label class="check"><input type="checkbox" id="rebuild">重新构建，跳过截图包缓存</label>
 <div class="actions dialog-actions"><button class="primary">加入队列</button></div></form>`,
  );
}
const vals = (name) =>
  Array.from(
    document.querySelectorAll(`input[name="${name}"]:checked`),
    (el) => el.value,
  );
async function action(a) {
  const [cmd, key] = a.split(":");
  if (cmd === "scanCleanup") {
    const { candidates } = await api("/api/cleanup/scan", {});
    cleanupDialog(candidates);
    return;
  }
  if (cmd === "cleanupApp" || cmd === "cleanupDevice") {
    const { groups } = await api("/api/cleanup");
    const group = groups.find((group) => group.apps.some((app) => app.id === Number(key) && app.can_uninstall));
    if (!group) throw Error("当前设备或清理记录已变化，请刷新后查看");
    cleanupDialog(group.apps.filter((app) => app.can_uninstall && (cmd === "cleanupDevice" || app.id === Number(key))));
    return;
  }
  if (cmd === "reloadFusion") {
    refreshCatalog = true;
    return refresh();
  }
  if (cmd === "listPage" || cmd === "listStatus") {
    const [section, value] = key.split("/");
    if (!listViews[section]) return;
    if (cmd === "listPage") {
      updateListView(section, { page: Math.max(1, Number(value) || 1) }, { resetPage: false, scroll: true });
    } else {
      if (section === "fusion") selectedPlatform.clear();
      updateListView(section, { status: value });
    }
    return;
  }
  if (cmd === "selectMatches") {
    selectedPlatform.clear();
    for (const r of matchingFusion($("#fusionSearch").value)) {
      if (r.feishu_record_id && r.feishu_duplicate_count <= 1)
        selectedPlatform.add(r.feishu_record_id);
    }
    fusionRows($("#fusionSearch").value);
    return;
  }
  if (cmd === "startAvd") {
    toast("正在检查并启动 " + key);
    const r = await api("/api/avds/start", { name: key });
    await refresh();
    toast(`${r.name} 已就绪 · ${r.serial}`);
    return;
  }
  if (cmd === "avdConfig") {
    const avdOptions = (selected) => (env.avds?.profiles || []).map(({ name }) =>
      `<option value="${esc(name)}" ${name === selected ? "selected" : ""}>${esc(name)}</option>`
    ).join("");
    dialog(
      "模拟器启动配置",
      `<form id="avd-form">
        ${field("模拟器可执行文件", input("avdPath", env.settings.emulator_path, 'placeholder="自动检测 Android SDK"'))}
        ${field("新任务的默认设备", `<select id="defaultAvd"><option value="">仅准备截图包</option>${avdOptions(env.settings.default_avd)}</select>`)}
        ${field("专用截图模拟器", `<select id="dedicatedCaptureAvd"><option value="">未设置</option>${avdOptions(env.settings.dedicated_capture_avd)}</select>`, "每轮采集开始时卸载目标应用及其数据，安装本批 APK 后冷启动。请只选择专供截图的模拟器。")}
        <button class="primary">保存配置</button>
      </form>`,
    );
    return;
  }
  if (cmd === "imageConfig") {
    const im = platformCatalog.images;
    dialog(
      "工具原图模型",
      `<form id="image-form">${field("原图生成渠道", `<select id="imageProvider"><option value="">跟随平台 · ${esc(im.platform_default)}</option>${im.choices.map((r) => `<option value="${esc(r.provider)}" ${im.selected === r.provider ? "selected" : ""} ${!r.ready ? "disabled" : ""}>${esc(r.label)} · ${esc(r.model)}${r.ready ? "" : " · 未配置"}</option>`).join("")}</select>`, "优先复用仓库原图。需要新素材时使用此渠道，密钥由 12345 平台管理。")}<button class="primary">保存配置</button></form>`,
    );
    return;
  }
  if (cmd === "manageBatches") {
    const view = route();
    await refreshFusionData();
    if (view !== route() || modal.open) return;
    if (catalogError) throw Error(catalogError);
    const batches = platformCatalog.batches;
    dialog(
      "白包批次管理",
      `<p class="hint">当前筛选 · ${esc(selectedBatchLabel())} · 已选 ${selectedPlatform.size} 个应用</p>
      <div class="actions"><a class="record-link" href="http://127.0.0.1:12345/#/whitepack" target="_blank" rel="noopener">到 12345 管理归属月份与小批次</a></div>
      <form id="white-batch-form" class="section-gap">${field("目标历史批次", `<select id="targetBatch"><option value="">选择历史批次</option>${batches.map((b) => `<option value="${esc(b.name)}" ${b.id === listViews.fusion.batch ? "selected" : ""}>${esc(b.name)} · ${b.count}</option>`).join("")}</select>`)}${field("新历史批次名", input("newBatch", "", 'placeholder="新建时填写" maxlength="80"'))}<div class="actions"><button data-mode="create">新建历史批次</button><button data-mode="add" ${!batches.length || !selectedPlatform.size ? "disabled" : ""}>加入目标批次</button><button data-mode="remove" ${!batches.length || !selectedPlatform.size ? "disabled" : ""}>从目标批次移出</button></div></form>`,
    );
    return;
  }
  if (cmd === "runSelected") {
    if (!selectedPlatform.size) throw Error("请选择应用");
    if (!environmentLoaded) {
      const view = route();
      await loadEnvironment();
      if (view !== route() || modal.open) return;
    }
    dialog(
      "批次生产",
      `<form id="run-selected"><p class="hint">${esc(selectedBatchLabel())} · ${selectedPlatform.size} 个所选应用</p>${batchDeviceFields("batchDevice")}<button class="primary">接入并排队</button></form>`,
    );
    return;
  }
  if (cmd === "batchFusion") {
    if (!selectedPlatform.size) throw Error("请先勾选平台应用");
    dialog(
      "批量接入平台应用",
      '<p class="hint" id="fusionProgress" role="status"></p><div id="batchResults"></div>',
    );
    const progress = $("#fusionProgress"),
      results = $("#batchResults"),
      keys = [...selectedPlatform];
    for (let i = 0; i < keys.length; i++) {
      const key = keys[i],
        name =
          platformCatalog.rows.find((r) => r.feishu_record_id === key)
            ?.app_name || key;
      progress.textContent = `正在接入 ${i + 1} / ${keys.length}`;
      try {
        const existing = state.projects.find((p) => p.fusion_id === key);
        if (!existing)
          await api("/api/fusion/bind", { record: key, source: "", sdk: "" });
        selectedPlatform.delete(key);
        results.insertAdjacentHTML("beforeend", `<p>${esc(name)} · 已接入</p>`);
      } catch (ex) {
        results.insertAdjacentHTML(
          "beforeend",
          `<p class="error">${esc(name)} · ${esc(ex.message)}</p>`,
        );
      }
    }
    progress.textContent = "接入完成，可在「新建任务」中多选应用入队。";
    await refresh();
    return;
  }
  if (cmd === "bind") return bindingForm(key);
  if (cmd === "keep-screenshots") {
    modal.close();
    return;
  }
  if (cmd === "screenshot-review") return screenshotReviewDialog(detail, key);
  if (cmd === "sync") {
    const job = detail.id;
    const handoff = await api("/api/jobs/" + job + "/sync", {});
    await refresh();
    showDeliveryResult(job, handoff);
    return;
  }
  if (cmd === "project") return projectForm();
  if (cmd === "edit")
    return projectForm(state.projects.find((p) => p.id === key));
  if (cmd === "batch" || cmd === "launch") {
    if (!environmentLoaded) {
      const view = route();
      await loadEnvironment();
      if (view !== route() || modal.open) return;
    }
    return batchForm(key);
  }
  if (cmd === "projectDetail") return openProject(key);
  if (cmd === "importlist") return $("#project-file").click();
  if (cmd === "exportlist") {
    const projects = state.projects.map(({ id, ...config }) => config);
    const blob = new Blob([JSON.stringify({ projects }, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob),
      a = document.createElement("a");
    a.href = url;
    a.download = "appcapture-projects.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return;
  }
  if (cmd === "job") {
    location.hash = "jobs/" + key;
    return;
  }
  if (cmd === "cancel-job") {
    const result = await api("/api/jobs/" + encodeURIComponent(key) + "/cancel", {});
    await refresh();
    toast(result.state === "cancelled" ? "任务已取消" : "取消请求已收到，当前操作结束后停止");
    return;
  }
  if (cmd === "refresh") {
    await refresh();
    if (route() === "overview" && environmentRead) await environmentRead;
    toast("已刷新");
    return;
  }
  if (cmd === "loadrecipe") return $("#recipe-file").click();
  if (cmd === "inspect") {
    const result = await api("/api/inspect", { source: $("#psource").value });
    if (!result.candidates.length)
      throw Error("未识别到页面标题，请手动填写目标");
    const r = {
      summary: $("#psummary").value,
      setup: [],
      targets: result.candidates.slice(0, 5),
    };
    applyRecipe(r);
    $("#inspect-note").textContent =
      `从源码提取 ${r.targets.length} 个标题，请核对功能并完善导航步骤。`;
    return;
  }
  if (cmd === "op") {
    const job = detail;
    const continuing = key === "auto" && job.state === "ready" && job.built;
    if (continuing || !environmentLoaded) {
      const view = route();
      await loadEnvironment();
      if (view !== route() || detail?.id !== job.id || (continuing && detail.state !== "ready") || modal.open) return;
    }
    const requireDevice = continuing || key !== "auto";
    const hint = continuing
      ? "使用本批次的截图包，按截图计划执行采集。"
      : key === "auto"
        ? "工作站会检查已有产物，再继续尚未完成的阶段。"
        : key === "install"
          ? "工作站会安装并启动应用。"
          : "配方完整时会从首页走到目标页。只有目标名称时，请先在设备打开目标页。";
    const hasDevice = env.avds?.profiles?.length || env.devices.some((device) => device.state === "device");
    dialog(
      continuing
        ? "选择设备并继续采集"
        : key === "auto"
        ? "重试并继续任务"
        : key === "install"
          ? "安装并启动应用"
          : "补拍此目标",
      `<form id="resume-form" data-job="${esc(job.id)}" data-op="${esc(key)}">
        ${field("采集设备", `<select id="serial"${requireDevice ? " required" : ""}>${deviceOptions(requireDevice ? job.serial || undefined : job.serial, { requireDevice })}</select>`, hint)}
        ${requireDevice && !hasDevice ? '<p class="hint">暂未发现采集设备。连接 ADB 设备或配置模拟器后，请重新打开此窗口。</p>' : ""}
        <div class="actions dialog-actions"><button class="primary"${requireDevice && !hasDevice ? " disabled" : ""}>${continuing ? "开始采集" : "执行"}</button></div>
      </form>`,
    );
    return;
  }
  if (cmd === "deliver") {
    const files = vals("shot");
    if (files.length < 4 || files.length > 5)
      throw Error("请先勾选 4～5 张不同功能或处理效果的截图");
    const job = detail.id;
    const { handoff } = await api("/api/jobs/" + job + "/deliver", { files });
    await refresh();
    showDeliveryResult(job, handoff);
  }
}
function error(e) {
  if (modal.open) $("#form-error").textContent = e.message;
  else toast(e.message);
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  e.preventDefault();
  b.disabled = true;
  try {
    await action(b.dataset.act);
  } catch (ex) {
    error(ex);
  } finally {
    b.disabled = false;
  }
});
document.addEventListener("dblclick", (e) => {
  if (e.target.closest("input,button,select,a,label,summary")) return;
  const row = e.target.closest(".application-row");
  if (row?.dataset.project) openProject(row.dataset.project);
  else if (row?.dataset.fusionRecord) bindingForm(row.dataset.fusionRecord).catch(error);
});
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target,
    go = form.querySelector("[type=submit],button.primary");
  if (go) go.disabled = true;
  try {
    if (form.id === "replace-screenshots") {
      const { job, confirmation } = form.dataset;
      const handoff = await api(
        `/api/jobs/${job}/sync?confirmed=${encodeURIComponent(confirmation)}`,
        {},
      );
      modal.close();
      await refresh();
      showDeliveryResult(job, handoff);
      return;
    } else if (form.id === "cleanup-form") {
      const ids = vals("cleanup-id").map(Number);
      if (!ids.length) throw Error("请选择要卸载的应用");
      await api("/api/cleanup/approve", { ids });
      toast("已加入清理队列");
    } else if (form.id === "avd-form") {
      await api("/api/settings/production", {
        emulator_path: $("#avdPath").value.trim(),
        default_avd: $("#defaultAvd").value,
        dedicated_capture_avd: $("#dedicatedCaptureAvd").value,
      });
    } else if (form.id === "image-form") {
      await api("/api/settings/production", {
        image_provider: $("#imageProvider").value,
      });
      refreshCatalog = true;
    } else if (form.id === "white-batch-form") {
      const action = e.submitter.dataset.mode,
        name =
          action === "create"
            ? $("#newBatch").value.trim()
            : $("#targetBatch").value;
      if (!name) throw Error(action === "create" ? "请输入新批次名" : "请选择目标历史批次");
      const { batch } = await api("/api/fusion/batch", {
        action,
        name,
        records: [...selectedPlatform],
      });
      listViews.fusion.batch = batch.id;
      listViews.fusion.page = 1;
      saveListViews();
      selectedPlatform.clear();
      refreshCatalog = true;
    } else if (form.id === "run-selected") {
      const keys = [...selectedPlatform],
        ids = [],
        issues = [];
      if (keys.length > 200)
        throw Error("单次队列支持最多 200 个应用，请缩小筛选范围");
      for (const record of keys) {
        try {
          const existing = state.projects.find((p) => p.fusion_id === record);
          ids.push(
            existing?.id ||
              (await api("/api/fusion/bind", { record, source: "", sdk: "" }))
                .id,
          );
        } catch (ex) {
          issues.push(
            (platformCatalog.rows.find((r) => r.feishu_record_id === record)
              ?.app_name || record) +
              " · " +
              ex.message,
          );
        }
      }
      const result = ids.length
        ? await api("/api/jobs", {
            projects: ids,
            ...selectedBatchDevices("batchDevice"),
            whitepack_batch_id: listViews.fusion.batch,
          })
        : { ids: [] };
      selectedPlatform.clear();
      modal.close();
      await refresh();
      dialog(
        "生产入队结果",
        `<p>本次创建 ${result.ids.length} 个任务。</p>${issues.map((msg) => `<p class="error">${esc(msg)}</p>`).join("")}<div class="actions dialog-actions">${actionLink("#jobs", "查看任务队列", { glyph: "arrow", style: "primary", id: "open-queued" })}</div>`,
      );
      $("#open-queued").onclick = () => modal.close();
      return;
    } else if (form.id === "binding-form") {
      const bound = await api("/api/fusion/bind", {
        record: form.dataset.record,
        source: $("#fusionSource").value.trim(),
      });
      if (e.submitter?.dataset.mode === "run") {
        const r = await api("/api/jobs", {
          projects: [bound.id],
          serial: $("#fusionSerial").value,
        });
        location.hash = "jobs/" + r.ids[0];
      } else location.hash = "projects";
    } else if (form.id === "project-form") {
      const recipe = JSON.parse($("#precipe").value),
        titles = $("#ptitles")
          .value.split("\n")
          .map((s) => s.trim())
          .filter(Boolean);
      if (titles.length < 4 || titles.length > 5)
        throw Error("请填写 4～5 个不同的功能名称");
      recipe.targets = titles.map((title, i) => ({
        ...((recipe.targets || [])[i] || {
          id: "view-" + (i + 1),
          ready: "",
          steps: [],
        }),
        title,
      }));
      recipe.summary = $("#psummary").value.trim();
      await api(
        "/api/projects" + (editKey ? "/" + editKey : ""),
        {
          name: $("#pname").value.trim(),
          source: $("#psource").value.trim(),
          mode: $("#pmode").value,
          adapter: $("#padapter").value.trim(),
          document: $("#pdoc").value.trim(),
          demo: $("#pdemo").value.trim(),
          recipe,
        },
        editKey ? "PUT" : "POST",
      );
      location.hash = "projects";
    } else if (form.id === "batch-form") {
      const projects = vals("project");
      if (!projects.length) throw Error("请至少选择一个应用");
      const result = await api("/api/jobs", {
        projects,
        ...selectedBatchDevices("serial"),
        rebuild: $("#rebuild").checked,
      });
      location.hash =
        result.ids.length === 1 ? "jobs/" + result.ids[0] : "projects";
    } else if (form.id === "screenshot-review-form") {
      const { job, decision, event } = form.dataset;
      const note = $("#review-note")?.value.trim() || "";
      const draft = $("#review-recipe")?.value;
      const recipe = draft ? JSON.parse(draft) : null;
      const edited = recipe && JSON.stringify(recipe) !== form.dataset.recipe;
      if (decision === "revise" && !edited && !note) throw Error("请填写调整要求或编辑截图配方");
      await api(`/api/jobs/${encodeURIComponent(job)}/review`, {
        decision, expected_event: event ? Number(event) : null, note,
        recipe: decision === "revise" && edited ? recipe : null,
      });
      selected.clear();
      toast(decision === "reject" ? "截图已打回" : "重新采集已入队");
    } else if (form.id === "resume-form") {
      await api("/api/jobs/" + encodeURIComponent(form.dataset.job) + "/continue", {
        serial: $("#serial").value,
        operation: form.dataset.op,
      });
    }
    modal.close();
    await refresh();
  } catch (ex) {
    error(ex);
  } finally {
    if (go) go.disabled = false;
  }
});

async function sendAgentMessage(panel, text) {
  const view = agentView;
  const message = text?.trim();
  if (!message || view.sending) return;
  const composer = panel.querySelector("loquix-chat-composer");
  const checkbox = panel.querySelector("[name=guidance]");
  const retry = panel.querySelector("#agent-resend");
  const status = panel.querySelector("#agent-status");
  const guidance = checkbox.checked;
  if (view.draft !== message || view.guidance !== guidance) view.requestId = "";
  view.draft = message;
  view.guidance = guidance;
  view.requestId ||= crypto.randomUUID();
  view.sending = composer.submitDisabled = true;
  retry.hidden = true;
  status.textContent = "正在发送…";
  try {
    await api(agentEndpoint(panel.dataset.project), { message, guidance, request_id: view.requestId });
    checkbox.checked = false;
    view.requestId = "";
    if (panel.isConnected) status.textContent = "智能体正在处理…";
  } catch (ex) {
    if (panel.isConnected) {
      status.textContent = ex.message;
      composer.submitDisabled = false;
      retry.hidden = false;
    }
  } finally { view.sending = false; }
}

window.addEventListener("hashchange", () => {
  if (nav() !== "agent" && agentView?.stream) {
    agentView.stream.close();
    agentView.stream = null;
  }
});
document.addEventListener("input", (e) => {
  if (e.target.id === "fusionSearch") {
    selectedPlatform.clear();
    updateListView("fusion", { search: e.target.value });
  }
  if (e.target.id === "search") {
    updateListView(nav(), { search: e.target.value });
  }
});
document.addEventListener("change", async (e) => {
  try {
    if (e.target.id === "whiteBatch") {
      selectedPlatform.clear();
      updateListView("fusion", { batch: e.target.value });
    }
    if (e.target.classList.contains("fusion-choice")) {
      if (e.target.checked) selectedPlatform.add(e.target.value);
      else selectedPlatform.delete(e.target.value);
      $("#fusionChosen").textContent = "已选 " + selectedPlatform.size + " 项";
    }
    if (e.target.dataset.listStatus) {
      const section = e.target.dataset.listStatus;
      if (section === "fusion") selectedPlatform.clear();
      updateListView(section, { status: e.target.value });
    }
    if (e.target.dataset.listSort) {
      updateListView(e.target.dataset.listSort, { sort: e.target.value });
    }
    if (e.target.dataset.listSize) {
      updateListView(e.target.dataset.listSize, { pageSize: Number(e.target.value) });
    }
    if (e.target.id === "pmode") toggleSource();
    if (e.target.name === "shot") selected = new Set(vals("shot"));
    if (e.target.id === "recipe-file" && e.target.files[0])
      applyRecipe(JSON.parse(await e.target.files[0].text()));
    if (e.target.id === "project-file" && e.target.files[0]) {
      const data = JSON.parse(await e.target.files[0].text());
      const imported = await api("/api/import-projects", {
        projects: Array.isArray(data) ? data : data.projects,
      });
      dialog(
        "项目导入结果",
        imported.results
          .map(
            (r) =>
              `<div class="row"><div class="grow"><strong>${esc(r.name)}</strong><small>${esc(r.message || "")}</small></div>${esc(r.status)}</div>`,
          )
          .join(""),
      );
      await refresh();
    }
    if (e.target.id === "precipe") {
      const r = JSON.parse(e.target.value);
      applyRecipe(r);
    }
  } catch (ex) {
    error(ex);
  }
});
$("#close").onclick = () => modal.close();
history.scrollRestoration = "manual";
window.addEventListener("scroll", () => {
  const section = route() === "jobs" ? "projects" : route();
  if (listViews[section]) listViews[section].scroll = window.scrollY;
}, { passive: true });
window.addEventListener("pagehide", saveListViews);
window.addEventListener("hashchange", (event) => {
  if (preview.open) preview.close();
  const previous = new URL(event.oldURL).hash.slice(1);
  const section = previous === "jobs" ? "projects" : previous;
  if (listViews[section]) {
    listViews[section].scroll = window.scrollY;
    if (/^(projects|jobs)\//.test(route())) {
      detailListSection = section;
      try { sessionStorage.setItem("capture-studio:detail-list", section); }
      catch { /* Keep the return destination in memory when storage is unavailable. */ }
    }
  }
  saveListViews();
  selected.clear();
  detail = null;
  refresh(false, true).then(restoreListScroll).catch(error);
});
refresh(false, true).then(restoreListScroll).catch(error);
setInterval(async () => {
  if (
    refreshing ||
    fullRefreshes ||
    modal.open ||
    preview.open ||
    document.hidden
  )
    return;
  const initialized = Boolean(document.querySelector("nav a"));
  if (
    initialized &&
    !["overview", "projects", "fusion", "assets", "agent"].includes(nav())
  )
    return;
  refreshing = true;
  try {
    await refresh(initialized);
  } catch (e) {
    if (route().includes("/")) error(e);
  } finally {
    refreshing = false;
  }
}, 3000);
let cleanupReading = false;
setInterval(async () => {
  if (nav() !== "env" || document.hidden || modal.open || cleanupReading) return;
  cleanupReading = true;
  try {
    await loadCleanupRecords();
  } catch {
    // Keep the last successful list during a transient reconnect.
  } finally {
    cleanupReading = false;
  }
}, 15000);
