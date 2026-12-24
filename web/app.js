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
  delivered: "本地已归档",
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
const publishing = new Set();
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
  ["ready", "包已就绪", ["ready"]],
  ["review", "待审核", ["review"]],
  ["delivered", "本地已归档", ["delivered"]],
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
    ...Object.entries(words).filter(([key]) => !["device", "offline", "unauthorized", "review", "ready", "delivered", "unstarted"].includes(key)),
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
  updateDevicePlan();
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
    return field("采集设备", `<select id="${id}">${deviceOptions()}</select>`);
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
function flutterVersionField() {
  const defaultVersion = env.flutter_version || "3.29.3";
  const versions = env.flutter_versions || ["3.29.3", "3.44.8"];
  const options = versions.map((version) => `<option value="${esc(version)}"${version === defaultVersion ? " selected" : ""}>${esc(version)}${version === defaultVersion ? "（默认）" : ""}</option>`).join("");
  return field("Flutter 打包版本", `<select name="flutter_version">${options}</select>`);
}
function updateBatchBuildOptions(form) {
  const options = form.querySelector("#batch-build-options");
  const projects = [...form.querySelectorAll('input[name="project"]:checked')];
  options.hidden = options.disabled = !projects.some((project) => project.dataset.source === "true");
}
function updateDevicePlan() {
  const form = mb.querySelector("form");
  if (!form) return;
  const id = { "binding-form": "fusionSerial", "batch-form": "serial", "run-selected": "batchDevice", "resume-form": "serial" }[form.id];
  if (!id) return;
  const selection = selectedBatchDevices(id);
  const devices = selection.serials || (selection.serial ? [selection.serial] : []);
  const selectedAVD = env.settings?.dedicated_capture_avd;
  const clean = selectedAVD && devices.includes("avd:" + selectedAVD);
  const cta = form.querySelector("button.primary");
  const resume = form.id === "resume-form";
  const requireDevice = resume && form.querySelector("#serial").required;
  if (!resume) {
    const prefix = form.id === "binding-form" ? "分析并" : "排队";
    cta.textContent = prefix + (devices.length ? "采集截图" : "准备截图包");
  }
  const status = form.querySelector(".device-plan") || document.createElement("p");
  status.className = "hint device-plan";
  status.setAttribute("role", "status");
  status.textContent = !devices.length && !cta.disabled
    ? requireDevice ? "请选择采集设备。" : "未选设备：只准备截图包，不会自动截图。包就绪后可在任务详情选择设备。"
    : clean ? `专用模拟器 ${selectedAVD} 可能会卸载目标应用并清除其数据，再安装本批截图包。`
      : devices.length > 1 ? `将依次分配到 ${devices.length} 台设备，同一台设备串行采集。` : "";
  status.classList.toggle("device-warning", Boolean(clean));
  if (!status.isConnected) (cta.closest(".dialog-actions") || cta).before(status);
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
// In-progress previews and historical screenshots must never enter the approval set.
function displayShots(job) {
  return job?.state === "running" ? (job.progress_shots || []) : (job?.shots || []);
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
    ${p.fusion_id ? actionLink("#agent/" + p.id, "应用对话") : ""}${button(configAction, "编辑配置")}${button("launch:" + p.id, "新建任务", job ? "" : "primary")}</div></div>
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
  ["delivery", "归档与同步"],
];
const stageName = (key) =>
  stages.find(([stage]) => stage === key)?.[1] || "任务";
function progressPanel(j) {
  const events = j.events || [];
  const current = events.at(-1);
  const { recovery, feishu } = j;
  const message = j.note || current?.message || recovery?.message || "";
  const diagnosis = recovery && ["failed", "attention", "waiting"].includes(j.state)
    ? [stageName(recovery?.stage || current?.stage), recovery?.category,
       recovery?.limit ? `自动重试 ${recovery.attempt} / ${recovery.limit}` : ""].filter(Boolean).join(" · ")
    : "";
  const startupIssue = ["attention", "failed"].includes(j.state) && j.startup_issue &&
    !message?.includes(j.startup_issue) ? j.startup_issue : null;
  const retry =
    j.state === "waiting" && recovery?.retry_at
      ? `<div class="actions recovery-actions"><small>最早 ${esc(jobTime(recovery.retry_at))} 继续</small>${button("op:auto", "立即重试")}</div>`
      : "";
  const retryable = ["failed", "cancelled", "attention"].includes(j.state);
  const missing = j.state === "attention" && j.built && j.serial && j.device ? reviewState(j).missing : [];
  const single = missing.length === 1 && missing[0];
  const continueCapture = j.state === "ready" && j.built
    ? `<div class="actions recovery-actions">${button("op:auto", "选择设备并继续采集", "primary")}</div>`
    : retryable && !j.delivery_eligible
      ? `<div class="actions recovery-actions">
        ${single ? button("op:retake:" + single.id, "只补拍：" + esc(single.title), "primary") : ""}
        ${button("op:auto", j.state === "cancelled" ? "重新排队" : j.built ? "检查并继续本批采集" : "重试当前任务", single ? "" : "primary")}</div>`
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
    ${diagnosis ? `<p class="hint">${esc(diagnosis)}</p>` : ""}
    <div class="note" role="status">${j.queue_position ? `队列第 ${j.queue_position} 位 · ` : ""}${esc(message)}${retry}</div>
    ${diagnosis && recovery?.message && !message.includes(recovery.message) ? `<p class="hint">最近一次异常 · ${esc(recovery.message)}</p>` : ""}
    ${startupIssue ? `<p class="hint">首启验收现场 · ${esc(startupIssue)}</p>` : ""}
    ${continueCapture}
    ${notification ? `<p class="hint">${esc([notification, decision].filter(Boolean).join(" · "))}</p>` : ""}
    <details id="production-events" ${activeJob(j) ? "open" : ""}><summary>生产日志${events.length ? ` · ${events.length} 条` : ""}</summary>
    ${timeline ? `<ol class="production-log">${timeline}</ol>` : empty("该历史批次仅保存了最后一次状态。")}</details>
    ${j.has_build_log ? `<details id="build-output"><summary>Flutter / Gradle 输出</summary><pre class="build-output">${esc(j.build_log)}</pre><div class="actions section-gap">${actionLink(path(j.id, "build.log"), "下载完整构建日志", { glyph: "download" })}</div></details>` : ""}
    </section>`;
}
function dashboard(latest) {
  const hero = latest
    ? `<div class="kicker">最近生产任务</div><h2>${esc(latest.name)}</h2><p>${esc(words[latest.state])} · ${displayShots(latest).length} / ${(latest.delivery_targets || latest.targets).length} 张${latest.state === "running" ? "采集预览" : "本批截图"}</p>${button("job:" + latest.id, `查看本次产出 ${icon("arrow")}`, "accent")}`
    : `<div class="kicker">采集流水线</div><h2>接入第一个白包</h2><p>从平台选择白包，或接入本地 Flutter 源码仓库。</p><div class="actions">${actionLink("#fusion", "选择平台白包", { glyph: "arrow", style: "accent" })}${button("project", "接入本地应用")}</div></div>`;
  const films =
    displayShots(latest)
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
      "本地归档批次",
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
      empty("人工审核并归档后，素材包会出现在这里。"));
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
      : `<section class="card"><p class="hint">这里列出本地已归档的批次。打开详情查看 LogoGen 同步及回读校验结果。</p><div class="filters"><input class="search" id="search" type="search" aria-label="搜索应用或批次" placeholder="搜索应用或批次" value="${esc(listViews.assets.search)}"></div><div id="rows"></div></section>`);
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
    <p class="hint">归档后次日 09:00 按设备发送飞书提醒。也可在这里选择应用卸载。</p>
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
    : empty("在线设备没有找到可清理的已归档应用"));
}
function reviewState(job) {
  const ids = job.delivery_targets || job.targets.map((target) => target.id);
  const targets = ids.map((id) => job.targets.find((target) => target.id === id) || { id, title: id });
  const current = job.shots.filter((shot) => ids.includes(shot.target));
  const missing = targets.filter((target) => !current.some((shot) => shot.target === target.id));
  const chosen = current.filter((shot) => selected.has(shot.file));
  const hashes = current.map((shot) => shot.sha256).filter(Boolean);
  const picked = new Map(chosen.map((shot) => [shot.target, shot.file]));
  const files = ids.map((id) => picked.get(id));
  const reviewable = ["review", "attention"].includes(job.state);
  let reason = "";
  if (![4, 5].includes(ids.length) || new Set(ids).size !== ids.length)
    reason = "截图计划需有 4～5 个不同目标，请先核对计划。";
  else if (missing.length)
    reason = "待补拍：" + missing.map((t) => t.title).join("、");
  else if (new Set(hashes).size !== hashes.length)
    reason = "不同目标出现相同截图，请核对页面并补拍重复项。";
  else if (!job.delivery_eligible)
    reason = "本批未通过归档校验，请检查生产进度和截图计划。";
  else if (picked.size !== chosen.length || new Set(chosen.map((shot) => shot.file)).size !== chosen.length)
    reason = "同一目标只能选一张，不同目标不能共用一张图。";
  else if (picked.size !== targets.length)
    reason = "请核对并勾选：" + targets.filter((t) => !picked.has(t.id)).map((t) => t.title).join("、");
  return { targets, current, missing, reviewable, files,
    canDeliver: reviewable && !reason,
    status: `已选 ${picked.size} / ${ids.length} · ${reason || "已选齐，请确认每张图的页面和内容正确。"}` };
}

function updateReviewSelection() {
  selected = new Set(vals("shot"));
  const status = $("#approval-status");
  if (!status || !detail) return;
  const review = reviewState(detail);
  status.textContent = review.status;
  $("#approve-delivery").disabled = !review.canDeliver;
}

function archiveStatus(job) {
  if (job.state !== "delivered") return "";
  if (job.legacy_archive)
    return '<section class="card section-gap archive-status"><h2>历史归档 · 只读</h2><p class="hint">旧批次没有当前执行凭证，可查看和下载，不可重新同步。</p></section>';
  if (!job.shots.length || reviewState(job).missing.length)
    return '<section class="card section-gap archive-status"><h2>归档校验不完整</h2><p class="error">请检查本地材料和执行凭证，暂不能同步。</p></section>';
  if (!job.platform) return "";
  const receipt = job.handoff;
  const verified = receipt?.status === "verified";
  const conflict = receipt?.status === "conflict";
  const heading = verified ? "LogoGen 已同步并校验" : conflict ? "LogoGen 有旧图，等待确认" : "LogoGen 未完成同步";
  const message = verified
    ? `已回读校验 ${receipt.verified_images} 张截图。`
    : conflict ? "本批素材已在本地归档，平台旧图尚未替换。" : receipt?.message || "本地素材已归档，可单独同步到 LogoGen。";
  return `<section class="card section-gap archive-status"><div class="section-head"><h2>${heading}</h2>
    ${verified ? "" : button("sync", conflict ? "核对并处理旧图" : "重试同步 LogoGen", "primary")}</div>
    <p class="hint">${esc(message)}</p>${receipt?.directory ? `<div class="path">${esc(receipt.directory)}</div>` : ""}</section>`;
}

function reviewPanel(job) {
  const { targets, current, missing, reviewable, canDeliver, status } = reviewState(job);
  const readOnly = job.state === "running" || job.state === "delivered";
  const observations = displayShots(job);
  if (readOnly && observations.length) {
    const running = job.state === "running";
    const gallery = observations.map((shot) =>
      `<div class="shot">${previewThumbnail(path(job.id, shot.file) + "?v=" + encodeURIComponent(shot.sha256 || ""), shot.title)}
        <strong>${esc(shot.title)}</strong><small>${esc(shot.width)} × ${esc(shot.height)}</small></div>`).join("");
    return `<section class="card section-gap review-panel"><div class="section-head">
      <h2>${running ? "采集中 · 仅供预览" : "已归档截图"}</h2><span>${observations.length} 张</span></div>
      <div class="gallery review-gallery">${gallery}</div></section>`;
  }
  if (job.state === "delivered") return "";
  const rejected = job.state === "rejected";
  const editable = job.built && !activeJob(job);
  const canRetake = editable && job.serial && targets.length;
  const canSingle = editable && reviewable && job.serial && job.device;
  const previous = (job.previous_shots || []).map((shot) =>
    `<div class="shot">${previewThumbnail(path(job.id, shot.file), shot.title)}<small>${esc(shot.title)}</small></div>`).join("");
  if (!rejected && !current.length && !previous && !reviewable) return "";
  const gallery = targets.map((target, i) => {
    const shots = current.filter((shot) => shot.target === target.id);
    const retake = canSingle ? `<button type="button" class="link" data-act="op:retake:${esc(target.id)}" aria-label="只补拍 ${esc(target.title)}">只补拍此页</button>` : "";
    if (!shots.length) {
      if (!reviewable) return "";
      return `<div class="shot missing-shot"><div class="missing-preview"><span>第 ${i + 1} 页</span><strong>待补拍</strong></div>
        <strong>${esc(target.title)}</strong><small class="mono">${esc(target.id)}</small>${retake}</div>`;
    }
    return shots.map((shot) => `<div class="shot">${previewThumbnail(path(job.id, shot.file) + "?v=" + encodeURIComponent(shot.sha256 || ""), target.title, reviewable ? shot.file : "")}
      ${reviewable ? `<label class="check"><input type="checkbox" name="shot" value="${esc(shot.file)}"${selected.has(shot.file) ? " checked" : ""}>${esc(target.title)}</label>` : `<strong>${esc(target.title)}</strong>`}
      <small>${esc(shot.width)} × ${esc(shot.height)}</small>${retake}</div>`).join("");
  }).join("");
  const otherActions = [
    canRetake && button("screenshot-review:revise", "调整计划并重拍整组"),
    canRetake && button("screenshot-review:retake", "按原计划重拍整组"),
    canRetake && !rejected && button("op:switch-device", "换设备重新采集"),
    reviewable && current.length && button("screenshot-review:reject", "打回整组", "quiet"),
  ].filter(Boolean).join("");
  return `<section class="card section-gap review-panel"><div class="section-head">
    <h2>${reviewable ? "截图审核" : "本批截图"}</h2>
    <span>当前覆盖 ${targets.length - missing.length} / ${targets.length} 页</span></div>
    ${gallery ? `<div class="gallery review-gallery">${gallery}</div>` : empty(rejected ? "本批截图已打回，可以调整计划或按原计划重拍。" : "当前尚无可用截图。")}
    ${job.screenshot_review?.note ? `<p class="hint section-gap">审核意见 · ${esc(job.screenshot_review.note)}</p>` : ""}
    ${reviewable ? `<div class="review-confirm">
      <p role="status" id="approval-status">${esc(status)}</p>
      <button type="button" class="primary" data-act="deliver" id="approve-delivery" aria-describedby="approval-status"${canDeliver ? "" : " disabled"}>${job.platform ? "确认归档并同步 LogoGen" : "确认并归档"}</button>
    </div>` : ""}
    ${otherActions ? `<details id="whole-batch" ${rejected ? "open" : ""}><summary>整组操作</summary><div class="actions">${otherActions}</div></details>` : ""}
    ${previous ? `<details id="previous-shots"><summary>历史截图 · 仅供对照，不可归档</summary><div class="gallery">${previous}</div></details>` : ""}</section>`;
}

function jobPage(j, project) {
  const sameJob = detail?.id === j.id && ["attention", "review"].includes(j.state);
  const identity = (shot) => JSON.stringify([shot.file, shot.target, shot.sha256, shot.checkpoint, shot.review_revision]);
  const prior = new Set(sameJob ? detail.shots.filter((s) => selected.has(s.file)).map(identity) : []);
  selected = new Set(j.shots.filter((s) => prior.has(identity(s))).map((s) => s.file));
  detail = j;
  const busy = activeJob(j),
    done = j.state === "delivered";
  content.innerHTML =
    head(
      esc(j.name),
      tag(j.state),
      `批次 ${esc(j.id)} · ${esc(j.commit?.slice(0, 9) || (j.platform || project?.mode === "source" ? "源码版本待确认" : "APK 输入"))}${j.built_flutter_version || j.flutter_version ? ` · Flutter ${esc(j.built_flutter_version || j.flutter_version)}` : ""}`,
    ) +
    `<div class="actions detail-actions">${backToProjects()}${cancelButton(j)}${done && j.shots.length ? actionLink(path(j.id, "store-assets.zip"), "下载素材包", { glyph: "download", style: "primary" }) : ""}</div>
  ${archiveStatus(j)}
  <div id="live-progress" class="section-gap">${progressPanel(j)}</div>
  ${reviewPanel(j)}
  <div class="split section-gap"><section class="card"><h2>截图计划</h2><p class="hint">${esc(j.summary)}</p>
  ${j.targets.map((t) => `<div class="row"><div class="grow"><strong>${esc(t.title)}</strong><small>${esc(t.evidence || "人工指定目标")}</small></div></div>`).join("")}
  ${!done && !busy && j.state !== "rejected" && j.built ? `<div class="actions">${button("op:install", "只安装并启动应用")}</div>` : ""}</section>
 <section class="card"><h2>任务文件</h2><p class="hint">任务目录</p><div class="path">${esc(j.path)}</div>${j.dirty ? '<p class="hint">构建使用 Git HEAD，排队时工作区有未提交修改。</p>' : ""}<div class="actions section-gap">
   ${j.built ? archiveFiles.map(([file, label]) => actionLink(path(j.id, file), label, { glyph: "download" })).join("") : ""}
   ${j.execution_contract ? actionLink(path(j.id, "execution_contract.json"), "实际执行清单", { glyph: "download" }) : ""}
   ${j.has_execution_diff ? actionLink(path(j.id, "execution-diff.json"), "执行差异记录", { glyph: "download" }) : ""}
  </div></section></div>
  ${project ? `<div class="section-gap">${projectContext(project, j)}</div>` : ""}`;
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
    const a = j.analysis;
    const warnings = Array.isArray(a?.validation_warnings) ? a.validation_warnings : [];
    const model = a
      ? `<h3>${esc(a.model)}</h3><p>${esc(a.profile?.positioning)}</p><p class="hint">${esc(a.document_source)} · ${esc(a.commit?.slice(0, 10))}</p>
        ${warnings.length ? `<details><summary>方案校验提示 · ${warnings.length} 条</summary>${warnings.map((warning) => `<p class="hint">${esc(warning)}</p>`).join("")}</details>` : ""}
        <details><summary>功能与源码依据</summary>${(a.profile?.features || []).map((f) => `<div class="row"><div class="grow"><strong>${esc(f.name)}</strong><small>${esc(f.evidence)}</small></div></div>`).join("")}</details>
        <h3>演示数据与临时注入</h3><p>${esc(a.injection?.reason)}</p>${(a.injection?.resources || []).map((r) => `<p class="path">${esc(r.kind)} · ${esc(r.name)}</p>`).join("")}`
      : '<p class="hint">模型分析成功后显示画像、源码依据和注入清单。</p>';
    content.insertAdjacentHTML(
      "beforeend",
      `<section class="card section-gap"><div class="section-head"><h2>平台生产记录</h2><small>${esc(j.platform.app_name)} · ${esc(j.platform.code || j.platform.feishu_record_id)}${j.whitepack_batch ? " · " + esc(j.whitepack_batch) : ""}</small></div>${model}${(j.assets?.images || []).map((im) => `<p class="hint">${esc(im.name)} · ${esc(im.provider)} / ${esc(im.model)}</p>`).join("")}</section>`,
    );
  }
}
function screenshotReviewDialog(job, decision) {
  const revise = decision === "revise";
  const useModel = Boolean(job.platform && job.analysis);
  const title = { reject: "打回整组截图", revise: "调整计划并重拍整组", retake: "按原计划重拍整组" }[decision];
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
      handoff?.status === "verified" ? "已回读校验 LogoGen 截图" : handoff?.status === "failed" ? "已在本地归档，LogoGen 同步失败" : "素材包已归档",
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
  updateReviewSelection();
});

function renderJob(j, project, poll) {
  const controls = ["production-events", "build-output", "previous-shots", "whole-batch"];
  const open = controls.map((id) => $("#" + id)?.open);
  const log = $(".production-log");
  const tail = $(".build-output");
  const same = detail?.id === j.id;
  const justStopped = same && activeJob(detail) && !activeJob(j);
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
      if (id === "production-events" && justStopped) return;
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
const agentDrafts = new Map();
const agentPendingRequests = new Map();
const agentEndpoint = (project) => "/api/agent/" + encodeURIComponent(project);
function setAgentReply(element, text, markdown) {
  if (markdown && window.renderAgentMarkdown) window.renderAgentMarkdown(element, text);
  else element.textContent = text;
}
function agentURL(panel, surface, query = {}) {
  return agentEndpoint(panel.dataset.project) + "?" + new URLSearchParams({ surface, ...query });
}
function showAgentStatus(panel, view) {
  const status = panel.querySelector("#agent-status");
  const send = panel.querySelector("#agent-send");
  send.disabled = view.sending || view.pending || !panel.querySelector("#agent-input").value.trim();
  panel.querySelector("#agent-resend").hidden = !view.retry;
  panel.querySelector("#agent-resend").disabled = view.pending || view.sending;
  status.textContent = view.error || (view.sending ? "正在发送…" : view.pending ? (view.phase || "正在处理你的消息") + "…"
    : view.reconnecting ? "连接中断，正在重连…" : "");
}

function agentRecord(panel, item) {
  const row = document.createElement("li");
  row.className = "agent-record";
  const expandable = ["request", "response", "tool"].includes(item.kind);
  row.innerHTML = `<div class="agent-event-head"><strong>${esc(item.title)}</strong><time datetime="${esc(item.at)}">${esc(jobTime(item.at))}</time></div>
    ${item.content ? `<div class="agent-text">${esc(item.content)}</div>` : ""}
    ${expandable ? '<details><summary>查看原始记录</summary><pre class="agent-payload">正在读取…</pre></details>' : ""}`;
  const disclosure = row.querySelector("details");
  disclosure?.addEventListener("toggle", async () => {
    if (!disclosure.open || disclosure.dataset.loaded || disclosure.dataset.loading) return;
    disclosure.dataset.loading = "1";
    const target = disclosure.querySelector("pre");
    try {
      const response = await api(`${agentEndpoint(panel.dataset.project)}/events/${item.id}`);
      try { target.textContent = JSON.stringify(JSON.parse(response.content), null, 2); }
      catch { target.textContent = response.content; }
      disclosure.dataset.loaded = "1";
    } catch (ex) { target.textContent = ex.message; }
    finally { delete disclosure.dataset.loading; }
  });
  return row;
}
function attachAgentTrace(panel, row, turn) {
  if (!turn || row.querySelector(".agent-reply-trace")) return;
  const disclosure = document.createElement("details");
  disclosure.className = "agent-reply-trace";
  disclosure.innerHTML = '<summary>本轮处理详情</summary><p class="hint"></p><ol></ol><button type="button" class="quiet" hidden>加载更早的步骤</button>';
  row.append(disclosure);
  let first = 0, loaded = false, loading = false;
  const status = disclosure.querySelector("p"), entries = disclosure.querySelector("ol"), older = disclosure.querySelector("button");
  const read = async () => {
    if (loading) return;
    loading = true; older.disabled = true; status.textContent = "正在读取…";
    try {
      const page = await api(agentURL(panel, "trace", { turn, ...(first ? { before: first } : {}) }));
      if (!panel.isConnected) return;
      entries.prepend(...page.events.map((item) => agentRecord(panel, item)));
      first = page.events[0]?.id || first;
      older.hidden = !page.more;
      status.textContent = entries.children.length ? "" : "这轮没有额外处理记录。";
      loaded = true;
    } catch (ex) { status.textContent = ex.message; }
    finally { loading = false; older.disabled = false; }
  };
  disclosure.addEventListener("toggle", () => { if (disclosure.open && !loaded) read(); });
  older.onclick = read;
}

function showAgentEvents(panel, view, events, prepend = false) {
  const list = panel.querySelector(".agent-events"), latest = panel.querySelector("#agent-latest");
  const atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 30;
  const height = list.scrollHeight;
  let unread = false;
  for (const item of prepend ? [...events].reverse() : events) {
    if (view.seen.has(item.id)) continue;
    view.seen.add(item.id);
    if (item.kind === "phase") {
      if (!prepend && !view.completed.has(item.turn)) view.phase = item.title;
      continue;
    }
    if (!["user", "assistant", "delta", "error"].includes(item.kind)) continue;
    const terminal = item.kind === "assistant" || item.kind === "error";
    if (terminal) {
      view.completed.add(item.turn);
      if (!prepend) { view.phase = ""; view.pending = false; }
    }
    const user = item.kind === "user";
    let row = user ? null : view.replies.get(item.turn);
    const streaming = item.kind === "delta";
    if (!row) {
      row = document.createElement("li");
      row.className = "agent-event agent-" + (user ? "user" : "assistant");
      row.innerHTML = `<loquix-message-item sender="${user ? "user" : "assistant"}"
        status="${streaming ? "streaming" : "complete"}" model="${user ? "你" : "截图智能体"}"
        timestamp="${esc(jobTime(item.at))}"><loquix-message-content${streaming ? ' streaming streaming-cursor="caret"' : ""}>
        <div class="agent-message-body"></div></loquix-message-content></loquix-message-item>`;
      if (user && item.guidance) row.insertAdjacentHTML("beforeend", '<small class="agent-guidance-note">已作为生产要求</small>');
      if (!user) view.replies.set(item.turn, row);
      if (prepend) list.prepend(row); else list.append(row);
    }
    const bubble = row.querySelector("loquix-message-item"), body = row.querySelector(".agent-message-body");
    if (!streaming || bubble.getAttribute("status") === "streaming") {
      const message = item.kind === "error" ? (item.content || item.title || "本轮处理失败。") : item.content;
      setAgentReply(body, streaming ? (prepend ? message + body.textContent : body.textContent + message) : message, item.kind === "assistant");
    }
    if (terminal) {
      body.parentElement.removeAttribute("streaming");
      bubble.setAttribute("status", item.kind === "error" ? "error" : "complete");
      attachAgentTrace(panel, row, item.turn);
    }
    unread = true;
  }
  panel.querySelector("#agent-chat-empty").hidden = !!list.children.length;
  if (!prepend && unread) {
    if (atEnd || view.follow) { list.scrollTop = list.scrollHeight; latest.hidden = true; }
    else latest.hidden = false;
  } else if (prepend) list.scrollTop += list.scrollHeight - height;
}

function showAgentActivity(panel, view) {
  const list = panel.querySelector(".agent-activity-events");
  const records = [...view.activity.records.values()].sort((a, b) => b.id - a.id);
  const existing = new Map([...list.children].map((entry) => [entry.dataset.jobGroup, entry]));
  const groups = new Map();
  for (const item of records) {
    const key = item.job || "project";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(item);
  }
  for (const [key, node] of existing) if (!groups.has(key)) node.remove();
  let next = list.firstElementChild;
  for (const [key, items] of groups) {
    const last = items[0];
    let entry = existing.get(key);
    if (!entry) {
      entry = document.createElement("li");
      entry.dataset.jobGroup = key;
      const task = key === "project" ? "应用记录" : "任务 " + key;
      entry.innerHTML = `<details data-group="${esc(key)}"><summary><span><strong>${esc(task)}</strong><small></small></span><time></time></summary>
        <div class="agent-activity-body">${last.job ? `<a class="record-link" href="#jobs/${esc(last.job)}">打开任务</a>` : ""}<ol></ol></div></details>`;
    }
    // Reuse expanded nodes and already-read raw records during live updates.
    if (entry !== next) list.insertBefore(entry, next);
    next = entry.nextElementSibling;
    entry.querySelector("summary small").textContent = last.title;
    const clock = entry.querySelector("summary time");
    clock.dateTime = last.at; clock.textContent = jobTime(last.at);
    const container = entry.querySelector("ol");
    const incident = items.find((x) => x.kind === "incident" || x.title === "已附加失败截图");
    if (last.job && incident && !entry.querySelector(".agent-failure-frame")) {
      container.insertAdjacentHTML("beforebegin", `<details class="agent-failure-frame"><summary>本任务最近一次失败画面</summary>
        <img class="agent-frame" loading="lazy" src="${agentEndpoint(panel.dataset.project)}/jobs/${encodeURIComponent(last.job)}/frame" alt="本任务最近一次失败画面"></details>`);
    }
    const rows = new Map([...container.children].map((node) => [node.dataset.eventId, node]));
    for (const [id, node] of rows) if (!view.activity.records.has(Number(id))) node.remove();
    let current = container.firstElementChild;
    for (const item of [...items].reverse()) {
      const row = rows.get(String(item.id)) || agentRecord(panel, item);
      row.dataset.eventId = item.id;
      if (row !== current) container.insertBefore(row, current);
      current = row.nextElementSibling;
    }
  }
  panel.querySelector("#agent-activity-status").textContent = records.length ? "" : "暂无任务记录。开始截图生产后会显示在这里。";
}

function streamAgentActivity(panel, view) {
  const activity = view.activity;
  if (activity.stream || view.surface !== "activity" || !activity.loaded || !panel.isConnected) return;
  const last = Math.max(0, ...activity.records.keys());
  const stream = activity.stream = new EventSource(`${agentEndpoint(panel.dataset.project)}/stream?surface=activity&after=${last}`);
  const status = panel.querySelector("#agent-activity-status");
  stream.onmessage = (event) => {
    if (!panel.isConnected || agentView !== view || view.surface !== "activity") { stream.close(); return; }
    let item;
    try { item = JSON.parse(event.data); } catch { return; }
    if (activity.records.has(item.id)) return;
    activity.records.set(item.id, item);
    activity.first ||= item.id;
    showAgentActivity(panel, view);
  };
  stream.onopen = () => {
    if (panel.isConnected) status.textContent = activity.records.size ? "" : "暂无任务记录。";
  };
  stream.onerror = () => { if (panel.isConnected) status.textContent = "正在重连任务记录…"; };
}
function closeAgentStreams(view) {
  view?.stream?.close();
  if (view) view.stream = null;
  view?.activity?.stream?.close();
  if (view?.activity) view.activity.stream = null;
}

async function loadAgentActivity(panel, view, older = false) {
  const activity = view.activity, status = panel.querySelector("#agent-activity-status");
  if (activity.loading) return;
  if (!older) { activity.stream?.close(); activity.stream = null; }
  activity.loading = true;
  const refresh = panel.querySelector("#agent-refresh-activity"), earlier = panel.querySelector("#agent-older-activity");
  refresh.disabled = earlier.disabled = true;
  status.textContent = "正在读取任务记录…";
  try {
    const page = await api(agentURL(panel, "activity", older && activity.first ? { before: activity.first } : {}));
    if (!panel.isConnected || agentView !== view) return;
    if (!older) activity.records.clear();
    for (const item of page.events) activity.records.set(item.id, item);
    activity.first = page.events[0]?.id || 0;
    activity.loaded = true;
    earlier.hidden = !page.more;
    showAgentActivity(panel, view);
    streamAgentActivity(panel, view);
  } catch (ex) { if (panel.isConnected) status.textContent = ex.message; }
  finally { activity.loading = false; refresh.disabled = earlier.disabled = false; }
}

function switchAgentSurface(panel, view, selected) {
  view.surface = selected;
  for (const tab of panel.querySelectorAll("[data-agent-surface]")) {
    const active = tab.dataset.agentSurface === selected;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
    panel.querySelector("#" + tab.getAttribute("aria-controls")).hidden = !active;
  }
  if (selected === "activity") {
    if (!view.activity.loaded) loadAgentActivity(panel, view);
    else streamAgentActivity(panel, view);
  } else {
    view.activity.stream?.close();
    view.activity.stream = null;
  }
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
    closeAgentStreams(agentView);
    content.innerHTML = head("应用对话") + `<section class="card agent-layout">${sidebar}
      <div class="agent-empty">${empty(projects.length ? "选择一个应用查看对话。" : "绑定白包应用后即可开启对话。")}</div></section>`;
    return;
  }
  let panel = $("#agent-panel");
  if (panel?.dataset.project !== key) {
    closeAgentStreams(agentView);
    content.innerHTML = head("应用对话") + `<section class="agent-layout">${sidebar}
      <section class="card section-gap agent-panel" id="agent-panel" data-project="${esc(key)}">
        <header class="agent-thread-head"><h2>${esc(project.name)}</h2>${actionLink("#projects/" + key, "应用任务", {style: "quiet"})}</header>
        <div class="agent-surfaces" role="tablist" aria-label="查看内容">
          <button id="agent-tab-chat" type="button" role="tab" data-agent-surface="chat" aria-selected="true" aria-controls="agent-surface-chat">对话</button>
          <button id="agent-tab-activity" type="button" role="tab" data-agent-surface="activity" aria-selected="false" aria-controls="agent-surface-activity" tabindex="-1">任务记录</button>
        </div>
        <div class="agent-surface" id="agent-surface-chat" role="tabpanel" aria-labelledby="agent-tab-chat">
          <button type="button" class="quiet" id="agent-older" hidden>加载更早的对话</button>
          <div id="agent-chat-empty" class="agent-chat-empty">${empty("还没有对话。可以问某次截图为什么失败，或补充下一次生产的要求。")}</div>
          <ol class="agent-events" aria-label="应用对话记录"></ol>
          <button type="button" id="agent-latest" class="quiet" hidden>回到最新回复 ↓</button>
          <p id="agent-status" class="hint agent-thread-status" role="status">正在读取对话…</p>
          <form id="agent-form" hidden>
            <label class="sr-only" for="agent-input">给截图智能体发消息</label>
            <textarea id="agent-input" rows="2" maxlength="4000" placeholder="询问失败原因，或补充生产要求"></textarea>
            <div class="agent-composer-actions">
              <label class="check"><input type="checkbox" name="guidance"> <span>作为后续生产要求</span></label>
              <div><button type="button" class="quiet" id="agent-resend" hidden>重试发送</button>
              <button type="submit" class="accent" id="agent-send" disabled>发送</button></div>
            </div>
            <p class="hint">默认只是提问。勾选后，这条消息也会用于此应用之后的生产与回修。</p>
          </form>
        </div>
        <div class="agent-surface" id="agent-surface-activity" role="tabpanel" aria-labelledby="agent-tab-activity" hidden>
          <div class="agent-activity-header"><p class="hint">打包、实拍和自动回修记录。展开任务查看原始证据。</p>
            <button type="button" class="quiet" id="agent-refresh-activity">刷新</button></div>
          <p id="agent-activity-status" class="hint" role="status"></p>
          <ol class="agent-activity-events" aria-label="任务记录"></ol>
          <button type="button" class="quiet" id="agent-older-activity" hidden>加载更早的任务记录</button>
          <details class="agent-capabilities"><summary>平台技能与证据</summary><p class="hint"></p></details>
        </div>
      </section></section>`;
    panel = $("#agent-panel");
    const previous = agentPendingRequests.get(key);
    const view = agentView = { first: 0, last: 0, sending: !!previous?.sending, pending: false, surface: "chat",
      retry: previous?.sending ? null : previous?.request,
      replies: new Map(), completed: new Set(), seen: new Set(), activity: { records: new Map() } };
    const input = panel.querySelector("#agent-input");
    const form = panel.querySelector("#agent-form");
    const guidance = form.elements.guidance;
    const list = panel.querySelector(".agent-events");
    const saved = agentDrafts.get(key);
    input.value = saved?.text || "";
    guidance.checked = !!saved?.guidance;
    const saveDraft = () => {
      if (input.value || guidance.checked) agentDrafts.set(key, { text: input.value, guidance: guidance.checked });
      else agentDrafts.delete(key);
      showAgentStatus(panel, view);
    };
    input.addEventListener("input", saveDraft);
    guidance.addEventListener("change", saveDraft);
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !event.isComposing) {
        event.preventDefault();
        if (!panel.querySelector("#agent-send").disabled) form.requestSubmit();
      }
    });
    form.addEventListener("submit", (event) => { event.preventDefault(); sendAgentMessage(panel); });
    panel.querySelector("#agent-resend").onclick = () => sendAgentMessage(panel, true);
    for (const tab of panel.querySelectorAll("[data-agent-surface]")) {
      tab.onclick = () => switchAgentSurface(panel, view, tab.dataset.agentSurface);
      tab.onkeydown = (event) => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        const next = event.key === "Home" ? "chat" : event.key === "End" ? "activity" : view.surface === "chat" ? "activity" : "chat";
        switchAgentSurface(panel, view, next);
        panel.querySelector("#agent-tab-" + next).focus();
      };
    }
    panel.querySelector("#agent-refresh-activity").onclick = () => loadAgentActivity(panel, view);
    panel.querySelector("#agent-older-activity").onclick = () => loadAgentActivity(panel, view, true);
    panel.querySelector("#agent-latest").onclick = (ev) => { list.scrollTop = list.scrollHeight; ev.currentTarget.hidden = true; };
    list.addEventListener("scroll", () => {
      if (list.scrollHeight - list.scrollTop - list.clientHeight < 30) panel.querySelector("#agent-latest").hidden = true;
      else view.follow = false;
    });
    panel.querySelector("#agent-older").onclick = async (event) => {
      const control = event.currentTarget;
      if (!view.first || control.disabled) return;
      control.disabled = true;
      try {
        const page = await api(agentURL(panel, "chat", { before: view.first }));
        if (!panel.isConnected || agentView !== view) return;
        showAgentEvents(panel, view, page.events, true);
        view.first = page.events[0]?.id || view.first;
        control.hidden = !page.more;
      } catch (ex) { if (panel.isConnected) { view.error = ex.message; showAgentStatus(panel, view); } }
      finally { control.disabled = false; }
    };
  }
  const view = agentView;
  if (view.stream || view.loading) return;
  view.loading = true;
  try {
    const data = await api(agentURL(panel, "chat", { after: view.last }));
    if (!current() || !panel.isConnected || agentView !== view) return;
    if (!view.last) {
      view.first = data.events[0]?.id || 0;
      panel.querySelector("#agent-older").hidden = !data.more;
    }
    showAgentEvents(panel, view, data.events);
    view.last = data.events.at(-1)?.id || view.last;
    view.pending = !!data.pending;
    view.error = "";
    panel.querySelector(".agent-capabilities p").textContent =
      `技能：${(data.skills || []).join("、")}。证据：${(data.tools || []).join("、")}。`;
    panel.querySelector("#agent-form").hidden = !data.can_send;
    showAgentStatus(panel, view);
    const stream = new EventSource(`${agentEndpoint(key)}/stream?surface=chat&after=${view.last}`);
    view.stream = stream;
    stream.onopen = () => {
      if (!panel.isConnected || agentView !== view) { stream.close(); return; }
      view.reconnecting = false; showAgentStatus(panel, view);
    };
    stream.onmessage = (event) => {
      if (!panel.isConnected || agentView !== view) { stream.close(); return; }
      let item;
      try { item = JSON.parse(event.data); } catch { return; }
      if (item.id <= view.last) return;
      showAgentEvents(panel, view, [item]);
      view.first ||= item.id;
      view.last = item.id;
      if (item.kind === "assistant" || item.kind === "error") view.follow = false;
      showAgentStatus(panel, view);
    };
    stream.addEventListener("pending", (event) => {
      if (!panel.isConnected || agentView !== view) { stream.close(); return; }
      view.pending = Number(event.data) > 0;
      if (!view.pending) view.phase = "";
      showAgentStatus(panel, view);
    });
    stream.onerror = () => { if (panel.isConnected) { view.reconnecting = true; showAgentStatus(panel, view); } };
  } catch (ex) { if (current()) { view.error = ex.message; showAgentStatus(panel, view); } }
  finally { view.loading = false; }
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
      `<details class="card model-panel" id="model-settings"><summary id="model-summary">平台模型配置</summary><div class="models" id="fusionModels"></div></details><section class="card collection section-gap"><div class="section-head"><h2>白包应用</h2><small id="fusionSummary" role="status"></small></div><div class="filters"><select id="whiteBatch" aria-label="筛选白包批次"></select>${button("manageBatches", "批次管理")}</div>${listControls("fusion", "搜索应用、编号或包名")}<div class="actions collection-tools">${button("selectMatches", "选择全部筛选结果")}${button("clearMatches", "清空选择", "link")}${button("batchFusion", "只接入不排队")}${button("runSelected", "为所选应用创建任务", "primary")}<small id="fusionChosen"></small></div><div class="pagination" data-list-pagination="fusion"></div><div id="fusionRows"></div><div class="pagination pagination-bottom" data-list-pagination="fusion"></div></section>`;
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
  const offline = c.channels.filter((m) => !m.ready).length;
  $("#model-summary").textContent = c.settings_error ? "平台模型配置读取失败，展开查看" :
    offline ? `平台模型配置 · ${offline} 个渠道未就绪` : "平台模型配置";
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
  updateFusionSelection();
}
function updateFusionSelection() {
  const summary = "已选 " + selectedPlatform.size + " 项";
  if ($("#fusionChosen").textContent !== summary) $("#fusionChosen").textContent = summary;
  for (const control of ["batchFusion", "runSelected", "clearMatches"])
    $(`[data-act="${control}"]`).disabled = !selectedPlatform.size;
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
    row?.app_name || project?.name || "平台应用",
    `<form id="binding-form" data-record="${esc(record)}">${field("本地 Flutter 目录", input("fusionSource", project?.source_override, 'placeholder="优先使用平台绑定的仓库"'), "仅在平台路径缺失或仓库含多个应用时填写。")}${flutterVersionField()}${field("本次设备", `<select id="fusionSerial">${deviceOptions()}</select>`)}<div class="actions dialog-actions"><button type="submit" data-mode="save">仅保存配置</button><button type="submit" class="primary" data-mode="run">分析并准备截图包</button></div></form>`,
  );
}
function projectForm(p) {
  editKey = p?.id || "";
  dialog(
    editKey ? "编辑应用配置" : "接入应用",
    `<form id="project-form"><div class="form-grid">${field("应用名称", input("pname", p?.name, 'required maxlength="100"'))}${field("输入类型", `<select id="pmode"><option value="source">Flutter 源码仓库</option><option value="apk" ${p?.mode === "apk" ? "selected" : ""}>现有 APK</option></select>`)}</div>
 ${field("本地来源路径", input("psource", p?.source, 'required placeholder="D:\\Apps\\MyApp"'), "源码目录应包含 pubspec.yaml。构建使用排队时的 Git HEAD。")}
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
          `<label class="row check"><input type="checkbox" name="project" value="${esc(p.id)}" data-source="${p.mode === "source"}" ${projectId || state.projects.length === 1 ? "checked" : ""}><span>${esc(p.name)}</span></label>`,
      )
      .join("")}
 ${batchDeviceFields("serial")}
 <fieldset id="batch-build-options" class="batch-devices">${flutterVersionField()}</fieldset>
 <label class="check"><input type="checkbox" id="rebuild">重新构建，跳过截图包缓存</label>
 <div class="actions dialog-actions"><button class="primary">加入队列</button></div></form>`,
  );
  updateBatchBuildOptions($("#batch-form"));
}
const vals = (name) =>
  Array.from(
    document.querySelectorAll(`input[name="${name}"]:checked`),
    (el) => el.value,
  );
async function showQueueResults(ids, issues = []) {
  // Creating a task may record a preflight failure without ever queueing the job.
  let refreshed = true;
  try { await refresh(); } catch { refreshed = false; }
  const byId = new Map(state.jobs.map((job) => [job.id, job]));
  const failed = ids.filter((id) => byId.get(id)?.state === "failed").length;
  const rows = ids.map((id) => {
    const job = byId.get(id);
    const description = job?.state === "failed" ? job.note : id;
    return `<div class="row"><div class="grow"><a class="record-link" href="#jobs/${esc(id)}">${esc(job?.name || id)}</a>
      <small>${esc(description)}</small></div>${job ? tag(job.state) : "状态待刷新"}</div>`;
  });
  const errors = issues.map(({ record, name, message }) =>
    `<div class="row"><div class="grow"><strong>${esc(name)}</strong><small class="error">${esc(message)}</small></div>
    ${button("bind:" + record, "核对接入配置", "link")}</div>`);
  dialog("本次任务", `<p>已创建 ${ids.length} 个任务${failed ? `，其中 ${failed} 个已失败` : ""}。</p>
    ${!refreshed ? '<p class="error">状态读取失败，已创建的任务请勿重复提交。</p>' : ""}
    ${issues.length ? `<p class="hint">另有 ${issues.length} 个应用未接入，已保留勾选，修正后可单独重试。</p>${errors.join("")}` : ""}
    <div id="queue-results">${rows.join("")}</div>`);
  $("#queue-results").onclick = (event) => { if (event.target.closest("a")) modal.close(); };
}

async function action(a) {
  const [cmd, ...parts] = a.split(":");
  const key = parts.join(":");
  if (publishing.has(detail?.id) && ["op", "screenshot-review", "deliver", "sync"].includes(cmd))
    throw Error("正在处理归档或同步，请勿重复操作。");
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
  if (cmd === "clearMatches") {
    selectedPlatform.clear();
    fusionRows($("#fusionSearch").value);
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
      `<form id="run-selected"><p class="hint">${esc(selectedBatchLabel())} · ${selectedPlatform.size} 个所选应用</p>${batchDeviceFields("batchDevice")}${flutterVersionField()}<p class="hint" id="queue-progress" role="status"></p><button class="primary">排队准备截图包</button></form>`,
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
    progress.textContent = `已处理 ${keys.length} 项，接入失败 ${keys.filter((id) => selectedPlatform.has(id)).length} 项。本次仅接入，未创建任务。`;
    await refresh();
    return;
  }
  if (cmd === "bind") {
    if (modal.open) modal.close();
    return bindingForm(key);
  }
  if (cmd === "keep-screenshots") {
    modal.close();
    return;
  }
  if (cmd === "screenshot-review") return screenshotReviewDialog(detail, key);
  if (cmd === "sync") {
    const job = detail.id;
    await deliverOrSync(job, true);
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
    const retake = key.startsWith("retake:");
    const target = retake && job.targets.find((item) => item.id === key.slice(7));
    if (retake && (!target || !job.serial || !job.device)) throw Error("本批尚未确认设备和目标，请先继续采集。");
    const continuing = key === "auto" && job.state === "ready" && job.built;
    const changeDevice = key === "switch-device";
    const requireDevice = continuing || key !== "auto";
    const view = route();
    await loadEnvironment();
    if (view !== route() || detail?.id !== job.id || detail.state !== job.state || modal.open) return;
    const hint = retake
      ? "只更新此页。配方完整时自动走到该页；仅有标题时，请先在原设备打开目标页面。更换设备或采集环境需整组重跑。"
      : changeDevice ? "更换设备将重新采集整组截图，旧设备的截图不能混用。"
        : continuing ? "使用本批次的截图包，按截图计划执行采集。"
          : key === "install" ? "安装并启动应用后，需打开目标页并逐页补拍。"
            : "检查已有产物，继续未完成的阶段。更换设备需重新采集整组截图。";
    const title = retake ? "只补拍：" + target.title : changeDevice ? "更换设备并重新采集"
      : continuing ? "选择设备并继续采集" : key === "install" ? "安装并启动应用" : "重试并继续任务";
    const options = retake
      ? `<option value="${esc(job.serial)}" selected>${esc(job.serial)} · 本批原设备</option>`
      : deviceOptions(changeDevice ? "" : requireDevice ? job.serial || undefined : job.serial, { requireDevice });
    const unavailable = requireDevice && !retake && !availableDevices().some(([value]) => !changeDevice || value !== job.serial);
    dialog(title, `<form id="resume-form" data-job="${esc(job.id)}" data-op="${esc(changeDevice ? "auto" : key)}">
      ${field("采集设备", `<select id="serial"${retake ? " disabled" : ""}${requireDevice ? " required" : ""}>${options}</select>`, hint)}
      ${unavailable ? '<p class="hint">暂未发现采集设备。连接 ADB 设备或配置模拟器后，请重新打开此窗口。</p>' : ""}
      <div class="actions dialog-actions"><button class="primary"${unavailable ? " disabled" : ""}>${retake ? "确认只补拍此页" : changeDevice ? "更换设备并重跑" : continuing ? "开始采集" : "执行"}</button></div>
    </form>`);
    if (changeDevice) {
      for (const option of $("#serial").options)
        if (option.value === job.serial) option.disabled = true;
    }
    return;
  }
  if (cmd === "deliver") {
    const review = reviewState(detail);
    if (!review.canDeliver) throw Error("请核对本批当前目标和勾选结果");
    await deliverOrSync(detail.id, false, review.files);
  }
}

async function deliverOrSync(job, syncOnly, files, confirmation) {
  if (publishing.has(job)) return;
  publishing.add(job);
  const panel = $(".review-panel");
  if (panel) panel.inert = true;
  const control = syncOnly ? '[data-act="sync"]' : "#approve-delivery";
  const label = $(control);
  const previous = label?.textContent;
  if (label) label.textContent = syncOnly ? "正在同步…" : "正在归档…";
  let result;
  try {
    const suffix = confirmation ? "?confirmed=" + encodeURIComponent(confirmation) : "";
    result = await api(`/api/jobs/${encodeURIComponent(job)}/${syncOnly ? "sync" : "deliver"}${suffix}`, syncOnly ? {} : { files });
  } catch (ex) {
    // Local archive may already have succeeded before LogoGen failed.
    await refresh().catch(() => {});
    throw ex;
  } finally {
    publishing.delete(job);
    if (panel) panel.inert = false;
    if (label) label.textContent = previous;
  }
  try { await refresh(); }
  catch {
    toast("已提交成功，状态刷新失败。请重新打开本批查看结果，不要重复提交。");
    return;
  }
  if (detail?.id === job && !modal.open) showDeliveryResult(job, syncOnly ? result : result.handoff);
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
    if (b.isConnected) {
      if (b.id === "approve-delivery") updateReviewSelection();
      else if (["batchFusion", "clearMatches", "runSelected"].includes(b.dataset.act)) updateFusionSelection();
      else b.disabled = false;
    }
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
  const form = e.target;
  if (form.dataset.submitting) return;
  form.dataset.submitting = "true";
  form.setAttribute("aria-busy", "true");
  const controls = [...form.querySelectorAll("button:enabled, input:enabled, select:enabled, textarea:enabled")];
  controls.forEach((el) => { el.disabled = true; });
  if (modal.contains(form)) $("#form-error").textContent = "";
  try {
    if (form.id === "replace-screenshots") {
      const { job, confirmation } = form.dataset;
      modal.close();
      await deliverOrSync(job, true, null, confirmation);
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
      const keys = [...selectedPlatform], devices = selectedBatchDevices("batchDevice");
      const flutter_version = form.elements.flutter_version.value;
      const batchId = listViews.fusion.batch;
      const progress = $("#queue-progress");
      const projects = [], issues = [];
      if (!keys.length || keys.length > 200) throw Error("请选择 1～200 个应用");
      for (const record of keys) {
        if (!form.isConnected || !modal.open) return;
        const name = platformCatalog.rows.find((r) => r.feishu_record_id === record)?.app_name || record;
        progress.textContent = `正在接入 ${projects.length + issues.length + 1} / ${keys.length} · ${name}`;
        try {
          const existing = state.projects.find((p) => p.fusion_id === record);
          const id = existing?.id || (await api("/api/fusion/bind", { record, source: "", sdk: "" })).id;
          projects.push(id);
        } catch (ex) {
          issues.push({ record, name, message: ex.message });
        }
      }
      if (!form.isConnected || !modal.open) return;
      progress.textContent = `正在创建 ${projects.length} 个任务，关闭窗口不会取消提交。`;
      const { ids } = projects.length
        ? await api("/api/jobs", { projects, ...devices, flutter_version, whitepack_batch_id: batchId })
        : { ids: [] };
      for (const record of keys)
        if (!issues.some((issue) => issue.record === record)) selectedPlatform.delete(record);
      if (form.isConnected && modal.open) {
        modal.close();
        await showQueueResults(ids, issues);
      } else {
        toast(`已创建 ${ids.length} 个任务，${issues.length} 个应用未接入。`);
        await refresh();
      }
      return;
    } else if (form.id === "binding-form") {
      const serial = $("#fusionSerial").value;
      const flutter_version = form.elements.flutter_version.value;
      const batch = route() === "fusion" ? listViews.fusion.batch : "";
      const bound = await api("/api/fusion/bind", {
        record: form.dataset.record,
        source: $("#fusionSource").value.trim(),
      });
      if (e.submitter?.dataset.mode === "run") {
        const r = await api("/api/jobs", {
          projects: [bound.id], serial, flutter_version, whitepack_batch_id: batch,
        });
        selectedPlatform.delete(form.dataset.record);
        location.hash = "jobs/" + r.ids[0];
      } else if (route() === "fusion") toast("已接入，未创建任务。");
      else location.hash = "projects";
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
      const buildOptions = $("#batch-build-options").disabled ? {} : {
        flutter_version: form.elements.flutter_version.value,
      };
      const result = await api("/api/jobs", {
        projects,
        ...selectedBatchDevices("serial"),
        ...buildOptions,
        rebuild: $("#rebuild").checked,
      });
      if (result.ids.length !== 1) {
        modal.close();
        await showQueueResults(result.ids);
        return;
      }
      location.hash = "jobs/" + result.ids[0];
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
      selected.clear();
      toast(form.dataset.op.startsWith("retake:") ? "单页补拍已入队" : "任务已重新入队");
    }
    modal.close();
    await refresh();
  } catch (ex) {
    error(ex);
  } finally {
    controls.forEach((el) => { el.disabled = false; });
    delete form.dataset.submitting;
    form.removeAttribute("aria-busy");
  }
});

async function sendAgentMessage(panel, resend = false) {
  const view = agentView, key = panel.dataset.project;
  if (!view || view.sending || view.pending || !panel.isConnected) return;
  const input = panel.querySelector("#agent-input"), guidance = panel.querySelector("[name=guidance]");
  const previous = agentPendingRequests.get(key);
  if (previous?.sending) return;
  const prior = view.retry || previous?.request;
  const message = resend ? prior?.message : input.value.trim();
  if (!message) return;
  const isGuidance = resend ? prior.guidance : guidance.checked;
  const request = prior && prior.message === message && prior.guidance === isGuidance
    ? prior : { message, guidance: isGuidance, request_id: crypto.randomUUID() };
  agentPendingRequests.set(key, {request, sending: true});
  view.sending = true;
  view.error = ""; view.retry = null; view.follow = true;
  showAgentStatus(panel, view);
  const active = () => {
    const next = $("#agent-panel");
    return next?.dataset.project === key && next.isConnected ? [next, agentView] : [];
  };
  try {
    const result = await api(agentEndpoint(key), request);
    agentPendingRequests.delete(key);
    const saved = agentDrafts.get(key);
    if (saved?.text.trim() === request.message && saved?.guidance === request.guidance) agentDrafts.delete(key);
    const [next, state] = active();
    if (!state) return;
    const latestInput = next.querySelector("#agent-input"), latestGuidance = next.querySelector("[name=guidance]");
    if (latestInput.value.trim() === request.message && latestGuidance.checked === request.guidance) {
      latestInput.value = ""; latestGuidance.checked = false;
    }
    state.pending = !state.completed.has(result.turn);
    state.retry = null; state.error = "";
  } catch (ex) {
    agentPendingRequests.set(key, {request, sending: false});
    const [, state] = active();
    if (state) { state.error = ex.message; state.retry = request; }
  } finally {
    const [next, state] = active();
    if (state) { state.sending = false; showAgentStatus(next, state); }
  }
}


window.addEventListener("hashchange", () => {
  if (nav() !== "agent") closeAgentStreams(agentView);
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
      updateFusionSelection();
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
    if (e.target.matches('#batch-form input[name="project"]')) updateBatchBuildOptions(e.target.form);
    if (e.target.name === "shot") updateReviewSelection();
    if (e.target.closest("#modal") && (e.target.id === "serial" || e.target.id === "fusionSerial" || e.target.id === "batchDevice" || ["serial", "batchDevice"].includes(e.target.name))) updateDevicePlan();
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
    preview.open || publishing.has(detail?.id) ||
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
