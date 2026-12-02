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
  delivered: "已交付",
  failed: "失败",
  device: "在线",
  offline: "离线",
  unauthorized: "待授权",
};
const lines = {
  overview: "M3 3h7v8H3z M14 3h7v5h-7z M3 15h7v6H3z M14 12h7v9h-7z",
  fusion: "M3 5h8v6H3z M13 13h8v6h-8z M7 11v5h6 M17 13V8h-6",
  projects: "M3 7V5h6l2 2h10v13H3z",
  jobs: "M8 6h13 M8 12h13 M8 18h13 M3 6h1 M3 12h1 M3 18h1",
  assets: "M3 8l9-5 9 5v10l-9 4-9-4z M3 8l9 4 9-4 M12 12v10",
  env: "M6 2h12v20H6z M10 18h4",
  capture:
    "M4 9V4h5 M15 4h5v5 M20 15v5h-5 M9 20H4v-5 M8 12a4 4 0 1 0 8 0a4 4 0 1 0-8 0",
  plus: "M12 5v14 M5 12h14",
  arrow: "M4 12h15 M13 6l6 6-6 6",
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
  search = "",
  statusFilter = "",
  renderId = 0;
let selected = new Set(),
  toastTimer,
  refreshing = false;
let fullRefreshes = 0;
let captureAppReady = false;
const route = () => location.hash.slice(1) || "overview";
const nav = () => {
  const section = route().split("/")[0];
  return section === "jobs" ? "projects" : section;
};
const activeJob = (j) =>
  j && ["queued", "running", "waiting"].includes(j.state);
const latestJob = (jobs) =>
  jobs.find((j) => j.state === "running") || jobs.find(activeJob) || jobs[0];
const jobTime = (value) =>
  value ? new Date(value).toLocaleString("zh-CN", { hour12: false }) : "";
const projectJobs = (id) => state.jobs.filter((j) => j.project === id);
const openProject = (id) => {
  location.hash = "projects/" + id;
};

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
function deviceOptions(chosen) {
  const pick =
    chosen ??
    (env.settings?.default_avd ? "avd:" + env.settings.default_avd : "");
  const options = [
    ["", "仅准备截图包"],
    ...(env.avds?.profiles || []).map((a) => [
      "avd:" + a.name,
      `${a.name} · ${a.serials.length ? "复用在线模拟器" : "自动启动模拟器"}`,
    ]),
    ...env.devices
      .filter((d) => d.state === "device")
      .map((d) => [d.serial, `${d.model} · ${d.serial}`]),
  ];
  return options
    .map(
      ([value, label]) =>
        `<option value="${esc(value)}" ${pick === value ? "selected" : ""}>${esc(label)}</option>`,
    )
    .join("");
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
  return `<div class="row"><span class="tile">${icon("capture")}</span><div class="grow"><strong>${esc(j.name)}</strong><small>${esc(j.id)}</small></div>${tag(j.state)}${button("job:" + j.id, "查看", "link")}</div>`;
}
function projectRow(p, job) {
  const meta = [
    p.fusion_id ? "平台模型" : p.mode === "apk" ? "APK" : "Flutter",
    p.source,
  ]
    .filter(Boolean)
    .join(" · ");
  const progress = job
    ? `${tag(job.state)}<small>${esc(job.note)}</small>`
    : '<span class="muted">未开始</span>';
  return `<div class="row application-row" data-project="${esc(p.id)}">
    <span class="tile">${icon(p.fusion_id ? "fusion" : "projects")}</span>
    <div class="grow"><a class="application-name" href="#projects/${esc(p.id)}">${esc(p.name)}</a><small>${esc(meta)}</small></div>
    <div class="project-progress">${progress}</div>
    ${button("projectDetail:" + p.id, "查看详情", "link")}</div>`;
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
    ${button(configAction, "编辑配置")}${button("launch:" + p.id, "新建任务", "primary")}</div></div>
    <dl class="project-fields">${values.map(([label, value]) => `<div><dt>${label}</dt><dd>${esc(value || "—")}</dd></div>`).join("")}</dl>
    <details ${jobs.length < 2 ? "" : 'class="project-history"'}><summary>任务历史 · ${jobs.length} 次</summary>
    ${jobs.map((j) => `<div class="row"><div class="grow"><a href="#jobs/${esc(j.id)}" ${j.id === job?.id ? 'aria-current="page"' : ""}>${esc(jobTime(j.created))}</a><small>${esc(j.id)} · ${esc(j.note)}</small></div>${tag(j.state)}</div>`).join("") || empty("这个应用还没有生产任务")}</details></section>`;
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
  const retry =
    j.state === "waiting" && recovery?.retry_at
      ? `<div class="actions recovery-actions"><small>最早 ${esc(jobTime(recovery.retry_at))} 继续</small>${button("op:auto", "立即重试")}</div>`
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
        ? ["failed", "attention"].includes(j.state)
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
    ${notification ? `<p class="hint">${esc([notification, decision].filter(Boolean).join(" · "))}</p>` : ""}
    <details id="production-events" open><summary>生产日志${events.length ? ` · ${events.length} 条` : ""}</summary>
    ${timeline ? `<ol class="production-log">${timeline}</ol>` : empty("该历史批次仅保存了最后一次状态。")}</details>
    ${j.has_build_log ? `<details id="build-output"><summary>Flutter / Gradle 输出</summary><pre class="build-output">${esc(j.build_log)}</pre><a href="${path(j.id, "build.log")}">下载完整构建日志</a></details>` : ""}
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
 <div class="split"><section class="card"><div class="section-head"><h2>近期任务</h2><a href="#projects">全部应用与任务</a></div>${state.jobs.slice(0, 4).map(jobRow).join("") || empty("尚未创建任务")}</section>
 <section class="card"><div class="section-head"><h2>连接设备</h2>${button("refresh", "刷新", "link")}</div>${deviceList()}</section></div>`;
}
function renderList() {
  const container = $("#rows");
  if (!container) return;
  const query = search.toLowerCase().trim();
  if (nav() === "assets") {
    container.innerHTML =
      state.jobs
        .filter(
          (j) =>
            j.state === "delivered" &&
            `${j.name} ${j.id}`.toLowerCase().includes(query),
        )
        .map(jobRow)
        .join("") || empty("通过审核的素材包会出现在这里。");
    return;
  }
  const rows = state.projects.flatMap((p) => {
    const jobs = projectJobs(p.id);
    if (
      !`${p.name} ${p.id} ${jobs.map((j) => j.id).join(" ")}`
        .toLowerCase()
        .includes(query)
    )
      return [];
    const job = statusFilter
      ? jobs.find((j) => j.state === statusFilter)
      : latestJob(jobs);
    return !statusFilter || job ? [projectRow(p, job)] : [];
  });
  container.innerHTML = rows.join("") || empty("暂无匹配记录");
}
function listPage(section) {
  const projects = section === "projects";
  const actions = projects
    ? button("project", "接入应用") +
      button("batch", icon("plus") + "新建任务", "primary")
    : "";
  const filters = projects
    ? `<select id="filter" aria-label="筛选任务状态"><option value="">所有状态</option>${Object.entries(
        words,
      )
        .slice(0, 8)
        .map(
          ([key, label]) =>
            `<option value="${key}" ${statusFilter === key ? "selected" : ""}>${label}</option>`,
        )
        .join(
          "",
        )}</select>${button("importlist", "批量导入项目")}<input type="file" hidden id="project-file" accept=".json">${button("exportlist", "导出项目配置")}`
    : "";
  content.innerHTML =
    head(names[section], actions) +
    `<section class="card"><div class="filters"><input class="search" id="search" aria-label="搜索应用或批次" placeholder="搜索应用或批次" value="${esc(search)}">${filters}</div><div id="rows"></div></section>`;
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
    `<section class="card section-gap"><div class="section-head"><h2>Android 虚拟设备</h2>${button("avdConfig", "启动配置")}</div><p class="hint">任务可以按 AVD 名称复用在线实例，或自动启动并等待 Android 就绪。</p>${avds.map((a) => `<div class="row"><div class="grow"><strong>${esc(a.name)}</strong><small>${esc(a.serials.join("、") || "已保存 · 当前关机")}</small></div>${env.settings?.default_avd === a.name ? '<span class="tag">默认设备</span>' : ""}${button("startAvd:" + a.name, a.serials.length ? "检查就绪" : "启动模拟器", "link")}</div>`).join("") || empty(env.avds?.error || "未发现本地 AVD")}<small class="mono">${esc(env.avds?.executable || "")}</small></section>`,
  );
  content.insertAdjacentHTML(
    "beforeend",
    `<section class="card section-gap"><div class="section-head"><h2>飞书通知</h2><a href="http://127.0.0.1:12345/#/dispatch" target="_blank" rel="noopener">打开主站通知设置</a></div><p class="hint" id="feishu-status" role="status">正在读取主站通知配置…</p></section>`,
  );
  const status = $("#feishu-status");
  api("/api/notifications/feishu")
    .then((cfg) => {
      status.textContent = cfg.message;
    })
    .catch((error) => {
      status.textContent = error.message;
    });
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
  content.innerHTML =
    head(
      esc(j.name),
      tag(j.state),
      `批次 ${esc(j.id)} · ${esc(j.commit?.slice(0, 9) || "APK 输入")}`,
    ) +
    `<div class="actions"><a href="#projects">返回应用与任务</a>${done ? `<a class="btn primary" href="${path(j.id, "store-assets.zip")}">${icon("assets")} 下载素材包</a>` : ""}</div>
 <div id="live-progress" class="section-gap">${progressPanel(j)}</div>
 ${project ? `<div class="section-gap">${projectContext(project, j)}</div>` : ""}
 <section class="card section-gap"><div class="section-head"><h2>截图审核</h2>${j.targets.length ? `<span>${j.shots.length} / ${j.targets.length} 个功能</span>` : ""}</div>
 ${gallery ? `<div class="gallery">${gallery}</div>` : empty(!busy && !j.built ? "构建完成并开始采集后，这里会显示截图。" : "候选图将在采集后显示。")}${!done && !busy && j.shots.length >= 4 ? `<div class="actions section-gap">${button("deliver", "确认选图并交付", "primary")}</div>` : ""}</section>
 <div class="split section-gap"><section class="card"><h2>截图计划</h2><p class="hint">${esc(j.summary)}</p>
 ${j.targets.map((t) => `<div class="row"><div class="grow"><strong>${esc(t.title)}</strong><small>${esc(t.evidence || "人工指定目标")}</small></div>${!done && !busy && j.built ? button("op:" + t.id, "补拍", "link") : ""}</div>`).join("")}
 ${!done && !busy ? `<div class="actions">${button("op:auto", j.built ? "继续采集" : "重试任务")}${j.built ? button("op:install", "安装并手动采集") : ""}</div>` : ""}</section>
 <section class="card"><h2>本地归档</h2><p class="hint">任务目录</p><div class="path">${esc(j.path)}</div>${j.dirty ? '<p class="hint">构建使用 Git HEAD，排队时工作区有未提交修改。</p>' : ""}<div class="actions section-gap">${j.built ? ["capture.apk", "product_profile.json", "capture_plan.json", "build_attestation.json"].map((n) => `<a href="${path(j.id, n)}">${n}</a>`).join("") : ""}</div></section></div>`;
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
  const controls = ["production-events", "build-output"];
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
async function refresh(poll = false) {
  if (poll && fullRefreshes) return;
  if (!poll) fullRefreshes++;
  try {
    await renderRoute(poll);
  } finally {
    if (!poll) fullRefreshes--;
  }
}
async function renderRoute(poll) {
  const id = ++renderId;
  const view = route();
  const [next, environmentState] = await Promise.all([
    api("/api/state"),
    poll ? env : api("/api/environment"),
  ]);
  const [section, key] = view.split("/");
  const project =
    section === "projects" && key
      ? next.projects.find((p) => p.id === key)
      : null;
  const jobId =
    section === "jobs"
      ? key
      : project
        ? latestJob(next.jobs.filter((j) => j.project === key))?.id
        : view === "overview"
          ? next.jobs[0]?.id
          : null;
  const job = jobId
    ? await api("/api/jobs/" + encodeURIComponent(jobId))
    : null;
  if (id !== renderId || view !== route() || (poll && preview.open)) return;
  const changed =
    JSON.stringify(state.jobs) !== JSON.stringify(next.jobs) ||
    JSON.stringify(state.projects) !== JSON.stringify(next.projects);
  state = next;
  env = environmentState;
  if (!poll)
    document.querySelector("nav").innerHTML = Object.entries(names)
      .map(
        ([k, label]) =>
          `<a href="#${k}" ${k === nav() ? 'aria-current="page"' : ""}>${icon(k)}${label}</a>`,
      )
      .join("");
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
        '<a href="#projects">返回应用与任务</a><div class="section-gap">' +
        projectContext(project) +
        "</div>";
  } else if (section === "fusion") {
    if (poll) {
      if (changed && $("#fusionRows")) fusionRows($("#fusionSearch").value);
      if (!fusionRead && Date.now() >= nextFusionRefresh) {
        fusionRead = refreshFusionData().finally(() => (fusionRead = null));
      }
    } else {
      await fusionPage(id);
    }
    if (!$("#fusionRows")) return;
  } else if (section === "env") {
    if (!poll) environment();
  } else if (["projects", "assets"].includes(nav())) {
    if (!poll) listPage(nav());
    else if (changed) renderList();
  } else if (!poll || changed) dashboard(job);
  if (id === renderId && view === route()) announceCaptureReady();
}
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
  platformLimit = 80,
  nextFusionRefresh = 0,
  fusionRequest = 0,
  fusionRead = null;
let materialStatuses = null;
let selectedBatch = "",
  refreshCatalog = false;
const selectedPlatform = new Set();
const renderedFusionHTML = new WeakMap();
function updateFusionHTML(element, html) {
  if (renderedFusionHTML.get(element) === html) return;
  element.innerHTML = html;
  renderedFusionHTML.set(element, html);
}
async function fusionPage(viewId) {
  if (!$("#fusionRows"))
    content.innerHTML =
      head("平台生产") +
      '<section class="card" id="fusionList" role="status">正在读取平台快照和模型渠道…</section>';
  if (!$("#fusionRows") || refreshCatalog || Date.now() >= nextFusionRefresh)
    await refreshFusionData(viewId);
  else fusionRows($("#fusionSearch").value);
}

async function refreshFusionData(viewId) {
  const request = ++fusionRequest;
  const container = $("#fusionRows");
  const force = refreshCatalog;
  refreshCatalog = false;
  nextFusionRefresh = Date.now() + FUSION_REFRESH_MS;
  const [catalog, statuses] = await Promise.allSettled([
    api("/api/fusion" + (force ? "?fresh=true" : "")),
    api("/api/fusion/material-status"),
  ]);
  if (
    request !== fusionRequest ||
    nav() !== "fusion" ||
    (viewId !== undefined && viewId !== renderId) ||
    container !== $("#fusionRows")
  )
    return;
  if (viewId === undefined && modal.open) {
    nextFusionRefresh = Date.now();
    return;
  }
  if (catalog.status === "fulfilled") platformCatalog = catalog.value;
  if (statuses.status === "fulfilled") materialStatuses = statuses.value;
  if (!platformCatalog) {
    content.innerHTML =
      head("平台生产") +
      `<section class="card"><p class="error">${esc(catalog.reason.message)}</p>${button("reloadFusion", "重新连接")}</section>`;
    return;
  }
  const c = platformCatalog;
  if (!container) {
    content.innerHTML =
      head("平台生产", button("reloadFusion", "刷新平台")) +
      `<section class="card model-panel"><h2>平台模型</h2><div class="models" id="fusionModels"></div></section><section class="card section-gap"><div class="section-head"><h2>白包应用</h2><small id="fusionSummary"></small></div><div class="filters"><select id="whiteBatch" aria-label="筛选白包批次"></select>${button("manageBatches", "批次管理")}</div><input id="fusionSearch" class="search" placeholder="搜索应用、编号或包名" aria-label="搜索平台应用"><div class="actions section-gap">${button("selectMatches", "选择全部筛选结果")}${button("batchFusion", "接入所选")}${button("runSelected", "所选加入生产队列", "primary")}<small id="fusionChosen"></small></div><div id="fusionRows"></div></section>`;
  }
  if (catalog.status === "fulfilled") {
    if (!c.batches.some((b) => b.name === selectedBatch)) selectedBatch = "";
    const validRecords = new Set(
      c.rows
        .filter(
          (r) =>
            r.feishu_record_id &&
            r.feishu_duplicate_count <= 1 &&
            (!selectedBatch || (r.batches || []).includes(selectedBatch)),
        )
        .map((r) => r.feishu_record_id),
    );
    for (const record of selectedPlatform)
      if (!validRecords.has(record)) selectedPlatform.delete(record);
  }
  const source =
    catalog.status === "rejected"
      ? "平台连接暂不可用"
      : c.stale
        ? "缓存快照"
        : "本地快照";
  const summary = [
    `${c.rows.length} 条`,
    source,
    c.built_at,
    c.upstream_sync,
    statuses.status === "rejected" ? "素材状态更新失败" : "",
  ]
    .filter(Boolean)
    .join(" · ");
  if ($("#fusionSummary").textContent !== summary)
    $("#fusionSummary").textContent = summary;
  updateFusionHTML(
    $("#fusionModels"),
    `${c.channels.map((m) => `<div class="row"><div class="grow"><strong>${esc(m.label)}</strong><small>${esc(m.key)}</small></div><code>${esc(m.model)}</code>${tag(m.ready ? "device" : "offline")}</div>`).join("")}<div class="row"><div class="grow"><strong>工具原图 · 纯文生图</strong><small>${c.images.selected ? "工作站指定渠道" : "跟随平台纯文生图渠道"} · ${esc(c.images.active?.provider || "未配置")}</small></div><code>${esc(c.images.active?.model || "未配置")}</code>${button("imageConfig", "配置生图模型", "link")}</div>`,
  );
  const batch = $("#whiteBatch");
  updateFusionHTML(
    batch,
    `<option value="">所有白包批次</option>${c.batches.map((b) => `<option value="${esc(b.name)}">${esc(b.name)} · ${b.count}</option>`).join("")}`,
  );
  if (batch.value !== selectedBatch) batch.value = selectedBatch;
  fusionRows($("#fusionSearch").value);
  announceCaptureReady();
}
function matchingFusion(q) {
  return platformCatalog.rows.filter(
    (r) =>
      (!selectedBatch || (r.batches || []).includes(selectedBatch)) &&
      [r.app_name, r.code, r.package_name]
        .join(" ")
        .toLowerCase()
        .includes(q.trim().toLowerCase()),
  );
}
function materialBadge(name) {
  const row = materialStatuses?.[name.replace(/\s+/g, "").toLowerCase()];
  let label = "待处理",
    style = "";
  if (!materialStatuses) label = "素材状态暂不可读";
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
  const rows = matchingFusion(q);
  const projects = new Map(
    state.projects.map((project) => [project.fusion_id, project]),
  );
  const container = $("#fusionRows");
  const focusedChoice =
    container.contains(document.activeElement) &&
    document.activeElement.classList.contains("fusion-choice")
      ? document.activeElement.value
      : "";
  updateFusionHTML(
    container,
    rows
      .slice(0, platformLimit)
      .map((r) => {
        const record = r.feishu_record_id;
        const actionable = record && r.feishu_duplicate_count <= 1;
        const project = actionable && projects.get(record);
        const job = project && latestJob(projectJobs(project.id));
        const name = project
          ? `<a class="application-name" href="#projects/${esc(project.id)}">${esc(r.app_name)}</a>`
          : `<strong>${esc(r.app_name)}</strong>`;
        const operation = project
          ? button("projectDetail:" + project.id, "查看详情", "link")
          : actionable
            ? button("bind:" + record, "接入生产", "link")
            : "待消歧";
        return `<div class="row application-row" ${project ? `data-project="${esc(project.id)}"` : actionable ? `data-fusion-record="${esc(record)}"` : ""}>
      ${actionable ? `<input type="checkbox" class="fusion-choice" aria-label="选择 ${esc(r.app_name)}" value="${esc(record)}">` : ""}
      <div class="grow"><div class="application-title">${name}${materialBadge(r.app_name)}</div>
      <small>${esc([r.code, r.package_name, ...(r.batches || [])].filter(Boolean).join(" · ") || "平台白包记录")}</small></div>
      ${job ? `<div class="project-progress">${tag(job.state)}<small>${esc(job.note)}</small></div>` : ""}${operation}</div>`;
      })
      .join("") +
      (rows.length > platformLimit
        ? button("moreFusion", "显示更多应用", "link")
        : ""),
  );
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
function bindingForm(record) {
  const project = state.projects.find((p) => p.fusion_id === record),
    row = platformCatalog?.rows.find((r) => r.feishu_record_id === record);
  dialog(
    esc(row?.app_name || project?.name || "平台应用"),
    `<form id="binding-form" data-record="${esc(record)}">${field("本地 Flutter 目录", input("fusionSource", project?.source_override, 'placeholder="优先使用平台绑定的仓库"'), "仅在平台路径缺失或仓库含多个应用时填写。")}${env.flutter_version ? `<p class="hint">构建使用 FVM Flutter ${esc(env.flutter_version)}。</p>` : ""}${field("本次设备", `<select id="fusionSerial">${deviceOptions()}</select>`)}<div class="actions dialog-actions"><button type="submit" data-mode="save">仅保存配置</button><button type="submit" class="primary" data-mode="run">分析并开始生产</button></div></form>`,
  );
}
function projectForm(p) {
  editKey = p?.id || "";
  dialog(
    editKey ? "编辑应用配置" : "接入应用",
    `<form id="project-form"><div class="form-grid">${field("应用名称", input("pname", p?.name, 'required maxlength="100"'))}${field("输入类型", `<select id="pmode"><option value="source">Flutter 源码仓库</option><option value="apk" ${p?.mode === "apk" ? "selected" : ""}>现有 APK</option></select>`)}</div>
 ${field("本地来源路径", input("psource", p?.source, 'required placeholder="D:\\Apps\\MyApp"'), "源码目录应包含 pubspec.yaml。构建使用排队时的 Git HEAD。")}
 ${env.flutter_version ? `<p class="source-only hint">构建使用 FVM Flutter ${esc(env.flutter_version)}。</p>` : ""}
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
 ${field("采集设备", `<select id="serial">${deviceOptions()}</select>`, "选定设备后将安装应用，并按各项目的截图配方依次执行。")}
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
  if (cmd === "reloadFusion") {
    refreshCatalog = true;
    return refresh();
  }
  if (cmd === "moreFusion") {
    platformLimit += 80;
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
    dialog(
      "模拟器启动配置",
      `<form id="avd-form">${field("模拟器可执行文件", input("avdPath", env.settings.emulator_path, 'placeholder="自动检测 Android SDK"'))}${field("新任务的默认设备", `<select id="defaultAvd"><option value="">仅准备截图包</option>${(env.avds?.profiles || []).map((a) => `<option value="${esc(a.name)}" ${a.name === env.settings.default_avd ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select>`)}<button class="primary">保存配置</button></form>`,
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
    dialog(
      "白包批次管理",
      `<form id="white-batch-form">${field("目标批次", `<select id="targetBatch">${platformCatalog.batches.map((b) => `<option value="${esc(b.name)}" ${b.name === selectedBatch ? "selected" : ""}>${esc(b.name)}</option>`).join("")}</select>`)}${field("新批次名", input("newBatch", "", 'placeholder="新建时填写" maxlength="80"'))}<p class="hint">当前批次：${esc(selectedBatch || "尚未选择")}。已勾选 ${selectedPlatform.size} 个应用，修改会同步到 12345 白包管理。</p><div class="actions"><button data-mode="create">新建批次</button><button data-mode="add" ${!platformCatalog.batches.length || !selectedPlatform.size ? "disabled" : ""}>加入目标批次</button><button data-mode="remove" ${!platformCatalog.batches.length || !selectedPlatform.size ? "disabled" : ""}>从目标批次移出</button></div></form>`,
    );
    return;
  }
  if (cmd === "runSelected") {
    if (!selectedPlatform.size) throw Error("请选择应用");
    dialog(
      "批次生产",
      `<form id="run-selected"><p class="hint">${esc(selectedBatch || "所有白包批次")} · ${selectedPlatform.size} 个所选应用</p>${field("采集设备", `<select id="batchDevice">${deviceOptions()}</select>`)}<button class="primary">接入并排队</button></form>`,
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
  if (cmd === "batch") return batchForm();
  if (cmd === "launch") return batchForm(key);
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
  if (cmd === "refresh") {
    await refresh();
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
    dialog(
      key === "auto"
        ? "重试并继续任务"
        : key === "install"
          ? "安装并启动应用"
          : "补拍此目标",
      `<form id="resume-form" data-op="${esc(key)}">${field("指定设备", `<select id="serial">${deviceOptions(detail.serial)}</select>`, key === "auto" ? "工作站会检查已有产物，再继续尚未完成的阶段。" : key === "install" ? "工作站会安装并启动应用。" : "配方完整时会启动应用，从首页走到目标页。只有目标名称时，请先在设备打开目标页。")}<button class="primary">执行</button></form>`,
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
  else if (row?.dataset.fusionRecord) bindingForm(row.dataset.fusionRecord);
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
    } else if (form.id === "avd-form") {
      await api("/api/settings/production", {
        emulator_path: $("#avdPath").value.trim(),
        default_avd: $("#defaultAvd").value,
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
      await api("/api/fusion/batch", {
        action,
        name,
        records: [...selectedPlatform],
      });
      selectedBatch = name;
      selectedPlatform.clear();
      refreshCatalog = true;
    } else if (form.id === "run-selected") {
      const serial = $("#batchDevice").value,
        keys = [...selectedPlatform],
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
            serial,
            whitepack_batch: selectedBatch,
          })
        : { ids: [] };
      selectedPlatform.clear();
      modal.close();
      await refresh();
      dialog(
        "生产入队结果",
        `<p>本次创建 ${result.ids.length} 个任务。</p>${issues.map((msg) => `<p class="error">${esc(msg)}</p>`).join("")}<a href="#jobs" id="open-queued">查看任务队列</a>`,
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
        serial: $("#serial").value,
        rebuild: $("#rebuild").checked,
      });
      location.hash =
        result.ids.length === 1 ? "jobs/" + result.ids[0] : "projects";
    } else if (form.id === "resume-form") {
      await api("/api/jobs/" + detail.id + "/continue", {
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
document.addEventListener("input", (e) => {
  if (e.target.id === "fusionSearch") {
    selectedPlatform.clear();
    fusionRows(e.target.value);
  }
  if (e.target.id === "search") {
    search = e.target.value;
    renderList();
  }
});
document.addEventListener("change", async (e) => {
  try {
    if (e.target.id === "whiteBatch") {
      selectedBatch = e.target.value;
      platformLimit = 80;
      selectedPlatform.clear();
      fusionRows($("#fusionSearch").value);
    }
    if (e.target.classList.contains("fusion-choice")) {
      if (e.target.checked) selectedPlatform.add(e.target.value);
      else selectedPlatform.delete(e.target.value);
      $("#fusionChosen").textContent = "已选 " + selectedPlatform.size + " 项";
    }
    if (e.target.id === "filter") {
      statusFilter = e.target.value;
      renderList();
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
window.addEventListener("hashchange", () => {
  if (preview.open) preview.close();
  search = "";
  statusFilter = "";
  selected.clear();
  detail = null;
  content.innerHTML = '<p class="hint" role="status">正在加载…</p>';
  refresh().catch(error);
});
refresh().catch(error);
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
    !["overview", "projects", "fusion", "assets"].includes(nav())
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
