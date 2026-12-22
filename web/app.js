import { CLAY_ERAS } from "./clay_assets.js";
import { ClayCivWorld } from "./world_clay.js";

const $ = id => document.getElementById(id);
const set = (id, text) => {
  const el = $(id);
  if (el) el.textContent = text;
};

let state = null;
let demoMode = false;
let demoProgress = 0;
let previewPercent = null;
let lastConfirmedPercent = null;
let busy = false;
let toastTimer = null;

const world = new ClayCivWorld($("clay-canvas"), $("stage"), (tag, text) => {
  set("activity-tag", tag);
  set("subtitle-text", text);
});
window.__civWorld = world;

function showToast(msg, ms = 3200) {
  set("toast", msg);
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, ms);
}

function toggleDrawer(force) {
  const open = typeof force === "boolean" ? force : $("drawer").hidden;
  $("drawer").hidden = !open;
  $("btn-drawer").setAttribute("aria-expanded", String(open));
}

function render(s) {
  const prevProjId = state?.active_project?.id;
  state = s;
  const proj = s.active_project;

  // Update desktop icon prey replicas & react to real Windows desktop icon moves!
  world.setDesktopIcons(s.desktop_icons || []);
  if (s.real_icon_tracking && s.real_icon_tracking.moved && s.real_icon_tracking.moved.length) {
    world.triggerIconEscaped("moved");
  }

  const realPercent = proj ? proj.progress : 0;
  // Detect real confirmed evolution (not project switch) to fire celebration burst!
  const didEvolve =
    proj &&
    prevProjId === proj.id &&
    lastConfirmedPercent !== null &&
    realPercent > lastConfirmedPercent;
  lastConfirmedPercent = realPercent;

  // Clear preview if switched projects
  if (prevProjId && proj && prevProjId !== proj.id) {
    previewPercent = null;
  }

  const showingPercent = previewPercent !== null ? previewPercent : realPercent;
  const eraMeta = CLAY_ERAS[showingPercent] || CLAY_ERAS[0];
  world.setDisplayEra(showingPercent, didEvolve);

  // Header & progress badges
  if (proj) {
    set("project-name", proj.name);
    set("era-label", `${proj.progress}% · ${proj.era.name}${proj.delivered ? "（已交工）" : ""}`);
    set("scan-badge", `有效文件 ${proj.valid_files}`);
    set(
      "scan-detail",
      `目录：${proj.path} · 有效非空文件 ${proj.valid_files} 个（已跳过忽略项 ${proj.ignored_skipped}、空文件 ${proj.empty_skipped}）`
    );
  } else {
    set("project-name", "未绑定项目");
    set("era-label", "0% · 原始露宿");
    set("scan-badge", "未绑定");
    set("scan-detail", "请点击「绑定目录」选择一个本地项目文件夹（只读监听，绝不改动文件）。");
  }

  // Preview ribbon
  const inPreview = previewPercent !== null;
  $("shell").dataset.preview = String(inPreview);
  $("preview-ribbon").hidden = !inPreview;
  if (inPreview) {
    set("preview-text", `正在预览 ${previewPercent}% · ${eraMeta.name}（未改动项目真实进度）`);
    const canApply = Boolean(proj) && previewPercent > realPercent;
    $("btn-apply-preview").hidden = !canApply;
    $("btn-apply-preview").textContent = previewPercent === 100 ? "确认交工（应用 100%）" : `应用为项目进度（${previewPercent}%）`;
  }

  // Proactive evolution question (only when not previewing!)
  const prompt = !inPreview ? s.prompt : null;
  $("evolve-prompt").hidden = !prompt;
  world.setPromptActive(Boolean(prompt), prompt ? prompt.milestone : null);
  if (prompt) {
    set("prompt-title", prompt.milestone === 100
      ? "项目差不多完成了，要确认交工进入 100% 现代社会吗？"
      : `今天完成了很多工作呢，项目进度有没有达到 ${prompt.milestone}%？`);
    const samples = prompt.sample_names && prompt.sample_names.length
      ? `（如 ${prompt.sample_names.join("、")}）`
      : "";
    set("prompt-desc", `检测到新增或更新了 ${prompt.changed_total} 个有效工程文件${samples}。点「确定」立即进化到「${prompt.era_name}」；点「取消」保持现状且不再重复催促。`);
    $("btn-prompt-confirm").textContent = prompt.milestone === 100 ? "确定交工，步入现代！" : `确定，进化到 ${prompt.milestone}%！`;
  }

  // 6-stage interactive milestone buttons (0 / 20 / 40 / 60 / 80 / 100)
  for (const btn of $("milestone-track").querySelectorAll(".ms-btn")) {
    const ms = Number(btn.dataset.ms);
    btn.classList.toggle("is-reached", ms <= realPercent);
    btn.classList.toggle("is-current", ms === realPercent);
    btn.classList.toggle("is-preview", inPreview && ms === previewPercent);
  }

  // Project list inside drawer
  const list = $("project-list");
  list.textContent = "";
  if (!s.projects || !s.projects.length) {
    const li = document.createElement("li");
    li.className = "muted";
    li.textContent = "还没有绑定的项目，在上方输入路径或打开文件夹选择器即可开始。";
    list.appendChild(li);
  } else {
    for (const item of s.projects) {
      const li = document.createElement("li");
      li.className = "proj-item" + (item.active ? " is-active" : "");
      const info = document.createElement("div");
      info.className = "proj-item-info";
      const title = document.createElement("strong");
      title.textContent = `${item.name} · ${item.progress}%${item.delivered ? "（已交工）" : ""}`;
      const sub = document.createElement("small");
      sub.textContent = item.path;
      info.append(title, sub);
      const act = document.createElement("button");
      act.type = "button";
      act.textContent = item.active ? "当前" : "切换";
      act.disabled = Boolean(item.active);
      act.onclick = () => apiPost("/api/switch", { id: item.id });
      li.append(info, act);
      list.appendChild(li);
    }
  }

  // Logs inside drawer
  const logList = $("log-list");
  logList.textContent = "";
  for (const lg of s.logs || []) {
    const li = document.createElement("li");
    li.textContent = lg.text;
    logList.appendChild(li);
  }
}

// Static-hosting fallback (e.g. GitHub Pages): no local server, so run a
// self-contained demo project in the browser. The full local version binds
// a real project directory via server.py.
function demoState() {
  const era = CLAY_ERAS[demoProgress] || CLAY_ERAS[0];
  const proj = {
    id: 0,
    name: "在线演示项目",
    path: "浏览器演示 · 本地版可绑定真实目录",
    progress: demoProgress,
    delivered: demoProgress === 100,
    era: { name: era.name },
    valid_files: (demoProgress / 20) * 12,
    ignored_skipped: 0,
    empty_skipped: 0,
  };
  return {
    active_project: proj,
    projects: [{ ...proj, active: true }],
    prompt: null,
    logs: [{ text: "在线演示模式：点下方 0%–100% 预览各时代文明，拖住图标猎物可以逗三个人。" }],
    desktop_icons: [
      { id: "demo-code", name: "Code", color: "#589ce6", glyph: "</>" },
      { id: "demo-docs", name: "项目资料", color: "#e8a33d", glyph: "DIR" },
      { id: "demo-web", name: "浏览器", color: "#4caf7d", glyph: "WEB" },
    ],
    real_icon_tracking: null,
  };
}

async function apiPost(path, payload = {}) {
  if (demoMode) {
    if (path === "/api/progress/apply") {
      demoProgress = payload.milestone;
      const s = demoState();
      render(s);
      return { state: s };
    }
    if (path === "/api/bind" || path === "/api/pick-folder") {
      showToast("在线演示不能绑定本地目录，下载本地版运行 server.py 即可绑定真实项目", 4200);
      return null;
    }
    const s = demoState();
    render(s);
    return { state: s };
  }
  if (busy) return;
  busy = true;
  try {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "操作失败");
    if (data.state) render(data.state);
    else if (data.active_project !== undefined) render(data);
    return data;
  } catch (err) {
    showToast(err.message, 4000);
  } finally {
    busy = false;
  }
}

async function pollState(force = false) {
  if (busy || demoMode) return;
  try {
    const res = await fetch(force ? "/api/state?force=1" : "/api/state", { cache: "no-store" });
    if (!res.ok) throw new Error("no local server");
    render(await res.json());
  } catch {
    if (state) return; // local server restarting: keep last state, retry next poll
    // No local server (static hosting): switch to the in-browser demo.
    demoMode = true;
    render(demoState());
    showToast("在线演示模式：三人照常打猎分食，点 0%–100% 看文明进化", 4200);
  }
}

// Button bindings
$("btn-bind").onclick = () => toggleDrawer(true);
$("btn-drawer").onclick = () => toggleDrawer();
$("btn-drawer-close").onclick = () => toggleDrawer(false);
$("btn-wiggle-tip").onclick = () => showToast("直接用鼠标拖住画面里的桌面图标猎物移开或左右晃，三个人会扑空挠头找！", 4200);

$("btn-bind-submit").onclick = async () => {
  const path = $("bind-path").value.trim();
  if (!path) return showToast("请输入项目文件夹路径");
  const ok = await apiPost("/api/bind", { path });
  if (ok) {
    previewPercent = null;
    $("bind-path").value = "";
    toggleDrawer(false);
    showToast("已绑定项目目录（只读监听）");
  }
};

$("btn-pick-native").onclick = async () => {
  const res = await apiPost("/api/pick-folder", {});
  if (res && res.chosen) {
    previewPercent = null;
    toggleDrawer(false);
    showToast("已绑定：" + res.chosen);
  }
};

$("btn-rescan").onclick = async () => {
  await apiPost("/api/rescan", {});
  showToast("已刷新项目目录扫描");
};

$("btn-prompt-confirm").onclick = async () => {
  if (!state || !state.prompt) return;
  await apiPost("/api/prompt/respond", { action: "confirm", milestone: state.prompt.milestone });
};

$("btn-prompt-cancel").onclick = async () => {
  if (!state || !state.prompt) return;
  await apiPost("/api/prompt/respond", { action: "cancel", milestone: state.prompt.milestone });
  showToast("已取消，保持当前时代，有下一批新进展再问你");
};

$("milestone-track").onclick = ev => {
  const btn = ev.target.closest(".ms-btn");
  if (!btn || !state) return;
  const ms = Number(btn.dataset.ms);
  const real = state.active_project ? state.active_project.progress : 0;
  if (ms === real && previewPercent === null) {
    showToast(`当前真实进度即为 ${ms}% · ${(CLAY_ERAS[ms] || CLAY_ERAS[0]).name}`);
    return;
  }
  previewPercent = ms === real ? null : ms;
  render(state);
};

$("btn-exit-preview").onclick = () => {
  previewPercent = null;
  if (state) render(state);
};

$("btn-apply-preview").onclick = async () => {
  if (previewPercent === null || !state || !state.active_project) return;
  const target = previewPercent;
  const ok = await apiPost("/api/progress/apply", { milestone: target, confirm_deliver: target === 100 });
  if (ok) {
    previewPercent = null;
    render(ok.state);
  }
};

pollState(true);
setInterval(() => { if (!document.hidden) pollState(false); }, 2500);
document.addEventListener("visibilitychange", () => { if (!document.hidden) pollState(true); });
