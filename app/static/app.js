// Review card UI. Everything from the video (captions, on-screen text, comments, model
// output) is untrusted, so it only ever reaches the DOM through esc().

const $ = (s, el = document) => el.querySelector(s);
const main = $("#main");
const state = { view: "home", videoId: null, card: null, startedAt: null, timerId: null,
  job: null, pollId: null };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const mode = () => $('input[name="mode"]:checked').value;
const fmtTs = (t) => (t == null ? "n/a" : `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`);
const pct = (x, dp = 2) => (x == null ? null : `${(x * 100).toFixed(dp)}%`);
const int = (x) => (x == null ? "not available" : Math.round(x).toLocaleString("en-US"));
const label = (v) => (v ? v.replaceAll("_", " ") : "—");
const chip = (v) => `<span class="chip ${v ? esc(v) : "muted"}">${esc(v ? label(v) : "not scored")}</span>`;

let currentAuthToken = (() => { try { return localStorage.getItem("partgram_token") || ""; } catch (_) { return ""; } })();
let currentUser = (() => { try { return JSON.parse(localStorage.getItem("partgram_user") || "null"); } catch (_) { return null; } })();

function showLoginModal(show = true) {
  const m = $("#login-modal");
  if (m) m.hidden = !show;
  if (show) {
    const err = $("#login-error");
    if (err) { err.hidden = true; err.textContent = ""; }
    $("#login-ident")?.focus();
  }
}

async function api(path, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  if (currentAuthToken && !headers["Authorization"]) {
    headers["Authorization"] = `Bearer ${currentAuthToken}`;
  }
  const sentToken = currentAuthToken;
  const mergedOpts = Object.assign({}, opts, { headers });
  const r = await fetch(path, mergedOpts);
  if (!r.ok) {
    // a late 401 for an earlier token must not sign out someone who has signed in since
    if (r.status === 401 && sentToken === currentAuthToken && path !== "/api/auth/login" && path !== "/api/auth/token") {
      currentAuthToken = "";
      currentUser = null;
      try {
        localStorage.removeItem("partgram_token");
        localStorage.removeItem("partgram_user");
        localStorage.removeItem("partgram_user_id");
      } catch (_) {}
      showLoginModal(true);
      if (typeof updateRoleUI === "function") updateRoleUI();
      main.innerHTML = '<p class="empty">Please sign in to access PartGram.</p>';
    }
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch (_) { /* not json */ }
    const err = new Error(typeof msg === "string" ? msg : msg.message || JSON.stringify(msg));
    err.detail = msg;
    err.status = r.status;
    throw err;
  }
  return r.headers.get("content-type")?.includes("json") ? r.json() : r.text();
}

// m:ss in already-escaped text -> a button that seeks the player
const linkTs = (escaped) => escaped.replace(/\b(\d{1,2}):(\d{2})\b/g,
  (m, a, b) => `<button class="ts" data-t="${+a * 60 + +b}" title="Jump to ${m}">${m}</button>`);

function seek(t) {
  const v = $("video");
  if (!v) return;
  v.currentTime = t;
  v.play().catch(() => {});
}

// ------------------------------------------------------------------ sidebar
// Views (video list, card, Evaluation) follow the open session's own run prompt: the server defaults to it, so no
// ?prompt= is sent. The Dataset tab's prompt selector (state.runPrompt) only chooses the prompt of the NEXT run.
const videosUrl = () => "/api/videos";
const listVideos = () => api(videosUrl());
async function loadList() {
  const vids = await listVideos();
  $("#process-all").disabled = !vids.length || !!state.job?.running;
  if (!vids.length) {
    $("#video-list").innerHTML = '<li class="hint">No videos yet. Fill in the form in the Dataset tab.</li>';
    return;
  }
  $("#video-list").innerHTML = vids.map((v) => `
    <li><button data-id="${esc(v.video_id)}" class="${v.video_id === state.videoId ? "active" : ""}">
      <span class="row1"><span>${esc(v.video_id)}${v.decided ? " ✓" : ""}</span>${chip(v.verdict)}</span>
      ${v.prompt_id !== v.active_prompt ? `<span class="cap">prompt ${esc(v.prompt_id)} (active: ${esc(v.active_prompt)})</span>` : ""}
      ${v.mixed ? `<span class="cap">mixed run · scored on ${esc(v.provider || "not available")}</span>` : ""}
      <span class="cap">${esc(v.brand)} · @${esc(v.creator)}</span>
      <span class="cap">${esc(v.caption)}</span>
    </button></li>`).join("");
}

// ------------------------------------------------------------------ dataset + pipeline run
const STEPS = { queued: "queued", downloading: "downloading video…", preprocessing: "keyframes + transcript…",
  analysing: "visual analysis…", scoring: "scoring…" };

// What one video is doing: the running job's word for it, else where it stands on disk.
// Seconds as "48s" or "3m 12s".
const dur = (s) => (s == null ? "—" : s < 60 ? `${s < 10 ? s.toFixed(1) : Math.round(s)}s` : `${Math.floor(s / 60)}m ${String(Math.round(s % 60)).padStart(2, "0")}s`);

// A job is pinned to the session it was started in (status.session_id). Any session can be opened while it runs;
// only the running session shows the job's per-video states, the others show a banner and stay read-only.
const jobIsHere = (job) => !job?.session_id || job.session_id === state.session?.id;
const jobElsewhere = (job) => !!job?.running && !jobIsHere(job);
state.sessionNames = {};
const sessionName = (id) => state.sessionNames[id] || id;

function videoStatus(v, job) {
  const j = jobIsHere(job) ? job?.videos?.[v.video_id] : null;
  if (j?.state === "error") return `<span class="err">${esc(j.error)}</span>`;
  if (j && j.state !== "done") return `<span class="busy">${esc(STEPS[j.state] || j.state)}</span>`;
  if (v.scored) return `${chip(v.verdict)}${v.prompt_id !== v.active_prompt ? ` <span class="hint">${esc(v.prompt_id)}</span>` : ""}${v.mixed ? ` <span class="hint" title="Mixed run: the provider that scored this video">on ${esc(v.provider || "not available")}</span>` : ""}${v.seconds != null ? ` <span class="hint" title="End-to-end pipeline time of its last full run">${dur(v.seconds)}</span>` : ""}`;
  if (v.source_url) return v.has_clip ? "downloaded, not scored" : "URL set, not downloaded";
  return v.has_clip ? "clip in dataset, not scored" : '<span class="na">no video: add a URL or file</span>';
}

function jobLine(job) {
  if (!job?.started_at || !jobIsHere(job)) return "";
  const errors = Object.values(job.videos).filter((v) => v.state === "error").length;
  const elapsed = job.running ? (Date.now() - new Date(job.started_at)) / 1000 : job.elapsed_s;
  return job.running ? `Running: ${job.done} / ${job.total} videos done · ${dur(elapsed)} so far`
    : `Finished: ${job.total - errors} of ${job.total} videos processed${errors ? `, ${errors} failed` : ""}${elapsed != null ? ` in ${dur(elapsed)}` : ""}
      (videos already scored reuse their cached steps, so they finish fast).`;
}

// Banner at the top of the page while a job runs: live progress in its own session, "running in <session>" elsewhere.
function updateJobBanner(job) {
  let el = $("#job-banner");
  const tile = state.view === "home" && $("#home-job");
  if (tile && job?.running && job.kind !== "bulk") {
    el?.remove();
    const html = jobTile(job);
    if (tile.dataset.shown !== html) { tile.innerHTML = html; tile.dataset.shown = html; }     // redrawn only on a change: screen readers
    return;
  }
  if (!job?.running) { el?.remove(); return; }
  if (!el) {
    el = document.createElement("p");
    el.id = "job-banner";
    el.className = "banner job-running";
  }
  if (main.firstChild !== el) main.prepend(el);      // pages re-render main; poll() puts the banner back
  const bk = job.kind === "bulk" ? job.bulk : null;
  if (bk) {                                            // an admin bulk job (FEAT-018); non-admins get only the counts
    const cur = bk.current_target || bk.current_session;
    el.innerHTML = `${state.sr?.jobId === bk.job_id ? "Run resume" : "Bulk run"} <b>${esc(bk.job_id)}</b> (${bk.mode === "score_only" ? "score-only" : "full"}${bk.prompt_id
      ? ` · ${esc(bk.prompt_id)} on ${esc(bk.provider)} / ${esc(bk.model)}` : ""}): ${bk.runs_done} / ${bk.runs_total} sessions,
      ${job.done} / ${job.total} videos${cur ? ` · now in <b>${esc(sessionName(cur))}</b>` : ""}.
      ${bk.cancel_requested ? "Stopping after the video in progress…"
        : isAdminUser() ? '<button class="btn danger small" id="br-cancel">Cancel</button>' : ""}
      Changes (generate, start, copy, delete, model) are disabled until it finishes.`;
    return;
  }
  const progress = `${job.done} / ${job.total} videos done`;
  el.innerHTML = jobElsewhere(job)
    ? `Pipeline running in <b>${esc(sessionName(job.session_id))}</b> (${progress}). You can look around here;
       changes (generate, start, copy, delete, model) are disabled until it finishes.`
    : `Pipeline running in this session: ${progress}.`;
}

// The dataset form. One editable table per data-template file (answer keys excluded);
// the columns come from /api/dataset/schema so the server and the form never disagree.
const REF_KEY = { "campaigns.csv": "campaign_id", "creators.csv": "creator_id", "videos.csv": "video_id" };
const CAMPAIGN = "campaigns.csv";          // one session = one campaign: a single record, asked first
const campaign = () => form.data[CAMPAIGN][0];
const campaignReady = () => !!(String(campaign().campaign_id ?? "").trim() && String(campaign().brand ?? "").trim());
const GENERATED = ["media.csv", "keyframes.csv", "transcripts.csv"];   // pipeline output, not form input
const form = { schema: null, data: null, errors: [] };
state.openSessions = new Set();
state.openCollections = new Set();
state.collections = [];
document.addEventListener("toggle", (ev) => {
  const d = ev.target;
  if (d.matches?.("details.sess")) state.openSessions[d.open ? "add" : "delete"](d.dataset.session);
  else if (d.matches?.("details.coll")) {
    const was = state.openCollections.has(d.dataset.collection);
    state.openCollections[d.open ? "add" : "delete"](d.dataset.collection);
    if (was && !d.open && $("#home-runs")) drawHomeLists();       // folding a parent's runs takes them off the screen
  }
}, true);
// Header menus (Admin, account): close on Escape, on a click elsewhere and after choosing an entry.
const closeMenus = (except) => document.querySelectorAll("details.menu[open]").forEach((d) => { if (d !== except) d.open = false; });
document.addEventListener("click", (ev) => closeMenus(ev.target.closest?.(".menu-list button") ? null : ev.target.closest?.("details.menu")));
document.addEventListener("keydown", (ev) => {
  const d = ev.key === "Escape" && document.querySelector("details.menu[open]");
  if (d) { d.open = false; $("summary", d).focus(); }
});

const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const formCols = (file) => form.schema.files[file].cols.filter((c) => !c.auto);
const blankRow = (file) => Object.fromEntries(formCols(file).map((c) => [c.name, ""]));

// The form is remembered server-side in the open session's session.json, saved as you type.
async function loadForm() {
  if (form.schema) return;
  form.schema = await api("/api/dataset/schema");
  setForm((await api("/api/session"))?.form);
}

function setForm(tables) {
  form.errors = [];
  if (!tables || !Object.values(tables).some((rows) => rows?.length)) { clearForm(); return; }
  form.data = {};
  for (const file of Object.keys(form.schema.files)) form.data[file] = (tables[file] || []).map((r) => ({ ...blankRow(file), ...r }));
  form.data[CAMPAIGN] = form.data[CAMPAIGN].slice(0, 1);
  if (!form.data[CAMPAIGN].length) form.data[CAMPAIGN].push(blankRow(CAMPAIGN));
}

function clearForm() {
  form.data = Object.fromEntries(Object.keys(form.schema.files).map((f) =>
    [f, form.schema.required.includes(f) ? [blankRow(f)] : []]));
  form.errors = [];
}

const formIsBlank = () => !Object.values(form.data).some((rows) =>
  rows.some((r) => Object.values(r).some((v) => String(v ?? "").trim())));

const localTime = (iso) => (iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "");

function setSaveStatus(text) { const el = $("#session-status"); if (el) el.textContent = text; }

// Debounced autosave. The first save of a fresh app opens a new session, so an untouched
// blank form never creates one. Saves run one after another, so two can't both create a session.
function saveDraft() {
  if (!state.session && formIsBlank()) return;
  clearTimeout(state.saveId);
  state.dirty = true;
  setSaveStatus("Unsaved changes…");
  state.saveId = setTimeout(flushDraft, 700);
}

function draftBody() {
  return JSON.stringify({ tables: form.data });     // the server names the session after its campaign
}

function flushDraft() {
  clearTimeout(state.saveId);
  if (!state.dirty) return state.saving || Promise.resolve();
  state.dirty = false;
  state.saving = (state.saving || Promise.resolve()).then(async () => {
    try {
      const s = await api("/api/session", { method: "PUT", headers: { "content-type": "application/json" }, body: draftBody() });
      const opened = s.id !== state.session?.id;
      state.session = s;
      setSaveStatus(`Saved ${new Date().toLocaleTimeString()} · uploads/${s.id}/session.json`);
      if ($("#session-title")) $("#session-title").textContent = s.name;
      refreshCrumb();
      if (opened) { $("#ds-reset")?.removeAttribute("disabled"); refreshSessionList(); }
    } catch (e) { state.dirty = true; setSaveStatus(`Not saved: ${e.message}`); }
  });
  return state.saving;
}

// Closing the tab with a save pending: hand it to the browser to send (keepalive outlives the page, and unlike
// sendBeacon it can carry the login).
window.addEventListener("pagehide", () => {
  if (state.dirty && form.data) fetch("/api/session", { method: "POST", keepalive: true, body: draftBody(),
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${currentAuthToken}` } }).catch(() => {});
});

// A plain link cannot send the login, so <a data-download> is fetched with it and saved from memory.
async function downloadFile(a) {
  if (a.dataset.busy) return;
  const text = a.textContent;
  a.dataset.busy = "1";
  a.textContent = "Preparing…";
  try {
    const r = await fetch(a.getAttribute("href"), { headers: { Authorization: `Bearer ${currentAuthToken}` } });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
    const cd = r.headers.get("content-disposition") || "";
    const name = /filename="([^"]+)"/.exec(cd) || /filename\*=utf-8''([^;]+)/i.exec(cd);   // the second form: accents
    repTriggerBlobDownload(await r.blob(), name ? decodeURIComponent(name[1]) : "download");
    a.textContent = text;
  } catch (e) {
    a.textContent = `Download failed: ${e.message}`;
    setTimeout(() => { a.textContent = text; }, 6000);
  } finally { delete a.dataset.busy; }
}
document.addEventListener("click", (ev) => {
  const a = ev.target.closest?.("a[data-download]");
  if (a) { ev.preventDefault(); downloadFile(a); }
});

async function refreshSessionList() {
  if (!$("#session-list")) return;
  const home = await loadHome().catch(() => null);      // a failed refresh keeps what is on screen
  if (!home || !$("#session-list")) return;
  state.home = home;
  drawHome();
}

async function copySession(btn) {
  const id = btn.dataset.copySession, msg = main.querySelector(`[data-copy-msg="${CSS.escape(id)}"]`);
  btn.disabled = true;
  if (msg) msg.textContent = "Copying… (clips included, can take a moment)";
  try {
    await flushDraft();                      // copy what was typed, not an older save
    const copy = await api(`/api/sessions/${encodeURIComponent(id)}/copy`, { method: "POST" });
    state.openSessions.add(copy.id);
    await refreshSessionList();
    const el = main.querySelector(`[data-copy-msg="${CSS.escape(copy.id)}"]`);
    if (el) el.textContent = `Copied as "${copy.name}".`;
  } catch (e) { btn.disabled = false; if (msg) msg.textContent = `Not copied: ${e.message}`; }
}

// Deleting a session moves it to the trash (an admin can restore it), so it goes through a modal that lists
// what goes and asks for the campaign's name to be typed.
function delDialog() {
  let dlg = $("#deldlg");
  if (!dlg) {
    dlg = document.createElement("dialog");
    dlg.id = "deldlg"; dlg.className = "vdlg deldlg";
    dlg.addEventListener("click", (ev) => { if (ev.target === dlg || ev.target.closest("[data-delclose]")) dlg.close(); });
    document.body.append(dlg);
  }
  return dlg;
}

// After a delete moved sessions to the trash: forget them, and when the open campaign was one of them go back to the
// empty start (it was closed server-side); else refresh what is on screen. home: the screen shown is gone (a deleted
// collection's dashboard), so land on Sessions.
async function afterRemoved(ids, closed, home = false) {
  for (const id of ids || []) {
    state.openSessions.delete(id);
    for (const sel of Object.values(state.runSel)) sel.delete(id);
  }
  if (closed || (ids || []).includes(state.session?.id)) {
    state.session = null; await loadForm(); clearForm(); state.videoId = null; state.card = null;
    return renderHome();
  }
  if (home) return renderHome();
  if (state.view === "coll" && state.coll) return openCollection(state.coll.cid, state.coll.tab);
  return refreshSessionList();
}

async function askDeleteSession(id) {
  const list = await api("/api/sessions").catch(() => []);
  const x = list.find((s) => s.id === id);
  if (!x) return refreshSessionList();
  const r = x.rows || {}, reviews = Object.entries(x.manual_review || {});
  const lost = [
    `${plural(r["creators.csv"] || 0, "creator")}, ${plural(r["videos.csv"] || 0, "video")}, ${plural(r["comments.csv"] || 0, "comment")} in the form`,
    x.generated && "the generated dataset CSVs",
    x.scored && `pipeline results for ${plural(x.scored, "video")}, and their clips`,
    x.recaps && plural(x.recaps, "recap"),
    x.decisions && plural(x.decisions, "review decision"),
    reviews.length && `manual reviews by ${reviews.map(([n, s]) => `${n}${s.submitted_at ? " (submitted)" : ""}`).join(", ")}`,
    x.ground_truth?.locked_at ? "the locked ground truth" : x.ground_truth?.draft_rows ? "the ground-truth draft" : null,
  ].filter(Boolean);
  const current = x.id === state.session?.id;
  const dlg = delDialog();
  dlg.innerHTML = `<form method="dialog" class="vdlg-in" id="delform">
    <h3 style="margin:0">Delete “${esc(x.name)}”?</h3>
    <p class="warn-text" style="margin:0">The folder <code>uploads/${esc(x.id)}/</code> moves to the trash with everything in it:</p>
    <ul style="margin:0">${lost.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>
    <p class="hint" style="margin:0">It disappears from your sessions. An admin can recover it from the trash.</p>
    ${current ? '<p class="hint" style="margin:0">It is the open campaign: the app closes it first.</p>' : ""}
    <label>Type <b>${esc(x.name)}</b> to confirm
      <input type="text" id="del-name" autocomplete="off" aria-label="Campaign name to confirm"></label>
    <p class="msg" id="del-msg" style="margin:0"></p>
    <div class="row" style="justify-content:flex-end">
      <button type="button" class="btn ghost small" data-delclose>Cancel</button>
      <button type="submit" class="btn danger small" id="del-go" disabled>Delete session</button></div></form>`;
  const input = dlg.querySelector("#del-name"), go = dlg.querySelector("#del-go");
  input.addEventListener("input", () => { go.disabled = input.value.trim() !== x.name.trim(); });
  dlg.querySelector("#delform").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (go.disabled) return;
    go.disabled = true;
    try {
      const res = await api(`/api/sessions/${encodeURIComponent(x.id)}`, { method: "DELETE" });
      dlg.close();
      await afterRemoved([x.id], current || !!res?.closed_open_session);
    } catch (e) { go.disabled = false; dlg.querySelector("#del-msg").textContent = `Not deleted: ${e.message}`; }
  });
  dlg.showModal();
  input.focus();
}

// --- Collection delete and bulk run delete (FEAT-015, FEAT-016), admin only -----------------------------------
// state.runSel: collection id -> Set of selected run ids. Run 001 of an auto-created parent (source_is_run) is the
// collection's source and can only go with the whole collection, so it never gets a checkbox.
state.runSel = {};
const runSel = (cid) => (state.runSel[cid] ||= new Set());
const NA = "not available";
const runNo = (i) => (i == null ? NA : `run ${String(i).padStart(3, "0")}`);
const isSourceRun = (id, c) => !!c?.source_is_run && id === c?.source;
const whoLabel = (by) => (by?.user_id ? `${ownerLabel(by.user_id)}${by.role ? ` (${by.role})` : ""}` : NA);

function runCheckbox(cid, id, c) {
  if (!isAdminUser()) return "";
  if (isSourceRun(id, c)) return '<span class="run-sel-none" title="Run 001 is the source: delete the whole collection instead"></span>';
  return `<input type="checkbox" class="run-sel" data-run-sel="${esc(id)}" data-cid="${esc(cid)}"
    ${runSel(cid).has(id) ? "checked" : ""} aria-label="Select run ${esc(id)}">`;
}

function selectAllBox(cid, ids) {
  if (!isAdminUser() || !ids.length) return "";
  const all = ids.every((id) => runSel(cid).has(id));
  return `<label class="hint run-selall"><input type="checkbox" data-run-selall="${esc(cid)}" ${all ? "checked" : ""}> Select all runs</label>`;
}

function bulkBar(cid) {
  if (!isAdminUser()) return "";
  const n = runSel(cid).size;
  return `<div class="bulk-bar" data-bulk-bar="${esc(cid)}" ${n ? "" : "hidden"}><span>${n} selected</span> ·
    <button class="btn danger small" data-delete-runs="${esc(cid)}" ${state.job?.running ? "disabled" : ""}>Delete…</button>
    <button class="btn ghost small" data-run-selnone="${esc(cid)}">Clear</button></div>`;
}

// The removals still on record (not restored): "N runs removed", each with who, when and why.
function removedRunsBlock(r) {
  const rows = r?.removed_runs || [];
  if (!r?.removed_count && !rows.length) return "";
  return `<div class="removed-runs"><b>${plural(r.removed_count ?? rows.length, "run")} removed</b>
    <span class="hint">(left out of this evaluation)</span>
    <ul>${rows.map((x) => `<li>${esc(runNo(x.index))} · ${esc(x.name || x.session_id || NA)} ·
      removed by ${esc(whoLabel(x.by))} · ${esc(localTime(x.at) || NA)} ·
      reason: ${x.reason ? `<i>${esc(x.reason)}</i>` : NA}</li>`).join("")}</ul></div>`;
}

// One run of a delete preview: what it holds and whether it is open or running now.
function memberLine(m) {
  const bits = [runNo(m.index), m.name || m.id, `owner: ${m.owner_id ? ownerLabel(m.owner_id) : "unowned"}`,
    m.ground_truth_locked ? "locked ground truth" : "ground truth not locked",
    m.decisions == null ? `decisions: ${NA}` : plural(m.decisions, "decision"),
    m.iterations == null ? `iterations: ${NA}` : plural(m.iterations, "iteration")];
  if (m.assignees?.length) bits.push(`assigned to ${m.assignees.map((a) => ownerLabel(a.user_id)).join(", ")}`);
  return `<li>${bits.map(esc).join(" · ")}${m.open_now ? ' <span class="chip SCALE">open now</span>' : ""}${m.running ? ' <span class="chip DEFER_TO_HUMAN">running</span>' : ""}${m.source_of?.length ? ` <span class="hint">source of ${m.source_of.map(esc).join(", ")}</span>` : ""}</li>`;
}

function collDeleteBody(p) {
  const members = p.members || [];
  return `<h3 style="margin:0">Delete collection “${esc(p.name)}”?</h3>
    <p class="warn-text" style="margin:0">The parent <code>uploads/_collections/${esc(p.id)}/</code> and ${plural(members.length, "run")}
      move to the trash. An admin can restore them from the Trash tab.</p>
    <ul class="del-list" style="margin:0">${members.map(memberLine).join("") || `<li>${NA}</li>`}</ul>
    <p class="hint" style="margin:0">${p.source_action === "deleted"
      ? "Run 001 is the session this collection was started from: it is deleted too."
      : `The source session <code>${esc(p.source)}</code> is not a run of this collection: it is kept.`}</p>
    ${p.open_now ? '<p class="hint" style="margin:0">One of these runs is the open campaign: the app closes it.</p>' : ""}
    ${p.running ? '<p class="bad" style="margin:0">A pipeline or collection test is running: delete when it finishes.</p>' : ""}
    <label>Type <b>${esc(p.name)}</b> to confirm
      <input type="text" id="del-name" autocomplete="off" aria-label="Collection name to confirm"></label>`;
}

function runsDeleteBody(p) {
  const runs = p.runs || [], refused = p.refused || [];
  return `<h3 style="margin:0">Delete ${plural(runs.length, "run")} of “${esc(p.name)}”?</h3>
    <p class="warn-text" style="margin:0">They leave this collection and move to the trash; the collection stays. Removing runs
      changes the collection's evaluation, so the reason is recorded and shown with it. An admin can restore them.</p>
    <ul class="del-list" style="margin:0">${runs.map(memberLine).join("") || "<li>No run can be deleted.</li>"}</ul>
    ${refused.length ? `<p class="bad" style="margin:0">Not deleted:</p><ul style="margin:0">${refused.map((x) =>
      `<li><code>${esc(x.id)}</code>: ${esc(x.reason)}</li>`).join("")}</ul>` : ""}
    ${p.open_now ? '<p class="hint" style="margin:0">One of these runs is the open campaign: the app closes it.</p>' : ""}
    ${p.stale_report ? '<p class="hint" style="margin:0">The collection test report in the folder is a snapshot: it still counts these runs.</p>' : ""}
    ${p.removed_count ? `<p class="hint" style="margin:0">${plural(p.removed_count, "run")} already removed from this collection.</p>` : ""}
    ${p.running ? '<p class="bad" style="margin:0">A pipeline or collection test is running: delete when it finishes.</p>' : ""}
    <label>Reason (required)
      <textarea id="del-reason" rows="2" maxlength="1000" aria-label="Why these runs are removed"></textarea></label>
    <label>Type <b>${esc(p.confirm)}</b> to confirm
      <input type="text" id="del-name" autocomplete="off" aria-label="Confirm text"></label>`;
}

function delForm(body, goLabel) {
  return `<form method="dialog" class="vdlg-in" id="delform">${body}
    <p class="msg" id="del-msg" style="margin:0"></p>
    <div class="row" style="justify-content:flex-end">
      <button type="button" class="btn ghost small" data-delclose>Cancel</button>
      <button type="submit" class="btn danger small" id="del-go" disabled>${esc(goLabel)}</button></div></form>`;
}

const deleteFailures = (res) => (res?.failed?.length
  ? `Moved ${plural(res.moved?.length || 0, "session")}; not moved: ${res.failed.map((f) => `${f.id} (${f.error})`).join(", ")}. Try again to finish.`
  : "");

async function askDeleteCollection(cid) {
  if (!isAdminUser()) return;
  let p;
  try { p = await api(`/api/collections/${encodeURIComponent(cid)}/delete-preview`); }
  catch (e) { const m = $("#home-msg") || $("#coll-msg"); if (m) m.textContent = `Cannot delete: ${e.message}`; return; }
  const dlg = delDialog();
  dlg.innerHTML = delForm(collDeleteBody(p), "Delete collection");
  const input = dlg.querySelector("#del-name"), go = dlg.querySelector("#del-go");
  input.addEventListener("input", () => { go.disabled = !!p.running || input.value.trim() !== String(p.name).trim(); });
  dlg.querySelector("#delform").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (go.disabled) return;
    go.disabled = true;
    try {
      const res = await api(`/api/collections/${encodeURIComponent(cid)}`, { method: "DELETE",
        headers: { "content-type": "application/json" }, body: JSON.stringify({ confirm_name: input.value.trim() }) });
      const fail = deleteFailures(res);
      if (fail) { dlg.querySelector("#del-msg").textContent = fail; go.disabled = false; }
      else dlg.close();
      delete state.runSel[cid];
      state.openCollections.delete(cid);
      await afterRemoved(res.moved, res.closed_open_session, state.view === "coll" && res.collection_moved);
    } catch (e) { go.disabled = false; dlg.querySelector("#del-msg").textContent = `Not deleted: ${e.message}`; }
  });
  dlg.showModal();
  input.focus();
}

async function askDeleteRuns(cid) {
  if (!isAdminUser()) return;
  const ids = [...runSel(cid)];
  if (!ids.length) return;
  let p;
  try { p = await api(`/api/collections/${encodeURIComponent(cid)}/runs/delete-preview`, { method: "POST",
    headers: { "content-type": "application/json" }, body: JSON.stringify({ ids }) }); }
  catch (e) { const m = $("#home-msg") || $("#coll-msg"); if (m) m.textContent = `Cannot delete: ${e.message}`; return; }
  const ok = (p.runs || []).map((m) => m.id);
  const dlg = delDialog();
  dlg.innerHTML = delForm(runsDeleteBody(p), `Delete ${plural(ok.length, "run")}`);
  const input = dlg.querySelector("#del-name"), reason = dlg.querySelector("#del-reason"), go = dlg.querySelector("#del-go");
  const typed = () => input.value.trim();
  const check = () => { go.disabled = !!p.running || !ok.length || !reason.value.trim()
    || !(typed() === p.confirm || (ok.length === 1 && typed() === "delete 1 run")); };
  input.addEventListener("input", check);
  reason.addEventListener("input", check);
  dlg.querySelector("#delform").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (go.disabled) return;
    go.disabled = true;
    try {
      const res = await api(`/api/collections/${encodeURIComponent(cid)}/runs/delete`, { method: "POST",
        headers: { "content-type": "application/json" }, body: JSON.stringify({ ids: ok, confirm: typed(), reason: reason.value.trim() }) });
      const fail = deleteFailures(res);
      if (fail) { dlg.querySelector("#del-msg").textContent = fail; go.disabled = false; }
      else dlg.close();
      await afterRemoved(res.moved, res.closed_open_session);
    } catch (e) { go.disabled = false; dlg.querySelector("#del-msg").textContent = `Not deleted: ${e.message}`; }
  });
  dlg.showModal();
  reason.focus();
}

// Ticking a run (or select all) keeps state.runSel, the select-all box and the sticky bar in step without a re-render.
function syncRunSel(cid) {
  const boxes = [...main.querySelectorAll(`[data-run-sel][data-cid="${CSS.escape(cid)}"]`)];
  const all = main.querySelector(`[data-run-selall="${CSS.escape(cid)}"]`);
  if (all) all.checked = boxes.length > 0 && boxes.every((b) => b.checked);
  const bar = main.querySelector(`[data-bulk-bar="${CSS.escape(cid)}"]`);
  if (bar) bar.outerHTML = bulkBar(cid);
}

// Admin only: who owns each session (FEAT-014). state.userNames comes from /api/admin/users; an owner id no longer
// there is shown as a deleted user, a session without owner_id as "unowned". state.ownerFilter narrows the list.
const isAdminUser = () => currentUser?.role === "admin";
const isTesterUser = () => currentUser?.role === "tester";
function ownerLabel(id) {
  if (!id) return "unowned";
  if (!state.userNames) return id;                  // names not loaded (yet): the id, not a guess
  const n = state.userNames[id];
  return n == null ? `${id} (deleted user)` : n;
}
function filterByOwner(list) {
  const f = state.ownerFilter;
  if (!isAdminUser() || !f) return list;
  return list.filter((x) => (f === "__unowned" ? !x.owner_id : x.owner_id === f));
}
function ownerFilterControl(list) {
  if (!isAdminUser()) return "";
  const ids = [...new Set([...Object.keys(state.userNames || {}), ...list.map((x) => x.owner_id).filter(Boolean)])];
  const opt = (v, t) => `<option value="${esc(v)}" ${state.ownerFilter === v ? "selected" : ""}>${esc(t)}</option>`;
  return `<label class="owner-filter">Owner <select id="owner-filter" aria-label="Filter sessions by owner">
    ${opt("", "All owners")}${ids.map((id) => opt(id, ownerLabel(id))).join("")}${opt("__unowned", "unowned")}</select></label>`;
}
async function loadUserNames() {
  if (!isAdminUser()) return;
  const users = await api("/api/admin/users").catch(() => null);
  if (users) state.userNames = Object.fromEntries(users.map((u) => [u.id, u.name || u.email || u.id]));
  if (users) state.testerUsers = users.filter((u) => u.role === "tester");     // the assign dropdown offers only these
}

// The runs of a parent session (session.json "collection"), as a toggle with one toggle per run.
function collectionGroup(cid, kids, c) {
  kids.sort((a, b) => (a.collection.index || 0) - (b.collection.index || 0));
  const t = c?.test, scored = kids.filter((k) => k.scored).length;
  const open = state.openCollections.has(cid) || kids.some((k) => k.id === state.session?.id);
  const selectable = c ? kids.map((k) => k.id).filter((id) => !isSourceRun(id, c)) : [];
  return `<details class="coll" data-collection="${esc(cid)}" ${open ? "open" : ""}>
    <summary><b>${esc(c?.name || kids[0].collection.name)}</b>
      <span class="chip">collection</span>
      <span class="hint">${plural(kids.length, "run")} of ${esc(c?.source_name || c?.source || "another session")} ·
        ${t ? `test: ${t.done} done, ${t.error} failed${t.running ? `, ${t.running} running` : ""}` : "no test run yet"}</span></summary>
    <dl class="features sess-body">
      <dt>Source</dt><dd>${esc(c?.source_name || "—")} · <code>uploads/${esc(c?.source || "?")}/</code> (copied, never changed)</dd>
      <dt>Runs</dt><dd>${plural(kids.length, "run")} · ${scored} with scored videos</dd>
      <dt>Test</dt><dd>${t ? `${esc(t.llm?.provider || "?")} / ${esc(t.llm?.model || "?")} · vision ${esc(t.vision || "?")} ·
        updated ${esc(localTime(t.updated_at) || "—")}${t.report ? " · report in the folder below" : ""}`
        : "not run yet (scripts/run_collection_test.py)"}</dd>
      <dt>Saved in</dt><dd><code>uploads/_collections/${esc(cid)}/</code></dd>
      ${c?.removed_count ? `<dt>Removed</dt><dd>${removedRunsBlock(c)}</dd>` : ""}
    </dl>
    <div class="row">${c ? `<button class="btn small" data-open-collection="${esc(cid)}">Open dashboard</button>
      <button class="btn ghost small" data-coll-tab="reviews" data-cid="${esc(cid)}">Reviews</button>
      ${isAdminUser() ? `<button class="btn danger small" data-delete-collection="${esc(cid)}" ${state.job?.running ? "disabled" : ""}>Delete collection</button>` : ""}` : ""}</div>
    ${selectAllBox(cid, selectable)}
    <div class="coll-kids">${kids.map((k) => (isAdminUser() && c     // no record: run 001 cannot be told apart, so no boxes
      ? `<div class="run-row">${runCheckbox(cid, k.id, c)}${sessionItem(k)}</div>` : sessionItem(k))).join("")}</div>
    ${bulkBar(cid)}
  </details>`;
}

function sessionItem(x) {
    const current = x.id === state.session?.id;
    state.sessionNames[x.id] = x.name;
    return `<details class="sess${current ? " current" : ""}" data-session="${esc(x.id)}" ${state.openSessions?.has(x.id) ? "open" : ""}>
      <summary><b>${esc(x.name)}</b>
        ${current ? '<span class="chip SCALE">open now</span>' : ""}
        <span class="chip ${x.generated ? "" : "muted"}">${x.generated ? "dataset generated" : "draft"}</span>
        <span class="hint">${plural(x.videos_in_form, "video")} · updated ${esc(localTime(x.updated_at) || "—")}</span>
        ${isAdminUser() ? `<span class="chip owner${x.owner_id ? "" : " muted"}" data-owner="${esc(x.owner_id || "")}" title="Owner">owner: ${esc(ownerLabel(x.owner_id))}</span>` : ""}</summary>
      ${sessionBody(x, current)}
    </details>`;
}

// Everything about one session and every action on it.
function sessionBody(x, current) {
  const r = x.rows || {};
  return `<dl class="features sess-body">
        <dt>Campaign</dt><dd>${esc(x.campaign?.brand || "—")} · ${esc(x.campaign?.campaign_id || "no id yet")}</dd>
        <dt>Details</dt><dd>${esc([x.campaign?.brand_category, label(x.campaign?.product_type || ""),
          x.campaign?.target_cac ? `target CAC $${x.campaign.target_cac}` : "", x.campaign?.target_countries].filter((v) => v && v !== "—").join(" · ") || "—")}</dd>
        <dt>Form rows</dt><dd>${plural(r["creators.csv"] || 0, "creator")} ·
          ${plural(r["videos.csv"] || 0, "video")} · ${plural(r["comments.csv"] || 0, "comment")}</dd>
        <dt>Pipeline</dt><dd>${x.scored} of ${x.videos_in_form} videos scored · ${plural(x.recaps, "recap")}</dd>
        <dt>Decisions</dt><dd>${plural(x.decisions, "review decision")} logged</dd>
        <dt>Ground truth</dt><dd>${x.ground_truth?.locked_at ? `🔒 locked ${esc(localTime(x.ground_truth.locked_at))}`
          : x.ground_truth?.draft_rows ? `draft, ${plural(x.ground_truth.draft_rows, "video")} filled in, not locked` : "not started"}</dd>
        <dt>Created</dt><dd>${esc(localTime(x.created_at) || "—")}</dd>
        <dt>Generated</dt><dd>${esc(localTime(x.generated_at) || (x.generated ? "yes" : "not yet"))}</dd>
        ${isAdminUser() ? `<dt>Owner</dt><dd>${esc(ownerLabel(x.owner_id))}${x.owner_id ? ` · <code>${esc(x.owner_id)}</code>` : ""}</dd>` : ""}
        <dt>Saved in</dt><dd><code>uploads/${esc(x.id)}/session.json</code></dd>
      </dl>
      ${assigneeControl(x)}
      <div class="row"><button class="btn small" data-open-session="${esc(x.id)}" data-scored="${+x.scored || 0}">${current ? "Go to this session" : "Open this session"}</button>
        <button class="btn ghost small" data-review-link="${esc(x.id)}" title="Generate shareable link for blind manual review">Create review link</button>
        ${current ? `<a class="btn small" href="/api/sessions/${encodeURIComponent(x.id)}/prompt-pack" data-download
          title="One Markdown file to give another AI for improving the P6 prompt: brief, current P6, evaluation, each video's input, answer, human decisions and real outcome">Prompt pack for AI</a>`
          : '<span class="hint" title="The pack rebuilds each video\'s exact P6 input, which needs the session open">Open to get the prompt pack</span>'}
        <a class="btn ghost small" href="/api/sessions/${encodeURIComponent(x.id)}/export" data-download
          title="ZIP: results.csv, decision log, scores and features JSON, dataset; ground truth and evaluation once locked">Download results</a>
        <a class="btn ghost small" href="/api/sessions/${encodeURIComponent(x.id)}/export?media=true" data-download
          title="Same ZIP plus clips, audio, keyframes and recap videos (can be large)">+ media</a>
        <button class="btn ghost small" data-copy-session="${esc(x.id)}" ${state.job?.running ? "disabled" : ""} title="Duplicate everything: form, clips, scores, reviews, ground truth">Copy session</button>
        <button class="btn danger small" data-delete-session="${esc(x.id)}" ${state.job?.running ? "disabled" : ""}>Delete session</button>
        <span class="hint" data-copy-msg="${esc(x.id)}"></span></div>`;
}

// Open a session and land on its results: Evaluation when it has scored videos (or when the caller asks for
// it, as the parent's dashboard does), else Dataset, where there is nothing to review yet. Review and Recap
// stay one click away in the session tabs.
async function openSession(id, then, scored) {
  await Promise.resolve(flushDraft()).catch(() => {});   // a refused autosave (e.g. while a job runs) must not block opening
  try {
    const s = await api(`/api/sessions/${encodeURIComponent(id)}/open`, { method: "POST" });
    clearTimeout(state.saveId); state.dirty = false;     // never write the previous session's unsaved form into this one
    state.session = s;
    const job = await api("/api/pipeline/status").catch(() => null);
    if (job) state.job = job;
    await loadForm();            // the landing screen never loaded the form schema; setForm needs it
    setForm(s.form);
    state.videoId = null; state.card = null;
    state.runPrompt = "";        // a prompt chosen for the last session may not exist here
    if (then === "truth" || then === "results") { state.evalTab = then; then = "eval"; }
    const land = then === "review" || then === "recap" ? then : then === "eval" || scored > 0 ? "eval" : "setup";
    setView(land);
    await Promise.all([land === "eval" ? renderEval() : land === "recap" ? renderRecap()
      : land === "review" ? openNextReview() : renderSetup(), land === "review" ? null : loadList()]);
    if (job?.running) { updateJobBanner(job); poll(); }   // live progress here, or "running in <session>" elsewhere
  } catch (e) {
    const m = $("#home-msg") || $("#coll-msg");
    if (m) m.textContent = `Could not open: ${e.message}`; else setSaveStatus(`Could not open: ${e.message}`);
  }
}

// The first video of the open session that is scored and has no decision yet; else the first one.
async function openNextReview() {
  const vids = await listVideos();
  const v = vids.find((x) => x.verdict && !x.decided) || vids.find((x) => !x.decided) || vids[0];
  if (v) return openVideo(v.video_id);
  main.innerHTML = '<p class="empty">No videos yet. Add them in the Dataset tab.</p>';
  return loadList();
}

// ------------------------------------------------------------------ Sessions screen (landing)
// Verdicts are drawn as a rack of 9:16 cells, one per Reel. The symbol repeats the colour, and the text names the counts.
const RACK = { SCALE: ["↑", "Scale"], DO_NOT_SCALE: ["✕", "Don’t scale"], DEFER_TO_HUMAN: ["?", "Human decides"], FLAG: ["!", "Flagged"],
  none: ["", "Not scored"] };
const rackKey = (v) => (RACK[v] ? v : v ? "FLAG" : "none");
function rackCounts(videos) {
  const n = {};
  for (const v of videos) n[rackKey(v.verdict)] = (n[rackKey(v.verdict)] || 0) + 1;
  return Object.keys(RACK).filter((k) => n[k]).map((k) => [k, n[k]]);
}
function rack(videos, big = false) {
  const cells = videos.slice(0, 40), more = videos.length - cells.length;
  return `<div class="rack${big ? " big" : ""}"${big ? ` style="--n: ${cells.length}"` : ""} role="img" aria-label="${esc(rackCounts(videos).map(([k, n]) => `${n} ${RACK[k][1].toLowerCase()}`).join(", "))}">${
    cells.map((v) => `<i class="${rackKey(v.verdict)}">${RACK[rackKey(v.verdict)][0]}</i>`).join("")}${more > 0 ? `<b>+${more}</b>` : ""}</div>`;
}
const rackLegend = (videos) => `<ul class="legend">${rackCounts(videos).map(([k, n]) =>
  `<li><i class="${k}" aria-hidden="true">${RACK[k][0]}</i><b>${n}</b> ${RACK[k][1]}</li>`).join("")}</ul>`;

// Where a session stands and what comes next: {kind, n, text, action, then}. `v` is its entry of /api/sessions/verdicts
// (missing when that call failed: the list's own counts are used). A submitted blind sheet covers every video.
// Real results and the evaluation are admin screens, so a brand goes from the review to the recap.
function nextStep(x, v) {
  const videos = v?.videos || [], total = videos.length || x.videos_in_form || 0;
  const scored = v ? videos.filter((y) => y.verdict).length : Math.min(x.scored || 0, total);
  const sheet = Object.values(x.manual_review || {}).some((r) => r?.submitted_at);
  const decided = sheet ? total : v ? videos.filter((y) => y.decided).length : Math.min(x.decisions || 0, total);
  const job = state.job, base = { total, scored, decided };
  if (job?.running && job.session_id === x.id) return { ...base, kind: "running", n: 0, text: `Scoring now: ${job.done} of ${job.total}.`, action: "See progress", then: "setup" };
  if (!x.generated || !total) return { ...base, kind: "draft", n: 0, text: "Draft. Finish its dataset.", action: "Continue setup", then: "setup" };
  if (scored < total) return { ...base, kind: "score", n: total - scored, then: "setup", action: "Score videos",
    text: scored ? `${scored} of ${total} scored.` : "Ready to score." };
  if (isAdminUser() && x.ground_truth?.locked_at) return { ...base, kind: "done", n: 0, text: "Results locked. Evaluation ready.", action: "See evaluation", then: "results" };
  if (decided < total) return { ...base, kind: "review", n: total - decided, then: "review", action: "Review",
    text: decided ? `${decided} of ${total} reviewed.` : "Scored. Ready to review." };
  if (isAdminUser()) return { ...base, kind: "results", n: 1, text: "All reviewed. Add the real results.", action: "Add results", then: "truth" };
  return { ...base, kind: "done", n: 0, text: "All reviewed.", action: "Open recap", then: "recap" };
}

const openBtn = (x, step, cls, text) => `<button class="btn ${cls}" data-open-session="${esc(x.id)}" data-then="${step.then}"
  aria-label="${esc(`${text}: ${x.name}`)}">${esc(text)}</button>`;

function heroTile(x, v) {
  if (!x) return `<section class="panel tile home-hero"><div><h1>No campaigns yet</h1>
    <p>A session is one campaign: its Reels, their scores and your decisions. Start one to see it here.</p></div></section>`;
  const s = nextStep(x, v);
  const text = { review: `Review the next ${plural(s.n, "video")}`, score: `Score ${plural(s.n, "video")}` }[s.kind] || s.action;
  return `<section class="panel tile home-hero"><div><p class="kick">Pick up where you left off</p><h1>${esc(x.name)}</h1>
      <p>${esc([plural(s.total, "Reel"), s.scored ? `${s.decided} of ${s.total} reviewed` : "", x.updated_at ? `updated ${localTime(x.updated_at)}` : ""].filter(Boolean).join(" · "))}</p></div>
    ${v?.videos.length ? rack(v.videos, true) + rackLegend(v.videos) : ""}
    <div class="row">${openBtn(x, s, "ink", text)}
      ${isAdminUser() && s.scored && s.then !== "results" ? openBtn(x, { then: "results" }, "line", "See evaluation") : ""}</div></section>`;
}

function startTile(loose, tall) {
  return `<section class="panel tile t-4 home-new${tall ? " t-tall" : ""}"><h2>Start a campaign</h2>
    <p>Upload its CSV files or fill in the form.</p>
    <div class="row"><button class="btn ink" id="home-new">New session</button></div>
    ${loose.length ? `<details class="repeat"><summary>Repeat a session</summary>
      <p>Makes a parent session with full copies of one campaign, to compare several runs. The original is only read.</p>
      <label>Session to repeat <select id="coll-source">${loose.map((x) => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join("")}</select></label>
      <label>Name of the parent <input type="text" id="coll-name" maxlength="100"></label>
      <label>Copies <input type="number" id="coll-n" value="3" min="0" max="1000"></label>
      <button class="btn ink small" id="coll-create">Create copies</button>
      <p class="msg" id="coll-msg"></p></details>` : ""}
    <p class="msg" id="home-msg"></p></section>`;
}

function jobTile(job) {
  const failed = Object.values(job.videos || {}).filter((v) => v.state === "error").length, left = job.total - job.done;
  return `<h2>Scoring now</h2><p>${esc(job.session_id ? state.sessionNames[job.session_id] || "Another session" : "Another session")}</p>
    <p class="num">${job.done} <small>of ${plural(job.total, "video")} done</small></p>
    <progress max="${job.total || 1}" value="${job.done}" aria-label="Videos done"></progress>
    <p>${[failed ? `${failed} failed` : "", `${left} left`].filter(Boolean).join(", ")}. New runs, copies and deletes wait until it ends.</p>`;
}

// One line per kind of work, over the sessions on their own; the button opens the first one named.
const TODO = { review: ["Videos to review", "Review"], score: ["Videos not scored yet", "Score"], results: ["Campaigns without real results", "Add"] };
function todoTile(loose, verdicts) {
  const by = {};
  for (const x of loose) {
    const s = nextStep(x, verdicts?.[x.id]);
    if (TODO[s.kind]) (by[s.kind] ||= []).push([x, s]);
  }
  const rows = Object.keys(TODO).filter((k) => by[k]).map((k) => {
    const list = by[k], names = list.slice(0, 2).map(([x]) => x.name).join(", "), more = list.length - 2;
    return `<li><span class="q">${list.reduce((n, [, s]) => n + s.n, 0)}</span><div><strong>${TODO[k][0]}</strong>${esc(names)}${more > 0 ? ` and ${more} more` : ""}</div>
      ${openBtn(list[0][0], list[0][1], "ink small", TODO[k][1])}</li>`;
  }).join("");
  return `<section class="panel tile home-todo"><h2>Waiting for you</h2>
    ${rows ? `<ul class="home-list">${rows}</ul>` : "<p>Nothing is waiting. Every campaign is up to date.</p>"}</section>`;
}

// Parent sessions with their number of runs. The runs themselves (there can be hundreds) are drawn only when asked for.
function parentsList(groups) {
  if (!groups.length) return "<h2>Parent sessions</h2><p>A parent session groups several runs of one campaign. Repeat a session to make one.</p>";
  return `<h2>Parent sessions</h2><ul class="home-list">${groups.map(([cid, kids, c]) => {
    const t = c?.test, open = state.openCollections.has(cid), name = c?.name || kids[0]?.collection.name || cid;
    return `<li><span class="q">${kids.length}</span><div><strong>${esc(name)}</strong>${t
      ? `${plural(t.done, "run")} done${t.error ? `, ${t.error} failed` : ""}${t.running ? `, ${t.running} running` : ""}`
      : `${plural(kids.length, "run")}, ${kids.filter((k) => k.scored).length} with scored videos`}</div>
      ${c ? `<button class="btn line small" data-open-collection="${esc(cid)}" aria-label="${esc(`Dashboard: ${name}`)}">Dashboard</button>` : ""}
      <button class="btn line small" data-home-runs="${esc(cid)}" aria-expanded="${open}" aria-label="${esc(`${open ? "Hide" : "Show"} runs: ${name}`)}">${open ? "Hide runs" : "Show runs"}</button></li>`;
  }).join("")}</ul>`;
}

function sessionCard(x, v) {
  const current = x.id === state.session?.id, s = nextStep(x, v);
  return `<article class="panel tile home-card">
    <header><h3>${esc(x.name)}</h3><p>${esc([x.campaign?.brand, plural(s.total, "Reel")].filter(Boolean).join(" · "))}</p>
      ${current ? '<span class="chip SCALE">open now</span>' : ""}
      ${isAdminUser() ? `<span class="chip owner${x.owner_id ? "" : " muted"}" data-owner="${esc(x.owner_id || "")}">${x.owner_id ? `owner: ${esc(ownerLabel(x.owner_id))}` : "no owner"}</span>` : ""}</header>
    ${v?.videos.length ? rack(v.videos) : ""}
    <p class="step">${esc(s.text)}</p>
    <footer>${openBtn(x, s, "line small", s.action)}<span>${esc(localTime(x.updated_at) || "—")}</span></footer>
    <details class="sess more" data-session="${esc(x.id)}" ${state.openSessions.has(x.id) ? "open" : ""}><summary>Details and actions</summary>
      ${sessionBody(x, current)}</details></article>`;
}

// {sessions, verdicts, job}; verdicts is null when they could not be read (the cards then show counts only)
async function loadHome() {
  const [sessions, colls, verdicts, job] = await Promise.all([api("/api/sessions"), api("/api/collections").catch(() => []),
    api("/api/sessions/verdicts").catch(() => null), api("/api/pipeline/status").catch(() => null), loadUserNames()]);
  state.collections = colls;
  for (const x of sessions) state.sessionNames[x.id] = x.name;
  if (job) state.job = job;
  return { sessions, verdicts };
}

function drawHome() {
  const { sessions, verdicts } = state.home, loose = sessions.filter((x) => !x.collection?.id);
  const last = sessions.find((x) => x.id === state.session?.id) || loose[0] || sessions[0];
  const running = state.job?.running && state.job.kind !== "bulk";
  $("#home-top").innerHTML = heroTile(last, verdicts?.[last?.id]) + startTile(loose, !running)
    + (running ? '<section class="panel tile t-4 home-job" id="home-job" aria-label="Pipeline running"></section>' : "")
    + (loose.length ? todoTile(loose, verdicts) : "")
    + `<section class="panel tile home-parents${loose.length ? "" : " t-12"}" id="home-parents"></section>`;
  drawHomeLists();
  updateJobBanner(state.job);
}

// What the owner filter and the search change: the parents, their opened runs and the session cards.
function drawHomeLists() {
  const { sessions, verdicts } = state.home, q = (state.homeFind || "").trim().toLowerCase();
  const meta = new Map((state.collections || []).map((c) => [c.id, c])), groups = new Map(), loose = [];
  for (const x of filterByOwner(sessions)) {
    const cid = x.collection?.id;
    if (!cid) loose.push(x);
    else if (groups.has(cid)) groups.get(cid).push(x);
    else groups.set(cid, [x]);
  }
  const all = [...groups].map(([cid, kids]) => [cid, kids, meta.get(cid)]);
  $("#home-parents").innerHTML = parentsList(all);
  $("#home-runs").innerHTML = all.filter(([cid]) => state.openCollections.has(cid))
    .map(([cid, kids, c]) => `<section class="panel">${collectionGroup(cid, kids, c)}</section>`).join("");
  const hits = loose.filter((x) => !q || [x.name, x.campaign?.brand, x.campaign?.campaign_id].some((t) => String(t || "").toLowerCase().includes(q)));
  $("#session-list").innerHTML = hits.map((x) => sessionCard(x, verdicts?.[x.id])).join("")
    || `<p class="hint">${q || state.ownerFilter ? "No session matches. Change the search or the owner." : "No sessions on their own yet."}</p>`;
}

// Landing screen. Dataset, Review, Evaluation and Recap are inside a session, reached from here.
async function renderHome() {
  if (!currentAuthToken) {
    showLoginModal(true);
    main.innerHTML = '<p class="empty">Please sign in to access PartGram.</p>';
    return;
  }
  if (isTesterUser()) return renderTesterHome();     // testers land on their assigned sessions, blind review only
  setView("home");
  clearInterval(state.timerId);
  main.innerHTML = `<p class="empty">Loading…</p>`;
  let home;
  try { home = await loadHome(); }
  catch (e) { main.innerHTML = `<p class="empty">Error: ${esc(e.message)}</p>`; return; }
  if (state.view !== "home") return;
  state.home = home;
  state.homeFind = "";
  main.innerHTML = `<div class="bento" id="home-top"></div><div id="home-runs"></div>
    <div class="home-head"><h2>Sessions</h2>
      <input type="search" id="home-find" placeholder="Find a session" aria-label="Find a session">
      ${ownerFilterControl(home.sessions)}</div>
    <div class="bento" id="session-list"></div>`;
  drawHome();
  if (state.job?.running) poll();
}

// A parent session has its own route: #/collections/<id> (Dashboard) and #/collections/<id>/reviews (Reviews),
// so reload, back and a pasted link all land on it. The menu switches between the two.
const COLL_TABS = { dashboard: "Dashboard", reviews: "Reviews" };
const collRoute = (cid, tab) => `#/collections/${encodeURIComponent(cid)}${tab === "reviews" ? "/reviews" : ""}`;
function parseCollRoute(hash) {
  const m = /^#\/collections\/([^/]+)(\/reviews)?\/?$/.exec(hash || "");
  if (!m) return null;
  try { return { cid: decodeURIComponent(m[1]), tab: m[2] ? "reviews" : "dashboard" }; }
  catch (_) { return null; }                      // malformed %-escape: not a collection route, home renders
}

// Dashboard: the evaluation of every child (cached scores, no model call). Reviews: every child's submitted reviews.
async function openCollection(cid, tab = "dashboard") {
  setView("coll");
  clearInterval(state.timerId);
  const prevBulkJob = state.coll?.cid === cid ? state.coll.bulkJob : null;
  const showRuns = state.coll?.cid === cid && !!state.coll.showRuns;
  const mine = state.coll = { cid, tab, bulkJob: prevBulkJob, showRuns, evalData: null, opts: null };
  if (location.hash !== collRoute(cid, tab)) location.hash = collRoute(cid, tab);   // hashchange sees state.coll is current: no reload
  main.innerHTML = `<p class="empty">${tab === "reviews" ? "Loading the reviews of the child sessions…" : "Evaluating child sessions…"}</p>`;
  const base = `/api/collections/${encodeURIComponent(cid)}`;
  let r;
  state.collUnique ??= true;                       // repeats are the norm (every run starts as a copy), so unique first
  const admin = isAdminUser() && tab !== "reviews";
  let rec = null;
  try {
    [r, rec] = await Promise.all([api(`${base}/${tab === "reviews" ? `reviews?unique=${state.collUnique}` : "evaluation"}`),
      admin ? api(base).catch(() => null) : null]);      // the evaluation has no source / source_is_run: the record does
  }
  catch (e) { if (state.coll === mine) main.innerHTML = `<p class="empty">Error: ${esc(e.message)}</p>`; return; }
  if (state.view !== "coll" || state.coll !== mine) return;
  // without the record the source run cannot be told apart: no checkboxes rather than one on run 001
  const opts = { admin: admin && !!rec, cid, source: rec?.source, source_is_run: rec?.source_is_run };
  mine.evalData = r;
  mine.opts = opts;
  main.innerHTML = `<section class="panel"><div class="row"><button class="btn ghost small" id="coll-back">← Sessions</button>
      <b class="session-title">${esc(r.name)}</b>
      ${admin ? `<a class="btn ghost small" href="#/reports?collection=${esc(encodeURIComponent(cid))}">Report</a>` : ""}
      ${admin ? `<button class="btn danger small" data-delete-collection="${esc(cid)}" ${state.job?.running ? "disabled" : ""}>Delete collection</button>` : ""}</div>
      ${collectionMenu(cid, tab)}<p class="msg" id="coll-msg"></p>
      ${admin ? '<div class="br-panel" id="br-panel"><h4>Bulk run</h4><p class="hint">Loading…</p></div>' : ""}
      </section>${tab === "reviews" ? collectionReviews(r) : `<div id="coll-dashboard">${collectionDashboard(r, opts)}</div>`}`;
  if (admin) renderBulkPanel(cid, (r.runs || []).map((x) => x.id));
}

function collectionMenu(cid, tab) {
  return `<nav class="tabs" role="tablist" aria-label="Parent session">${Object.entries(COLL_TABS).map(([k, name]) =>
    `<button class="tab${k === tab ? " active" : ""}" role="tab" data-coll-tab="${k}" data-cid="${esc(cid)}">${name}</button>`).join("")}</nav>`;
}

function routeFromHash() {
  if (isTesterUser()) return;                        // a tester has one screen: assigned sessions -> blind review
  if (location.hash === "#/prompts") { if (state.view !== "prompts") openPromptLibrary(); return; }
  const rep = parseReportsRoute(location.hash);
  if (rep) { if (state.view !== "reports" || state.repHash !== location.hash) openReports(rep); return; }
  if (location.hash === "#/users") { if (state.view !== "users") openUsersView(); return; }
  if (location.hash === "#/trash") { if (state.view !== "trash") openTrash(); return; }
  if (location.hash === "#/stopped") { if (state.view !== "stopped") openStoppedRuns(); return; }
  const r = parseCollRoute(location.hash);
  if (r) { if (state.view !== "coll" || state.coll?.cid !== r.cid || state.coll.tab !== r.tab) openCollection(r.cid, r.tab); }
  else if (["coll", "prompts", "users", "trash", "stopped", "reports"].includes(state.view)) renderHome();
}
window.addEventListener("hashchange", routeFromHash);

function refIds(file) {
  const key = REF_KEY[file];
  return [...new Set(form.data[file].map((r) => String(r[key] ?? "").trim()).filter(Boolean))];
}

function refOptions(file, v) {
  const ids = refIds(file);
  const missing = v && !ids.includes(v) ? `<option selected value="${esc(v)}">${esc(v)} (not found)</option>` : "";
  return `<option value=""></option>${missing}${ids.map((id) =>
    `<option ${id === v ? "selected" : ""}>${esc(id)}</option>`).join("")}`;
}

function formCell(file, i, c, v) {
  v = v ?? "";
  const err = form.errors.find((e) => e.file === file && e.row === i && e.column === c.name);
  const a = `data-file="${esc(file)}" data-row="${i}" data-col="${esc(c.name)}" class="fc k-${c.kind}${err ? " invalid" : ""}"
    aria-label="${esc(c.label)}, row ${i + 1}"${err ? ` title="${esc(err.message)}" aria-invalid="true"` : ""}`;
  if (c.kind === "enum") return `<select ${a}><option value=""></option>${c.options.map((o) =>
    `<option ${o === String(v).toLowerCase() ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
  if (c.kind === "ref") return `<select ${a} data-ref="${esc(c.options)}">${refOptions(c.options, String(v))}</select>`;
  if (c.kind === "long") return `<textarea ${a} rows="1" placeholder="${esc(c.hint)}">${esc(v)}</textarea>`;
  const mode = c.kind === "int" ? ' inputmode="numeric"' : c.kind === "float" ? ' inputmode="decimal"' : "";
  if (c.name === "video_url") return `<div class="url-cell"><input type="text" ${a} value="${esc(v)}"
      placeholder="${esc(c.hint.replace(/^optional: /, ""))}">
    <label class="btn ghost small" title="Upload a video from this computer; its file:// URL fills the field">Upload…
      <input type="file" class="url-file" data-file="${esc(file)}" data-row="${i}" accept="video/*" hidden
        aria-label="Upload video file, row ${i + 1}"></label></div>`;
  return `<input type="text" ${a}${mode} value="${esc(v)}" placeholder="${esc(c.hint.replace(/^e\.g\. /, ""))}"
    ${c.suggest ? `list="dl-${esc(file)}-${esc(c.name)}"` : ""}>`;
}

function formSection(file) {
  const spec = form.schema.files[file], cols = formCols(file), rows = form.data[file];
  const req = form.schema.required.includes(file);
  const errs = form.errors.filter((e) => e.file === file);
  return `<details class="ftable panel tile" data-file="${esc(file)}" ${errs.length || (!state.dsReady && (req || rows.length)) ? "open" : ""}>
    <summary><span class="q">${rows.length}</span> <b>${esc(spec.title)}</b> <code>${esc(file)}</code> ${req ? '<span class="chip">required</span>' : '<span class="chip muted">optional</span>'}
      <span class="hint">${rows.length === 1 ? "row" : "rows"}, one per ${esc(spec.one_row_per)}</span>
      ${errs.length ? `<span class="chip DO_NOT_SCALE">${errs.length} to fix</span>` : ""}</summary>
    ${cols.filter((c) => c.suggest).map((c) => `<datalist id="dl-${esc(file)}-${esc(c.name)}">
      ${c.suggest.map((o) => `<option value="${esc(o)}">`).join("")}</datalist>`).join("")}
    ${rows.length ? `<div class="fwrap"><table class="form">
      <tr><th>#</th>${cols.map((c) => `<th title="${esc(c.hint)}">${esc(c.label)}${c.required ? ' <span class="req" aria-label="required">*</span>' : ""}</th>`).join("")}<th></th></tr>
      ${rows.map((r, i) => `<tr><td class="num">${i + 1}</td>${cols.map((c) => `<td>${formCell(file, i, c, r[c.name])}</td>`).join("")}
        <td><button class="btn ghost small" data-delrow="${i}" data-file="${esc(file)}" aria-label="Delete row ${i + 1}">✕</button></td></tr>`).join("")}
    </table></div>` : ""}
    ${errs.length ? `<ul class="ferrs">${errs.map((e) => `<li>${e.row != null ? `Row ${e.row + 1}: ` : ""}${esc(e.message)}</li>`).join("")}</ul>` : ""}
    <div class="row" style="margin-top:8px"><button class="btn ghost small" data-addrow="${esc(file)}">+ Add row</button>
      ${rows.length > 1 ? `<button class="btn ghost small" data-dupvideo="${esc(file)}">+ Add row, same IDs as last</button>` : ""}</div>
    ${BULK_FILES.includes(file) ? bulkPanel(file, !rows.length) : ""}
  </details>`;
}

// Bulk add, one panel per table: paste rows copied from a spreadsheet (tab-separated) or a CSV,
// or upload a file. A header row with the data-template/ column names maps the columns in any order;
// without one, columns are in template order. Rows whose ID is already in the form replace it.
// Comments keep their quick mode: headerless lines are text ⇥ username ⇥ likes ⇥ posted at, for the chosen video.
const BULK_FILES = ["creators.csv", "videos.csv", "comments.csv"];
const BULK_COLS = ["text", "username", "like_count", "timestamp"];

function bulkPanel(file, open) {
  const cols = form.schema.files[file].cols.map((c) => c.name).join(", ");
  const comments = file === "comments.csv";
  return `<details class="bulk" data-bulk="${esc(file)}"${open ? " open" : ""}><summary>Bulk add</summary><div class="bulk-in">
    <p class="hint">Paste rows from a spreadsheet or a CSV, header row first (<code>${esc(cols)}</code>), or upload a
      <code>${esc(file)}</code>. Rows with an ID already in the table replace it.${comments
        ? " Without a header: one comment per line, or text ⇥ username ⇥ likes ⇥ posted at (UTC), for the video chosen here." : ""}</p>
    ${comments ? `<div class="row"><label>Video <select id="bulk-video" aria-label="Video for comments without a video_id">${refOptions("videos.csv", state.bulkVideo || "")}</select></label></div>` : ""}
    <textarea data-bulktext="${esc(file)}" rows="5" aria-label="Rows to add to ${esc(file)}"
      placeholder="${comments ? "One comment per line, or rows with a header" : `${esc(cols.split(", ").slice(0, 4).join(","))},…`}"></textarea>
    <div class="row"><button class="btn ghost small" data-bulkadd="${esc(file)}">Add rows</button>
      <label class="btn ghost small">Upload ${esc(file)}…
        <input type="file" data-bulkfile="${esc(file)}" accept=".csv,.tsv,.txt,text/csv,text/tab-separated-values" hidden></label>
      <span class="hint" data-bulkmsg="${esc(file)}"></span></div></div></details>`;
}

// Rows of pasted or uploaded text as [{column: value}], plus the header columns this table does not have.
function bulkRows(file, text) {
  const all = form.schema.files[file].cols.map((c) => c.name);
  const lines = text.replace(/^\uFEFF/, "").split(/\r?\n/).filter((l) => l.trim());
  if (!lines.length) return { rows: [], unknown: [] };
  const sep = lines[0].includes("\t") ? "\t" : ",";
  const first = parseDelimited(lines[0], sep)[0].map((h) => h.trim().toLowerCase());
  if (first.some((h) => all.includes(h))) {
    return { rows: parseDelimited(text, sep, true).map((r) => Object.fromEntries(
               Object.entries(r).map(([k, v]) => [k.trim().toLowerCase(), v]))),
             unknown: first.filter((h) => h && !all.includes(h)) };
  }
  if (file === "comments.csv") {         // quick mode: the text first, for the chosen video
    return { rows: lines.map((l) => {
      const parts = l.includes("\t") ? l.split("\t") : [l];
      return Object.fromEntries(BULK_COLS.map((c, i) => [c, parts[i] ?? ""]));
    }), unknown: [] };
  }
  return { rows: parseDelimited(text, sep).map((r) => Object.fromEntries(all.map((c, i) => [c, r[i] ?? ""]))), unknown: [] };
}

function addBulk(file, text) {
  const msg = main.querySelector(`[data-bulkmsg="${CSS.escape(file)}"]`);
  const say = (m) => { const el = main.querySelector(`[data-bulkmsg="${CSS.escape(file)}"]`); if (el) el.textContent = m; };
  let { rows: incoming, unknown } = bulkRows(file, text);
  if (!incoming.length) { msg.textContent = "Paste or upload at least one row."; return; }
  const cols = formCols(file), key = REF_KEY[file], notes = [];
  if (file === "comments.csv") {
    const vid = $("#bulk-video")?.value || "";
    const missing = incoming.filter((r) => !String(r.video_id ?? "").trim());
    if (missing.length && !vid) { msg.textContent = "Choose the video for rows without a video_id (add it in Videos)."; return; }
    missing.forEach((r) => { r.video_id = vid; });
    incoming.forEach((r) => { if (r.username) r.username = String(r.username).trim().replace(/^@/, ""); });
  }
  if (file === "videos.csv") {           // a session is one campaign: other campaigns' videos stay out
    let cid = String(campaign().campaign_id ?? "").trim();
    if (!cid) {
      const vidCid = incoming.find((r) => String(r.campaign_id ?? "").trim())?.campaign_id?.trim();
      if (vidCid) {
        cid = vidCid;
        campaign().campaign_id = vidCid;
        if (!campaign().brand) {
          const rawBrand = vidCid.split(/[_-]/)[0];
          campaign().brand = rawBrand ? (rawBrand.charAt(0).toUpperCase() + rawBrand.slice(1)) : vidCid;
        }
      }
    }
    const other = incoming.filter((r) => String(r.campaign_id ?? "").trim() && r.campaign_id.trim() !== cid);
    if (other.length) notes.push(`${other.length} row(s) of other campaigns left out`);
    incoming = incoming.filter((r) => !other.includes(r));
  }
  const rows = form.data[file];
  const blank = (r) => !Object.values(r).some((v) => String(v ?? "").trim());
  for (let i = rows.length - 1; i >= 0; i--) if (blank(rows[i])) rows.splice(i, 1);
  const same = (a, b) => cols.every((c) => String(a[c.name] ?? "").trim() === String(b[c.name] ?? "").trim());
  let added = 0, replaced = 0, dupes = 0;
  for (const r of incoming) {
    const row = Object.fromEntries(cols.filter((c) => c.name in r).map((c) => [c.name, String(r[c.name] ?? "").trim()]));
    if (blank(row)) continue;
    if (!key && rows.some((x) => same(x, { ...blankRow(file), ...row }))) { dupes++; continue; }   // comments: no ID, skip exact repeats
    const at = key && row[key] ? rows.findIndex((x) => String(x[key] ?? "").trim() === row[key]) : -1;
    if (at >= 0) { rows[at] = { ...rows[at], ...row }; replaced++; }
    else { rows.push({ ...blankRow(file), ...row }); added++; }
  }
  if (dupes) notes.push(`${dupes} already in the table skipped`);
  if (unknown.length) notes.push(`ignored columns: ${unknown.join(", ")}`);
  form.errors = form.errors.filter((e) => e.file !== file);   // row numbers may have shifted
  saveDraft(); renderForm();
  say(`Added ${plural(added, "row")}${replaced ? `, replaced ${replaced}` : ""}.${notes.length ? ` ${notes.join("; ")}.` : ""}`);
}

function campaignCard() {
  const cols = formCols(CAMPAIGN), errs = form.errors.filter((e) => e.file === CAMPAIGN);
  return `${cols.filter((c) => c.suggest).map((c) => `<datalist id="dl-${CAMPAIGN}-${esc(c.name)}">
      ${c.suggest.map((o) => `<option value="${esc(o)}">`).join("")}</datalist>`).join("")}
    <div class="card-form">${cols.map((c) => `<label><span>${esc(c.label)}${c.required ? ' <span class="req" aria-label="required">*</span>' : ""}</span>
      ${formCell(CAMPAIGN, 0, c, campaign()[c.name]).replace(/placeholder="[^"]*"/, "")}<small>${esc(c.hint)}</small></label>`).join("")}</div>
    ${errs.length ? `<ul class="ferrs">${errs.map((e) => `<li>${esc(e.message)}</li>`).join("")}</ul>` : ""}`;
}

function renderForm() {
  const card = $("#ds-campaign");
  if (card) card.innerHTML = campaignCard();
  const el = $("#ds-form");
  if (!el) return;
  const ready = campaignReady();
  if (!ready) {
    const nVids = form.data["videos.csv"]?.filter((r) => Object.values(r).some((v) => String(v ?? "").trim())).length || 0;
    const nCrs = form.data["creators.csv"]?.filter((r) => Object.values(r).some((v) => String(v ?? "").trim())).length || 0;
    const nCmts = form.data["comments.csv"]?.filter((r) => Object.values(r).some((v) => String(v ?? "").trim())).length || 0;
    const hasRows = nVids > 0 || nCrs > 0 || nCmts > 0;
    const info = hasRows ? ` (${nVids ? `${plural(nVids, "video")}` : ""}${nVids && nCrs ? ", " : ""}${nCrs ? `${plural(nCrs, "creator")}` : ""}${hasRows && nCmts ? `, ${plural(nCmts, "comment")}` : ""} imported)` : "";
    el.innerHTML = `<p class="locked"><b>Campaign details required:</b> Fill in the Campaign ID and Brand in the Campaign tile to unlock and generate the dataset${info}.</p>`
      + (hasRows ? Object.keys(form.schema.files).filter((f) => f !== CAMPAIGN).map(formSection).join("") : "");
    $("#generate")?.setAttribute("disabled", "");
    return;
  }
  $("#generate")?.removeAttribute("disabled");
  const open = Object.fromEntries([...el.querySelectorAll("details.ftable")].map((d) => [d.dataset.file, d.open]));
  const openBulk = Object.fromEntries([...el.querySelectorAll("details.bulk")].map((d) => [d.dataset.bulk, d.open]));
  el.innerHTML = Object.keys(form.schema.files).filter((f) => f !== CAMPAIGN).map(formSection).join("");
  el.querySelectorAll("details.bulk").forEach((d) => { if (openBulk[d.dataset.bulk] != null) d.open = openBulk[d.dataset.bulk]; });
  // keep the sections the user opened or closed as they were
  el.querySelectorAll("details.ftable").forEach((d) => {
    if (open[d.dataset.file] != null && !form.errors.some((e) => e.file === d.dataset.file)) d.open = open[d.dataset.file];
  });
}

// Ids typed in one table feed the dropdowns of the others.
function refreshRefs() {
  main.querySelectorAll("select[data-ref]").forEach((sel) => {
    const v = form.data[sel.dataset.file][+sel.dataset.row][sel.dataset.col] ?? "";
    sel.innerHTML = refOptions(sel.dataset.ref, String(v));
  });
  const bulk = $("#bulk-video");
  if (bulk) bulk.innerHTML = refOptions("videos.csv", bulk.value);
}

// RFC 4180 CSV: quoted fields, doubled quotes, newlines inside quotes. Rows as arrays, or as
// {header: value} objects when the first row is the header.
function parseDelimited(text, sep = ",", header = false) {
  const rows = [];
  let row = [], field = "", q = false;
  text = text.replace(/^\uFEFF/, "");
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (q) {
      if (ch === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (ch === '"') q = false;
      else field += ch;
    } else if (ch === '"' && !field) q = true;
    else if (ch === sep) { row.push(field); field = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(field); rows.push(row); row = []; field = "";
    } else field += ch;
  }
  if (field || row.length) { row.push(field); rows.push(row); }
  const kept = rows.filter((r) => r.some((x) => x.trim()));
  if (!header) return kept;
  const [head = [], ...body] = kept;
  return body.map((r) => Object.fromEntries(head.map((h, i) => [h.trim(), r[i] ?? ""])));
}

const parseCsv = (text) => parseDelimited(text, ",", true);

function matchSchemaFile(filename) {
  const lower = filename.toLowerCase();
  if (form.schema.files[lower]) return lower;
  if (lower.endsWith("campaigns.csv") || lower.endsWith("campaign.csv")) return "campaigns.csv";
  if (lower.endsWith("creators.csv") || lower.endsWith("creator.csv")) return "creators.csv";
  if (lower.endsWith("videos.csv") || lower.endsWith("video.csv")) return "videos.csv";
  if (lower.endsWith("comments.csv") || lower.endsWith("comment.csv")) return "comments.csv";
  return null;
}

async function importCsvs(files) {
  const done = [], skipped = [], generated = [], parsed = {};
  for (const f of files) {
    const matched = matchSchemaFile(f.name);
    if (matched) {
      parsed[matched] = parseCsv(await f.text());
    } else if (GENERATED.includes(f.name.toLowerCase()) || GENERATED.some((g) => f.name.toLowerCase().endsWith(g))) {
      generated.push(f.name);
    } else {
      skipped.push(f.name);
    }
  }

  // If campaigns.csv was not provided or empty, but videos.csv has a campaign_id, infer campaign and brand
  let inferredCampaign = false;
  if ((!parsed[CAMPAIGN] || !parsed[CAMPAIGN].length) && parsed["videos.csv"]?.length) {
    const vidCid = parsed["videos.csv"].find((r) => String(r.campaign_id ?? "").trim())?.campaign_id?.trim();
    if (vidCid) {
      inferredCampaign = true;
      if (!campaign().campaign_id) campaign().campaign_id = vidCid;
      if (!campaign().brand) {
        const rawBrand = vidCid.split(/[_-]/)[0];
        campaign().brand = rawBrand ? (rawBrand.charAt(0).toUpperCase() + rawBrand.slice(1)) : vidCid;
      }
      const countryMatch = /[_-]([a-zA-Z]{2})$/.exec(vidCid);
      if (countryMatch && !campaign().target_countries) {
        campaign().target_countries = countryMatch[1].toUpperCase();
      }
    }
  }

  // A session is one campaign: keep this session's campaign (or the file's first) and only its rows.
  let other = [];
  if (parsed[CAMPAIGN]) {
    const keep = parsed[CAMPAIGN].find((r) => r.campaign_id === campaign().campaign_id) || parsed[CAMPAIGN][0];
    other = parsed[CAMPAIGN].filter((r) => r !== keep).map((r) => r.campaign_id);
    parsed[CAMPAIGN] = keep ? [keep] : [];
  }
  const cid = parsed[CAMPAIGN]?.[0]?.campaign_id || campaign().campaign_id;
  if (parsed["videos.csv"] && cid && parsed["videos.csv"].some((r) => r.campaign_id)) {
    parsed["videos.csv"] = parsed["videos.csv"].filter((r) => r.campaign_id === cid);
    const vids = new Set(parsed["videos.csv"].map((r) => r.video_id)), crs = new Set(parsed["videos.csv"].map((r) => r.creator_id));
    if (parsed["comments.csv"]) parsed["comments.csv"] = parsed["comments.csv"].filter((r) => vids.has(r.video_id));
    if (parsed["creators.csv"]) parsed["creators.csv"] = parsed["creators.csv"].filter((r) => crs.has(r.creator_id));
  }
  for (const [name, rows] of Object.entries(parsed)) {
    const cols = formCols(name);
    form.data[name] = rows.map((r) => Object.fromEntries(cols.map((c) => [c.name, r[c.name] ?? ""])));
    done.push(`${name} (${form.data[name].length})`);
  }
  if (!form.data[CAMPAIGN].length) form.data[CAMPAIGN].push(blankRow(CAMPAIGN));
  form.errors = [];
  saveDraft();
  renderForm();
  const ready = campaignReady();
  $("#form-msg").textContent = [
    done.length ? `Imported into the form: ${done.join(", ")}.` : "",
    inferredCampaign ? `Campaign '${campaign().campaign_id}' (Brand: '${campaign().brand}') was set from videos.csv; check or edit it in section 1.` : "",
    ready ? "Check the details, then click Generate dataset." : "Fill in the Campaign ID and Brand above, then click Generate dataset.",
    other.length ? `Other campaigns in the file were left out (${other.join(", ")}): start a new session for each.` : "",
    generated.length ? `Skipped ${generated.join(", ")}: the pipeline produces these from each video.` : "",
    skipped.length ? `Not a form table, skipped: ${skipped.join(", ")} (answer keys go in the Evaluation tab).` : ""
  ].filter(Boolean).join(" ");
}

async function generateDataset() {
  const btn = $("#generate"), msg = $("#form-msg");
  btn.disabled = true;
  msg.textContent = "Checking and building the dataset…";
  try {
    clearTimeout(state.saveId); state.dirty = false;
    await state.saving;
    await api("/api/dataset", { method: "POST", headers: { "content-type": "application/json" }, body: draftBody() });
    state.session = await api("/api/session");
    refreshCrumb();
    form.errors = [];
    state.videoId = null; state.card = null;
    await Promise.all([renderSetup(), loadList()]);
    $("#form-msg").textContent = "Dataset created. Add a video for each row below, then start the pipeline.";
  } catch (e) {
    form.errors = e.detail?.errors || [];
    state.dirty = true; flushDraft();          // invalid rows are still remembered
    renderForm();
    msg.textContent = form.errors.length ? `Not created: ${form.errors.length} problem(s), marked in red below.` : `Not created: ${e.message}`;
    btn.disabled = false;
  }
}

async function resetDataset() {
  try {
    await flushDraft();
    await api("/api/dataset/reset", { method: "POST" });
    state.session = null;
    refreshCrumb();
    await loadForm();
    clearForm();
    state.videoId = null; state.card = null;
    await Promise.all([renderSetup(), loadList()]);
  } catch (e) { setSaveStatus(`Could not start a new session: ${e.message}`); }
}

// The Reels of the open dataset as verdict cells; a video the current model has not scored is an empty one.
function dsReels(vids) {
  const cells = vids.map((v) => ({ verdict: v.scored ? v.verdict : null }));
  return cells.length ? rack(cells, true) + rackLegend(cells) : "";
}

async function renderSetup() {
  main.innerHTML = `<p class="empty">Loading…</p>`;
  let ds, vids, job;
  try {
    [ds, vids, job] = await Promise.all([api("/api/dataset"), listVideos(),
      api("/api/pipeline/status"), loadForm()]);
    const admin = currentUser?.role === "admin";
    [state.promptList, state.effective, state.llmStatus] = await Promise.all([
      admin ? api("/api/prompts").catch(() => null) : null,           // the library and model config stay admin-only
      api("/api/prompts/effective").catch(() => null),
      admin ? null : api("/api/llm/status").catch(() => null)]);
    if (!admin) state.runPrompt = "";
    if (state.runPrompt && !(state.promptList?.versions || []).some((v) => v.id === state.runPrompt)) state.runPrompt = "";
  } catch (e) { main.innerHTML = `<p class="empty">Error: ${esc(e.message)}</p>`; return; }
  if (state.view !== "setup") return;
  state.job = job;
  state.session = ds.session;
  const busy = job.running ? "disabled" : "";
  refreshCrumb();
  const active = ds.files.includes("videos.csv");
  const s = ds.session;
  state.dsReady = active;                    // a finished dataset shows its tables folded, a draft shows them open
  const importBtn = (cls) => `<label class="btn ${cls}">Import from CSV files…
          <input type="file" id="ds-import" multiple accept=".csv,text/csv" hidden></label>`;
  const runTile = !active ? `<section class="panel tile pg go t-4"><h2>Have the CSV files?</h2>
      <p>Import them and the form below fills itself. Same columns as the files in <code>data-template/</code>.</p>
      <div class="row">${importBtn("ink")}</div></section>`
    : currentUser?.role !== "admin" ? brandRunSection(job, state.llmStatus, state.effective) : `<section class="panel tile pg go t-4"><h2>Run the pipeline</h2>
      <p id="run-line"></p>
      <label class="field">Prompt for the next run <select id="run-prompt" title="Which prompt version the next run scores with. Choosing it does not adopt it.">
          <option value="">Active (${esc(state.effective?.effective_prompt_id || "not available")})</option>
          ${(state.promptList?.versions || []).filter((v) => v.id !== state.promptList.baseline).map((v) =>
            `<option value="${esc(v.id)}" ${state.runPrompt === v.id ? "selected" : ""}>${esc(v.id)}${v.builtin ? " (built in)" : ""}</option>`).join("")}
        </select></label>
      <label class="check"><input type="checkbox" id="force"> Re-run videos that are already scored</label>
      <div class="row"><button class="btn ink" id="start" ${job.running ? "disabled" : ""}>Start pipeline</button></div>
      <p id="job-msg" class="msg">${esc(jobLine(job))}</p></section>`;
  main.innerHTML = `<div class="bento">
    <section class="panel tile pg t-8"><div><p class="kick">${active ? `Dataset ready: ${plural(ds.videos, "video")}` : "Dataset not generated yet"}</p>
        <h1 id="session-title" class="session-title">${esc(s?.name || "No campaign open")}</h1>
        <p class="hint" id="session-status">${s ? `Saved ${esc(localTime(s.updated_at))} · uploads/${esc(s.id)}/session.json`
          : "Each session is one campaign. A new one starts, and is saved, as soon as you type below."}</p></div>
      ${active ? `<div id="ds-reels">${dsReels(vids)}</div>` : `<p>Fill in the campaign, then its creators, videos and comments, and generate the dataset.
        After that you add the video files and run the pipeline.</p>`}
      <div class="row"><button class="btn line" id="ds-reset" ${s && !busy ? "" : "disabled"}>New campaign</button>
        <span class="hint">Everything typed is saved in this session. Other sessions are listed under Sessions.</span></div></section>
    ${runTile}
    ${active && currentUser?.role === "admin" ? `<section class="panel tile"><h2>Model</h2>
      <div id="llm-picker"><p class="hint">Loading models…</p></div></section>` : ""}
    ${active ? `<section class="panel tile"><h2>Video files</h2>
      <p class="hint">Each video needs a URL or a file: the pipeline extracts its keyframes, transcript and
        on-screen text from it. Without one, the video is scored on its metrics and comments only.</p>
      <div class="tablewrap"><table class="urls"><tr><th>Video</th><th>Brand · creator</th><th>Video URL</th><th>or upload the file</th><th>Status</th></tr>
      ${vids.map((v) => `<tr><td><b>${esc(v.video_id)}</b></td><td>${esc(v.brand)} · @${esc(v.creator)}</td>
        <td><input type="url" class="url" data-id="${esc(v.video_id)}" value="${esc(v.source_url || "")}"
          placeholder="https://… (mp4 link, or Instagram / TikTok / YouTube page)" aria-label="Video URL for ${esc(v.video_id)}"></td>
        <td><input type="file" class="clip" data-id="${esc(v.video_id)}" accept="video/*" aria-label="Video file for ${esc(v.video_id)}"></td>
        <td class="st" data-id="${esc(v.video_id)}">${videoStatus(v, job)}</td></tr>`).join("")}</table></div></section>` : ""}
    <section class="panel tile"><div class="tile-head"><h2>Campaign</h2>
        <div class="row">${active ? importBtn("ghost small") : ""}<button class="btn ghost small" id="form-clear">Clear form</button></div></div>
      <p class="hint">Leave a value blank when you don't know it, never 0. <span class="req">*</span> = required.
        Ratios left blank are computed when possible.</p>
      <div id="ds-campaign"></div></section>
  </div>
  <div class="home-head"><h2>Creators, videos and comments</h2>
    <p class="hint">Creator IDs must match between tables. Hover a column title for help. Keyframes and transcripts are not entered here:
      the pipeline produces them from each video.</p></div>
  <div class="bento" id="ds-form"></div>
  <section class="panel ds-save"><div><h2>${active ? "Changed something?" : "Ready?"}</h2>
      <p class="hint">${active ? `Generated from ${esc(ds.files.join(", "))}. Regenerating scores every video again.`
        : "Checks the form, then creates the dataset files."}</p>
      <p id="form-msg" class="msg"></p></div>
    <button class="btn" id="generate" ${busy}>${active ? "Regenerate dataset (re-scores every video)" : "Generate dataset"}</button></section>`;
  renderForm();
  updateJobBanner(job);
  state.vids = vids;
  if (active) { if (currentUser?.role === "admin") renderLlmPicker(); refreshRunLine(); }
  if (job.running) poll();
}

// Brand run section: a read-only badge (model, where it runs, prompt; all chosen by an admin) and the Run button.
// No provider, base URL, prompt or re-run controls: the server refuses them from non-admins anyway.
const EXEC_MODE = { cloud_api: "Cloud API", local_machine: "Local machine" };
function brandRunSection(job, status, eff) {
  const model = status?.model || "not available", where = EXEC_MODE[status?.execution_mode] || "not available";
  return `<section class="panel tile pg go t-4"><h2>Score this campaign</h2>
      <p class="run-badge" id="run-badge">Model: <b>${esc(model)}</b> · ${esc(where)} · Prompt: <b>${esc(eff?.effective_prompt_id || "not available")}</b></p>
      <div class="row">
        <button class="btn ink" id="start" ${job.running ? "disabled" : ""}>Run Pipeline</button>
      </div>
      <p id="job-msg" class="msg">${esc(jobLine(job))}</p></section>`;
}

// ------------------------------------------------------------------ which LLM runs the pipeline
// The choice is saved per session. Each provider + model keeps its own cached answers, so the
// statuses, cards and evaluation follow the chosen model, and switching back costs nothing.
const visionNote = (v) => (v === true ? "reads images" : v === false ? "text only: no keyframe analysis" : "");

// The two common ways to run: this machine's Claude Code (subscription login) or the Anthropic API.
// Availability comes from /api/llm (no model call): an option that cannot run is disabled with the reason.
// Whether the CLI is actually logged in is only known on the first run. Never shows a key, only its env name.
const LLM_TWO = [["claude_code", "This machine — Claude Code (subscription)"], ["anthropic", "Anthropic API"]];
function llmReason(p) {
  if (!p) return "not available";
  if (p.missing_sdk) return `Python package missing: ${p.missing_sdk}`;
  if (!p.configured) return p.id === "claude_code" ? "the claude CLI was not found (install Claude Code and log in, or set CLAUDE_CODE_BIN)" : `${p.env} is not set`;
  return p.id === "claude_code" ? "claude CLI found; login is checked on the first run" : "API key present";
}
function llmTwoChoice(info, running) {
  const cur = info.current.provider;
  return `<fieldset class="llm-two" aria-label="Where the model runs"><legend>Run on</legend>
    ${LLM_TWO.map(([id, name]) => {
      const p = info.providers.find((x) => x.id === id), ok = p && p.configured && !p.missing_sdk;
      return `<label class="llm-opt${ok ? "" : " off"}" title="${esc(llmReason(p))}"><input type="radio" name="llm-which" value="${esc(id)}"
        ${cur === id ? "checked" : ""} ${ok && !running ? "" : "disabled"}> <b>${esc(name)}</b>
        <span class="hint">${esc(llmReason(p))}</span></label>`;
    }).join("")}
    ${LLM_TWO.some(([id]) => id === cur) ? "" : `<span class="hint">Using ${esc(cur)} (chosen below).</span>`}</fieldset>`;
}

async function renderLlmPicker(provider) {
  const box = $("#llm-picker");
  if (!box) return;
  let info;
  try { info = await api("/api/llm"); } catch (e) { box.innerHTML = `<p class="msg err">Models: ${esc(e.message)}</p>`; return; }
  const cur = info.current, pid = provider || cur.provider;
  const p = info.providers.find((x) => x.id === pid);
  box.innerHTML = `${llmTwoChoice(info, state.job?.running)}<div class="row llm">
      <label>LLM provider <select id="llm-provider">${info.providers.map((x) => `<option value="${esc(x.id)}"
        ${x.id === pid ? "selected" : ""}>${esc(x.label)}${x.configured ? "" : " (not set up)"}</option>`).join("")}</select></label>
      <label>Model <input id="llm-model" list="llm-models" autocomplete="off" placeholder="loading…"
        value="${esc(pid === cur.provider ? cur.model || "" : p.default_model || "")}"></label>
      <datalist id="llm-models"></datalist>
      <button class="btn ghost small" id="llm-save" ${state.job?.running ? "disabled" : ""}>Use this model</button>
    </div>
    <p class="hint" id="llm-msg">Runs on <b>${esc(cur.provider)} / ${esc(cur.model || "no model chosen")}</b>
      (default ${esc(info.default.provider)} / ${esc(info.default.model || "none")}). <span id="llm-list"></span></p>`;
  const r = await api(`/api/llm/models?provider=${encodeURIComponent(pid)}`).catch((e) => ({ models: [], error: e.message }));
  if ($("#llm-provider")?.value !== pid) return;             // the provider changed meanwhile
  $("#llm-models").innerHTML = r.models.map((m) => `<option value="${esc(m.id)}">${esc(visionNote(m.vision))}</option>`).join("");
  $("#llm-model").placeholder = r.models.length ? "choose or type a model id" : "type a model id";
  const list = $("#llm-list");
  list.className = r.error ? "err" : "";
  list.textContent = r.error ? `Model list unavailable: ${r.error}`
    : r.models.length ? `${r.models.length} model${r.models.length === 1 ? "" : "s"} available.`
    : "No models installed" + (pid === "ollama" ? " (e.g. ollama pull qwen2.5vl)." : ".");
}

// What Start pipeline will do for the prompt chosen for the next run (no model call): the run line + button label.
async function refreshRunLine() {
  const line = $("#run-line"), btn = $("#start");
  if (!line) return;                                         // brand view: no run line, the button keeps "Run Pipeline"
  let p;
  try { p = await api(`/api/pipeline/plan${state.runPrompt ? `?prompt_id=${encodeURIComponent(state.runPrompt)}` : ""}`); }
  catch (e) { line.textContent = `Run: ${e.message}`; return; }
  const r = p.run;
  line.innerHTML = r ? `This session's run ${String(r.n ?? 1).padStart(3, "0")}${r.inferred ? " (inferred)" : ""}: <b>${esc(r.prompt_id)}</b> on
      ${esc(r.provider)} / ${esc(r.model)} · ${esc(r.status)}${r.scored != null ? ` ${r.scored}/${r.videos}` : ""}.${r.mixed
        ? ` <span class="chip mixed" title="Resumed on another provider with the same model id">mixed: ${[...new Set((r.passes || []).map((x) => x.provider).filter(Boolean))].map(esc).join(" + ") || "more than one provider"}</span>` : ""}${
      r.status === "partial" && isAdminUser() && !state.job?.running ? ' <a class="chip stopped" href="#/stopped" title="Resume this run on the Claude API or this machine">Stopped: resume…</a>' : ""}`
    : "No run yet: Start runs the first one in this session.";
  if (btn) btn.textContent = p.button || "Start pipeline";
}

// The two-step confirm before any model call. Returns the mode to send ("auto" | "resume" | "child") or null on cancel.
function startChoice(p, ask) {
  if (p.action === "ask") return ask(p.message_resume) ? "resume" : ask(p.message_child) ? "child" : null;
  return ask(p.message) ? "auto" : null;
}

async function saveLlm(provider) {
  const body = provider ? { provider, model: "" }          // empty model = that provider's default
    : { provider: $("#llm-provider").value, model: $("#llm-model").value.trim() };
  try {
    await api("/api/llm", { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  } catch (e) {
    await renderLlmPicker();                                  // show what the session really uses, not the radio just clicked
    if ($("#llm-msg")) $("#llm-msg").textContent = `Not changed: ${e.message}`;
    return;
  }
  await renderLlmPicker();
  refreshRunLine();
  const vids = await listVideos();                     // statuses now follow the new model
  if ($("#ds-reels")) $("#ds-reels").innerHTML = dsReels(vids);
  for (const v of vids) {
    const td = main.querySelector(`td.st[data-id="${CSS.escape(v.video_id)}"]`);
    if (td) td.innerHTML = videoStatus(v, state.job);
  }
  state.card = null;
  loadList();
}

// Prompt versions and iterations: the tuning loop of the workflow design. The team reads the error
// report, saves a tuned P6 as a new immutable version, runs an iteration (the version and P5 on every
// video, same model), and adopts it only when it beats P5 against the ground truth.
const pvMetric = (m) => (m && m.n ? `${m.accuracy == null ? "—" : `${Math.round(m.accuracy * 100)}%`} · ${m.fp} false SCALE · ${m.tp}/${m.winners} winners` : "—");
const pvBasis = { cac_outcome: "real CAC outcome", expected_scale: "expected verdict" };
// Results screen: ONE measure. The real CAC outcome when any video has one, else the expected verdict (as the adoption gate does).
const evalBasis = (c) => (c.cac_outcome && c.cac_outcome.videos ? "cac_outcome" : "expected_verdict");
const evalBasisName = { cac_outcome: "real CAC outcome", expected_verdict: "expected verdict (scale / don't scale)" };

function pvResult(it) {
  if (!it) return '<span class="hint">no iteration yet</span>';
  if (it.status !== "done") return `<span class="hint">${esc(it.status)}</span>`;
  const b = it.comparison?.beats_baseline;
  return b == null ? `<span class="hint" title="${esc(it.comparison?.why)}">not judged</span>`
    : `<span class="chip ${b ? "SCALE" : "DO_NOT_SCALE"}" title="${esc(it.comparison.why)}">${b ? "beats P5" : "not better"}</span>`;
}

async function renderPrompts() {
  const body = $("#eval-body");
  let pl, its, job;
  try { [pl, its, job] = await Promise.all([api("/api/prompts"), api("/api/iterations"), api("/api/pipeline/status")]); }
  catch (_) { body.innerHTML = `<section class="panel"><p>Open a campaign in the Dataset tab first.</p></section>`; return; }
  state.job = job;
  const latest = {};                         // iterations come newest first
  for (const it of its) if (!(it.prompt_id in latest)) latest[it.prompt_id] = it;
  const busy = job.running;
  const view = state.pvView, ov = state.pvOverride;
  const rows = pl.versions.map((v) => {
    const p6family = v.id !== pl.baseline;
    return `<tr>
      <td><b>${esc(v.id)}</b> ${v.active ? '<span class="chip SCALE">active</span>' : ""}${v.id === pl.baseline ? ' <span class="chip muted">baseline</span>' : ""}</td>
      <td>${esc(v.parent || "—")}</td>
      <td class="pv-note">${esc(v.note || "")}</td>
      <td>${v.created_at ? esc(localTime(v.created_at)) : "built in"}</td>
      <td><code title="SHA-256 ${esc(v.sha256)}">${esc(v.sha256.slice(0, 8))}</code></td>
      <td>${p6family ? pvResult(latest[v.id]) : '<span class="hint">measured in every iteration</span>'}</td>
      <td class="pv-actions">
        <button class="btn ghost small" data-pv="view" data-id="${esc(v.id)}">View</button>
        ${v.parent ? `<button class="btn ghost small" data-pv="diff" data-id="${esc(v.id)}">Diff vs ${esc(v.parent)}</button>` : ""}
        ${p6family ? `<button class="btn small" data-pv="run" data-id="${esc(v.id)}" ${busy ? "disabled" : ""}>Run iteration</button>` : ""}
        ${p6family && !v.active ? `<button class="btn ghost small" data-pv="adopt" data-id="${esc(v.id)}" ${busy ? "disabled" : ""}>Adopt</button>` : ""}
      </td></tr>`;
  }).join("");
  const itRows = its.map((it) => {
    const c = it.comparison, basis = c?.basis;
    return `<tr><td>#${it.n}</td><td><b>${esc(it.prompt_id)}</b>${it.prompt_exists ? "" : ' <span class="hint">(deleted)</span>'}</td>
      <td>${esc(it.llm.provider)} / ${esc(it.llm.model || "")}</td><td>${esc(localTime(it.started_at))}</td>
      <td>${c ? `${c.videos}${it.errors ? ` <span class="hint">(${it.errors} errors)</span>` : ""}` : "—"}</td>
      <td>${basis ? esc(pvBasis[basis]) : "—"}</td>
      <td>${basis ? pvMetric(c.baseline[basis]) : "—"}</td><td>${basis ? pvMetric(c.candidate[basis]) : "—"}</td>
      <td>${pvResult(it)}${it.note ? `<div class="hint">${esc(it.note)}</div>` : ""}</td></tr>`;
  }).join("");
  const adoptions = pl.adoptions.slice(-5).reverse().map((a) => `<li>${esc(localTime(a.at))}: <b>${esc(a.id)}</b>
      ${a.override_reason ? `adopted by override: “${esc(a.override_reason)}”` : a.beats_baseline ? `beat P5 in iteration #${a.iteration}` : "restored as default"}</li>`).join("");

  body.innerHTML = `<section class="panel"><h3>Prompts for this campaign</h3>
      <p class="hint" style="margin-top:0">The review card uses <b>${esc(pl.active)}</b>. Versions are created once in the global
        <button class="linkish" data-pv="library">Prompts</button> area and any campaign can run them; P5 is the fixed baseline and never changes.
        <b>Run iteration</b> scores every video with that version
        <i>and</i> with P5 on the current model (API calls), then freezes the verdicts. A version is adopted only when its latest
        iteration on this model beats P5 against the locked ground truth: never more false SCALE, then better accuracy.
        Anything else needs a written override reason, which is logged.</p>
      <p id="pv-job" class="msg">${busy ? esc(pvJobLine(job)) : ""}</p>
      <div class="tablewrap"><table class="rv"><thead><tr><th>Version</th><th>Parent</th><th>Note</th><th>Created</th><th>Hash</th>
        <th>Latest iteration</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
      <p id="pv-msg" class="msg"></p></section>
    ${ov ? `<section class="panel"><h3>Adopt ${esc(ov.id)} anyway?</h3><p>${esc(ov.why)}</p>
      <label class="pv-field">Written reason (logged with the adoption)<textarea id="pv-reason" rows="3"></textarea></label>
      <div class="row"><button class="btn danger small" data-pv="force" data-id="${esc(ov.id)}">Adopt with this reason</button>
        <button class="btn ghost small" data-pv="cancel">Cancel</button></div></section>` : ""}
    ${view ? `<section class="panel"><h3>${esc(view.title)}</h3><button class="btn ghost small" data-pv="close">Close</button>
      <pre class="text pv-pre">${esc(view.text)}</pre></section>` : ""}
    <section class="panel"><h3>Iterations</h3>
      ${its.length ? `<div class="tablewrap"><table class="rv"><thead><tr><th>#</th><th>Version</th><th>Model</th><th>Started</th>
        <th>Videos compared</th><th>Measured on</th><th>P5 baseline</th><th>Version</th><th>Result</th></tr></thead>
        <tbody>${itRows}</tbody></table></div>
        <p class="hint">Each cell: accuracy · false SCALE (budget on a loser) · winners caught. Measured now against the ground truth,
          from the verdicts frozen when the iteration ran.</p>`
      : "<p>No iteration yet. Run one from a version above.</p>"}
      ${adoptions ? `<h3 style="margin-top:16px">Recent adoptions</h3><ul class="pv-log">${adoptions}</ul>` : ""}</section>`;
  if (busy) pvPoll();
}

// The global Prompts module: one library of versions for every session (uploads/_prompts/library.json).
async function openPromptLibrary() {
  setView("prompts");
  clearInterval(state.timerId); clearInterval(state.pvPollId);
  if (location.hash !== "#/prompts") location.hash = "#/prompts";
  return renderPromptLibrary();
}

async function renderPromptLibrary() {
  let pl;
  try { pl = await api("/api/prompts"); }
  catch (e) { main.innerHTML = `<p class="empty">Error: ${esc(e.message)}</p>`; return; }
  if (state.view !== "prompts") return;
  const ed = state.pvEdit, view = state.pvView;
  const from = (v) => `${v.parent ? `from ${esc(v.parent)} · ` : ""}${v.created_at ? esc(localTime(v.created_at)) : "built in"}`;
  const size = (v) => `${esc(int(v.chars))} characters · <code title="SHA-256 ${esc(v.sha256)}">${esc(v.sha256.slice(0, 8))}</code>`;
  const actions = (v) => `<div class="pv-actions">
        <button class="btn ghost small" data-pv="view" data-id="${esc(v.id)}">View</button>
        ${v.parent ? `<button class="btn ghost small" data-pv="diff" data-id="${esc(v.id)}">Diff vs ${esc(v.parent)}</button>` : ""}
        ${v.id !== pl.baseline ? `<button class="btn ghost small" data-pv="new" data-id="${esc(v.id)}">New version from this</button>` : ""}
        ${!v.is_production && v.id !== pl.baseline ? `<button class="btn ghost small" data-pv="set-production" data-id="${esc(v.id)}">Set Production</button>` : ""}
        ${!v.builtin ? `<button class="btn danger small" data-pv="delete" data-id="${esc(v.id)}">Delete</button>` : ""}
      </div>`;
  const prod = pl.versions.find((v) => v.is_production);
  const cards = pl.versions.filter((v) => v !== prod).reverse().map((v) => `<section class="panel tile item">
      <header><h3>${esc(v.id)}${v.id === pl.baseline ? ' <span class="chip muted">baseline</span>' : v.builtin ? ' <span class="chip muted">built in</span>' : ""}</h3>
        <p>${from(v)}</p></header>
      <p class="pv-note">${esc(v.note || "")}</p>
      <footer><p class="hint">${size(v)}</p>${actions(v)}</footer></section>`).join("");
  main.innerHTML = `<div class="bento">
    <section class="panel tile pg t-8"><div><p class="kick">In production</p><h1>${prod ? esc(prod.id) : "No version in production"}</h1>
        ${prod ? `<p>${from(prod)} · ${size(prod)}</p>` : ""}</div>
      ${prod ? `<p class="pv-note">${esc(prod.note || "")}</p>${actions(prod)}` : "<p>Choose one of the versions below.</p>"}</section>
    <section class="panel tile pg soft t-4"><h2>How versions work</h2>
      <p>One library for every campaign. A version is saved once, from a parent, and never edited afterwards.
        P5 (the fixed baseline) and P6 are built in and read-only.</p>
      <p>Saving a version does not score or adopt anything: pick it in a campaign's Dataset tab to run it, then compare it with P5
        under that campaign's <b>Evaluation → Prompts for this campaign</b>. A version a campaign has active cannot be deleted.</p></section>
    ${ed ? `<section class="panel tile" id="pv-editor"><h2>New version from ${esc(ed.parent)}</h2>
      <p class="hint">Keep <code>{video_summary}</code> exactly once: it is where each video's data goes.
        Write any other literal brace doubled, <code>{{</code> or <code>}}</code>, as in P5.</p>
      <label class="pv-field">What changed and why (from the error report)<input id="pv-note" type="text" maxlength="500" value="${esc(ed.note || "")}"></label>
      <textarea id="pv-text" class="pv-text" rows="24" spellcheck="false" aria-label="Prompt text">${esc(ed.text)}</textarea>
      <div class="row"><button class="btn small" data-pv="save">Save version</button>
        <button class="btn ghost small" data-pv="cancel">Cancel</button></div>
      <p id="pv-edmsg" class="msg"></p></section>` : ""}
    ${view ? `<section class="panel tile" id="pv-view"><div class="tile-head"><h2>${esc(view.title)}</h2><button class="btn ghost small" data-pv="close">Close</button></div>
      <pre class="text pv-pre">${esc(view.text)}</pre></section>` : ""}
  </div>
  <div class="home-head"><h2>${prod ? "Other versions" : "Versions"}</h2><p id="pv-msg" class="msg" role="status"></p></div>
  <div class="bento">${cards}</div>`;
}

const pvJobLine = (job) => `${job.kind === "iteration" ? `Iteration #${job.iteration} (${job.prompt_id} + P5)` : "Pipeline"} running: ${job.done}/${job.total} videos…`;

function pvPoll() {
  clearInterval(state.pvPollId);
  state.pvPollId = setInterval(async () => {
    let job;
    try { job = await api("/api/pipeline/status"); } catch (_) { return; }
    if (state.view !== "eval" || state.evalTab !== "prompts") return clearInterval(state.pvPollId);
    if ($("#pv-job")) $("#pv-job").textContent = job.running ? pvJobLine(job) : "";
    if (!job.running) { clearInterval(state.pvPollId); loadList(); renderPrompts(); }
  }, 1500);
}

async function promptAction(action, id, btn) {
  const msg = (t) => { const el = $("#pv-edmsg") || $("#pv-msg"); if (el) el.textContent = t; };
  const json = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  try {
    if (action === "view") { const v = await api(`/api/prompts/${encodeURIComponent(id)}`); state.pvView = { title: `${v.id} · full text`, text: v.text }; }
    else if (action === "diff") { const d = await api(`/api/prompts/${encodeURIComponent(id)}/diff`); state.pvView = { title: `${id} · changes`, text: d }; }
    else if (action === "close") state.pvView = null;
    else if (action === "new") { const v = await api(`/api/prompts/${encodeURIComponent(id)}`); state.pvEdit = { parent: v.id, text: v.text }; state.pvOverride = null; }
    else if (action === "cancel") { state.pvEdit = null; state.pvOverride = null; }
    else if (action === "save") {
      const ed = state.pvEdit;
      ed.text = $("#pv-text").value; ed.note = $("#pv-note").value;
      btn.disabled = true;
      const v = await api("/api/prompts", json("POST", { parent: ed.parent, text: ed.text, note: ed.note }));
      state.pvEdit = null;
      await rerenderPrompts(); $("#pv-msg").textContent = `Saved ${v.id}. Open a campaign and run an iteration to compare it with P5.`; return;
    }
    else if (action === "run") {
      btn.disabled = true;
      await api("/api/iterations", json("POST", { prompt_id: id }));
    }
    else if (action === "adopt" || action === "force") {
      const reason = action === "force" ? $("#pv-reason").value : "";
      try { await api("/api/prompts/active", json("PUT", { id, override_reason: reason })); state.pvOverride = null; }
      catch (e) {
        if (!/override reason/.test(e.message)) throw e;
        state.pvOverride = { id, why: e.message };
        await rerenderPrompts(); if (action === "force") msg(e.message); return;
      }
      loadList();
    }
    else if (action === "library") return openPromptLibrary();
    else if (action === "set-production") {
      btn.disabled = true;
      await api("/api/prompts/production", json("POST", { id }));
    }
    else if (action === "delete") {
      btn.disabled = true; await api(`/api/prompts/${encodeURIComponent(id)}`, { method: "DELETE" });
      if (state.runPrompt === id) state.runPrompt = "";
    }
  } catch (e) {
    if (btn) btn.disabled = false;
    msg(`${action === "save" ? "Not saved" : "Failed"}: ${e.message}`); return;
  }
  await rerenderPrompts();
  // the text opens above the cards: bring it on screen for someone who clicked further down
  if (state.view === "prompts") $({ view: "#pv-view", diff: "#pv-view", new: "#pv-editor" }[action] || "#pv-none")?.scrollIntoView({ block: "start" });
}
const rerenderPrompts = () => (state.view === "prompts" ? renderPromptLibrary() : renderPrompts());

function poll() {
  clearInterval(state.pollId);
  const id = state.pollId = setInterval(async () => {
    let job, vids;
    try { [job, vids] = await Promise.all([api("/api/pipeline/status"), listVideos().catch(() => [])]); } catch (_) { return; }
    if (state.pollId !== id) return;                  // a slow tick: the end of the job was already handled
    state.job = job;
    updateJobBanner(job);
    const btn = $("#process-all");
    btn.disabled = job.running;
    btn.textContent = job.running ? `Running ${job.done}/${job.total}…` : "Run pipeline";
    if (state.view === "setup") {
      for (const v of vids) {
        const td = main.querySelector(`td.st[data-id="${CSS.escape(v.video_id)}"]`);
        if (td) td.innerHTML = videoStatus(v, job);
      }
      if ($("#ds-reels")) $("#ds-reels").innerHTML = dsReels(vids);
      if ($("#job-msg")) $("#job-msg").textContent = jobLine(job);
      if ($("#start")) $("#start").disabled = job.running;
    }
    if (!job.running) {
      clearInterval(id); state.pollId = null;
      $("#generate")?.removeAttribute("disabled");
      if (state.session) $("#ds-reset")?.removeAttribute("disabled");
      if (state.view === "home") refreshSessionList();     // new verdicts, the tile gone, copy and delete enabled again
      loadList();
      cardAfterJob(job);
    }
  }, 1500);
}

// Reloading the card resets its clip, override note and decision timer, so a card in use is never reloaded under the
// reviewer: the clip was played, an override is open or typed, or the decision is still being timed.
function cardInUse() {
  const v = main.querySelector("video");
  if (v && (!v.paused || v.currentTime > 0)) return true;
  if ($("#ov")?.classList.contains("open") || $("#ov-note")?.value.trim()) return true;
  return !!$("#elapsed") && !main.querySelector(".decision button:disabled");      // decide() disables the buttons
}

// A job ended: show its result on the open card, or offer it. state.cardStale lasts until the card is read again.
function cardAfterJob(job) {
  if (!state.videoId || !(jobIsHere(job) || job.kind === "bulk")) return;      // another session's job changes nothing here
  state.cardStale = true;
  if (state.view !== "review") return;                  // the Review tab reads it again
  if (!cardInUse()) { openVideo(state.videoId); return; }
  if ($("#card-new")) return;
  const el = document.createElement("p");
  el.id = "card-new";
  el.className = "banner job-running card-new";
  el.style.top = `${($(".topbar")?.offsetHeight || 0) + 8}px`;
  el.innerHTML = '<button class="btn ghost small" id="card-reload">New results available, reload card</button>';
  main.prepend(el);
}

async function startPipeline() {
  const urls = {};
  main.querySelectorAll("input.url").forEach((i) => (urls[i.dataset.id] = i.value.trim()));
  state.runPrompt = $("#run-prompt")?.value || "";
  if ($("#start")) $("#start").disabled = true;
  try {
    const plan = await api(`/api/pipeline/plan${state.runPrompt ? `?prompt_id=${encodeURIComponent(state.runPrompt)}` : ""}`);
    const mode = startChoice(plan, (text) => window.confirm(text));         // nothing is created or scored before a yes
    if (!mode) { if ($("#start")) $("#start").disabled = false; return; }
    const body = { force: !!$("#force")?.checked, urls, prompt_id: state.runPrompt || null, mode };
    const res = await api("/api/pipeline/start", {
      method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
    if (res.created_child && res.session_id) {                                // the new run is its own session: open it
      state.runPrompt = "";
      await openSession(res.session_id, "setup");
      return;
    }
    state.job = res;
    if ($("#job-msg")) $("#job-msg").textContent = jobLine(state.job);
    refreshRunLine();
    poll();
  } catch (e) {
    if ($("#job-msg")) $("#job-msg").textContent = `Not started: ${e.message}`;
    if ($("#start")) $("#start").disabled = false;
  }
}

async function uploadClip(input) {
  const id = input.dataset.id, f = input.files[0];
  const td = main.querySelector(`td.st[data-id="${CSS.escape(id)}"]`);
  if (!f) return;
  td.innerHTML = '<span class="busy">uploading…</span>';
  const body = new FormData();
  body.append("file", f);
  try {
    await api(`/api/videos/${encodeURIComponent(id)}/clip`, { method: "POST", body });
    const url = main.querySelector(`input.url[data-id="${CSS.escape(id)}"]`);
    if (url) url.value = "";                 // the uploaded file replaces the URL
    const v = (await listVideos()).find((x) => x.video_id === id);
    td.innerHTML = v ? videoStatus(v, state.job) : "uploaded";
  } catch (e) { td.innerHTML = `<span class="err">${esc(e.message)}</span>`; }
  input.value = "";
}

// Upload a video to this machine and put its file:// URL in the form's Video URL cell.
async function uploadVideoFile(input) {
  const f = input.files[0];
  if (!f) return;
  const row = +input.dataset.row, file = input.dataset.file;
  const field = main.querySelector(`.fc[data-file="${CSS.escape(file)}"][data-row="${row}"][data-col="video_url"]`);
  const label = input.closest("label"), was = label.firstChild.textContent;
  label.firstChild.textContent = "Uploading…";
  const body = new FormData();
  body.append("file", f);
  try {
    const { url } = await api("/api/video-files", { method: "POST", body });
    form.data[file][row].video_url = url;
    if (field) { field.value = url; field.classList.remove("invalid"); field.removeAttribute("title"); }
    saveDraft();
  } catch (e) {
    if (field) { field.classList.add("invalid"); field.title = `Upload failed: ${e.message}`; }
  }
  label.firstChild.textContent = was;
  input.value = "";
}

async function uploadAnswerKeys() {
  const files = $("#ak-files").files, msg = $("#ak-msg");
  if (!files.length) { msg.textContent = "Choose ground_truth_media.csv first."; return; }
  const body = new FormData();
  for (const f of files) body.append("files", f);
  try {
    await api("/api/dataset/answer-keys", { method: "POST", body });
    renderResults();
  } catch (e) { msg.textContent = `Not added: ${e.message}`; }
}

// ------------------------------------------------------------------ card pieces
// The verdict tile of the card: the final verdict in words, then the score and its range.
function scoreBlock(s) {
  const has = s.score != null, na = '<span class="na">not available</span>';
  return `<p class="verdict">${chip(s.verdict)}</p>
    <div class="score-row">
      <div class="score-num">${has ? `${s.score}<small> / 100</small>` : `<small>Score ${na}</small>`}</div>
      <div class="confidence">Confidence: <b>${s.confidence ? esc(s.confidence) : na}</b></div>
      <button class="btn ghost small" id="tts">🔊 Listen to summary</button>
    </div>
    ${!has ? "" : s.score_low == null || s.score_high == null ? `<p class="tile-note">Plausible range ${na}</p>` : `
    <div class="range" role="img" aria-label="Score ${s.score}, plausible range ${s.score_low} to ${s.score_high}">
      <div class="band" style="left:${s.score_low}%;width:${Math.max(1, s.score_high - s.score_low)}%"></div>
      <div class="mark" style="left:${s.score}%"></div>
    </div>
    <div class="range-labels"><span>0</span>
      <span>plausible range <b>${s.score_low}–${s.score_high}</b> (${esc(s.range_source)})</span><span>100</span></div>`}`;
}

function reasonsBlock(s) {
  return `${s.reasons?.length ? `<ol class="reasons">${s.reasons.map((r) => `<li>${linkTs(esc(r))}</li>`).join("")}</ol>`
    : '<p class="na">not available</p>'}
    ${s.usage?.model ? `<p class="hint">Scored by ${esc(s.usage.provider || "anthropic")} / ${esc(s.usage.model)}${s.prompt_id ? ` · prompt ${esc(s.prompt_id)}` : ""}</p>` : ""}`;
}

function banners(c) {
  const s = c.score || {};
  let h = "";
  if (s.rule_override) {
    h += `<div class="banner warn"><b>Rule guard overrode the model.</b> The model said ${esc(label(s.model_verdict))};
      the final verdict is DEFER TO HUMAN because: ${esc(s.rule_hits.join("; "))}.</div>`;
  } else if (s.rule_hits?.length) {
    h += `<div class="banner warn"><b>Data rule applies:</b> ${esc(s.rule_hits.join("; "))}.</div>`;
  }
  if (c.injection_flags.length) {
    h += `<div class="banner danger"><b>Injection guard: ${c.injection_flags.length} suspected instruction(s) in third-party text.</b>
      Treated as data, not obeyed.<ul>${c.injection_flags.map((f) =>
        `<li>${esc(f.channel.replaceAll("_", " "))}${f.t_s != null ? ` at ${linkTs(esc(fmtTs(f.t_s)))}` : ""}:
         <code>${esc(f.text)}</code></li>`).join("")}</ul></div>`;
  }
  return h;
}

function strip(frames) {
  if (!frames.length) return `<p>Keyframes: not available</p>`;
  return `<div class="strip">${frames.map((f) => `
    <button class="kf ${f.flagged ? "flagged" : ""}" data-t="${f.t_s}" title="Jump to ${fmtTs(f.t_s)}">
      ${f.url ? `<img loading="lazy" src="${esc(f.url)}" alt="Keyframe at ${fmtTs(f.t_s)}">` : `<div class="ph"></div>`}
      <div class="body">
        <div class="t"><span>${fmtTs(f.t_s)}</span>${f.flagged ? '<span class="chip DO_NOT_SCALE">flagged</span>' : ""}</div>
        <div>${esc(f.note || "not available")}</div>
        <div class="ost">${f.on_screen_text ? `“${esc(f.on_screen_text)}”` : "<i>no on-screen text</i>"}</div>
      </div>
    </button>`).join("")}</div>`;
}

function features(f) {
  const na = "not available";
  const yn = (b) => (b == null ? na : b ? "yes" : "no");
  f = f || {};
  const product = f.product_visible == null ? na
    : (f.product_visible && f.product_first_seen_s != null ? fmtTs(f.product_first_seen_s) : "never shown");
  const issues = f.safety_issues == null ? na : !f.safety_issues.length ? "none found"
    : f.safety_issues.map((i) => `${label(i.type)}${i.t_s != null ? ` @ ${fmtTs(i.t_s)}` : ""}`).join(", ");
  const rows = [
    ["Hook (first 3s)", f.hook_strength || na], ["Product first seen", product],
    ["Matches brand", f.brand_match || na],
    ["Call to action", yn(f.cta_present) + (f.cta_present && f.cta_t_s != null ? ` @ ${fmtTs(f.cta_t_s)}` : "")],
    ["Face on screen", yn(f.face_on_screen)], ["Safety problems", issues],
  ];
  return `<dl class="features">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${linkTs(esc(v))}</dd>`).join("")}</dl>
    ${f.hook_reason ? `<p style="font-size:13px;margin:12px 0 0">${esc(f.hook_reason)}</p>` : ""}`;
}

function chart(m) {
  // Rates share one axis (they are all "% of reach"); skip rate is 0-100 on its own axis.
  const rates = [["Engagement rate", m.rates.engagement_rate], ["Save rate", m.rates.save_rate], ["Share rate", m.rates.share_rate]];
  const max = Math.max(0.01, ...rates.map(([, v]) => v || 0));
  const row = (name, width, text, alt) => `
    <div class="bar-row"><span>${name}</span>
      ${width == null ? "<span></span>" : `<div class="track"><div class="fill ${alt ? "alt" : ""}" style="width:${Math.min(100, width)}%"></div></div>`}
      <span class="v ${text == null ? "na" : ""}">${text ?? "not available"}</span></div>`;
  const r = m.raw;
  return `<div class="bars">
      ${rates.map(([n, v]) => row(n, v == null ? null : (v / max) * 100, pct(v))).join("")}
      ${row("Skip rate", m.skip_rate_pct, m.skip_rate_pct == null ? null : `${m.skip_rate_pct.toFixed(1)}%`, true)}
    </div>
    <div class="counts">
      ${[["Reach", r.reach], ["Views", r.views], ["Likes", r.likes], ["Comments", r.comments], ["Shares", r.shares], ["Saved", r.saved]]
        .map(([k, v]) => `<div><b class="${v == null ? "na" : ""}">${int(v)}</b>${k}</div>`).join("")}
      <div><b>${m.avg_watch_time_s == null ? "not available" : m.avg_watch_time_s.toFixed(1) + "s"}</b>Avg watch</div>
    </div>`;
}

function decisionBar() {
  return `<section class="panel decision" aria-label="Human decision">
    <button class="btn" data-action="scale">Scale</button>
    <button class="btn danger" data-action="do_not_scale">Don't scale</button>
    <button class="btn ghost" id="ov-toggle">Override…</button>
    <span class="timer">Deciding for <b id="elapsed">0s</b> · ${mode() === "card" ? "card view" : "text-only view"}</span>
    <div class="override" id="ov">
      <select id="ov-verdict" aria-label="Override verdict">
        <option value="DEFER_TO_HUMAN">Defer / escalate</option>
        <option value="FLAG_AUTHENTICITY">Flag authenticity</option>
        <option value="SCALE">Scale</option>
        <option value="DO_NOT_SCALE">Do not scale</option>
      </select>
      <input id="ov-note" placeholder="Why are you overriding? (required)">
      <button class="btn" data-action="override">Log override</button>
    </div>
    <div class="logged" id="logged"></div>
  </section>`;
}

// ------------------------------------------------------------------ views
function renderCard(c) {
  const or = (v, what, pre = "") => (v == null && mode() === "card" ? `${what} not available` : pre + esc(v));   // text mode keeps its markup
  const head = `<section class="panel head">
      <h1>${or(c.brand, "Brand")} <span style="font-weight:400">· ${or(c.creator, "creator", "@")}</span></h1>
      <div class="meta">${esc(c.video_id)} · ${or(c.brand_category, "category")} · ${c.hours_since_post == null && mode() === "card" ? "posting time not available" : `posted ${c.hours_since_post ?? "?"}h ago`} ·
        spoken language: ${esc(c.language || "not available")} · media: ${esc(c.media_source || "not available")}</div>
      <div class="cap">${or(c.caption, "Caption")}</div>${c.prompt_id !== c.active_prompt
        ? `<p class="hint">This session's run used <b>${esc(c.prompt_id)}</b>; the active (adopted) prompt is <b>${esc(c.active_prompt)}</b>.</p>` : ""}${c.mixed
        ? `<p class="hint"><span class="chip mixed">mixed run</span> This video was scored on <b>${esc(c.provider || "not available")}</b> (the run used more than one provider with the same model id).</p>` : ""}${mode() === "card" ? banners(c) : ""}</section>`;

  if (!c.score) {
    main.innerHTML = head + `<section class="panel" style="text-align:center">
      <p>This video has not been through the pipeline yet.</p>
      <button class="btn" id="run">Run pipeline</button><p id="run-msg" style="font-size:13px"></p></section>`;
    return;
  }

  if (mode() === "text") {
    main.innerHTML = head + `
      <section class="panel"><h3>Data summary</h3><pre class="text">${esc(c.text_summary)}</pre></section>
      <section class="panel"><h3>AI recommendation</h3><pre class="text">${esc(c.score.raw_output)}</pre></section>`
      + decisionBar();
  } else {
    main.innerHTML = head + `
      <div class="bento card-grid">
        <section class="panel tile t-8"><h3 class="tile-name">Final verdict</h3>${scoreBlock(c.score)}</section>
        <section class="panel tile t-4 t-tall" aria-label="Clip">${c.video_url ? `<video controls playsinline preload="metadata" src="${esc(c.video_url)}">
            ${c.captions_url ? `<track kind="captions" srclang="${esc(c.language || "und")}" label="Transcript" src="${esc(c.captions_url)}" default>` : ""}
          </video>` : `<div class="no-video">No clip on disk.<br>Dataset fixtures used.</div>`}</section>
        <section class="panel tile t-8"><h3 class="tile-name">Reasons</h3>${reasonsBlock(c.score)}</section>
        <section class="panel tile t-6"><h3 class="tile-name">Engagement</h3>${chart(c.metrics)}</section>
        <section class="panel tile t-6"><h3 class="tile-name">Content features</h3>${features(c.features)}</section>
        <section class="panel tile t-12"><h3 class="tile-name">Keyframes · AI notes</h3>${strip(c.frames)}</section>
        <section class="panel tile t-12"><h3 class="tile-name">Transcript</h3>${
          c.transcript == null ? "<p>not available</p>" : !c.transcript.length ? "<p>No speech detected.</p>"
          : `<ul class="transcript">${c.transcript.map((s) =>
              `<li>${linkTs(esc(fmtTs(s.start_s)))} ${esc(s.text)}</li>`).join("")}</ul>`}</section>
      </div>
      <details class="panel"><summary>What the model read (flatten, 7 sections)</summary>
        <pre class="text" id="mm-summary">loading…</pre></details>`
      + decisionBar();
    api(`/api/videos/${c.video_id}/summary?multimodal=true`).then((t) => { $("#mm-summary").textContent = t; });
    const v = $("video");
    if (v) v.addEventListener("loadedmetadata", () => { for (const t of v.textTracks) t.mode = "showing"; });
  }
  startTimer();
}

function startTimer() {
  clearInterval(state.timerId);
  state.startedAt = performance.now();
  state.timerId = setInterval(() => {
    const el = $("#elapsed");
    if (el) el.textContent = `${Math.round((performance.now() - state.startedAt) / 1000)}s`;
  }, 500);
}

async function openVideo(id) {
  speechSynthesis.cancel();
  state.videoId = id;
  main.innerHTML = `<p class="empty">Loading…</p>`;
  try {
    const card = await api(`/api/videos/${id}/card`);
    if (state.videoId !== id) return;                   // a slower answer for a video already left
    state.card = card;
    state.cardStale = false;
    renderCard(state.card);
  } catch (e) { if (state.videoId === id) main.innerHTML = `<p class="empty">Error: ${esc(e.message)}</p>`; }
  loadList();
}

// Draw the open card again, or read it again when a job ended since it was read.
function showCard() {
  if (state.cardStale) openVideo(state.videoId); else renderCard(state.card);
}

async function decide(action) {
  const card = state.card;                              // the decision belongs to the card on screen
  const body = { action, reviewer: $("#reviewer").value, mode: mode(),
    elapsed_ms: Math.round(performance.now() - state.startedAt), note: "" };
  if (action === "override") {
    body.override_verdict = $("#ov-verdict").value;
    body.note = $("#ov-note").value;
    if (!body.note.trim()) { $("#logged").textContent = "An override needs a note."; return; }
  }
  try {
    if (state.cardStale) {                              // a job ended since: the server compares with its newest verdict
      const now = await api(`/api/videos/${card.video_id}/card`);
      if (now.score?.verdict !== card.score?.verdict) {
        $("#logged").textContent = "Not logged: the AI result changed. Reload the card, then decide.";
        return;
      }
    }
    const r = await api(`/api/videos/${card.video_id}/decision`, {
      method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
    clearInterval(state.timerId);
    $("#logged").textContent = `Logged ${r.ts}: ${label(r.human_verdict)} in ${(r.elapsed_ms / 1000).toFixed(1)}s — ` +
      (r.agrees_with_ai ? "agrees with the AI." : `differs from the AI (${label(r.ai_verdict)}).`);
    main.querySelectorAll(".decision button").forEach((b) => (b.disabled = true));
    loadList();
  } catch (e) { $("#logged").textContent = `Not logged: ${e.message}`; }
}

// Evaluation has three parts: the blind manual review (human baseline), the locked ground truth
// (real results), and the results measured against it.
async function renderEval(runMissing = false) {
  state.evalTab ||= "manual";
  const tabs = { manual: "Manual review", reviews: "Reviews", truth: "Ground truth", results: "Results", prompts: "Prompts for this campaign" };
  main.innerHTML = `<nav class="subtabs" role="tablist">
      ${Object.entries(tabs).map(([k, v]) => `<button class="tab ${state.evalTab === k ? "active" : ""}" data-evaltab="${k}" role="tab">${v}</button>`).join("")}
    </nav><div id="eval-body"><p class="empty">Loading…</p></div>`;
  return { manual: renderManual, reviews: renderReviews, truth: renderTruth, results: renderResults,
    prompts: renderPrompts }[state.evalTab](runMissing);
}

// Which reviewers count as "Human" in Results: everyone (state.rvFilter null) or a chosen set.
function reviewerFilter(r) {
  if (!r.all.length) return "";
  const everyone = !state.rvFilter;
  return `<section class="panel rvfilter"><h3>Reviewers</h3>
    <div class="row" role="group" aria-label="Reviewers counted as Human">
      <button class="btn small ${everyone ? "" : "ghost"}" data-rvall aria-pressed="${everyone}">Everyone (${r.all.length})</button>
      ${r.all.map((n) => `<label class="rvpick"><input type="checkbox" data-rvpick="${esc(n)}"
        ${!everyone && r.selected.includes(n) ? "checked" : ""}> ${esc(n)}</label>`).join("")}</div>
    <p class="hint" style="margin:6px 0 0">${everyone ? "Every submitted reviewer counts as Human below. Tick names to compare only some."
      : `Human below = ${r.selected.map(esc).join(", ")}. The AI rows do not change.`}</p></section>`;
}

// The rule guard thresholds: editable per campaign, the config defaults until changed.
function thresholdPanel(th) {
  if (!th) return "";
  const v = th.values, d = th.defaults;
  const changed = Object.keys(d).some((k) => v[k] !== d[k]);
  const field = (k, name, unit) => `<label class="th-field">${name}
    <input type="number" min="0" step="any" id="th-${k}" value="${v[k]}" placeholder="${d[k]}">
    <span class="hint">${unit} · default ${d[k].toLocaleString()}</span></label>`;
  return `<section class="panel thresholds"><h3>Rule guard thresholds</h3>
    <div class="row">${field("min_hours", "Minimum hours since post", "hours")}${field("min_reach", "Minimum reach", "accounts")}
      <button class="btn small" id="th-save">Save</button>
      ${changed ? `<button class="btn ghost small" id="th-reset">Back to defaults</button>` : ""}</div>
    <p class="hint" style="margin:6px 0 0">A video under either one ends as defer to human, whatever the model said.
      Changing them re-applies the rules to the scores already made (no new model call), so the AI rows below update.
      ${changed ? "<b>Changed from the defaults for this campaign.</b>" : "Using the defaults."}</p>
    <p id="th-msg" class="msg"></p></section>`;
}

async function saveThresholds(reset) {
  const body = reset ? {} : { min_hours: $("#th-min_hours").value, min_reach: $("#th-min_reach").value };
  try { await api("/api/thresholds", { method: "PUT", body: JSON.stringify(body), headers: { "Content-Type": "application/json" } }); }
  catch (err) { $("#th-msg").textContent = err.message; return; }
  renderResults();
}

// The version whose answers fill the "P6" rows of the open evaluation (P6, P6.2, ...); keys stay "P6 ..." in the API.
let evalP = "P6";
const pname = (s) => String(s).replace(/\bP6(?![\w.])/g, evalP);

// A result row or column named after a prompt (P5 / P6) shows only once that prompt has scored something.
const shown = (name, has) => !/^P5/.test(name) || has.p5 ? !/^P6/.test(name) || has.p6 : false;

// Precision / recall / F1 / accuracy of the three methods; recall leads, since a missed winner costs most.
function classificationPanel(c, has) {
  const na = '<span class="na">not available</span>';
  const pc = (x) => (x == null ? na : `${Math.round(x * 100)}%`);
  const basis = evalBasis(c);
  const names = { [basis]: `Measured against the ${evalBasisName[basis]}` };
  const scopes = { all: "Every video each method decided", same: "Only the videos the reviewers decided (same items for all three)" };
  const table = (m) => `<div class="tablewrap"><table class="cls"><tr><th>Method</th><th>Recall</th><th>Precision</th><th>F1</th>
      <th title="Misleading when winners are rare">Accuracy ⚠</th><th title="true pos · false pos · missed winners · true neg">TP · FP · FN · TN</th><th>n</th></tr>
    ${Object.entries(scopes).map(([s, title]) => `<tr><td colspan="7" class="cls-scope">${title}</td></tr>
      ${Object.entries(m[s]).filter(([name]) => shown(name, has)).map(([name, x]) => `<tr><td>${esc(pname(name))}</td>
        <td class="num"><b>${pc(x.recall)}</b>${x.winners ? ` <span class="hint">${x.tp}/${x.winners}</span>` : ""}</td>
        <td class="num">${pc(x.precision)}${x.tp + x.fp ? ` <span class="hint">${x.tp}/${x.tp + x.fp}</span>` : ""}</td>
        <td class="num">${pc(x.f1)}</td><td class="num">${pc(x.accuracy)}</td>
        <td class="num">${x.n ? `${x.tp} · ${x.fp} · ${x.fn} · ${x.tn}` : na}</td><td class="num">${x.n}</td></tr>`).join("")}`).join("")}</table></div>`;
  return `<section class="panel"><h3>Precision, recall, F1</h3>
    <p style="font-size:13px">"Scale" is the positive class: a <b>winner</b> is a video the truth says to scale.
      An AI verdict other than SCALE (defer, flag) counts as don't scale, as for the reviewers.${has.p5 || has.p6
        ? ` ${[has.p5 && "P5", has.p6 && evalP].filter(Boolean).join(" and ")} ${has.p5 && has.p6 ? "are their" : "is its"} final
        verdict${has.p5 && has.p6 ? "s" : ""}, after the rule guard.` : ""}</p>
    ${Object.entries(names).map(([k, title]) => {
      const m = c[k];
      if (!m.videos) return `<h4>${title}</h4><p class="hint">Lock the ground truth first. (No video has a real CAC outcome yet either.)</p>`;
      return `<h4>${title}</h4>${table(m)}
        <p class="hint">${m.winners} winner${m.winners === 1 ? "" : "s"} among ${m.videos} video${m.videos === 1 ? "" : "s"} with a known result.
          ⚠ Accuracy: a method that never scales anything would score <b>${pc(m.never_scale_accuracy)}</b> here while catching no winner,
          so read it next to recall.</p>`;
    }).join("")}
    <p style="font-size:13px"><b>Recall</b>: of all the real winners, how many were caught (the main metric: a missed winner hurts most).
      <b>Precision</b>: of everything scaled, how much was actually good (the cost: wasted ad money).
      <b>F1</b>: balances the two in one number. <b>Accuracy</b>: of all decisions, how many were right.
      Human rows pool every reviewer's decisions.</p></section>`;
}

const STAGE_NAMES = { download: "Download video", preprocess: "Keyframes + transcript", analyse: "Visual analysis",
  score_p6: "P6 multimodal score", score_p5: "P5 text-only score (evaluation only)" };

// "4.0× faster" only when both times were measured; otherwise null and nothing is claimed.
function aiVsHuman({ end_to_end: ai, human }) {
  const x = ai.mean_s && human.mean_s ? human.mean_s / ai.mean_s : null;
  return x == null ? null : x >= 1 ? `${x.toFixed(1)}× faster` : `${(1 / x).toFixed(1)}× slower`;
}

function timingPanel(pt) {
  const e2e = pt.end_to_end, h = pt.human, faster = aiVsHuman(pt);
  const t = (x) => (x == null ? `<span class="na">${NA}</span>` : dur(x));
  return `<section class="panel"><h3>Pipeline time</h3>
    <div class="stat"><div><b>${t(e2e.mean_s)}</b> per video, AI pipeline<br><span style="font-size:13px">mean of ${e2e.n} timed
        video${e2e.n === 1 ? "" : "s"} · median ${t(e2e.median_s)} · ${t(e2e.total_s)} in all</span></div>
      <div><b>${t(h.mean_s)}</b> per video, blind human review<br><span style="font-size:13px">${h.n
        ? `mean of ${h.n} decision${h.n === 1 ? "" : "s"} · median ${t(h.median_s)}` : "no submitted review with minutes yet"}</span></div>
      ${faster ? `<div><b>${faster}</b><br>
        <span style="font-size:13px">AI vs human, mean per video</span></div>` : ""}</div>
    <div class="tablewrap"><table><tr><th>Stage</th><th>Videos timed</th><th>Mean</th><th>Median</th><th>Total</th></tr>
      ${Object.entries(pt.stages).filter(([, s]) => s.n).map(([k, s]) => `<tr><td>${esc(pname(STAGE_NAMES[k] || k))}</td><td class="num">${s.n}</td>
        <td class="num">${t(s.mean_s)}</td><td class="num">${t(s.median_s)}</td><td class="num">${t(s.total_s)}</td></tr>`).join("")}
      ${e2e.n ? `<tr><td><b>End to end</b> <span class="hint">(download + keyframes + vision + ${esc(evalP)})</span></td><td class="num">${e2e.n}</td>
        <td class="num"><b>${t(e2e.mean_s)}</b></td><td class="num">${t(e2e.median_s)}</td><td class="num">${t(e2e.total_s)}</td></tr>` : ""}</table></div>
    ${Object.keys(pt.per_video).length ? `<p class="hint">Per video: ${Object.entries(pt.per_video).map(([v, s]) =>
      `${esc(v)} ${t(s)}`).join(" · ")}</p>` : ""}
    <p style="font-size:13px">Wall-clock seconds each step took the last time it actually ran for a video (cached steps
      keep their earlier time); downloads count only for videos fetched from a URL. Videos processed before timing was added
      show no time until they are re-run (Regenerate dataset, or upload a new clip). Human time is the blind reviewers'
      minutes spent per video.</p></section>`;
}

// The evaluation of every child session of a parent, and the mean across them.
// opts {admin, cid, source, source_is_run}: an admin gets a checkbox per run (never on run 001 of an auto-created
// parent) and the bulk bar; everyone sees the runs removed from the collection.
function collectionDashboard(r, opts = {}) {
  const bj = opts.bulkJob ?? (typeof state !== "undefined" ? state.coll?.bulkJob : null);
  if (bj && typeof collBulkDashboard === "function") return `<section class="panel">${collBulkDashboard(r, bj, opts)}</section>`;
  const na = '<span class="na">not available</span>';
  const pc = (x) => (x == null ? na : `${Math.round(x * 100)}%`);
  // CAC first; only when no run has a real CAC outcome is the whole dashboard measured against the expected verdict
  const aggs = Object.values(r.aggregate);
  const basis = !aggs.some((m) => m.cac_outcome?.runs) && aggs.some((m) => m.expected_verdict?.runs) ? "expected_verdict" : "cac_outcome";
  const byLabel = basis === "expected_verdict", versus = byLabel ? "expected verdict" : "CAC outcome";
  // one tile per prompt: "P6.2 multimodal, after rule guard" and "..., model verdict" belong to the same one
  const prompts = {};
  for (const [name, m] of Object.entries(r.aggregate)) {
    const [prompt, kind = ""] = name.split(/, (?=[^,]*$)/);
    (prompts[prompt] ||= []).push({ kind, m: m[basis] });
  }
  const over = (m) => `mean of ${plural(m.runs, "run")}${m.runs > 1 && m.min_accuracy != null ? `, from ${pc(m.min_accuracy)} to ${pc(m.max_accuracy)}` : ""}`;
  const count = Object.keys(prompts).length, size = count === 1 ? "t-12" : count === 2 || count === 4 ? "t-6" : "t-4";
  const tiles = Object.entries(prompts).map(([prompt, kinds]) => {
    const top = kinds.find((x) => x.kind === "after rule guard") || kinds[0];
    return `<section class="panel tile ${size}"><h3 class="tile-name">${esc(prompt)}</h3>
      <div class="tile-pair"><div><p class="tile-value">${pc(top.m.mean_accuracy)}</p><p class="tile-note">Accuracy vs ${versus}${top.m.runs ? `<br>${over(top.m)}` : ""}</p></div>
        <div><p class="tile-value">${pc(top.m.mean_recall)}</p><p class="tile-note">Recall: winners caught${top.m.mean_recall != null ? "<br>mean of the runs with a winner" : ""}</p></div></div>
      <p class="tile-note">${top.m.runs ? `${top.kind ? `Verdicts ${esc(top.kind)}.` : ""}${kinds.filter((x) => x !== top && x.m.runs).map((x) =>
        ` ${esc(x.kind[0].toUpperCase() + x.kind.slice(1))} alone: accuracy ${pc(x.m.mean_accuracy)} (${over(x.m)}), recall ${pc(x.m.mean_recall)}.`).join("")}`
        : byLabel ? "No run has both a score from this prompt and an expected verdict yet." : "No run has both a score from this prompt and a real CAC outcome yet."}</p></section>`;
  }).join("");
  const cellAcc = (a) => (a && a.n ? `${pc(a.accuracy)} <span class="hint">${a.correct}/${a.n}</span>` : na);
  const names = Object.keys(r.aggregate);
  const sel = opts.admin ? r.runs.filter((x) => !isSourceRun(x.id, opts)).map((x) => x.id) : [];
  const box = (x) => (opts.admin ? `<td>${runCheckbox(opts.cid, x.id, opts)}</td>` : "");
  return `<h4>${esc(r.name)}: ${r.evaluated} of ${r.runs.length} runs evaluated${r.failed ? `, ${r.failed} failed` : ""}</h4>
    ${byLabel ? `<p class="hint">No run has a real CAC outcome yet, so these results are measured against the expected verdict in the ground truth.</p>` : ""}
    ${tiles && r.runs.length ? `<div class="bento">${tiles}</div>` : ""}
    <section class="panel"><h3>Runs</h3>
    ${r.removed_count || r.removed_runs?.length ? removedRunsBlock(r) : ""}
    ${opts.admin ? selectAllBox(opts.cid, sel) : ""}
    ${r.runs.length ? `<div class="tablewrap"><table><tr>${opts.admin ? '<th><span class="sr">Select</span></th>' : ""}<th>Run</th><th>Prompt · model</th><th>Scored</th>${names.map((n) => `<th>${esc(n)}</th>`).join("")}<th></th></tr>
      ${r.runs.map((x) => `<tr>${box(x)}<td>${esc(x.name ?? x.id)}</td><td>${x.run ? `<b>${esc(x.run.prompt_id)}</b> · ${esc(x.run.provider)} / ${esc(x.run.model)}${x.run.status && x.run.status !== "done" ? ` <span class="hint">${esc(x.run.status)}</span>` : ""}` : esc(x.llm?.model ?? x.llm?.provider ?? "not available")}${x.mixed
          ? ` <span class="chip mixed" title="Resumed on another provider with the same model id">mixed${x.providers?.length ? `: ${x.providers.map(esc).join(" + ")}` : ""}</span>` : ""}${
          opts.admin && x.run?.status === "partial" ? ' <a class="chip stopped" href="#/stopped">Stopped</a>' : ""}</td>
        ${x.error ? `<td colspan="${names.length + 1}" class="bad">${esc(x.error)}</td>`
          : `<td class="num">${x.scored ?? na} / ${x.videos ?? na}</td>${names.map((n) => `<td class="num">${cellAcc(byLabel ? x.verdict_accuracy[n] : x.verdict_accuracy[n]?.cac)}</td>`).join("")}`}
        <td><button class="btn ghost small" data-open-session="${esc(x.id)}" data-then="eval">Open</button></td></tr>`).join("")}</table></div>
      <p class="hint">${byLabel ? `Accuracy against the expected verdict in the ground truth. "Not available" means that run has no scored video with an expected verdict.`
        : `Accuracy against the real CAC outcome (CAC vs target CAC). "Not available" means that run has no scored video with a real outcome.`} Averages skip those runs, never count them as 0.</p>
      ${collByLlm(r, basis)}`
      : `<p class="hint">This collection has no runs.</p>`}
    ${opts.admin ? bulkBar(opts.cid) : ""}</section>`;
}

// The per provider / model comparison (aggregate_by_llm). Mixed runs span providers, so the server leaves them out of it;
// they are named here and still count in the per-prompt means above. Shown only when there is something to compare.
function collByLlm(r, basis = "cac_outcome") {
  const by = r.aggregate_by_llm || {}, mixed = r.mixed_runs || [];
  if (Object.keys(by).length < 2 && !mixed.length) return "";
  const pc = (x) => (x == null ? '<span class="na">not available</span>' : `${Math.round(x * 100)}%`);
  const rows = Object.entries(by).flatMap(([llm, agg]) => Object.entries(agg).map(([name, m]) => `<tr><td>${esc(llm)}</td><td>${esc(name)}</td>
    <td class="num">${m[basis]?.runs ? `<b>${pc(m[basis].mean_accuracy)}</b> <span class="hint">${plural(m[basis].runs, "run")}</span>` : '<span class="na">not available</span>'}</td>
    <td class="num">${pc(m[basis]?.mean_recall)}</td></tr>`)).join("");
  const name = (id) => esc(r.runs.find((x) => x.id === id)?.name ?? id);
  return `<h4>By provider / model</h4>${rows ? `<div class="tablewrap"><table><tr><th>Provider / model</th><th>Prompt</th><th>Accuracy vs ${basis === "expected_verdict" ? "expected verdict" : "CAC outcome"}</th><th>Recall</th></tr>${rows}</table></div>` : '<p class="hint">No unmixed run to compare.</p>'}
    ${mixed.length ? `<p class="hint">${plural(mixed.length, "mixed run")} (${mixed.map(name).join(", ")}) left out of this comparison: each spans more than one provider.</p>` : ""}`;
}

// Every run's submitted reviews per video; identical calls from all reviewers show once.
function collectionReviews(rv) {
  const labels = rv.columns;                       // the server orders them (runs numerically)
  const one = (c) => `<span class="chip ${esc(c.decision)}">${esc(CALL[c.decision] || label(c.decision))}</span>
    ${c.reason ? `<div class="cap rv-reason">${esc(c.reason)}</div>` : ""}`;
  const runsOf = (c) => (c.runs?.length > 1 ? `<div class="cap">${c.count}× · runs ${c.runs.map(esc).join(", ")}</div>`
    : c.runs?.length ? `<div class="cap">run ${esc(c.runs[0])}</div>` : "");
  // unique mode: one cell per reviewer, their distinct calls stacked, each with the runs it came from
  const cell = (c) => !c ? '<span class="na">—</span>'
    : c.variants ? c.variants.map((x) => `<div>${one(x)}${runsOf(x)}</div>`).join("") : one(c);
  const errs = rv.runs.filter((x) => x.error);
  return `<section class="panel"><h3>Reviews · all runs of ${esc(rv.name)}</h3>
    <label class="hint"><input type="checkbox" id="coll-unique" ${rv.unique ? "checked" : ""}> Unique reviews only
      (the same reviewer's identical call, repeated across runs, shows once)</label>
    ${errs.map((x) => `<p class="bad">${esc(x.name ?? x.id)}: ${esc(x.error)}</p>`).join("")}
    ${labels.length ? `<div class="fwrap"><table class="rv rv-grid"><tr><th>Video</th>${labels.map((l) => `<th>${esc(l)}</th>`).join("")}<th>Agreement</th></tr>
      ${rv.videos.map((v) => `<tr><td>${esc(v.video_id)}<div class="cap">@${esc(v.creator || "—")} · ${esc((v.caption || "").slice(0, 60))}</div></td>
        ${v.merged ? `<td colspan="${labels.length}">${cell(v.merged)}
            <div class="cap">same call from ${v.merged.count} reviews: ${v.merged.reviewers.map(esc).join(", ")}</div></td>`
          : labels.map((l) => `<td>${cell(v.calls[l])}</td>`).join("")}
        <td>${v.agreement === "agree" ? '<span class="chip SCALE">Agree</span>' : v.agreement === "split" ? '<span class="chip DEFER_TO_HUMAN">Split</span>' : '<span class="na">—</span>'}</td></tr>`).join("")}
    </table></div><p class="hint">Submitted reviews only; drafts stay hidden.${rv.agreement.n ? ` Agree on ${rv.agreement.agree} of ${rv.agreement.n} videos with 2 or more reviews.` : ""}</p>`
      : "<p>No submitted review in any run yet.</p>"}</section>`;
}

async function renderResults(runMissing = false) {
  const body = $("#eval-body");
  body.innerHTML = `<p class="empty">${runMissing ? "Running pipeline on unscored videos…" : "Loading…"}</p>`;
  let e;
  const who = state.rvFilter ? [...state.rvFilter].map((n) => `&reviewer=${encodeURIComponent(n)}`).join("") : "";
  try { e = await api(`/api/evaluate?run_missing=${runMissing}${who}`); }       // the session's own run prompt (server default)
  catch (err) { body.innerHTML = `<p class="empty">Error: ${esc(err.message)}</p>`; return; }
  evalP = e.prompt || "P6";
  const ds = await api("/api/dataset").catch(() => ({ id: null, files: [] }));
  const th = ds.id == null ? null : await api("/api/thresholds").catch(() => null);
  const has = { p5: e.videos.some((v) => v.p5_model || v.p5_final), p6: e.videos.some((v) => v.p6_model || v.p6_final) };
  const gtLocked = ds.files.includes("ground_truth.csv"), media = ds.files.includes("ground_truth_media.csv");
  const keyPanel = `<section class="panel"><h3>Answer keys</h3>
    ${ds.id == null ? "<p>Open a campaign in the Dataset tab first.</p>" : `
    <p>Ground truth: ${gtLocked ? "<b>locked</b>, results below are measured against it"
      : 'not locked yet. Fill in and lock it under <button class="linkish" data-evaltab="truth">Ground truth</button>.'}<br>
      Expected vision features (<code>ground_truth_media.csv</code>, optional): ${media ? "loaded" : "not loaded"}.
      Both are only read here, never by the scoring steps.</p>
    <div class="row"><input type="file" id="ak-files" accept=".csv,text/csv" aria-label="ground_truth_media.csv">
      <button class="btn ghost small" id="ak-upload">Add ground_truth_media.csv</button></div>
    <p id="ak-msg" class="msg"></p>`}</section>`;
  const sid = ds.id == null ? null : encodeURIComponent(ds.id);
  const exportPanel = sid == null ? "" : `<section class="panel"><h3>Export</h3>
    <p class="hint" style="margin-top:0">Hand the prompt pack to another AI to improve P6: it holds the brief and constraints,
      the current P6, this evaluation, and per video the exact input, the model's answer, human decisions
      and the real outcome (misses first).${gtLocked ? "" : " <b>Lock ground truth first</b>, or the pack has no outcomes to learn from."}</p>
    <div class="row">
      <a class="btn small" href="/api/sessions/${sid}/prompt-pack" data-download>Download prompt pack for AI (.md)</a>
      <a class="btn ghost small" href="/api/sessions/${sid}/export" data-download>Download results (.zip)</a>
      <a class="btn ghost small" href="/api/sessions/${sid}/export?media=true" data-download title="Adds clips, audio, keyframes and recap videos (can be large)">Results + media (.zip)</a>
      ${isAdminUser() ? `<a class="btn ghost small" href="#/reports?session=${sid}">Open in Reports</a>` : ""}
    </div></section>`;
  const na = `<span class="na">${NA}</span>`;
  const text = (v) => (v == null || v === "" ? na : esc(label(v)));
  const cell = (got, exp) => `<td class="${got == null || exp == null || !gtLocked ? "" : got === exp ? "ok" : "bad"}">${text(got)}</td>`;
  const t = e.reviewer_timing;
  const accCell = (a) => `<td class="num">${a.n ? `${a.correct} / ${a.n} · ${(a.accuracy * 100).toFixed(0)}%` : na}</td>`;
  const basis = evalBasis(e.classification);
  const basisCap = evalBasisName[basis][0].toUpperCase() + evalBasisName[basis].slice(1);
  // the three facts first: the run's own prompt after the rule guard, and no accuracy number before the lock
  const own = e.classification[basis].all["P6 multimodal"], pt = e.pipeline_timing, faster = aiVsHuman(pt);
  const judged = gtLocked && own.n > 0;
  const blank = ds.id == null ? "Open a campaign in the Dataset tab first."
    : !gtLocked ? 'Shown once the <button class="linkish" data-evaltab="truth">ground truth</button> is locked.'
    : `No video scored with ${esc(evalP)} has a known result yet.`;
  const basisNote = `<p class="tile-note">${esc(evalP)} after the rule guard, against the ${evalBasisName[basis]}</p>`;
  const timeHalf = (x, who, of) => `<div><p class="tile-value">${x.mean_s == null ? na : dur(x.mean_s)}</p>
    <p class="tile-note">${who}<br>${of}</p></div>`;
  const tiles = `<div class="bento">
    <section class="panel tile t-4"><h3 class="tile-name">Recall: winners caught</h3>
      <p class="tile-value">${judged && own.recall != null ? `${Math.round(own.recall * 100)}%` : na}</p>
      <p class="tile-note">${!judged ? blank : own.winners ? `${own.tp} of ${plural(own.winners, "winner")}` : `No winner among ${plural(own.n, "judged video")}`}</p>${basisNote}</section>
    <section class="panel tile t-4"><h3 class="tile-name">False SCALE: budget on a loser</h3>
      <p class="tile-value">${judged ? own.fp : na}</p>
      <p class="tile-note">${!judged ? blank : `${own.tp + own.fp ? `of ${plural(own.tp + own.fp, "video")} it scaled` : "It scaled no video"}, ${own.n} judged`}</p>${basisNote}</section>
    <section class="panel tile t-4"><h3 class="tile-name">Time per video: AI and human</h3>
      <div class="tile-pair">${timeHalf(pt.end_to_end, "AI pipeline", pt.end_to_end.n ? `mean of ${plural(pt.end_to_end.n, "timed video")}` : "no timed video yet")}
        ${timeHalf(pt.human, "Blind human review", pt.human.n ? `mean of ${plural(pt.human.n, "decision")}` : "no submitted review with minutes yet")}</div>
      ${faster ? `<p class="tile-note">The AI is <b>${faster}</b>, mean per video</p>` : ""}</section></div>`;
  const manualPanel = `<section class="panel"><h3>Manual review vs AI</h3>
    ${e.manual_review.length ? `<div class="tablewrap"><table><tr><th>Reviewer</th><th>Videos</th><th>Measured against</th><th>Human (blind)</th>
        ${has.p5 ? "<th>P5 final</th>" : ""}${has.p6 ? `<th>${esc(evalP)} final</th>` : ""}<th>Minutes / video</th></tr>
      ${e.manual_review.map((m) => `<tr>
        <td><b>${esc(m.reviewer)}</b></td><td class="num">${m.videos}</td>
        <td>${esc(basisCap)}</td>${accCell(m[basis].human)}${has.p5 ? accCell(m[basis].p5_final) : ""}${has.p6 ? accCell(m[basis].p6_final) : ""}
        <td class="num">${m.mean_minutes ?? na}${m.total_minutes != null ? `<br><span class="hint">${m.total_minutes} total</span>` : ""}</td></tr>`).join("")}</table></div>
      <p style="font-size:13px">Scored on exactly the videos each reviewer decided, so human and AI are judged on the same set.
        Reviewers choose only scale / don't scale, so every AI verdict other than SCALE (defer, flag) counts as don't scale.
        ${basis === "cac_outcome" ? "<b>Real CAC outcome</b>: scale when the video performed well after scaling (CAC ≤ target), don't scale when it did not; videos never scaled are left out."
          : "<b>Expected verdict</b>: the ground truth's verdict (no video has a real CAC outcome yet)."}</p>`
    : `<p>No submitted manual review yet. Fill one in under <button class="linkish" data-evaltab="manual">Manual review</button>.</p>`}</section>`;
  const accRows = Object.entries(e.verdict_accuracy).filter(([k]) => shown(k, has));
  const pi = e.prompt_info || {};
  const methodsPanel = `<section class="panel"><h3>Methods evaluated</h3>
    <p style="font-size:13px;margin:0"><b>Human (blind)</b> · <b>P5 text-only</b> · <b>${esc(evalP)} multimodal</b>
      <span class="hint">on ${e.mixed ? esc((e.providers || []).join(" + ") || "not available") : esc(e.llm?.provider || "")} / ${esc(e.llm?.model || "no model")}</span>${e.mixed
        ? ` <span class="chip mixed" title="Resumed on another provider with the same model id: the per-video table says who scored each video">mixed run</span>` : ""}<br>
      <span class="hint">${esc(evalP)}: ${pi.scored ?? "?"} of ${pi.videos ?? "?"} videos scored${pi.other_text ? `, ${pi.other_text} from a different text under this id (re-score)` : ""}${
        pi.active && pi.active !== evalP ? ` · this session's run used ${esc(evalP)}; the active (adopted) prompt is ${esc(pi.active)}` : ""}.</span></p></section>`;
  body.innerHTML = tiles + methodsPanel + reviewerFilter(e.reviewers) + classificationPanel(e.classification, has) + manualPanel + `
    <section class="panel"><h3>Verdict accuracy vs ground truth</h3>
      ${accRows.length && !gtLocked ? "<p>Shown once the ground truth is locked.</p>" : accRows.length ? `<div class="tablewrap"><table><tr><th rowspan="2">Prompt</th><th colspan="3">Measured against the ${evalBasisName[basis]}</th></tr>
        <tr><th>Recall</th><th>Correct</th><th>Accuracy</th></tr>
      ${accRows.map(([k, v]) => `<tr><td>${esc(pname(k))}</td>${[basis === "cac_outcome" ? v.cac || { n: 0 } : v].map((a) => `<td class="num"><b>${a.recall == null ? na
          : (a.recall * 100).toFixed(0) + "%"}</b>${a.winners ? ` <span class="hint">${a.tp}/${a.winners}</span>` : ""}</td>
        <td class="num">${a.n ? `${a.correct} / ${a.n}` : na}</td>
        <td class="num">${a.accuracy == null ? na : (a.accuracy * 100).toFixed(0) + "%"}</td>`).join("")}</tr>`).join("")}</table></div>
      <p style="font-size:13px"><b>Recall</b>: of the real winners (truth says scale), how many the prompt scaled.
        A verdict of defer or flag on a winner counts as missed.</p>
      <p style="font-size:13px">${basis === "cac_outcome"
        ? `<b>Real CAC outcome</b>: right when the verdict matches what the real CAC showed after scaling
        (CAC ≤ target = scale). Only scale / don't scale is compared, so defer and flag count as don't scale; videos never
        scaled have no CAC outcome and are left out.`
        : `<b>Expected verdict</b>: used because no video has a real CAC outcome yet; once one does, this table switches to it.`}</p>
      <p style="font-size:13px">${[has.p5 && "P5 is compared with <code>ground_truth.csv</code>",
        has.p6 && `${esc(evalP)} with the multimodal key in <code>ground_truth_media.csv</code>`].filter(Boolean).join("; ")}.
        "After rule guard" applies the ${th ? `${th.values.min_hours}h / ${th.values.min_reach.toLocaleString()} reach` : "hours / reach"} / missing-metric rules in code.</p>`
      : "<p>No video has been scored yet.</p>"}
      <button class="btn ghost small" id="eval-run">Score any unprocessed videos</button></section>
    <section class="panel"><h3>Per video</h3>
      <div class="tablewrap"><table><tr><th>Video</th><th>Scenario</th><th>Expected (text / multimodal)</th>
        ${has.p5 ? "<th>P5 model</th><th>P5 final</th>" : ""}
        ${has.p6 ? `<th>${esc(evalP)} model</th><th>${esc(evalP)} final</th><th>${esc(evalP)} reasons citing time</th>` : ""}${e.mixed ? "<th>Scored on</th>" : ""}<th>Human (blind)</th></tr>
      ${e.videos.map((v) => `<tr><td>${esc(v.video_id)}</td><td>${text(v.scenario)}</td>
        <td>${text(v.expected)} / ${text(v.expected_multimodal)}</td>
        ${has.p5 ? cell(v.p5_model, v.expected) + cell(v.p5_final, v.expected) : ""}
        ${has.p6 ? `${cell(v.p6_model, v.expected_multimodal)}${cell(v.p6_final, v.expected_multimodal)}
        <td class="num">${text(v.p6_reasons_citing_time)}</td>` : ""}
        ${e.mixed ? `<td>${v.provider ? esc(v.provider) : '<span class="na">not available</span>'}</td>` : ""}
        <td>${Object.entries(v.manual).map(([who, d]) => `<span class="${v.expected_scale == null ? "" : d === v.expected_scale ? "ok-text" : "bad-text"}"
          title="${esc(who)}">${esc(label(d))}</span>`).join("<br>") || na}</td></tr>`).join("")}</table></div></section>
    <section class="panel"><h3>Content features vs ground truth</h3>
      ${!gtLocked ? "<p>Shown once the ground truth is locked.</p>" : !Object.keys(e.feature_accuracy).length ? `<p>${na}</p>` : `<div class="tablewrap"><table><tr><th>Feature</th><th>Correct</th><th>Misses (got → expected)</th></tr>
      ${Object.entries(e.feature_accuracy).map(([k, v]) => `<tr><td>${esc(label(k))}</td><td class="num">${v.correct} / ${v.n}</td>
        <td>${e.videos.filter((x) => x.features[k] && !x.features[k].ok).map((x) =>
          `${esc(x.video_id)}: ${esc(x.features[k].got ?? "none")} → ${esc(x.features[k].expected ?? "none")}`).join("; ") || "none"}</td></tr>`).join("")}</table></div>`}</section>
    ${timingPanel(e.pipeline_timing)}
    <section class="panel"><h3>Reviewer decision time</h3>
      <div class="stat">${["card", "text", "card_before"].filter((m) => m !== "card_before" || t[m]?.decisions).map((m) => `<div><b>${t[m].median_s == null ? na : t[m].median_s + "s"}</b>
        median, ${{ card: "with the card", text: "text only", card_before: "with the previous card design" }[m]}<br><span style="font-size:13px">${t[m].decisions ? `${plural(t[m].decisions, "decision")} ·
        mean ${t[m].mean_s == null ? na : `${t[m].mean_s}s`} · agreed with AI ${t[m].agreed_with_ai}/${t[m].decisions}` : "no decision logged in this mode"}</span></div>`).join("")}</div>
      <p style="font-size:13px">Timed from the moment a video's view is shown until a decision is logged.
        Switch the mode toggle in the header to collect both conditions.${t.card_before?.decisions ? " Times from the previous card design are kept apart: that layout was different." : ""}</p></section>` + exportPanel + thresholdPanel(th) + keyPanel;
}

// ------------------------------------------------------------------ bulk run (admin, FEAT-018)
// One job over several sessions with one fixed (prompt, provider, model, mode). It sits at the top of a parent's
// Dashboard (the parent's runs are ticked first) but any saved session can be picked. Preview (GET /api/bulk/plan)
// makes no model call; Start stays disabled until the preview of the CURRENT settings has no blocking issue, and a
// paid provider needs the confirm box ticked before confirm:true is sent. The model chosen here never changes any
// session's own model (no PUT /api/llm), and no session is opened: the open session stays as it was.
state.br = null;
const BR_MODES = { full: "Full: vision + scoring, one new run per session", score_only: "Score-only: cached features, no session copies" };
const BR_ACTION = { first: "first run", resume: "resume its run", child: "new child run", score_only: "score only" };
const brNa = (x) => (x == null || x === "" ? `<span class="na">${NA}</span>` : esc(x));
const brPct = (x) => (x == null ? `<span class="na">${NA}</span>` : `${Math.round(x * 100)}%`);
const brIds = (b) => b.sessions.filter((x) => b.sel.has(x.id)).map((x) => x.id);
const brKey = (b) => JSON.stringify([[...b.sel].sort(), b.prompt, b.provider, b.model, b.mode]);
const brProviderOk = (p) => !!(p && p.configured && !p.missing_sdk);
const brStatus = (s) => `<span class="chip ${s === "done" ? "SCALE" : s === "partial" ? "DEFER_TO_HUMAN"
  : s === "error" ? "DO_NOT_SCALE" : "muted"}">${esc(s || NA)}</span>`;
const brCanStart = (b) => !!(b?.plan && b.planKey === brKey(b) && b.plan.can_start && !state.job?.running
  && (!b.plan.confirm_required || b.confirmed));

function brDefaultModel(info, pid) {
  if (pid === info.default.provider) return info.default.model || "";
  return info.providers.find((x) => x.id === pid)?.default_model || "";
}

async function renderBulkPanel(cid, runIds) {
  const box = $("#br-panel");
  if (!box || !isAdminUser()) return;
  let sessions, pl, info, jobList, job;
  try {
    [sessions, pl, info, jobList, job] = await Promise.all([api("/api/sessions"), api("/api/prompts"), api("/api/llm"),
      api("/api/bulk"), api("/api/pipeline/status").catch(() => null)]);
  } catch (e) { box.innerHTML = `<h4>Bulk run</h4><p class="msg err">Not available: ${esc(e.message)}</p>`; return; }
  if ($("#br-panel") !== box) return;                         // navigated away meanwhile
  if (job) state.job = job;
  const prompts = pl.versions.filter((v) => v.id !== pl.baseline);           // P5 is the fixed baseline, never bulk-run
  if (!state.br || state.br.cid !== cid) {
    const def = info.providers.find((x) => x.id === info.default.provider);
    const pid = brProviderOk(def) ? def.id : (info.providers.find(brProviderOk)?.id || info.default.provider);
    state.br = { cid, sel: new Set(runIds), mode: "full", provider: pid, model: brDefaultModel(info, pid),
      prompt: prompts.some((v) => v.id === pl.system_default) ? pl.system_default : prompts[0]?.id || "",
      plan: null, planKey: null, confirmed: false, jobId: null, detailJob: null, resumeAsk: null, filterColl: true };
  }
  const b = state.br;
  Object.assign(b, { sessions, prompts, info, jobs: jobList });
  for (const x of sessions) state.sessionNames[x.id] = x.name;
  b.sel = new Set([...b.sel].filter((id) => sessions.some((x) => x.id === id)));
  if (!prompts.some((v) => v.id === b.prompt)) b.prompt = prompts[0]?.id || "";
  // this parent's runs first, then every other session
  const order = (x) => (runIds.includes(x.id) ? 0 : 1);
  b.sessions = [...sessions].sort((x, y) => order(x) - order(y));
  b.runIds = runIds;
  box.innerHTML = brForm(b) + `<div id="br-plan">${brPlanHtml(b)}</div>
    <h4>Recent bulk jobs</h4><div id="br-jobs">${brJobsHtml(b)}</div><div id="br-detail"></div>`;
  brModels(b.provider);
  if (b.jobId) brOpenJob(b.jobId);
  if (state.job?.running) { updateJobBanner(state.job); brPoll(); }
  const own = brOwnJob(jobList, runIds), coll = state.coll;
  if (own && coll?.cid === cid && coll.tab !== "reviews" && !coll.bulkJob && !coll.showRuns) {
    const msg = $("#coll-msg"), text = "Loading the results of this collection's bulk run…";
    if (msg) msg.textContent = text;
    await brSelectBulkKpis(own.job_id, null, false);
    if (msg && msg.textContent === text) msg.textContent = "";
  }
}

function brForm(b) {
  const busy = state.job?.running ? "disabled" : "";
  const sess = (x) => `<label class="br-sess"><input type="checkbox" data-br-sel="${esc(x.id)}" ${b.sel.has(x.id) ? "checked" : ""}>
    <b>${esc(x.name)}</b> <span class="hint">${b.runIds.includes(x.id) ? "this parent · " : x.collection?.name ? `${esc(x.collection.name)} · ` : ""}${plural(x.videos_in_form || 0, "video")} ·
    ${x.scored ?? 0} scored${x.generated ? "" : " · draft"}</span></label>`;
  return `<h4>Bulk run <span class="chip admin">admin</span></h4>
    <p class="hint">One job over several sessions, one after the other, with one prompt and model. Full makes a new run per
      session (vision + scoring); score-only scores each session's cached vision features and copies nothing.
      Preview makes no model call.</p>
    <div class="row br-selbar"><b>Sessions</b> <span class="hint" id="br-count">${b.sel.size} selected</span>
      <button class="btn ghost small" id="br-sel-coll">This parent's runs</button>
      <button class="btn ghost small" id="br-sel-all">All</button>
      <button class="btn ghost small" id="br-sel-none">None</button></div>
    <div class="br-sessions" role="group" aria-label="Sessions for the bulk run">${b.sessions.length ? b.sessions.map(sess).join("")
      : '<p class="hint">No saved sessions.</p>'}</div>
    <div class="row llm br-settings">
      <label>Prompt <select id="br-prompt">${b.prompts.map((v) => `<option value="${esc(v.id)}" ${v.id === b.prompt ? "selected" : ""}>${esc(v.id)}${v.builtin ? " (built in)" : ""}${v.is_production ? " · production" : ""}</option>`).join("")}</select></label>
      <label>LLM provider <select id="br-provider">${b.info.providers.map((x) => `<option value="${esc(x.id)}"
        ${x.id === b.provider ? "selected" : ""} title="${esc(llmReason(x))}">${esc(x.label)}${brProviderOk(x) ? "" : " (not set up)"}</option>`).join("")}</select></label>
      <label>Model <input id="br-model" list="br-models" autocomplete="off" value="${esc(b.model)}" placeholder="loading…"></label>
      <datalist id="br-models"></datalist>
      <fieldset class="mode" aria-label="Bulk mode">${Object.entries(BR_MODES).map(([k, t]) =>
        `<label title="${esc(t)}"><input type="radio" name="br-mode" value="${k}" ${b.mode === k ? "checked" : ""}> ${k === "full" ? "Full" : "Score-only"}</label>`).join("")}</fieldset>
    </div>
    <p class="hint"><span id="br-mode-hint">${esc(BR_MODES[b.mode])}.</span> <span id="br-model-msg"></span></p>
    <div class="row"><button class="btn ghost" id="br-preview" ${busy}>Preview</button>
      <span class="msg" id="br-msg"></span></div>`;
}

function brPlanHtml(b) {
  const p = b.plan;
  if (!p) return '<p class="hint">Preview shows the model calls, what happens to each session and anything that blocks the job. Start unlocks after a preview with no blocking issue.</p>';
  const stale = b.planKey !== brKey(b);
  const name = (sid, x) => esc(x?.name || sessionName(sid));
  const rows = p.sessions.map((x) => `<tr><td>${name(x.session_id, x)}<div class="cap"><code>${esc(x.session_id)}</code></div></td>
    <td class="num">${x.videos ?? `<span class="na">${NA}</span>`}</td><td>${esc(BR_ACTION[x.action] || x.action)}${x.run?.n ? ` <span class="hint">(run ${String(x.run.n).padStart(3, "0")})</span>` : ""}</td>
    <td class="num">${x.vision_calls ?? `<span class="na">${NA}</span>`}</td><td class="num">${x.scoring_calls ?? `<span class="na">${NA}</span>`}</td>
    <td>${x.vision_reused == null ? `<span class="na">${NA}</span>` : x.vision_reused ? "yes" : "no"}</td>
    <td class="num">${x.disk_bytes == null ? `<span class="na">${NA}</span>` : x.disk_bytes ? fmtBytes(x.disk_bytes) : "none"}</td>
    <td>${x.missing_features?.length ? `<span class="bad">${x.missing_features.map(esc).join(", ")}</span>` : x.action === "score_only" ? "none" : "—"}</td></tr>`).join("");
  const blocking = p.blocking?.length ? `<div class="banner danger"><b>Blocking:</b><ul>${p.blocking.map((x) =>
    `<li>${esc(x.message)}${x.code === "missing_features" ? " (run the full pipeline on them first, or pick Full)" : ""}</li>`).join("")}</ul></div>` : "";
  const confirm = p.confirm_required && p.can_start ? `<label class="br-confirm"><input type="checkbox" id="br-confirm" ${b.confirmed ? "checked" : ""} ${stale ? "disabled" : ""}>
    I confirm this paid run on ${esc(p.settings.provider)}: about ${p.calls.total} billed model calls.</label>` : "";
  return `${stale ? '<p class="banner warn">The settings changed since this preview: preview again before starting.</p>' : ""}
    <table class="br-calls"><tr><th>Model calls</th><th>Vision</th><th>Scoring</th><th>Total</th><th>Disk (new copies)</th><th>Runs on</th></tr>
      <tr><td>${esc(p.settings.prompt_id)} · ${esc(p.settings.provider)} / ${brNa(p.settings.model)} · ${esc(p.settings.mode === "full" ? "Full" : "Score-only")}</td>
        <td class="num">${p.calls.vision}</td><td class="num">${p.calls.scoring}</td><td class="num"><b>${p.calls.total}</b></td>
        <td class="num">${p.disk_bytes ? fmtBytes(p.disk_bytes) : "none"}</td>
        <td>${p.execution_mode === "local_machine" ? "this machine" : "cloud API"}${p.paid ? ' · <span class="warn-text">paid</span>' : ""}</td></tr></table>
    <div class="fwrap"><table><tr><th>Session</th><th>Videos</th><th>Action</th><th>Vision calls</th><th>Scoring calls</th><th>Vision reused</th><th>Disk</th><th>Missing features</th></tr>${rows}</table></div>
    ${blocking}<p class="hint">${esc(p.confirm_text)}</p>${confirm}
    <div class="row"><button class="btn" id="br-start" ${brCanStart(b) ? "" : "disabled"}>Start bulk run</button>
      ${state.job?.running ? '<span class="hint">A job is running; wait for it to finish.</span>' : ""}</div>`;
}

function brJobOverlap(j, runIds) {
  if (!Array.isArray(runIds)) return null;
  const runSet = new Set(runIds);
  const total = runSet.size;
  const jIds = [...new Set(j.settings?.session_ids || Object.keys(j.sessions || {}))];
  const matched = jIds.filter((id) => runSet.has(id)).length;
  const extra = jIds.length - matched;
  if (total > 0 && matched === total && extra === 0) {
    return { kind: "exact", matched, total, extra, text: "Exact match", cls: "SCALE" };
  }
  if (matched > 0) {
    return { kind: "partial", matched, total, extra,
      text: `${matched} of ${total} runs${extra ? ` (+${extra} other)` : ""}`, cls: "DEFER_TO_HUMAN" };
  }
  return { kind: "other", matched: 0, total, extra, text: "Other sessions", cls: "muted" };
}

// The newest finished score-only job over exactly this collection's runs. Its answers live in the job, not in the runs, so
// without it the dashboard would show only the scores the runs were copied with. (A full job makes its own new runs.)
function brOwnJob(jobs, runIds) {
  return (jobs || []).find((j) => j.status === "done" && j.settings?.mode === "score_only" && brJobOverlap(j, runIds)?.kind === "exact") || null;
}

function brJobsHtml(b) {
  if (!b.jobs?.length) return '<p class="hint">No bulk job yet.</p>';
  const running = state.job?.running && state.job?.bulk?.job_id;
  const hasScope = Array.isArray(b.runIds);
  const ovMap = hasScope ? new Map(b.jobs.map((j) => [j.job_id, brJobOverlap(j, b.runIds)])) : null;
  const matchingCount = hasScope ? b.jobs.filter((j) => ovMap.get(j.job_id)?.kind !== "other").length : b.jobs.length;
  const filterOn = !!(hasScope && b.filterColl);
  const visible = filterOn ? b.jobs.filter((j) => ovMap.get(j.job_id)?.kind !== "other") : b.jobs;
  const toggle = hasScope ? `<div class="row" style="margin:4px 0 8px"><label class="hint"><input type="checkbox" id="br-filter-coll" ${b.filterColl ? "checked" : ""}> This collection (${matchingCount} of ${b.jobs.length})</label></div>` : "";
  if (!visible.length) return `${toggle}<p class="hint">No bulk job matches this collection's runs yet. Uncheck "This collection" to view all ${plural(b.jobs.length, "job")}.</p>`;
  const activeBulkId = typeof state !== "undefined" ? state.coll?.bulkJob?.job_id : null;
  return `${toggle}<div class="fwrap"><table><tr><th>Job</th>${hasScope ? "<th>Scope</th>" : ""}<th>Status</th><th>Mode</th><th>Prompt · model</th><th>Sessions done</th><th>Created</th><th>Finished</th><th></th></tr>
    ${visible.slice(0, 20).map((j) => {
      const ov = ovMap?.get(j.job_id);
      const viewing = activeBulkId === j.job_id;
      return `<tr${j.job_id === b.jobId ? ' class="current"' : ""}><td><code>${esc(j.job_id)}</code>${j.origin === "run_resume" ? '<div class="cap">Run resume</div>' : ""}</td>
      ${hasScope ? `<td>${ov ? `<span class="chip ${ov.cls}">${esc(ov.text)}</span>` : ""}</td>` : ""}
      <td>${brStatus(j.job_id === running ? "running" : j.status)}${j.cancelled ? ' <span class="hint">cancelled</span>' : ""}${j.stop_error ? ` <span class="err">${esc(j.stop_error)}</span>` : ""}${j.mixed ? ' <span class="chip mixed">mixed</span>' : ""}
        ${j.status === "partial" && j.job_id !== running ? '<a class="chip stopped" href="#/stopped" title="Resume it on the Stopped runs page (choose the provider there)">Stopped</a>' : ""}</td>
      <td>${esc(j.settings?.mode === "score_only" ? "Score-only" : j.settings?.mode === "full" ? "Full" : NA)}</td>
      <td>${brNa(j.settings?.prompt_id)} · ${brNa(j.settings?.provider)} / ${brNa(j.settings?.model)}</td>
      <td class="num">${j.runs_done} / ${j.runs_total}</td><td>${brNa(localTime(j.created_at))}</td><td>${brNa(localTime(j.finished_at))}</td>
      <td><div class="row" style="gap:6px"><button class="btn ${viewing ? "" : "ghost "}small" data-br-kpis="${esc(j.job_id)}" aria-pressed="${viewing}">${viewing ? "View KPIs above ✓" : "View KPIs above"}</button>
        <button class="btn ghost small" data-br-job="${esc(j.job_id)}">Details</button></div></td></tr>`;
    }).join("")}</table></div>`;
}

async function brModels(pid) {
  const r = await api(`/api/llm/models?provider=${encodeURIComponent(pid)}`).catch((e) => ({ models: [], error: e.message }));
  if (state.br?.provider !== pid || !$("#br-models")) return;     // the provider changed meanwhile
  $("#br-models").innerHTML = (r.models || []).map((m) => `<option value="${esc(m.id)}">${esc(visionNote(m.vision))}</option>`).join("");
  $("#br-model").placeholder = r.models?.length ? "choose or type a model id" : "type a model id (empty = default)";
  const msg = $("#br-model-msg");
  msg.className = r.error ? "err" : "";
  msg.textContent = r.error ? `Model list unavailable: ${r.error}` : `${plural(r.models?.length || 0, "model")} listed for ${pid}.`;
}

// Any settings change keeps the old preview on screen but marks it stale, so Start stays disabled until a new preview.
function brChanged() {
  const b = state.br;
  b.confirmed = false;
  if ($("#br-count")) $("#br-count").textContent = `${b.sel.size} selected`;
  if ($("#br-plan")) $("#br-plan").innerHTML = brPlanHtml(b);
}

async function brPreview() {
  const b = state.br, msg = $("#br-msg");
  if (!b.sel.size) { msg.textContent = "Pick at least one session."; return; }
  if (!b.prompt) { msg.textContent = "No prompt version to run (P5 is the baseline and cannot be bulk-run)."; return; }
  const q = new URLSearchParams({ session_ids: brIds(b).join(","), prompt_id: b.prompt, provider: b.provider, mode: b.mode });
  if (b.model) q.set("model", b.model);
  const key = brKey(b);
  msg.textContent = "Planning (no model call)…";
  try {
    b.plan = await api(`/api/bulk/plan?${q}`);
    b.planKey = key; b.confirmed = false;
    msg.textContent = "";
  } catch (e) { b.plan = null; b.planKey = null; msg.textContent = `No preview: ${e.message}`; }
  if ($("#br-plan")) $("#br-plan").innerHTML = brPlanHtml(b);
}

// 409 detail objects from start / resume: busy, missing_features {missing}, confirm_required {preview}, complete, conflict.
function brErrorText(e) {
  const d = e.detail;
  if (d && typeof d === "object" && d.code === "missing_features" && d.missing)
    return `${d.message}: ${Object.entries(d.missing).map(([sid, v]) => `${sessionName(sid)} (${v.join(", ")})`).join("; ")}`;
  return (d && typeof d === "object" ? d.message : null) || e.message;
}

async function brStart(btn) {
  const b = state.br;
  if (!brCanStart(b)) return;
  btn.disabled = true;
  const s = b.plan.settings;                 // exactly what was previewed (the server resolved the model)
  const body = { session_ids: s.session_ids, prompt_id: s.prompt_id, provider: s.provider, model: s.model, mode: s.mode,
    confirm: !!(b.plan.confirm_required && b.confirmed) };
  try {
    const res = await api("/api/bulk", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
    b.jobId = res.job_id; b.plan = null; b.planKey = null; b.confirmed = false;
    if (res.status) state.job = res.status;
    if ($("#br-msg")) $("#br-msg").textContent = `Started ${res.job_id}.`;
    await brAfterStart();
  } catch (e) {
    if (e.detail?.code === "confirm_required" && e.detail.preview) { b.plan = e.detail.preview; b.planKey = brKey(b); b.confirmed = false; }
    if ($("#br-msg")) $("#br-msg").textContent = `Not started: ${brErrorText(e)}`;
    if ($("#br-plan")) $("#br-plan").innerHTML = brPlanHtml(b);
  }
}

async function brAfterStart() {
  updateJobBanner(state.job);
  if ($("#br-preview")) $("#br-preview").disabled = !!state.job?.running;
  if ($("#br-plan")) $("#br-plan").innerHTML = brPlanHtml(state.br);
  await brRefreshJobs();
  if (state.br.jobId) brOpenJob(state.br.jobId);
  brPoll();
}

async function brRefreshJobs() {
  const b = state.br;
  if (!b || !$("#br-jobs")) return;
  b.jobs = await api("/api/bulk").catch(() => b.jobs);
  if ($("#br-jobs")) $("#br-jobs").innerHTML = brJobsHtml(b);
}

// Progress: the banner (updateJobBanner) from /api/pipeline/status, the open job's detail, and the list once it ends.
function brPoll() {
  clearInterval(state.brPollId);
  state.brPollId = setInterval(async () => {
    let job;
    try { job = await api("/api/pipeline/status"); } catch (_) { return; }
    state.job = job;
    updateJobBanner(job);
    const b = state.br, here = !!$("#br-panel");
    if (here && b?.jobId && job.bulk?.job_id === b.jobId) brOpenJob(b.jobId);
    if (!job.running) {
      clearInterval(state.brPollId);
      if (!here) return;
      if ($("#br-preview")) $("#br-preview").disabled = false;
      if ($("#br-plan")) $("#br-plan").innerHTML = brPlanHtml(b);
      await brRefreshJobs();
      if (b?.jobId) brOpenJob(b.jobId);
    }
  }, 1500);
}

async function brCancel(btn) {
  btn.disabled = true;
  try {
    const res = await api("/api/bulk/cancel", { method: "POST" });
    if (res.status) { state.job = res.status; updateJobBanner(res.status); }
  } catch (e) { btn.disabled = false; btn.title = `Not cancelled: ${e.message}`; }
}

function brMetrics(ev) {
  if (!ev) return `<span class="na">${NA}</span>`;
  const m = ev.metrics;
  if (!m) return `<span class="na">${NA}</span>${ev.why ? ` <span class="hint">(${esc(ev.why)})</span>` : ""}`;
  const c = m.cac_outcome || {}, x = m.expected_verdict || {};
  return `vs CAC outcome: <b>${brPct(c.accuracy)}</b> <span class="hint">n=${c.n ?? 0}</span> · false SCALE ${c.n ? c.fp : `<span class="na">${NA}</span>`} ·
    recall ${brPct(c.recall)}<br>vs expected verdict: ${brPct(x.accuracy)} <span class="hint">${x.n ? `${x.correct}/${x.n}` : ""}</span>`;
}

function brVerdicts(ev, sid) {
  const vids = Object.entries(ev?.videos || {});
  if (!vids.length) return "";
  return `<details data-br-sid="${esc(sid)}"><summary class="hint">${plural(vids.length, "answered video")}</summary>
    <table><tr><th>Video</th><th>Model verdict</th><th>Final verdict</th><th>Score</th><th>Rule override</th></tr>
    ${vids.map(([vid, a]) => `<tr><td>${esc(vid)}</td><td>${chip(a.model_verdict)}</td><td>${chip(a.final_verdict)}</td>
      <td class="num">${a.score == null ? `<span class="na">${NA}</span>` : esc(a.score)}</td>
      <td>${a.rule_override ? esc(typeof a.rule_override === "string" ? a.rule_override : JSON.stringify(a.rule_override)) : "—"}</td></tr>`).join("")}</table></details>`;
}

function brDetailHtml(j) {
  const s = j.settings || {}, b = state.br, so = s.mode === "score_only";
  const rows = (s.session_ids || Object.keys(j.sessions || {})).map((sid) => {
    const e = j.sessions?.[sid] || {};
    const where = so ? (e.answers_path ? `<code>${esc(e.answers_path)}</code>` : `<span class="na">${NA}</span>`)
      : e.target_session ? `${esc(sessionName(e.target_session))}${e.run_n ? ` · run ${String(e.run_n).padStart(3, "0")}` : ""}${e.created_child ? ' <span class="chip">new child</span>' : ""}`
      : `<span class="na">${NA}</span>`;
    const result = so ? `${e.evaluation ? `${e.evaluation.answered ?? 0} answered · ground truth ${e.evaluation.ground_truth_locked ? "locked" : "not locked"}<br>${brMetrics(e.evaluation)}${brVerdicts(e.evaluation, sid)}` : `<span class="na">${NA}</span>`}`
      : e.run ? `<b>${esc(e.run.prompt_id)}</b> · ${esc(e.run.provider)} / ${esc(e.run.model)} · ${esc(e.run.status)}${e.run.scored != null ? ` ${e.run.scored}/${e.run.videos}` : ""}` : `<span class="na">${NA}</span>`;
    return `<tr><td>${esc(sessionName(sid))}<div class="cap"><code>${esc(sid)}</code></div></td><td>${brStatus(e.status)}</td>
      <td class="num">${e.done ?? `<span class="na">${NA}</span>`} / ${e.videos ?? `<span class="na">${NA}</span>`}</td>
      <td class="num">${e.errors ?? `<span class="na">${NA}</span>`}</td><td>${e.error ? `<span class="err">${esc(e.error)}</span>` : "—"}</td>
      <td>${where}</td><td>${result}</td></tr>`;
  }).join("");
  const canResume = !j.running && j.status !== "done" && j.status !== "running" && !state.job?.running;
  const ask = b?.resumeAsk?.job_id === j.job_id ? b.resumeAsk : null;
  const activeBulkId = typeof state !== "undefined" ? state.coll?.bulkJob?.job_id : null;
  const isViewingKpis = activeBulkId === j.job_id;
  return `<div class="br-detail"><div class="row"><b>Job <code>${esc(j.job_id)}</code></b> ${brStatus(j.running ? "running" : j.status)}
      ${j.cancelled ? '<span class="hint">cancelled</span>' : ""}${j.stop_error ? ` <span class="err">stopped: ${esc(j.stop_error)}</span>` : ""}
      <button class="btn ${isViewingKpis ? "" : "ghost "}small" data-br-kpis="${esc(j.job_id)}" aria-pressed="${isViewingKpis}">${isViewingKpis ? "View KPIs above ✓" : "View KPIs above"}</button>
      ${canResume ? `<button class="btn small" data-br-resume="${esc(j.job_id)}">Resume</button>` : ""}
      <button class="btn ghost small" id="br-detail-close">Close</button></div>
    <p class="hint">${esc(so ? "Score-only" : "Full")} · <b>${brNa(s.prompt_id)}</b>${s.prompt_sha256 ? ` <code title="prompt SHA-256">${esc(s.prompt_sha256.slice(0, 12))}</code>` : ""} ·
      ${brNa(s.provider)} / ${brNa(s.model)} · created ${brNa(localTime(j.created_at))} · finished ${brNa(localTime(j.finished_at))}</p>
    ${ask ? `<div class="banner warn">${esc(ask.text)}<br><label><input type="checkbox" id="br-resume-confirm"> I confirm the billed calls</label>
      <button class="btn small" id="br-resume-go" data-job="${esc(j.job_id)}" disabled>Resume with confirm</button></div>` : ""}
    <p class="msg" id="br-detail-msg"></p>
    <div class="fwrap"><table><tr><th>Session</th><th>Status</th><th>Videos done</th><th>Errors</th><th>Error</th><th>${so ? "Answers" : "Ran in"}</th><th>${so ? "Evaluation" : "Run"}</th></tr>${rows}</table></div>
    ${so ? '<p class="hint">Metrics use the session\'s locked ground truth (final verdicts after the rule guard); "not available" when it is not locked or no answered video has a key.</p>' : ""}</div>`;
}

async function brOpenJob(id) {
  const b = state.br;
  if (!b) return;
  b.jobId = id;
  let j;
  try { j = await api(`/api/bulk/${encodeURIComponent(id)}`); }
  catch (e) { if ($("#br-detail")) $("#br-detail").innerHTML = `<p class="msg err">Job ${esc(id)}: ${esc(e.message)}</p>`; return; }
  if (state.br !== b || b.jobId !== id || !$("#br-detail")) return;
  b.detailJob = j;
  if (state.coll?.bulkJob?.job_id === id) {
    state.coll.bulkJob = j;
    const el = $("#coll-dashboard");
    if (el && state.coll.evalData) collPaint(el, collectionDashboard(state.coll.evalData, state.coll.opts || {}));
  }
  const keep = $("#br-resume-confirm")?.checked;               // the poll re-renders: keep a ticked box ticked
  const open = new Set([...main.querySelectorAll("#br-detail details[data-br-sid][open]")].map((d) => d.dataset.brSid));
  $("#br-detail").innerHTML = brDetailHtml(j);
  main.querySelectorAll("#br-detail details[data-br-sid]").forEach((d) => { if (open.has(d.dataset.brSid)) d.open = true; });
  if (keep && $("#br-resume-confirm")) { $("#br-resume-confirm").checked = true; $("#br-resume-go").disabled = false; }
}

// The poll repaints the dashboard: do nothing when it did not change, else keep the focused control and the table scroll.
function collPaint(el, html) {
  if (el.painted === html) return;
  const id = (x) => x.tagName + x.id + JSON.stringify(x.dataset);
  const focused = el.contains?.(document.activeElement) ? id(document.activeElement) : null;
  const scrolled = el.querySelectorAll ? [...el.querySelectorAll(".tablewrap")].map((x) => x.scrollLeft) : [];
  el.innerHTML = el.painted = html;
  if (scrolled.some(Boolean)) el.querySelectorAll(".tablewrap").forEach((x, i) => { x.scrollLeft = scrolled[i] || 0; });
  if (focused) [...el.querySelectorAll("button, a, input, summary")].find((x) => id(x) === focused)?.focus({ preventScroll: true });
}

function collRefreshDashboard() {
  const el = $("#coll-dashboard");
  if (el && state.coll?.evalData) {
    collPaint(el, collectionDashboard(state.coll.evalData, state.coll.opts || {}));
  }
  if (state.br && $("#br-jobs")) $("#br-jobs").innerHTML = brJobsHtml(state.br);
  if (state.br?.detailJob && $("#br-detail") && state.br.jobId === state.br.detailJob.job_id) {
    $("#br-detail").innerHTML = brDetailHtml(state.br.detailJob);
  }
}

async function brSelectBulkKpis(id, btn, scroll = true) {
  const b = state.br, coll = state.coll;
  if (!coll) return;
  const listed = b?.jobs?.find((x) => x.job_id === id);
  let j = b?.detailJob?.job_id === id && b.detailJob.aggregate && !b.detailJob.running
    && (!listed || listed.status === b.detailJob.status) ? b.detailJob : null;
  if (!j) {
    if (btn) btn.disabled = true;
    try { j = await api(`/api/bulk/${encodeURIComponent(id)}`); }
    catch (e) {
      if (btn) btn.disabled = false;
      if (state.coll !== coll) return;
      if ($("#coll-msg")) $("#coll-msg").textContent = `Could not load bulk job ${id}: ${e.message}`;
      return;
    }
    if (b && (!b.jobId || b.jobId === id)) b.detailJob = j;
  }
  if (state.coll !== coll || (!scroll && (coll.bulkJob || coll.showRuns))) return;   // left, or chose a view meanwhile
  coll.bulkJob = j;
  collRefreshDashboard();
  if (scroll) $("#coll-dashboard")?.scrollIntoView({ block: "nearest" });
}

function collResetBulkKpis() {
  if (!state.coll) return;
  state.coll.bulkJob = null;
  state.coll.showRuns = true;                      // asked for the runs' own scores: do not load the bulk job again
  collRefreshDashboard();
}

function collBulkDashboard(r, j) {
  const agg = j.aggregate || {};
  const s = j.settings || {};
  const source = agg.metric_source || null;
  const sourceLabel = source === "cac_outcome" ? "real CAC outcome"
    : source === "expected_verdict" ? "expected verdict (scale / don't scale; real CAC not available)"
    : NA;
  const provs = agg.providers?.length ? agg.providers : (s.provider ? [s.provider] : []);
  const models = agg.models?.length ? agg.models : (s.model ? [s.model] : []);
  const isMixed = !!(agg.mixed || j.mixed);
  const modeLabel = s.mode === "score_only" ? "Score-only" : s.mode === "full" ? "Full" : NA;
  const llmSummary = isMixed
    ? `${provs.length ? provs.map(esc).join(" + ") : esc(NA)} / ${models.length ? models.map(esc).join(", ") : brNa(s.model)} <span class="chip mixed">mixed</span>`
    : `${provs.length ? provs.map(esc).join(" + ") : brNa(s.provider)} / ${models.length ? models.map(esc).join(", ") : brNa(s.model)}`;

  const kpiPct = (x) => (x == null ? `<span class="na">${NA}</span>` : `${Math.round(x * 100)}%`);
  const kpiFalseScale = (fs, rate, n) => (n && fs != null
    ? `${fs}${rate != null ? ` <span class="hint">(${Math.round(rate * 100)}%)</span>` : ""}`
    : `<span class="na">${NA}</span>`);
  const kpiWinners = (wc, w, rate, n) => (n && w && wc != null
    ? `${wc} / ${w}${rate != null ? ` <span class="hint">(${Math.round(rate * 100)}%)</span>` : ""}`
    : `<span class="na">${NA}</span>`);
  const kpiN = (n) => (n ? esc(n) : `<span class="na">${NA}</span>`);
  const kpiConf = (k) => (k?.n && k.tp != null ? `${k.tp} · ${k.fp} · ${k.fn} · ${k.tn}` : "—");

  const banner = `<div class="banner lock row" style="justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:12px">
    <div><b>Bulk job KPIs:</b> <code>${esc(j.job_id)}</code> ${brStatus(j.running ? "running" : j.status)} ·
      <b>${brNa(s.prompt_id)}</b> · ${llmSummary} · ${esc(modeLabel)} ·
      <span class="hint">Measured against ${esc(sourceLabel)}</span></div>
    <button class="btn ghost small" id="coll-bulk-reset">Back to collection runs</button></div>`;

  const h = agg.human;
  const hRow = h
    ? `<tr><td><b>Human (blind)</b>${h.reviewers?.length ? `<div class="cap">${esc(h.reviewers.join(", "))}${h.mean_minutes != null ? ` · ${esc(h.mean_minutes)} min/video` : ""}</div>` : ""}</td>
        <td class="num">${kpiPct(h.accuracy)}</td>
        <td class="num">${kpiPct(h.precision)}</td>
        <td class="num">${kpiPct(h.recall)}</td>
        <td class="num">${kpiPct(h.f1)}</td>
        <td class="num">${kpiFalseScale(h.false_scale, h.false_scale_rate, h.n)}</td>
        <td class="num">${kpiWinners(h.winners_caught, h.winners, h.winners_caught_rate, h.n)}</td>
        <td class="num">${kpiConf(h)}</td>
        <td class="num">${kpiN(h.n)}</td></tr>`
    : `<tr><td><b>Human (blind)</b></td><td colspan="8"><span class="na">${NA}</span> <span class="hint">(no submitted manual review)</span></td></tr>`;

  const accHint = agg.n && agg.mean_accuracy != null
    ? `<div class="cap">mean ${Math.round(agg.mean_accuracy * 100)}% (${Math.round((agg.min_accuracy ?? agg.mean_accuracy) * 100)}%–${Math.round((agg.max_accuracy ?? agg.mean_accuracy) * 100)}%)</div>`
    : "";
  const exactHint = source === "expected_verdict" && agg.expected_verdict?.exact_n
    ? `<div class="cap">exact 3-way: ${Math.round(agg.expected_verdict.exact_accuracy * 100)}% (${agg.expected_verdict.exact_correct}/${agg.expected_verdict.exact_n})</div>`
    : "";

  const summaryTable = `<div class="tablewrap"><table>
    <tr><th>Method</th><th>Accuracy</th><th>Precision</th><th>Recall</th><th>F1</th><th>False SCALE</th><th>Winners Caught</th><th title="true pos · false pos · missed winners · true neg">TP · FP · FN · TN</th><th>n</th></tr>
    <tr><td><b>${brNa(s.prompt_id)}</b> <span class="hint">(${esc(modeLabel)})</span>${exactHint}</td>
      <td class="num"><b>${kpiPct(agg.accuracy)}</b>${accHint}</td>
      <td class="num">${kpiPct(agg.precision)}</td>
      <td class="num">${kpiPct(agg.recall)}</td>
      <td class="num">${kpiPct(agg.f1)}</td>
      <td class="num">${kpiFalseScale(agg.false_scale, agg.false_scale_rate, agg.n)}</td>
      <td class="num">${kpiWinners(agg.winners_caught, agg.winners, agg.winners_caught_rate, agg.n)}</td>
      <td class="num">${kpiConf(agg)}</td>
      <td class="num">${kpiN(agg.n)}</td></tr>
    ${hRow}
  </table></div>`;

  const sessIds = s.session_ids?.length ? s.session_ids : Object.keys(j.sessions || {});
  const runRows = sessIds.map((sid) => {
    const ent = j.sessions?.[sid] || {};
    const ev = ent.evaluation;
    const m = ev?.metrics;
    const rowKpi = source === "cac_outcome"
      ? (m?.cac_outcome?.n ? m.cac_outcome : null)
      : source === "expected_verdict"
        ? (m?.expected_scale?.n ? m.expected_scale : m?.expected_verdict?.n ? m.expected_verdict : null)
        : null;
    const rowMix = !!(ev?.mixed || ent.run?.mixed);
    const rowProvs = ev?.providers?.length ? ev.providers : (ent.run?.provider ? [ent.run.provider] : (s.provider ? [s.provider] : []));
    const rowModel = ev?.models?.length ? ev.models.join(", ") : (ent.run?.model || s.model);
    const rowPrompt = ent.run?.prompt_id || s.prompt_id;
    const target = ent.target_session || sid;
    const runMeta = ent.run_n ? ` · run ${String(ent.run_n).padStart(3, "0")}` : "";
    const scoredText = ent.videos != null
      ? `${ev?.answered ?? ent.done ?? 0}/${ent.videos}`
      : (ev?.answered != null ? `${ev.answered}` : `<span class="na">${NA}</span>`);

    let cells;
    if (ent.error) {
      cells = `<td colspan="7" class="bad">${esc(ent.error)}</td>`;
    } else if (!rowKpi) {
      const why = ev?.why ? ` <span class="hint">(${esc(ev.why)})</span>` : "";
      cells = `<td class="num">${scoredText}</td>
        <td class="num"><span class="na">${NA}</span>${why}</td>
        <td class="num">—</td><td class="num">—</td><td class="num">—</td><td class="num">—</td><td class="num">—</td>`;
    } else {
      const fs = rowKpi.false_scale ?? rowKpi.fp;
      const neg = rowKpi.fp != null && rowKpi.tn != null ? rowKpi.fp + rowKpi.tn : null;
      const fsRate = rowKpi.false_scale_rate ?? (neg ? fs / neg : null);
      const wc = rowKpi.winners_caught ?? rowKpi.tp;
      const wt = rowKpi.winners ?? (rowKpi.tp != null && rowKpi.fn != null ? rowKpi.tp + rowKpi.fn : null);
      const wr = rowKpi.winners_caught_rate ?? (wt ? wc / wt : null);
      const accSub = rowKpi.tp != null && rowKpi.tn != null && rowKpi.n ? `${rowKpi.tp + rowKpi.tn}/${rowKpi.n}`
        : (rowKpi.correct != null && rowKpi.n ? `${rowKpi.correct}/${rowKpi.n}` : "");
      cells = `<td class="num">${scoredText}</td>
        <td class="num">${kpiPct(rowKpi.accuracy)}${accSub ? ` <span class="hint">${esc(accSub)}</span>` : ""}</td>
        <td class="num">${kpiPct(rowKpi.precision)}</td>
        <td class="num">${kpiPct(rowKpi.recall)}</td>
        <td class="num">${kpiPct(rowKpi.f1)}</td>
        <td class="num">${kpiFalseScale(fs, fsRate, rowKpi.n)}</td>
        <td class="num">${kpiWinners(wc, wt, wr, rowKpi.n)}</td>`;
    }

    return `<tr><td>${esc(sessionName(sid))}${esc(runMeta)}<div class="cap"><code>${esc(sid)}</code>${ent.target_session && ent.target_session !== sid ? ` → <code>${esc(ent.target_session)}</code>` : ""}</div></td>
      <td><b>${brNa(rowPrompt)}</b> · ${rowProvs.length ? esc(rowProvs.join(" + ")) : `<span class="na">${NA}</span>`} / ${brNa(rowModel)}${ent.status && ent.status !== "done" ? ` <span class="hint">${esc(ent.status)}</span>` : ""}${rowMix ? ' <span class="chip mixed">mixed</span>' : ""}</td>
      ${cells}
      <td><button class="btn ghost small" data-open-session="${esc(target)}" data-then="eval">Open</button></td></tr>`;
  }).join("");

  const evCount = agg.sessions_evaluated ?? 0;
  const totCount = agg.sessions_total ?? sessIds.length;
  return `${banner}
    <h4>${esc(r?.name || "Bulk job")}: ${evCount} of ${totCount} sessions evaluated (${agg.videos_scored == null ? NA : agg.videos_scored} videos scored)</h4>
    ${summaryTable}
    ${sessIds.length ? `<div class="tablewrap"><table><tr><th>Session</th><th>Prompt · model</th><th>Scored</th><th>Accuracy</th><th>Precision</th><th>Recall</th><th>F1</th><th>False SCALE</th><th>Winners Caught</th><th></th></tr>${runRows}</table></div>`
      : '<p class="hint">This bulk job has no sessions.</p>'}
    <p class="hint">Bulk job KPIs measured against ${esc(sourceLabel)}. Missing metrics and unlocked ground truth stay "not available" / "—", never 0.</p>`;
}

async function brResume(id, confirm, btn) {
  const b = state.br;
  if (btn) btn.disabled = true;
  try {
    const res = await api(`/api/bulk/${encodeURIComponent(id)}/resume`, { method: "POST",
      headers: { "content-type": "application/json" }, body: JSON.stringify({ confirm: !!confirm }) });
    b.resumeAsk = null; b.jobId = id;
    if (res.status) state.job = res.status;
    await brAfterStart();
  } catch (e) {
    if (e.detail?.code === "confirm_required") {
      b.resumeAsk = { job_id: id, text: e.detail.preview?.confirm_text || e.detail.message };
      return brOpenJob(id);
    }
    if (btn) btn.disabled = false;
    if ($("#br-detail-msg")) $("#br-detail-msg").textContent = `Not resumed: ${brErrorText(e)}`;
  }
}

// ------------------------------------------------------------------ ground truth (real results, locked)
function gtCell(i, c, v, locked) {
  v = v ?? "";
  if (locked) return `<span class="${v ? "" : "na"}">${esc(label(v) || "—")}</span>`;
  const err = state.gtErrors.find((e) => e.row === i && e.column === c.name);
  const a = `class="fc gc k-${c.kind}${err ? " invalid" : ""}" data-gt="${i}" data-col="${esc(c.name)}"
    aria-label="${esc(c.label)}, ${esc(state.gt.rows[i].video_id)}"${err ? ` title="${esc(err.message)}" aria-invalid="true"` : ""}`;
  if (c.kind === "enum") {
    const auto = c.name === "performed_well_after_scaling" && state.gt.target_cac != null ? "auto from CAC" : "";
    return `<select ${a}><option value="">${auto}</option>${c.options.map((o) =>
      `<option ${o.toLowerCase() === String(v).toLowerCase() ? "selected" : ""} value="${esc(o)}">${esc(label(o))}</option>`).join("")}</select>`;
  }
  if (c.kind === "long") return `<textarea ${a} rows="1" placeholder="${esc(c.hint)}">${esc(v)}</textarea>`;
  const mode = c.kind === "int" ? ' inputmode="numeric"' : c.kind === "float" ? ' inputmode="decimal"' : "";
  if (c.name === "video_url") return `<div class="url-cell"><input type="text" ${a} value="${esc(v)}"
      placeholder="${esc(c.hint.replace(/^optional: /, ""))}">
    <label class="btn ghost small" title="Upload a video from this computer; its file:// URL fills the field">Upload…
      <input type="file" class="url-file" data-file="${esc(file)}" data-row="${i}" accept="video/*" hidden
        aria-label="Upload video file, row ${i + 1}"></label></div>`;
  return `<input type="text" ${a}${mode} value="${esc(v)}" placeholder="${esc(c.hint)}"
    ${c.suggest ? `list="dl-gt-${esc(c.name)}"` : ""}>`;
}

async function renderTruth() {
  const body = $("#eval-body");
  let g, ds;
  if (state.gtDirty) flushTruth();          // a draft still being typed is saved before it is read back
  await state.gtSaving;
  try { [g, ds] = await Promise.all([api("/api/ground-truth"), api("/api/dataset")]); }
  catch (_) { body.innerHTML = `<section class="panel"><p>Open a campaign in the Dataset tab first.</p></section>`; return; }
  if (state.view !== "eval" || state.evalTab !== "truth") return;
  state.gt = g; state.gtErrors ||= [];
  const name = esc(ds.session?.name || "this campaign");
  if (!g.rows.length) {
    body.innerHTML = `<section class="panel"><h3>Ground truth · ${name}</h3>
      <p>Generate the campaign's dataset in the Dataset tab first: the results are entered per video.</p></section>`;
    return;
  }
  const locked = !!g.locked_at, cols = g.cols.filter((c) => !c.auto);
  body.innerHTML = `<section class="panel"><h3>Ground truth · ${name}</h3>
    ${locked ? `<div class="banner lock"><b>🔒 Locked ${esc(localTime(g.locked_at))}.</b> These real results can no longer change;
        every evaluation of this campaign is measured against them.<br>
        ${g.videos_at_lock} video${g.videos_at_lock === 1 ? "" : "s"} with results · SHA-256 <code>${esc(g.sha256.slice(0, 16))}…</code> ·
        copy saved as <code>${esc(g.file)}</code> ·
        ${g.scored_at_lock ? `<span class="warn-text">locked after ${g.scored_at_lock} of ${g.rows.length} videos were already scored</span>`
          : "locked before any video was scored"}</div>`
    : `<p>Enter what really happened to each video after the campaign: the right verdict, and the spend and
        conversions if it was scaled. Leave a video blank if its results are unknown; it is left out of the evaluation.
        ${g.target_cac != null ? `Target CAC for this campaign: <b>$${esc(g.target_cac)}</b>.` : "This campaign has no target CAC, so fill in <i>performed well</i> yourself."}
        Lock it <b>before</b> looking at the AI's scores, so the comparison is fair.</p>`}
    ${cols.filter((c) => c.suggest).map((c) => `<datalist id="dl-gt-${esc(c.name)}">
      ${c.suggest.map((o) => `<option value="${esc(o)}">`).join("")}</datalist>`).join("")}
    <div class="fwrap"><table class="form gt">
      <tr><th>Video</th>${cols.map((c) => `<th title="${esc(c.hint)}">${esc(c.label)}</th>`).join("")}</tr>
      ${g.rows.map((r, i) => `<tr><td><button class="vplay" data-gtplay="${i}" title="Watch this video"
          ${!r.url && !r.clip ? "disabled" : ""}>▶ ${esc(r.video_id)}</button><div class="cap">@${esc(r.creator || "—")} · ${esc((r.caption || "").slice(0, 60))}</div>
        <div class="vlinks">${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">Open post ↗</a>` : ""}
          ${!r.url && !r.clip ? '<span class="hint">no link or clip yet</span>' : ""}</div></td>
        ${cols.map((c) => `<td>${gtCell(i, c, r[c.name], locked)}</td>`).join("")}</tr>`).join("")}
    </table></div>
    ${state.gtErrors.length ? `<ul class="ferrs">${state.gtErrors.map((e) => `<li>${esc(e.message)}</li>`).join("")}</ul>` : ""}
    ${locked ? "" : `<div class="row" style="margin-top:12px">
        <label class="btn ghost small">Import from ground_truth.csv…
          <input type="file" id="gt-import" accept=".csv,text/csv" hidden></label>
        <span class="hint" id="gt-status">Saved as you type, as a draft in the campaign's session.json.</span></div>
      <div class="lockbox">
        <label><input type="checkbox" id="gt-confirm"> I understand that once locked, these results can never be changed.</label>
        <button class="btn" id="gt-lock" disabled>🔒 Lock ground truth</button>
        <p id="gt-msg" class="msg"></p></div>`}</section>`;
}

// Watch a video without leaving the Ground truth screen: its clip when there is one, else the
// post's own embed player (Instagram, TikTok, YouTube) or a direct video link.
function embedUrl(url) {
  let u;
  try { u = new URL(url); } catch (_) { return null; }
  const host = u.hostname.replace(/^www\./, ""), path = u.pathname;
  let m;
  if (host.endsWith("instagram.com") && (m = path.match(/^\/(?:[^/]+\/)?(p|reels?|tv)\/([A-Za-z0-9_-]+)/)))
    return `https://www.instagram.com/${m[1] === "tv" ? "tv" : m[1].startsWith("reel") ? "reel" : "p"}/${m[2]}/embed/`;
  if (host.endsWith("tiktok.com") && (m = path.match(/\/video\/(\d+)/))) return `https://www.tiktok.com/embed/v2/${m[1]}`;
  if (host === "youtu.be") return `https://www.youtube.com/embed/${path.slice(1)}`;
  if (host.endsWith("youtube.com")) {
    const id = u.searchParams.get("v") || (path.match(/^\/(?:shorts|embed)\/([\w-]+)/) || [])[1];
    return id ? `https://www.youtube.com/embed/${id}` : null;
  }
  return null;
}

function playVideo(r) {
  const embed = r.url && embedUrl(r.url);
  const player = r.clip ? `<video src="${esc(r.clip)}" controls autoplay playsinline></video>`
    : embed ? `<iframe src="${esc(embed)}" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe>`
    : r.url && /\.(mp4|mov|webm|m4v)(\?|$)/i.test(r.url) ? `<video src="${esc(r.url)}" controls autoplay playsinline></video>`
    : `<p class="hint">This link can't play here.</p>`;
  let dlg = $("#vdlg");
  if (!dlg) {
    dlg = document.createElement("dialog");
    dlg.id = "vdlg"; dlg.className = "vdlg";
    dlg.addEventListener("click", (ev) => { if (ev.target === dlg || ev.target.closest("[data-vclose]")) dlg.close(); });
    dlg.addEventListener("close", () => { dlg.innerHTML = ""; });   // stops playback
    document.body.append(dlg);
  }
  dlg.innerHTML = `<div class="vdlg-in"><div class="row"><b>${esc(r.video_id)}</b>
      <span class="hint">@${esc(r.creator || "—")}</span>
      ${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">Open post ↗</a>` : ""}
      <button class="btn ghost small" data-vclose aria-label="Close video">✕</button></div>
    <div class="vbody"><div class="vframe${embed && !r.clip ? " embed" : ""}">${player}</div>
      <div class="vinfo">${r.caption ? `<h4>Caption</h4><p class="vcap">${esc(r.caption)}</p>` : ""}
        ${(r.info || []).map(([title, rows]) => `<h4>${esc(title)}</h4><dl>${rows.map(([k, v]) =>
          `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>`).join("")}</div></div></div>`;
  dlg.showModal();
}

function saveTruth() {
  clearTimeout(state.gtSaveId);
  if ($("#gt-status")) $("#gt-status").textContent = "Unsaved changes…";
  state.gtDirty = true;
  state.gtSaveId = setTimeout(flushTruth, 700);
}

// Only the result columns go back to the server; the rows also carry the viewer's info, link and clip.
const gtBody = () => JSON.stringify({ rows: state.gt.rows.map((r) => Object.fromEntries(
  [["video_id", r.video_id], ...state.gt.cols.filter((c) => !c.auto).map((c) => [c.name, r[c.name] ?? ""])])) });

function flushTruth() {
  clearTimeout(state.gtSaveId);
  state.gtDirty = false;
  state.gtSaving = (state.gtSaving || Promise.resolve()).then(async () => {
    try {
      await api("/api/ground-truth", { method: "PUT", headers: { "content-type": "application/json" },
        body: gtBody() });
      state.gtSaveError = null;
      if ($("#gt-status")) $("#gt-status").textContent = `Draft saved ${new Date().toLocaleTimeString()}.`;
    } catch (e) {
      state.gtSaveError = e.message;
      if ($("#gt-status")) $("#gt-status").textContent = `Not saved: ${e.message}`;
    }
  });
  return state.gtSaving;
}

async function lockTruth() {
  const btn = $("#gt-lock");
  btn.disabled = true;
  await flushTruth();
  try {
    await api("/api/ground-truth/lock", { method: "POST", headers: { "content-type": "application/json" },
      body: gtBody() });
    state.gtErrors = [];
    renderTruth();
  } catch (e) {
    state.gtErrors = e.detail?.errors || [];
    await renderTruth();
    if ($("#gt-msg")) $("#gt-msg").textContent = state.gtErrors.length
      ? `Not locked: ${state.gtErrors.length} problem(s), marked in red.` : `Not locked: ${e.message}`;
  }
}

async function importTruth(file) {
  const rows = parseCsv(await file.text()).map((r) => Object.fromEntries(
    Object.entries(r).map(([k, v]) => [k.trim().toLowerCase(), String(v ?? "").trim()])));
  const byId = Object.fromEntries(rows.map((r) => [r.video_id, r]));
  let n = 0;
  for (const row of state.gt.rows) {
    const r = byId[row.video_id];
    if (!r) continue;
    n++;
    for (const c of state.gt.cols) if (!c.auto && r[c.name] != null) row[c.name] = r[c.name];
  }
  state.gtErrors = [];
  await flushTruth();
  await renderTruth();
  if ($("#gt-msg")) $("#gt-msg").textContent = state.gtSaveError
    ? `Imported ${n} of ${state.gt.rows.length} videos, but the draft was not saved: ${state.gtSaveError}`
    : `Imported results for ${n} of ${state.gt.rows.length} videos (matched by video_id) and saved them as the draft.`;
}

// ------------------------------------------------------------------ reviews: every reviewer at a glance
const CALL = { SCALE: "Scale", DO_NOT_SCALE: "Don't scale" };

async function renderReviews() {
  const body = $("#eval-body");
  let rv, ds;
  try { [rv, ds] = await Promise.all([api("/api/reviews"), api("/api/dataset")]); }
  catch (_) { body.innerHTML = `<section class="panel"><p>Open a campaign in the Dataset tab first.</p></section>`; return; }
  if (state.view !== "eval" || state.evalTab !== "reviews") return;
  state.rv = rv;
  const name = esc(ds.session?.name || "this campaign");
  if (!rv.videos.length) {
    body.innerHTML = `<section class="panel"><h3>Reviews · ${name}</h3>
      <p>Generate the campaign's dataset in the Dataset tab first: reviews are made per video.</p></section>`;
    return;
  }
  const done = rv.reviewers.filter((p) => p.submitted_at);
  const pct = (a, n) => (n ? `${Math.round((a / n) * 100)}%` : "—");
  const cell = (c) => c ? `<span class="chip ${esc(c.decision)}" title="${esc([c.reason, c.minutes && `${c.minutes} min`].filter(Boolean).join(" · "))}">${esc(CALL[c.decision] || label(c.decision))}</span>
      ${c.reason ? `<div class="cap rv-reason">${esc(c.reason)}</div>` : ""}` : '<span class="na">—</span>';
  body.innerHTML = `<section class="panel"><h3>Reviewers · ${name}</h3>
    ${rv.reviewers.length ? `<div class="fwrap"><table class="rv">
      <tr><th>Reviewer</th><th>Status</th><th>Reviewed</th><th>Scale</th><th>Minutes (total · per video)</th>
        <th>${rv.ground_truth_locked ? "Matches ground truth" : "Matches ground truth <span class=\"hint\">(after lock)</span>"}</th><th></th></tr>
      ${rv.reviewers.map((p) => `<tr>
        <td><button class="linkish" data-rvsheet="${esc(p.reviewer)}" title="Open ${esc(p.reviewer)}'s sheet">${esc(p.reviewer)}</button></td>
        <td>${p.submitted_at ? `<span class="chip SCALE">🔒 Submitted</span> <span class="hint">${esc(localTime(p.submitted_at))}</span>
            ${p.scored_at_submit ? `<div class="warn-text cap">after ${p.scored_at_submit} videos were scored</div>` : ""}`
          : '<span class="chip muted">Draft</span>'}</td>
        <td>${p.reviewed} / ${p.videos}</td>
        <td>${p.scale == null ? "—" : `${p.scale} <span class="hint">(${pct(p.scale, p.reviewed)})</span>`}</td>
        <td>${p.total_minutes == null ? "—" : `${p.total_minutes} · ${p.mean_minutes}`}</td>
        <td>${p.correct == null ? "—" : `<b>${p.correct} / ${p.judged}</b> <span class="hint">(${pct(p.correct, p.judged)})</span>`}</td>
        <td class="rv-del">${state.rvDelete === p.reviewer
          ? `<span class="warn-text">Delete ${esc(p.reviewer)}'s review${p.submitted_at ? " (submitted)" : ""} for good?</span>
             <button class="btn small danger" data-rvdelyes="${esc(p.reviewer)}">Delete</button>
             <button class="btn ghost small" data-rvdelno>Cancel</button>`
          : `<button class="btn ghost small" data-rvdel="${esc(p.reviewer)}" aria-label="Delete ${esc(p.reviewer)}'s review">✕</button>`}</td></tr>`).join("")}
    </table></div>` : `<p>No reviewer yet. Type a name in the <b>Reviewer</b> field at the top and fill in
      <button class="linkish" data-evaltab="manual">Manual review</button>.</p>`}
    <p class="hint">A draft's decisions stay hidden until it is submitted, so nobody copies another reviewer's calls.
      Click a name to open that sheet.${rv.agreement.n ? ` Reviewers agree on <b>${rv.agreement.agree} of ${rv.agreement.n}</b>
      videos decided by two or more (${pct(rv.agreement.agree, rv.agreement.n)}).` : ""}</p></section>
    <p id="rv-msg" class="msg"></p>
    <section class="panel"><h3>Decisions per video</h3>
    ${done.length ? `<div class="fwrap"><table class="rv rv-grid">
      <tr><th>Video</th>${done.map((p) => `<th>${esc(p.reviewer)}</th>`).join("")}<th>Agreement</th>
        ${rv.ground_truth_locked ? "<th>Expected</th>" : ""}</tr>
      ${rv.videos.map((v, i) => `<tr><td><button class="vplay" data-rvplay="${i}" title="Watch this video"
            ${!v.url && !v.clip ? "disabled" : ""}>▶ ${esc(v.video_id)}</button>
          <div class="cap">@${esc(v.creator || "—")} · ${esc((v.caption || "").slice(0, 60))}</div></td>
        ${v.merged ? `<td colspan="${done.length}">${cell(v.merged)}
            <div class="cap">same call from ${v.merged.count} reviewers: ${v.merged.reviewers.map(esc).join(", ")}</div></td>`
          : done.map((p) => `<td>${cell(v.calls[p.reviewer])}</td>`).join("")}
        <td>${v.agreement === "agree" ? '<span class="chip SCALE">Agree</span>' : v.agreement === "split" ? '<span class="chip DEFER_TO_HUMAN">Split</span>' : '<span class="na">—</span>'}</td>
        ${rv.ground_truth_locked ? `<td>${v.expected ? `<span class="chip ${esc(v.expected)}">${esc(label(v.expected))}</span>` : '<span class="na">—</span>'}</td>` : ""}</tr>`).join("")}
    </table></div>` : "<p>No submitted review yet: decisions appear here once a reviewer submits.</p>"}</section>`;
}

// ------------------------------------------------------------------ manual review (blind human baseline)
const reviewerName = () => $("#reviewer").value.trim();
const BLIND_METRICS = [["hours_since_post", "h since post"], ["reach", "reach"], ["views", "views"], ["likes", "likes"],
  ["comments", "comments"], ["shares", "shares"], ["saved", "saved"], ["total_interactions", "interactions"]];

function blindSignals(r) {
  const na = "not available";
  const parts = BLIND_METRICS.map(([k, name]) => `<span>${r[k] == null ? na : esc(int(r[k]))} ${name}</span>`);
  parts.push(`<span>${r.avg_watch_time_ms == null ? na : (r.avg_watch_time_ms / 1000).toFixed(1) + "s"} avg watch</span>`,
    `<span>${r.skip_rate_pct == null ? na : esc(r.skip_rate_pct) + "%"} skip</span>`);
  if (/^https?:\/\//i.test(r.video_url || "")) parts.push(`<a href="${esc(r.video_url)}" target="_blank" rel="noopener noreferrer">open post ↗</a>`);
  return `<div class="signals">${parts.join("")}</div>`;
}

function mrCell(i, c, v, done) {
  v = v ?? "";
  if (done) return `<span class="${v ? "" : "na"}">${esc(label(v) || "—")}</span>`;
  const err = state.mrErrors.find((e) => e.row === i && e.column === c.name);
  const a = `class="fc mc k-${c.kind}${err ? " invalid" : ""}" data-mr="${i}" data-col="${esc(c.name)}"
    aria-label="${esc(c.label)}, ${esc(state.mr.rows[i].video_id)}"${err ? ` title="${esc(err.message)}" aria-invalid="true"` : ""}`;
  if (c.kind === "enum") return `<select ${a}><option value=""></option>${c.options.map((o) =>
    `<option ${o.toLowerCase() === String(v).toLowerCase() ? "selected" : ""} value="${esc(o)}">${esc(label(o))}</option>`).join("")}</select>`;
  if (c.kind === "long") return `<textarea ${a} rows="2" placeholder="${esc(c.hint)}">${esc(v)}</textarea>`;
  return `<input type="text" ${a} inputmode="decimal" value="${esc(v)}" placeholder="${esc(c.hint)}">`;
}

// A tester (FEAT-012) fills in the same sheet through /api/tester/sessions/<id>/manual-review: the reviewer is their
// user id (from the login, not typed), and the server writes it into that session whatever session is open.
const mrUrl = () => (isTesterUser() ? `/api/tester/sessions/${encodeURIComponent(state.testerSid)}/manual-review` : "/api/manual-review");
const mrShown = () => (isTesterUser() ? state.view === "tester" && !!state.testerSid : state.view === "eval" && state.evalTab === "manual");

async function renderManual() {
  const body = $("#eval-body"), who = isTesterUser() ? currentUser.id : reviewerName();
  if (!who) {
    body.innerHTML = `<section class="panel"><h3>Manual review</h3>
      <p>Type your name in the <b>Reviewer</b> field at the top first: each reviewer fills in their own sheet.</p></section>`;
    return;
  }
  let m, ds;
  try {
    [m, ds] = await Promise.all(isTesterUser()
      ? [api(mrUrl()), Promise.resolve({ session: { name: sessionName(state.testerSid) } })]
      : [api(`/api/manual-review?reviewer=${encodeURIComponent(who)}`), api("/api/dataset")]);
  } catch (e) {
    body.innerHTML = isTesterUser() ? `<section class="panel"><p class="msg">Could not load your review: ${esc(e.message)}</p></section>`
      : `<section class="panel"><p>Open a campaign in the Dataset tab first.</p></section>`;
    return;
  }
  if (!mrShown()) return;
  if (state.mr?.reviewer !== m.reviewer) { state.mrErrors = []; state.mrStart = {}; }
  state.mr = m; state.mrErrors ||= []; state.mrStart ||= {};
  const name = esc(ds.session?.name || "this campaign");
  if (!m.rows.length) {
    body.innerHTML = `<section class="panel"><h3>Manual review · ${name}</h3>
      <p>Generate the campaign's dataset in the Dataset tab first: decisions are made per video.</p></section>`;
    return;
  }
  const done = !!m.submitted_at, cols = m.cols.filter((c) => !c.auto), k = m.campaign;
  const others = (m.reviewers || []).filter((r) => r.reviewer !== m.reviewer);
  body.innerHTML = `<section class="panel"><h3>Manual review · ${name} · ${esc(m.reviewer)}</h3>
    ${done ? `<div class="banner lock"><b>🔒 Submitted ${esc(localTime(m.submitted_at))}.</b> These decisions can no longer change;
        they are in <code>manual_review.csv</code> and compared with the AI under Results.<br>
        ${m.scored_at_submit ? `<span class="warn-text">submitted after ${m.scored_at_submit} of ${m.rows.length} videos were already scored: not blind if you looked</span>`
          : "submitted before any video was scored"}</div>`
    : `<p>Decide each video as you would without the AI: <b>scale</b> or <b>don't scale</b>, from the signals below only.
        Do not open the Review tab or Results until you submit. Minutes spent are timed from when you first touch a row
        to when you pick a decision; overwrite them if you prefer. Leave a video blank to skip it.</p>`}
    <p class="brief"><b>${esc(k.brand || "—")}</b> · ${esc(label(k.brand_category))} · ${esc(label(k.product_type))}
      · target CAC ${k.target_cac == null ? "not set" : `<b>$${esc(k.target_cac)}</b>`} · countries ${esc(k.target_countries || "—")}</p>
    ${others.length ? `<p class="hint">Other reviewers: ${others.map((r) => `${esc(r.reviewer)} (${r.submitted_at ? "submitted" : `draft, ${r.rows} rows`})`).join(" · ")}</p>` : ""}
    <div class="fwrap"><table class="form gt mr">
      <tr><th>Video</th><th>Signals</th>${cols.map((c) => `<th title="${esc(c.hint)}">${esc(c.label)}</th>`).join("")}</tr>
      ${m.rows.map((r, i) => `<tr data-mrrow="${i}"><td><b>${esc(r.video_id)}</b>
          <div class="cap">@${esc(r.handle || "—")} · ${r.followers == null ? "not available" : esc(int(r.followers))} followers${r.media_product_type ? ` · ${esc(r.media_product_type)}` : ""}</div>
          <div class="cap full" title="${esc(r.caption || "")}">${esc(r.caption || "")}</div>
          ${isTesterUser() ? `<button class="btn ghost small" data-tester-card="${esc(r.video_id)}">View video</button>` : ""}</td>
        <td>${blindSignals(r)}</td>
        ${cols.map((c) => `<td>${mrCell(i, c, r[c.name], done)}</td>`).join("")}</tr>`).join("")}
    </table></div>
    ${state.mrErrors.length ? `<ul class="ferrs">${state.mrErrors.map((e) => `<li>${esc(e.message)}</li>`).join("")}</ul>` : ""}
    ${done ? "" : `<div class="row" style="margin-top:12px">
        <label class="btn ghost small">Import from manual_review.csv…
          <input type="file" id="mr-import" accept=".csv,text/csv" hidden></label>
        <span class="hint" id="mr-status">Saved as you type, as a draft in the campaign's session.json.</span></div>
      <div class="lockbox">
        <label><input type="checkbox" id="mr-confirm"> I decided from these signals only, without seeing the AI's scores. Once submitted it cannot change.</label>
        <button class="btn" id="mr-submit" disabled>🔒 Submit manual review</button>
        <p id="mr-msg" class="msg"></p></div>`}</section>`;
}

function saveManual() {
  clearTimeout(state.mrSaveId);
  if ($("#mr-status")) $("#mr-status").textContent = "Unsaved changes…";
  state.mrSaveId = setTimeout(flushManual, 700);
}

function flushManual() {
  clearTimeout(state.mrSaveId);
  const { reviewer, rows } = state.mr;
  state.mrSaving = (state.mrSaving || Promise.resolve()).then(async () => {
    try {
      await api(mrUrl(), { method: "PUT", headers: { "content-type": "application/json" },
        body: JSON.stringify(isTesterUser() ? { rows } : { reviewer, rows }) });
      if ($("#mr-status")) $("#mr-status").textContent = `Draft saved ${new Date().toLocaleTimeString()}.`;
    } catch (e) { if ($("#mr-status")) $("#mr-status").textContent = `Not saved: ${e.message}`; }
  });
  return state.mrSaving;
}

async function submitManual() {
  $("#mr-submit").disabled = true;
  await flushManual();
  try {
    await api(`${mrUrl()}/submit`, { method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify(isTesterUser() ? { rows: state.mr.rows } : { reviewer: state.mr.reviewer, rows: state.mr.rows }) });
    state.mrErrors = [];
    renderManual();
  } catch (e) {
    state.mrErrors = e.detail?.errors || [];
    await renderManual();
    if ($("#mr-msg")) $("#mr-msg").textContent = state.mrErrors.length
      ? `Not submitted: ${state.mrErrors.length} problem(s), marked in red.` : `Not submitted: ${e.message}`;
  }
}

// A file may hold several reviewers: take this reviewer's rows, or all rows when none carry their name.
async function importManual(file) {
  const all = parseCsv(await file.text()), who = state.mr.reviewer.toLowerCase();
  const mine = all.filter((r) => (r.reviewer || "").trim().toLowerCase() === who);
  const byId = Object.fromEntries((mine.length ? mine : all).map((r) => [r.video_id, r]));
  let n = 0;
  for (const row of state.mr.rows) {
    const r = byId[row.video_id];
    if (!r) continue;
    n++;
    for (const c of state.mr.cols) if (!c.auto && r[c.name] != null) row[c.name] = r[c.name];
  }
  state.mrErrors = [];
  await flushManual();
  await renderManual();
  if ($("#mr-msg")) $("#mr-msg").textContent = `Imported decisions for ${n} of ${state.mr.rows.length} videos (matched by video_id).`;
}

// ------------------------------------------------------------------ campaign recap (step 10)
// Recaps are made in one language at a time: Spanish by default, English as the option. Each language is
// kept on its own, so making the English one leaves the Spanish one in place.
const RECAP_LANGS = { es: "Spanish", en: "English" };
state.recapLang ??= "es";
const recapsOf = (c) => Object.entries(c.recaps || {}).filter(([, r]) => r).map(([lang, r]) => ({ ...c, recap: r, lang }));

function recapPanel(c) {
  const r = c.recap, na = '<span class="na">not available</span>';
  const or = (v) => (v == null || v === "" ? na : esc(v));
  const cut = (x) => `${esc(x.video_id)} from ${fmtTs(x.start_s)} for ${x.length_s == null ? na : `${x.length_s.toFixed(1)}s`} (AI cited ${fmtTs(x.cited_s)})`;
  const cuts = Object.values(r.cuts || {}).flat().filter(Boolean), script = Object.values(r.script || {}).filter(Boolean);
  const links = [r.video_url && `<a href="${esc(r.video_url)}" download>Download mp4</a>`,
    r.chart_url && `<a href="${esc(r.chart_url)}" target="_blank" rel="noopener">chart image</a>`].filter(Boolean).join(" · ");
  return `<h3>${esc(c.brand)} · ${esc(c.campaign_id)} · ${esc(RECAP_LANGS[r.language] || r.language || "not available")} · ${r.duration_s == null ? na : `${esc(r.duration_s)}s`}</h3>
    <div class="bento">
      <section class="panel tile t-4" aria-label="Recap video">${r.video_url ? `<video controls playsinline preload="metadata" src="${esc(r.video_url)}">
        ${r.captions_url ? `<track kind="captions" srclang="${esc(r.language)}" label="Narration" src="${esc(r.captions_url)}">` : ""}</video>`
        : `<p>No video file for this recap. Generate it again in the table above.</p>`}</section>
      <section class="panel tile t-8"><h3>Facts</h3>
        <dl class="features">
          <dt>Top-scored video</dt><dd>${or(r.top_video)}</dd>
          <dt>Do-not-scale example</dt><dd>${esc(r.do_not_scale_video || "none in this campaign")}</dd>
          <dt>Clips</dt><dd>${cuts.map(cut).join("<br>") || na}</dd>
          <dt>Voice</dt><dd>${esc(r.voice || "macOS say")} · ${or(r.language)}${r.tempo > 1 ? ` · sped up ×${esc(r.tempo)}` : ""}</dd>
          <dt>Generated</dt><dd>${or(r.generated_at)}</dd>
        </dl>
        <h3 style="margin-top:16px">Narration</h3>
        ${script.length ? `<ol class="reasons">${script.map((x) => `<li>${esc(x)}</li>`).join("")}</ol>` : `<p>${na}</p>`}
        <p class="hint">${r.video_url && r.captions_url ? `Captions are burned into the video; the same text is in the
          <a href="${esc(r.captions_url)}" download>.vtt file</a>. ` : ""}${links}</p>
      </section>
    </div>`;
}

async function renderRecap(message = "", isError = false) {
  main.innerHTML = `<p class="empty">Loading…</p>`;
  let cs;
  try { cs = await api("/api/campaigns"); }
  catch (e) { main.innerHTML = `<p class="empty">Error: ${esc(e.message)}</p>`; return; }
  if (state.view !== "recap") return;
  const lang = RECAP_LANGS[state.recapLang] ? state.recapLang : "es";
  main.innerHTML = `
    <section class="panel"><h3>Campaign recap videos</h3>
      <label class="recap-lang">Language
        <select id="recap-lang" aria-label="Recap language">${Object.entries(RECAP_LANGS).map(([k, n]) =>
          `<option value="${k}" ${k === lang ? "selected" : ""}>${n}</option>`).join("")}</select></label>
      <div class="tablewrap"><table><tr><th>Campaign</th><th>Brand</th><th>Videos scored</th><th>Prompt</th><th>Recap (${RECAP_LANGS[lang]})</th><th></th></tr>
      ${cs.map((c) => {
        const canGenerate = c.scored >= c.videos;
        const promptLabel = c.prompt_id ? esc(c.prompt_id) : "—";
        const titleHint = canGenerate ? "" : `title="${c.videos - c.scored} video(s) still unscored in this run"`;
        const r = (c.recaps || {})[lang];
        return `<tr><td>${esc(c.campaign_id)}</td><td>${esc(c.brand)} · ${esc(c.brand_category)}</td>
        <td class="num">${c.scored} / ${c.videos}</td>
        <td><code>${promptLabel}</code></td>
        <td>${r ? `${r.duration_s}s · ${esc(r.generated_at)}` : '<span class="muted">not generated</span>'}</td>
        <td><button class="btn ${r ? "ghost" : ""} small" data-recap="${esc(c.campaign_id)}" data-lang="${lang}"
          data-force="${r ? "true" : "false"}" ${canGenerate ? "" : "disabled"} ${titleHint}>
          ${r ? `Regenerate in ${RECAP_LANGS[lang]}` : `Generate in ${RECAP_LANGS[lang]}`}</button></td></tr>`;
      }).join("")}</table></div>
      <p class="hint">A recap highlights the top-scored video and one instructive do-not-scale example, cut at AI-cited timestamps with narration from verified facts.</p>
      <div id="recap-spinner" class="recap-loading" hidden><span class="recap-spinner-icon"></span> <span id="recap-status-text">Assembling recap video…</span></div>
      <p id="recap-msg" class="msg ${isError ? "error-alert" : ""}">${esc(message)}</p></section>
    ${cs.flatMap(recapsOf).map(recapPanel).join("") || `<section class="panel"><h3>No recap video yet</h3>
      <p>Generate one in the table above. A campaign needs every video scored first.</p></section>`}`;
}

async function makeRecap(btn) {
  btn.disabled = true;
  const spinner = $("#recap-spinner");
  const statusText = $("#recap-status-text");
  const msg = $("#recap-msg");
  if (spinner) spinner.hidden = false;
  const lang = RECAP_LANGS[btn.dataset.lang] ? btn.dataset.lang : "es";
  if (statusText) statusText.textContent = `Writing the ${RECAP_LANGS[lang]} script, synthesizing voice, and assembling ${btn.dataset.recap}… (about 30s)`;
  if (msg) { msg.textContent = ""; msg.className = "msg"; }
  try {
    await api(`/api/campaigns/${encodeURIComponent(btn.dataset.recap)}/recap?force=${btn.dataset.force}&language=${lang}`, { method: "POST" });
    await renderRecap(`${RECAP_LANGS[lang]} recap generated successfully for ${btn.dataset.recap}!`);
  } catch (e) {
    await renderRecap(`Failed to generate recap for ${btn.dataset.recap}: ${e.message}`, true);
  }
}

// ------------------------------------------------------------------ stopped runs (admin, FEAT-019)
// Top-level admin page #/stopped: every partial bulk job and partial session run (GET /api/admin/stopped), why it
// stopped and when a usage limit resets. Resume is manual only: pick where it runs (Claude API, paid; this machine,
// subscription; or another configured provider) and the model (default: the run's model id), Preview (GET .../resume/plan,
// no model call), then Resume. Resume stays disabled until the preview matches the current choice, nothing blocks and,
// on a paid provider, the confirm box is ticked. Like the bulk panel it has its own provider / model picker (never
// PUT /api/llm) and never opens a session: the open session stays as it was.
state.sr = null;
const SR_PROVIDERS = [["anthropic", "Claude API (paid)"], ["claude_code", "This machine (subscription)"]];
const SR_ACTION = { resume: "Resume in place: the same run continues on the same provider",
  mixed: "Continue as a mixed run: the same run, the same model id, the missing videos on another provider",
  child: "New child run: another model id, so a new session copy is scored" };
const SR_REASON = { cancelled: "Cancelled by an admin", interrupted: "Interrupted (the server stopped mid-run)",
  stop_error: "Stopped by a provider error", errors: "Finished with failed videos" };
const srNa = () => `<span class="na">${NA}</span>`;
const hhmm = (d) => `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
// resets_at is epoch seconds (a usage-limit reset); shown in local time, with the date when it is not today
function srResets(t, now = Date.now()) {
  if (t == null || !Number.isFinite(+t)) return srNa();
  const d = new Date(+t * 1000), today = new Date(now);
  const at = `${d.toDateString() === today.toDateString() ? "" : `${d.toLocaleDateString([], { month: "short", day: "numeric" })} `}${hhmm(d)}`;
  return d.getTime() <= now ? `resumable now <span class="hint">(limit reset at ${esc(at)})</span>` : `resumable after <b>${esc(at)}</b>`;
}
const srKind = (x) => (x.kind === "run" ? "Session run" : x.origin === "run_resume" ? "Run resume" : "Bulk job");
const srMixed = (mixed, providers) => (mixed ? ` <span class="chip mixed" title="Scored on more than one provider with the same model id">mixed${providers?.length ? `: ${providers.map(esc).join(" + ")}` : ""}</span>` : "");
const srCount = (a, b) => `${a == null ? srNa() : esc(a)} / ${b == null ? srNa() : esc(b)}`;
const srRowKey = (x) => `${x.kind}:${x.kind === "run" ? x.session_id : x.job_id}`;
const srKey = (s) => JSON.stringify([s.rowKey, s.provider, s.model]);
const srPaid = (p) => !!(p && (p.paid || p.confirm_required));
const srCanResume = (s) => !!(s?.plan && s.planKey === srKey(s) && s.plan.can_start && !state.job?.running
  && (!srPaid(s.plan) || s.confirmed));
const srRow = (s) => s?.list?.find((x) => srRowKey(x) === s.rowKey) || null;

async function openStoppedRuns() {
  if (!isAdminUser()) return renderHome();
  setView("stopped");
  clearInterval(state.timerId);
  if (location.hash !== "#/stopped") location.hash = "#/stopped";
  return renderStopped();
}

async function renderStopped(msg = "") {
  if (!isAdminUser()) return renderHome();
  setView("stopped");
  let list, info, job;
  try { [list, info, job] = await Promise.all([api("/api/admin/stopped"), api("/api/llm"), api("/api/pipeline/status").catch(() => null)]); }
  catch (e) { main.innerHTML = `<p class="empty">Error: ${esc(e.message)}</p>`; return; }
  if (state.view !== "stopped") return;
  if (job) state.job = job;
  state.sr = Object.assign(state.sr || { rowKey: null, provider: null, model: "", plan: null, planKey: null, confirmed: false, jobId: null }, { list, info });
  const s = state.sr;
  if (s.rowKey && !srRow(s)) Object.assign(s, { rowKey: null, plan: null, planKey: null, confirmed: false });
  const n = list?.length || 0;
  main.innerHTML = `<div class="bento">
    <section class="panel tile pg t-8"><h1>${n ? `${plural(n, "stopped run")}` : "Nothing is stopped"}</h1>
      <p>Bulk jobs and session runs that stopped before every video was scored.</p>
      <p class="msg" id="sr-msg" role="status">${esc(msg)}</p></section>
    <section class="panel tile pg soft t-4"><h2>Before you resume</h2>
      <p>Nothing resumes on its own. Resume asks where to run (the Claude API is billed, this machine uses the Claude Code
        subscription), previews the calls without any model call, and scores only the missing videos.</p></section>
    <section class="panel tile sr-dialog" id="sr-dialog" role="dialog" aria-label="Resume a stopped run"${s.rowKey ? "" : " hidden"}>${srDialogHtml(s)}</section>
  </div><div id="sr-list">${srListHtml(s)}</div>`;
  if (s.rowKey) srModels(s.provider);
  if (state.job?.running) { updateJobBanner(state.job); srPoll(); }
}

function srListHtml(s) {
  if (!s.list?.length) return '<section class="panel"><p>No stopped run: every bulk job and session run finished.</p></section>';
  const busy = !!state.job?.running;
  return `${busy ? '<p class="hint">A job is running; resume after it finishes.</p>' : ""}<div class="bento">
    ${s.list.map((x) => `<section class="panel tile item${srRowKey(x) === s.rowKey ? " current" : ""}">
      <header><h3>${x.name ? esc(x.name) : srNa()}</h3>
        <p>${esc(srKind(x))}${x.kind === "bulk" && x.mode ? ` · ${esc(x.mode === "score_only" ? "score-only" : "full")}` : ""}${
          x.kind === "run" && x.run_n != null ? ` · run ${String(x.run_n).padStart(3, "0")}` : ""}</p>
        ${x.collection ? `<p>in ${esc(x.collection.name || x.collection.id)}${x.collection.index != null ? ` · run ${String(x.collection.index).padStart(3, "0")}` : ""}</p>` : ""}
        <p class="hint"><code>${esc(x.id)}</code></p></header>
      <p class="step">${srCount(x.scored, x.videos)} videos scored</p>
      ${x.scored != null && x.videos ? `<progress value="${esc(x.scored)}" max="${esc(x.videos)}" aria-label="Videos scored"></progress>` : ""}
      <dl class="facts">
        <dt>Stopped</dt><dd>${esc(SR_REASON[x.reason] || x.reason || NA)}${x.stop_error ? `<div class="err">${esc(x.stop_error)}</div>` : ""}</dd>
        <dt>Prompt</dt><dd>${x.prompt_id ? esc(x.prompt_id) : srNa()}</dd>
        <dt>Model</dt><dd>${x.provider ? esc(x.provider) : srNa()} / ${x.model ? esc(x.model) : srNa()}${srMixed(x.mixed)}</dd>
        <dt>Resumable</dt><dd>${srResets(x.resets_at)}</dd>
        <dt>Updated</dt><dd>${x.updated_at ? esc(localTime(x.updated_at)) : srNa()}</dd></dl>
      <footer><button class="btn ink small" data-sr-open="${esc(srRowKey(x))}" ${busy ? "disabled" : ""}>Resume…</button></footer></section>`).join("")}</div>`;
}

function srPickerHtml(s) {
  const info = s.info, ok = (p) => !!(p && p.configured && !p.missing_sdk);
  const two = SR_PROVIDERS.map(([id]) => id);
  const opt = (id, name) => {
    const p = info?.providers?.find((x) => x.id === id);
    return `<label class="llm-opt${ok(p) ? "" : " off"}" title="${esc(llmReason(p))}"><input type="radio" name="sr-provider" value="${esc(id)}"
      ${s.provider === id ? "checked" : ""} ${ok(p) ? "" : "disabled"}> <b>${esc(name)}</b> <span class="hint">${esc(llmReason(p))}</span></label>`;
  };
  const others = (info?.providers || []).filter((x) => !two.includes(x.id) && ok(x));
  return `<fieldset class="llm-two" aria-label="Where the resume runs"><legend>Resume on</legend>
      ${SR_PROVIDERS.map(([id, name]) => opt(id, name)).join("")}
      ${others.map((x) => opt(x.id, x.label || x.id)).join("")}</fieldset>
    <div class="row llm"><label>Model <input id="sr-model" list="sr-models" autocomplete="off" value="${esc(s.model)}" placeholder="loading…"></label>
      <datalist id="sr-models"></datalist><span class="hint" id="sr-model-msg"></span></div>
    <p class="hint">The same model id on another provider continues the run as a mixed run; another model id makes a new child run.</p>`;
}

function srPlanHtml(s) {
  const p = s.plan;
  if (!p) return '<p class="hint">Preview shows what the resume does, the model calls and anything that blocks it. Resume unlocks after a current preview with no blocking issue.</p>';
  const stale = s.planKey !== srKey(s), st = p.settings || {};
  const blocking = p.blocking?.length ? `<div class="banner danger"><b>Blocking:</b><ul>${p.blocking.map((x) => `<li>${esc(x.message || x.code)}</li>`).join("")}</ul></div>` : "";
  const confirm = srPaid(p) && p.can_start ? `<label class="br-confirm"><input type="checkbox" id="sr-confirm" ${s.confirmed ? "checked" : ""} ${stale ? "disabled" : ""}>
      I confirm this paid resume on ${esc(st.provider)}: about ${esc(p.calls?.total ?? NA)} billed model calls.</label>` : "";
  const c = p.calls || {};
  return `${stale ? '<p class="banner warn">The provider or model changed since this preview: preview again before resuming.</p>' : ""}
    <p><b>${esc(SR_ACTION[p.action] || p.action || NA)}</b>${p.run_n != null ? ` <span class="hint">(run ${String(p.run_n).padStart(3, "0")})</span>` : ""}</p>
    <table class="br-calls"><tr><th>Settings</th><th>Vision</th><th>Scoring</th><th>Total</th><th>Runs on</th></tr>
      <tr><td>${st.prompt_id ? esc(st.prompt_id) : srNa()} · ${st.provider ? esc(st.provider) : srNa()} / ${st.model ? esc(st.model) : srNa()}</td>
        <td class="num">${c.vision ?? srNa()}</td><td class="num">${c.scoring ?? srNa()}</td><td class="num"><b>${c.total ?? srNa()}</b></td>
        <td>${p.execution_mode === "local_machine" ? "this machine" : p.execution_mode === "cloud_api" ? "cloud API" : NA}${srPaid(p) ? ' · <span class="warn-text">paid</span>' : ""}</td></tr></table>
    ${blocking}${p.confirm_text ? `<p class="hint">${esc(p.confirm_text)}</p>` : ""}${confirm}`;
}

function srDialogHtml(s) {
  const x = srRow(s);
  if (!x) return "";
  return `<div class="row"><h4 style="margin:0">Resume ${esc(srKind(x).toLowerCase())}: ${x.name ? esc(x.name) : srNa()}</h4>
      <button class="btn ghost small" id="sr-close">Close</button></div>
    <p class="hint">Stopped on ${x.provider ? esc(x.provider) : NA} / ${x.model ? esc(x.model) : NA} · ${srCount(x.scored, x.videos)} scored ·
      ${esc(SR_REASON[x.reason] || x.reason || NA)} · ${srResets(x.resets_at)}</p>
    ${srPickerHtml(s)}
    <div class="row"><button class="btn ghost" id="sr-preview" ${state.job?.running ? "disabled" : ""}>Preview</button><span class="msg" id="sr-dmsg"></span></div>
    <div id="sr-plan">${srPlanHtml(s)}</div>
    <div class="row"><button class="btn" id="sr-go" ${srCanResume(s) ? "" : "disabled"}>Resume</button>
      ${state.job?.running ? '<span class="hint">A job is running; wait for it to finish.</span>' : ""}</div>`;
}

function srRedrawPlan() {
  const s = state.sr;
  if ($("#sr-plan")) $("#sr-plan").innerHTML = srPlanHtml(s);
  if ($("#sr-go")) $("#sr-go").disabled = !srCanResume(s);
}

function srOpen(key) {
  const s = state.sr, x = s?.list?.find((r) => srRowKey(r) === key);
  if (!x) return;
  Object.assign(s, { rowKey: key, provider: x.provider || "", model: x.model || "", plan: null, planKey: null, confirmed: false });
  const d = $("#sr-dialog");
  if (!d) return;
  d.hidden = false;
  d.innerHTML = srDialogHtml(s);
  if ($("#sr-list")) $("#sr-list").innerHTML = srListHtml(s);
  srModels(s.provider);
  d.scrollIntoView?.({ block: "nearest" });
}

async function srModels(pid) {
  if (!pid) return;
  const r = await api(`/api/llm/models?provider=${encodeURIComponent(pid)}`).catch((e) => ({ models: [], error: e.message }));
  if (state.sr?.provider !== pid || !$("#sr-models")) return;       // the provider changed meanwhile
  $("#sr-models").innerHTML = (r.models || []).map((m) => `<option value="${esc(m.id)}">${esc(visionNote(m.vision))}</option>`).join("");
  $("#sr-model").placeholder = r.models?.length ? "choose or type a model id" : "type a model id";
  const msg = $("#sr-model-msg");
  msg.className = r.error ? "hint err" : "hint";
  msg.textContent = r.error ? `Model list unavailable: ${r.error}` : `${plural(r.models?.length || 0, "model")} listed for ${pid}.`;
}

// Any provider / model change keeps the old preview on screen, marked stale, so Resume stays disabled until a new one.
function srChanged() { state.sr.confirmed = false; srRedrawPlan(); }

const srBase = (x) => (x.kind === "run" ? `/api/admin/runs/${encodeURIComponent(x.session_id)}` : `/api/bulk/${encodeURIComponent(x.job_id)}`);

async function srPreview() {
  const s = state.sr, x = srRow(s), msg = $("#sr-dmsg");
  if (!x) return;
  const q = new URLSearchParams();
  if (s.provider) q.set("provider", s.provider);
  if (s.model) q.set("model", s.model);
  const key = srKey(s);
  if (msg) msg.textContent = "Planning (no model call)…";
  try {
    s.plan = await api(`${srBase(x)}/resume/plan?${q}`);
    s.planKey = key; s.confirmed = false;
    if (msg) msg.textContent = "";
  } catch (e) { s.plan = null; s.planKey = null; if (msg) msg.textContent = `No preview: ${srErrorText(e)}`; }
  srRedrawPlan();
}

// 409 {code, message, preview} / 422 {code: key_rejected, message} or a plain string
function srErrorText(e) {
  const d = e.detail;
  if (d && typeof d === "object" && d.code === "key_rejected") return `the ${state.sr?.provider || "provider"} key was rejected: ${d.message}`;
  return (d && typeof d === "object" ? d.message : null) || e.message;
}

async function srResume(btn) {
  const s = state.sr, x = srRow(s);
  if (!x || !srCanResume(s)) return;
  btn.disabled = true;
  const st = s.plan.settings || {};           // exactly what was previewed (the server resolved the defaults)
  const body = { provider: st.provider || s.provider, model: st.model || s.model, confirm: !!(srPaid(s.plan) && s.confirmed) };
  const msg = $("#sr-dmsg");
  try {
    const res = await api(`${srBase(x)}/resume`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
    s.jobId = res.job_id; s.plan = null; s.planKey = null; s.confirmed = false;
    if (res.status) state.job = res.status;
    if (msg) msg.textContent = `Resumed as job ${res.job_id}.`;
    updateJobBanner(state.job);
    if ($("#sr-preview")) $("#sr-preview").disabled = !!state.job?.running;
    if ($("#sr-list")) $("#sr-list").innerHTML = srListHtml(s);
    srRedrawPlan();
    srPoll();
  } catch (e) {
    if (e.detail?.code === "confirm_required" && e.detail.preview) {      // the preview the server holds: confirm on it
      s.plan = e.detail.preview; s.planKey = srKey(s); s.confirmed = false;
      if (msg) msg.textContent = "Confirm the paid resume below, then press Resume.";
    } else if (msg) msg.textContent = `Not resumed: ${srErrorText(e)}`;
    srRedrawPlan();
  }
}

// Progress: the bulk-variant banner (updateJobBanner, with Cancel) from /api/pipeline/status; the list once it ends.
function srPoll() {
  clearInterval(state.srPollId);
  state.srPollId = setInterval(async () => {
    let job;
    try { job = await api("/api/pipeline/status"); } catch (_) { return; }
    state.job = job;
    updateJobBanner(job);
    if (!job.running) {
      clearInterval(state.srPollId);
      if (state.view === "stopped") renderStopped(state.sr?.jobId ? `Job ${state.sr.jobId} finished (${job.bulk?.status || "see the list"}).` : "");
    }
  }, 1500);
}

// ------------------------------------------------------------------ events
main.addEventListener("change", (ev) => {
  if (state.view === "reports" && ev.target.closest?.("#rep-root")) return repHandleChange(ev.target);
  if (ev.target.id === "run-prompt") { state.runPrompt = ev.target.value; refreshRunLine(); }
  if (state.br && ev.target.closest?.("#br-panel")) {          // bulk run settings: any change makes the preview stale
    const t = ev.target, b = state.br;
    if (t.dataset.brSel) { b.sel[t.checked ? "add" : "delete"](t.dataset.brSel); return brChanged(); }
    if (t.id === "br-prompt") { b.prompt = t.value; return brChanged(); }
    if (t.id === "br-provider") { b.provider = t.value; b.model = brDefaultModel(b.info, t.value); $("#br-model").value = b.model; brModels(t.value); return brChanged(); }
    if (t.id === "br-model") { b.model = t.value.trim(); return brChanged(); }
    if (t.name === "br-mode") { b.mode = t.value; if ($("#br-mode-hint")) $("#br-mode-hint").textContent = `${BR_MODES[b.mode]}.`; return brChanged(); }
    if (t.id === "br-confirm") { b.confirmed = t.checked; if ($("#br-start")) $("#br-start").disabled = !brCanStart(b); return; }
    if (t.id === "br-resume-confirm") { if ($("#br-resume-go")) $("#br-resume-go").disabled = !t.checked; return; }
    if (t.id === "br-filter-coll") { b.filterColl = t.checked; if ($("#br-jobs")) $("#br-jobs").innerHTML = brJobsHtml(b); return; }
  }
  if (state.sr && ev.target.closest?.("#sr-dialog")) {          // resume choice: any change makes the preview stale
    const t = ev.target, sr = state.sr;
    if (t.name === "sr-provider") { sr.provider = t.value; sr.model = srRow(sr)?.model || ""; if ($("#sr-model")) $("#sr-model").value = sr.model; srModels(t.value); return srChanged(); }
    if (t.id === "sr-model") { sr.model = t.value.trim(); return srChanged(); }
    if (t.id === "sr-confirm") { sr.confirmed = t.checked; if ($("#sr-go")) $("#sr-go").disabled = !srCanResume(sr); return; }
  }
  if (ev.target.name === "llm-which") saveLlm(ev.target.value);
  if (ev.target.id === "owner-filter") { state.ownerFilter = ev.target.value; drawHomeLists(); }
  if (ev.target.id === "coll-unique" && state.coll) { state.collUnique = ev.target.checked; openCollection(state.coll.cid, "reviews"); }
  if (ev.target.dataset?.runSel) {
    const cid = ev.target.dataset.cid;
    runSel(cid)[ev.target.checked ? "add" : "delete"](ev.target.dataset.runSel);
    syncRunSel(cid);
  }
  if (ev.target.id === "recap-lang") { state.recapLang = ev.target.value; renderRecap(); }
  if (ev.target.id === "trash-all") main.querySelectorAll("[data-trash-item]").forEach((b) => { b.checked = ev.target.checked; });
  if (ev.target.dataset?.runSelall) {
    const cid = ev.target.dataset.runSelall;
    for (const b of main.querySelectorAll(`[data-run-sel][data-cid="${CSS.escape(cid)}"]`)) {
      b.checked = ev.target.checked;
      runSel(cid)[b.checked ? "add" : "delete"](b.dataset.runSel);
    }
    syncRunSel(cid);
  }
});
main.addEventListener("input", (ev) => {
  if (ev.target.id === "home-find") { state.homeFind = ev.target.value; drawHomeLists(); }
});
main.addEventListener("click", async (ev) => {
  const t = ev.target.closest("button");
  if (!t) return;
  if (t.dataset.homeRuns) {
    const cid = t.dataset.homeRuns, open = !state.openCollections.has(cid);
    state.openCollections[open ? "add" : "delete"](cid);
    drawHomeLists();
    main.querySelector(`[data-home-runs="${CSS.escape(cid)}"]`)?.focus();
    if (open) main.querySelector(`details.coll[data-collection="${CSS.escape(cid)}"]`)?.scrollIntoView({ block: "nearest" });
    return;
  }
  if (state.view === "reports" && t.closest?.("#rep-root") && await repHandleClick(t)) return;
  if (t.dataset.t != null) return seek(+t.dataset.t);
  if (t.dataset.action) return decide(t.dataset.action);
  if (t.id === "card-reload") return openVideo(state.videoId);
  if (t.id === "ov-toggle") return $("#ov").classList.toggle("open");
  if (t.id === "eval-run") return renderResults(true);
  if (t.id === "home-new") { setView("setup"); return resetDataset(); }
  if (t.id === "coll-back") return renderHome();
  if (t.id === "br-cancel") return brCancel(t);
  if (t.id === "br-preview") return brPreview();
  if (t.id === "br-start") return brStart(t);
  if (t.id === "br-sel-coll" || t.id === "br-sel-all" || t.id === "br-sel-none") {
    const b = state.br;
    b.sel = new Set(t.id === "br-sel-none" ? [] : t.id === "br-sel-all" ? b.sessions.map((x) => x.id) : b.runIds);
    main.querySelectorAll("[data-br-sel]").forEach((c) => { c.checked = b.sel.has(c.dataset.brSel); });
    return brChanged();
  }
  if (t.dataset.brJob) { state.br.resumeAsk = null; return brOpenJob(t.dataset.brJob).then(() => $("#br-detail")?.scrollIntoView({ block: "nearest" })); }
  if (t.dataset.brKpis) return brSelectBulkKpis(t.dataset.brKpis, t);
  if (t.id === "coll-bulk-reset") return collResetBulkKpis();
  if (t.id === "br-detail-close") { state.br.jobId = null; state.br.detailJob = null; state.br.resumeAsk = null; $("#br-detail").innerHTML = ""; return; }
  if (t.dataset.brResume) return brResume(t.dataset.brResume, false, t);
  if (t.id === "br-resume-go") return brResume(t.dataset.job, !!$("#br-resume-confirm")?.checked, t);
  if (t.dataset.srOpen) return srOpen(t.dataset.srOpen);
  if (t.id === "sr-close") { Object.assign(state.sr, { rowKey: null, plan: null, planKey: null, confirmed: false }); $("#sr-dialog").hidden = true; $("#sr-list").innerHTML = srListHtml(state.sr); return; }
  if (t.id === "sr-preview") return srPreview();
  if (t.id === "sr-go") return srResume(t);
  if (t.id === "coll-create") return createCollection(t);
  if (t.dataset.openCollection) return openCollection(t.dataset.openCollection);
  if (t.dataset.collTab) return openCollection(t.dataset.cid, t.dataset.collTab);
  if (t.dataset.rvall != null) { state.rvFilter = null; return renderResults(); }
  if (t.dataset.reviewLink) {
    const sid = t.dataset.reviewLink;
    const name = prompt("Enter tester name (or leave empty):", "Guest Tester");
    if (name !== null) {
      try {
        const res = await api(`/api/sessions/${encodeURIComponent(sid)}/review-links`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ reviewer_name: name || "Guest Tester", expires_in_days: 7 })
        });
        prompt("Copy the shareable blind review link below:", `${window.location.origin}${res.review_url}`);
      } catch (e) {
        alert("Error creating review link: " + e.message);
      }
    }
    return;
  }
  if (t.id === "th-save" || t.id === "th-reset") return saveThresholds(t.id === "th-reset");
  if (t.id === "llm-save") return saveLlm();
  if (t.dataset.evaltab) { state.evalTab = t.dataset.evaltab; return renderEval(); }
  if (t.dataset.pv) return promptAction(t.dataset.pv, t.dataset.id, t);
  if (t.id === "gt-lock") return lockTruth();
  if (t.dataset.gtplay != null) return playVideo(state.gt.rows[+t.dataset.gtplay]);
  if (t.dataset.rvplay != null) return playVideo(state.rv.videos[+t.dataset.rvplay]);
  if (t.dataset.rvdel) { state.rvDelete = t.dataset.rvdel; return renderReviews(); }
  if (t.dataset.rvdelno != null) { state.rvDelete = null; return renderReviews(); }
  if (t.dataset.rvdelyes) {
    const who = t.dataset.rvdelyes;
    t.disabled = true;
    try {
      await api(`/api/manual-review?reviewer=${encodeURIComponent(who)}`, { method: "DELETE" });
      state.rvDelete = null;
      if (state.mr?.reviewer === who) state.mr = null;
      await renderReviews();
      if ($("#rv-msg")) $("#rv-msg").textContent = `Deleted ${who}'s review.`;
    } catch (e) { t.disabled = false; if ($("#rv-msg")) $("#rv-msg").textContent = `Not deleted: ${e.message}`; }
    return;
  }
  if (t.dataset.rvsheet) {                   // open that reviewer's own sheet
    $("#reviewer").value = t.dataset.rvsheet;
    try { localStorage.setItem("reviewer", t.dataset.rvsheet); } catch (_) { /* private mode */ }
    state.evalTab = "manual";
    return renderEval();
  }
  if (t.id === "mr-submit") return submitManual();
  if (t.dataset.testerOpen) return openTesterReview(t.dataset.testerOpen);
  if (t.id === "tester-back") return renderHome();
  if (t.dataset.testerCard) return openTesterCard(t.dataset.testerCard);
  if (t.dataset.assignSession) return assignTester(t.dataset.assignSession, t);
  if (t.dataset.unassign) return unassignTester(t.dataset.sid, t.dataset.unassign, t);
  if (t.dataset.testerInputs) return toggleTesterInputs(t.dataset.testerInputs);
  if (t.id === "generate") return generateDataset();
  if (t.dataset.openSession) return openSession(t.dataset.openSession, t.dataset.then, +t.dataset.scored || 0);
  if (t.dataset.copySession) return copySession(t);
  if (t.dataset.deleteSession) return askDeleteSession(t.dataset.deleteSession);
  if (t.dataset.deleteCollection) return askDeleteCollection(t.dataset.deleteCollection);
  if (t.dataset.trashOpen) { state.trashEid = t.dataset.trashOpen; return renderTrash(); }
  if (t.dataset.trashClose != null) { state.trashEid = null; return renderTrash(); }
  if (t.dataset.trashRestore) return restoreTrash(t.dataset.trashRestore, !!t.dataset.standalone, t);
  if (t.dataset.trashPurge) return purgeTrash(t.dataset.trashPurge, t);
  if (t.dataset.deleteRuns) return askDeleteRuns(t.dataset.deleteRuns);
  if (t.dataset.runSelnone) {
    const cid = t.dataset.runSelnone;
    runSel(cid).clear();
    for (const b of main.querySelectorAll(`[data-run-sel][data-cid="${CSS.escape(cid)}"]`)) b.checked = false;
    return syncRunSel(cid);
  }
  if (t.id === "ds-reset") return resetDataset();
  if (t.id === "form-clear") { clearForm(); saveDraft(); renderForm(); $("#form-msg").textContent = ""; return; }
  if (t.id === "ak-upload") return uploadAnswerKeys();
  if (t.dataset.bulkadd) return addBulk(t.dataset.bulkadd, main.querySelector(`[data-bulktext="${CSS.escape(t.dataset.bulkadd)}"]`).value);
  if (t.dataset.addrow || t.dataset.dupvideo) {
    const file = t.dataset.addrow || t.dataset.dupvideo, rows = form.data[file];
    const last = rows[rows.length - 1];
    // a copy keeps the row's video/creator/campaign links, which is what repeats in child tables
    rows.push(t.dataset.dupvideo && last ? { ...blankRow(file), ...Object.fromEntries(formCols(file)
      .filter((c) => c.kind === "ref").map((c) => [c.name, last[c.name]])) } : blankRow(file));
    saveDraft(); renderForm();
    main.querySelector(`[data-file="${CSS.escape(file)}"][data-row="${rows.length - 1}"]`)?.focus();
    return;
  }
  if (t.dataset.delrow != null) {
    form.data[t.dataset.file].splice(+t.dataset.delrow, 1);
    form.errors = form.errors.filter((e) => e.file !== t.dataset.file);   // row numbers shifted
    saveDraft(); renderForm(); refreshRefs();
    return;
  }
  if (t.id === "start") return startPipeline();
  if (t.dataset.recap) return makeRecap(t);
  if (t.id === "tts") {
    if (speechSynthesis.speaking) { speechSynthesis.cancel(); t.textContent = "🔊 Listen to summary"; return; }
    const u = new SpeechSynthesisUtterance(state.card.spoken_summary);
    u.lang = "en-US";
    u.onend = () => (t.textContent = "🔊 Listen to summary");
    t.textContent = "■ Stop";
    speechSynthesis.speak(u);
    return;
  }
  if (t.id === "run") {
    t.disabled = true;
    $("#run-msg").textContent = "Extracting keyframes, transcribing, analysing, scoring… (about 30–60s)";
    try {
      state.card = await api(`/api/videos/${state.videoId}/process`, { method: "POST" });
      renderCard(state.card); loadList();
    } catch (e) { $("#run-msg").textContent = `Failed: ${e.message}`; t.disabled = false; }
  }
});

$("#video-list").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-id]");
  if (b) { setView("review"); openVideo(b.dataset.id); }
});

// Sidebar shortcut: show the Dataset tab (URLs, progress) and start from there.
$("#process-all").addEventListener("click", async () => {
  setView("setup"); clearInterval(state.timerId);
  await renderSetup();
  startPipeline();
});

// A URL is saved as soon as the field is left, so it survives a reload before the run.
main.addEventListener("change", async (ev) => {
  const t = ev.target;
  if (t.id === "bulk-video") { state.bulkVideo = t.value; return; }
  if (t.dataset.bulkfile) { const f = t.files[0]; t.value = ""; if (f) addBulk(t.dataset.bulkfile, await f.text()); return; }
  if (t.id === "gt-confirm") { $("#gt-lock").disabled = !t.checked; return; }
  if (t.id === "llm-provider") return renderLlmPicker(t.value);
  if (t.dataset.rvpick != null) {           // ticking names narrows the Human side; none ticked = everyone
    const picked = [...main.querySelectorAll("[data-rvpick]:checked")].map((x) => x.dataset.rvpick);
    state.rvFilter = picked.length ? new Set(picked) : null;
    return renderResults();
  }
  if (t.id === "gt-import") { importTruth(t.files[0]); t.value = ""; return; }
  if (t.id === "mr-confirm") { $("#mr-submit").disabled = !t.checked; return; }
  if (t.id === "mr-import") { importManual(t.files[0]); t.value = ""; return; }
  if (t.matches(".mc")) return;
  if (t.id === "ds-import") { importCsvs([...t.files]); t.value = ""; return; }
  if (t.matches("input.clip")) return uploadClip(t);
  if (t.matches("input.url-file")) return uploadVideoFile(t);
  if (t.matches(".gc")) return;
  if (t.matches(".fc")) {
    // the change is already in form.data (see the input listener); ids feed the dropdowns
    if (t.dataset.file === CAMPAIGN) {
      const ready = campaignReady();
      const hasLock = !!$("#ds-form .locked");
      if (hasLock === ready) renderForm();   // unlock / lock the rest
      return;
    }
    if (REF_KEY[t.dataset.file] === t.dataset.col) refreshRefs();
    return;
  }
  if (!t.matches("input.url")) return;
  const td = main.querySelector(`td.st[data-id="${CSS.escape(t.dataset.id)}"]`);
  try {
    await api(`/api/videos/${encodeURIComponent(t.dataset.id)}/url`, {
      method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ url: t.value.trim() }) });
    const v = (await listVideos()).find((x) => x.video_id === t.dataset.id);
    if (td && v) td.innerHTML = videoStatus(v, state.job);
  } catch (e) { if (td) td.innerHTML = `<span class="err">${esc(e.message)}</span>`; }
});

// Typing updates the form data directly; the table is not re-rendered, so focus stays put.
main.addEventListener("input", (ev) => {
  const t = ev.target;
  if (t.id === "rep-filter-campaign" && state.rep) { state.rep.filters.campaign = t.value; return; }
  if (t.matches(".mc")) {
    const i = +t.dataset.mr, row = state.mr.rows[i];
    row[t.dataset.col] = t.value;
    if (t.classList.contains("invalid")) { t.classList.remove("invalid"); t.removeAttribute("title"); }
    const start = state.mrStart[row.video_id];
    if (t.dataset.col === "decision" && t.value && start && !String(row.minutes_spent ?? "").trim()) {
      row.minutes_spent = Math.max(0.1, (Date.now() - start) / 60000).toFixed(1);
      const m = main.querySelector(`.mc[data-mr="${i}"][data-col="minutes_spent"]`);
      if (m) m.value = row.minutes_spent;
    }
    return saveManual();
  }
  if (t.matches(".gc")) {
    state.gt.rows[+t.dataset.gt][t.dataset.col] = t.value;
    if (t.classList.contains("invalid")) { t.classList.remove("invalid"); t.removeAttribute("title"); }
    return saveTruth();
  }
  if (!t.matches(".fc")) return;
  form.data[t.dataset.file][+t.dataset.row][t.dataset.col] = t.value;
  if (t.classList.contains("invalid")) { t.classList.remove("invalid"); t.removeAttribute("title"); }
  if (t.dataset.file === CAMPAIGN) {
    if (campaignReady()) $("#generate")?.removeAttribute("disabled");
    else $("#generate")?.setAttribute("disabled", "");
  }
  saveDraft();
});

// Home and a parent's dashboard are outside any session; Dataset, Review, Evaluation and Recap are sub-items
// of the open session (shown with the video list, under a breadcrumb).
function refreshCrumb() {
  $("#crumb").textContent = [state.session?.collection?.name, state.session?.name].filter(Boolean).join(" › ");
}
const SESSION_VIEWS = ["setup", "review", "eval", "recap"];
function setView(v) {
  state.view = v;
  if (v !== "coll") state.coll = null;
  if (v !== "reports") state.repHash = null;
  if (!(v === "coll" || v === "prompts" || v === "users" || v === "trash" || v === "stopped" || v === "reports") && /^#\/(collections\/|prompts$|users$|trash$|stopped$|reports(?:$|\?))/.test(location.hash)) history.replaceState(null, "", location.pathname + location.search);
  const inside = SESSION_VIEWS.includes(v);
  $("#session-tabs").hidden = !inside;
  $(".layout").classList.toggle("wide", !inside);
  $("#tab-home").classList.toggle("active", !inside && v !== "prompts" && v !== "users" && v !== "trash" && v !== "stopped" && v !== "reports");
  $("#tab-trash")?.classList.toggle("active", v === "trash");
  $("#tab-stopped")?.classList.toggle("active", v === "stopped");
  $("#tab-prompts").classList.toggle("active", v === "prompts");
  $("#tab-reports")?.classList.toggle("active", v === "reports");
  const tabUsers = $("#tab-users");
  if (tabUsers) tabUsers.classList.toggle("active", v === "users");
  $("#admin-menu > summary")?.classList.toggle("active", v === "users" || v === "trash" || v === "stopped");
  $("#review-controls").hidden = isTesterUser() || (v !== "review" && v !== "eval");
  $("fieldset.mode").hidden = isTesterUser() || v !== "review";
  refreshCrumb();
  for (const name of SESSION_VIEWS) $(`#tab-${name}`).classList.toggle("active", v === name);
}
$("#tab-prompts").addEventListener("click", () => openPromptLibrary());
$("#tab-reports")?.addEventListener("click", () => openReports());
$("#tab-home").addEventListener("click", () => renderHome());
$("#tab-users")?.addEventListener("click", () => openUsersView());
$("#tab-trash")?.addEventListener("click", () => openTrash());
$("#tab-stopped")?.addEventListener("click", () => openStoppedRuns());
$("#tab-setup").addEventListener("click", () => { setView("setup"); clearInterval(state.timerId); renderSetup(); });
$("#tab-recap").addEventListener("click", () => { setView("recap"); clearInterval(state.timerId); renderRecap(); });
$("#tab-review").addEventListener("click", () => { setView("review"); state.card ? showCard() : (main.innerHTML = '<p class="empty">Select a video.</p>'); });
$("#tab-eval").addEventListener("click", () => { setView("eval"); clearInterval(state.timerId); renderEval(); });
document.querySelectorAll('input[name="mode"]').forEach((r) =>
  r.addEventListener("change", () => { if (state.view === "review" && state.card) showCard(); }));

const savedName = (() => { try { return localStorage.getItem("reviewer") || ""; } catch (_) { return ""; } })();
$("#reviewer").value = savedName;
$("#reviewer").addEventListener("change", (e) => { try { localStorage.setItem("reviewer", e.target.value); } catch (_) { /* private mode */ } });
$("#reviewer").addEventListener("change", () => { if (state.view === "eval" && state.evalTab === "manual") renderEval(); });

// Manual review timing starts when a row is first touched.
main.addEventListener("focusin", (ev) => {
  const tr = ev.target.closest("tr[data-mrrow]");
  if (tr && state.mr) state.mrStart[state.mr.rows[+tr.dataset.mrrow].video_id] ||= Date.now();
});

// Navigation and routing will initialize after authentication is verified.

async function createCollection(btn) {
  const msg = $("#coll-msg"), name = $("#coll-name").value.trim();
  if (!name) { msg.textContent = "Give the parent a name."; return; }
  btn.disabled = true;
  msg.textContent = "Copying the session…";
  try {
    await api("/api/collections", { method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ source: $("#coll-source").value, name, children: +$("#coll-n").value || 0 }) });
    await renderHome();
  } catch (e) { btn.disabled = false; msg.textContent = `Not created: ${e.message}`; }
}

// --- Admin User Management View & Modals (FEAT-009) --------------------------

async function openUsersView() {
  if (!currentUser || currentUser.role !== "admin") {
    renderHome();
    return;
  }
  setView("users");
  location.hash = "#/users";
  await renderUsers();
}

async function renderUsers() {
  setView("users");
  main.innerHTML = `<div class="bento">
      <section class="panel tile pg t-8"><h1 id="users-count">Users</h1>
        <p id="users-roles">Everyone who can sign in, with their role and brand.</p></section>
      <section class="panel tile pg go t-4"><h2>Add someone</h2><p>Set their email, password, role and brand.</p>
        <div class="row"><button id="btn-create-user" class="btn ink">+ Create User</button></div></section>
      <aside id="activity-drawer" class="panel tile activity-drawer" hidden aria-label="User activity"></aside>
    </div>
    <div class="bento" id="users-list"><p class="hint">Loading users…</p></div>
    <div id="users-other-activity"></div>`;

  $("#btn-create-user")?.addEventListener("click", () => openUserModal());

  try {
    const [users, ov] = await Promise.all([api("/api/admin/users"), api("/api/admin/users/activity").catch(() => null)]);
    const acts = new Map((ov?.users || []).map((a) => [a.user_id, a]));
    const box = $("#users-list");
    if (!box) return;
    if (!users.length) {
      box.innerHTML = '<p class="hint">No users found.</p>';
      return;
    }
    const roles = {};
    for (const u of users) roles[u.role] = (roles[u.role] || 0) + 1;
    $("#users-count").textContent = plural(users.length, "user");
    $("#users-roles").textContent = Object.entries(roles).map(([r, n]) => plural(n, r)).join(" · ");
    box.innerHTML = users.map(u => {
      const isSelf = currentUser && currentUser.id === u.id;
      return `<section class="panel tile item" data-user-id="${esc(u.id)}">
          <header><h3>${esc(u.name || "—")}</h3>
            <p>${esc(u.email)}</p>
            <p><span class="chip ${esc(u.role)}">${esc(u.role.toUpperCase())}</span>${u.brand_name ? ` <span class="chip">${esc(u.brand_name)}</span>` : ""}</p></header>
          <p>${activitySummary(acts.get(u.id))}</p>
          <footer>
            <div class="row">
              <button class="btn line small btn-activity-user" data-activity-user="${esc(u.id)}">Activity</button>
              <button class="btn ghost small btn-edit-user" data-id="${esc(u.id)}" data-name="${esc(u.name)}" data-email="${esc(u.email)}" data-role="${esc(u.role)}" data-brand="${esc(u.brand_name || "")}">Edit</button>
              ${isSelf ? '<button class="btn ghost small" disabled title="Cannot delete your active account">Active</button>' : `<button class="btn danger small btn-del-user" data-id="${esc(u.id)}" data-email="${esc(u.email)}">Delete</button>`}
            </div><code>${esc(u.id)}</code>
          </footer></section>`;
    }).join("");

    // Activity not tied to a current account: deleted users, blind-link reviewers, sessions without an owner.
    const others = (ov?.users || []).filter((a) => a.kind !== "user");
    const otherEl = $("#users-other-activity");
    if (otherEl && others.length) otherEl.innerHTML = `<section class="panel"><h2>Other activity</h2>
      <ul class="activity-others">${others.map((a) => `<li><b>${esc(a.name || `${a.user_id} (deleted user)`)}</b>
        <span class="chip muted">${esc(a.kind === "deleted" ? "deleted user" : a.kind)}</span> ${activitySummary(a)}
        <button class="btn ghost small btn-activity-user" data-activity-user="${esc(a.user_id)}">Activity</button></li>`).join("")}</ul></section>`;
    main.querySelectorAll(".btn-activity-user").forEach((btn) => {
      btn.addEventListener("click", () => openActivityDrawer(btn.dataset.activityUser));
    });

    box.querySelectorAll(".btn-edit-user").forEach(btn => {
      btn.addEventListener("click", () => openUserModal({
        id: btn.dataset.id,
        name: btn.dataset.name,
        email: btn.dataset.email,
        role: btn.dataset.role,
        brand_name: btn.dataset.brand,
      }));
    });

    box.querySelectorAll(".btn-del-user").forEach(btn => {
      btn.addEventListener("click", async () => {
        if (!confirm(`Delete user ${btn.dataset.email}? This action cannot be undone.`)) return;
        try {
          await api(`/api/admin/users/${encodeURIComponent(btn.dataset.id)}`, { method: "DELETE" });
          await renderUsers();
        } catch (e) {
          alert(`Failed to delete user: ${e.message}`);
        }
      });
    });
  } catch (err) {
    const box = $("#users-list");
    if (box) box.innerHTML = `<p class="hint err">Failed to load users: ${esc(err.message)}</p>`;
  }
}

// --- Admin per-user activity (FEAT-014) ---------------------------------------
// Read-only: GET /api/admin/users/activity (overview) and /api/admin/users/<id>/activity (drawer). Missing values
// render "not available", never 0. Rows attributed to the session owner from older records are marked "inferred".

const NA_TXT = "not available";
const agreeRate = (a) => (a?.rate == null ? NA_TXT : `${Math.round(a.rate * 100)}% of ${a.compared}`);

function activitySummary(a) {
  if (!a) return `<span class="hint">${NA_TXT}</span>`;
  const d = a.decisions || {};
  return `<span class="hint activity-summary">${plural(a.sessions_owned ?? 0, "session")} · ${plural(d.total ?? 0, "decision")}
    · agrees with AI: ${esc(agreeRate(d.agreement))}${d.inferred ? ` · ${d.inferred} inferred` : ""}</span>`;
}

function verdictCounts(c) {
  const by = c?.by_verdict || {};
  return Object.entries(by).filter(([, n]) => n).map(([v, n]) => `${chip(v)} ${n}`).join(" ") || `<span class="hint">no decisions</span>`;
}

const inferredMark = (x) => (x?.inferred ? ' <span class="chip muted" title="Older record without a user id: attributed to the session owner">inferred</span>' : "");
const agreeCell = (v) => (v == null ? NA_TXT : v ? "yes" : "no");
const elapsedCell = (ms) => (ms == null ? NA_TXT : `${(ms / 1000).toFixed(1)} s`);

function activityRunRows(runs) {
  if (!runs.length) return `<p class="hint">No run started.</p>`;
  return `<table class="users-table activity-table"><thead><tr><th>Session</th><th>Run</th><th>Prompt</th><th>Provider / model</th>
      <th>Started</th><th>Status</th></tr></thead><tbody>${runs.map((r) => `<tr>
      <td>${esc(r.session_name || r.session_id)}</td><td>${r.n == null ? NA_TXT : String(r.n).padStart(3, "0")}</td>
      <td>${esc(r.prompt_id || NA_TXT)}</td><td>${esc(r.provider || NA_TXT)} / ${esc(r.model || NA_TXT)}</td>
      <td>${esc(localTime(r.started_at) || NA_TXT)}</td><td>${esc(r.status || NA_TXT)}${inferredMark(r)}</td></tr>`).join("")}</tbody></table>`;
}

function activitySession(s) {
  const decs = s.decisions || [];
  return `<details class="activity-session" data-activity-session="${esc(s.id)}">
    <summary><b>${esc(s.name || s.id)}</b> ${s.owned ? '<span class="chip">owner</span>' : ""}
      ${s.collection ? `<span class="chip muted">${esc(s.collection.name || "collection")} · run ${esc(s.collection.index ?? "?")}</span>` : ""}
      <span class="hint">${s.scored == null ? NA_TXT : s.scored} of ${s.videos == null ? NA_TXT : s.videos} scored ·
        run ${esc(s.run_status || NA_TXT)} · updated ${esc(localTime(s.updated_at) || NA_TXT)} · ${plural(decs.length, "decision")}</span></summary>
    ${decs.length ? `<table class="users-table activity-table"><thead><tr><th>Video</th><th>Human</th><th>AI</th><th>Agrees</th>
        <th>Note</th><th>Time</th><th>Elapsed</th></tr></thead><tbody>${decs.map((d) => `<tr>
        <td><code>${esc(d.video_id)}</code></td><td>${chip(d.human_verdict)}</td><td>${chip(d.ai_verdict)}</td>
        <td>${agreeCell(d.agrees_with_ai)}</td><td>${esc(d.note || "—")}</td><td>${esc(localTime(d.ts) || NA_TXT)}</td>
        <td>${elapsedCell(d.elapsed_ms)}${inferredMark(d)}</td></tr>`).join("")}</tbody></table>`
      : '<p class="hint">No review decisions in this session.</p>'}
    ${(s.sheets || []).length ? `<p class="hint">Manual-review sheets: ${s.sheets.map((sh) => `${esc(sh.reviewer)}
      (${sh.submitted ? `submitted ${esc(localTime(sh.submitted_at) || "")}` : "draft"}, ${plural(sh.rows, "video")})${inferredMark(sh)}`).join(" · ")}</p>` : ""}
  </details>`;
}

async function openActivityDrawer(userId) {
  const el = $("#activity-drawer");
  if (!el) return;
  el.hidden = false;
  el.innerHTML = '<p class="empty">Loading activity…</p>';
  let d;
  try { d = await api(`/api/admin/users/${encodeURIComponent(userId)}/activity`); }
  catch (e) { el.innerHTML = `<p class="msg">Could not load activity: ${esc(e.message)}</p>`; return; }
  const u = d.user || {};
  el.innerHTML = `<div class="activity-head"><h3>Activity: ${esc(u.name || `${u.user_id} (deleted user)`)}</h3>
      <button class="btn-close" id="activity-close" aria-label="Close activity">×</button></div>
    <p class="hint">${esc(u.email || "")} ${u.role ? `<span class="chip ${esc(u.role)}">${esc(u.role.toUpperCase())}</span>` : ""}
      · ${plural(d.sessions.length, "session")} · agrees with AI: ${esc(agreeRate(d.counts?.agreement))}</p>
    <p>${verdictCounts(d.counts)}</p>
    <h4>Run choices</h4>${activityRunRows(d.runs || [])}
    <h4>Sessions and decisions</h4>${d.sessions.length ? d.sessions.map(activitySession).join("") : '<p class="hint">No sessions.</p>'}`;
  $("#activity-close")?.addEventListener("click", () => { el.hidden = true; el.innerHTML = ""; });
  el.scrollIntoView?.({ block: "nearest" });
}

function openUserModal(user = null) {
  const modal = $("#user-modal");
  const title = $("#user-modal-title");
  const idInput = $("#user-form-id");
  const emailInput = $("#user-form-email");
  const nameInput = $("#user-form-name");
  const roleSelect = $("#user-form-role");
  const brandInput = $("#user-form-brand");
  const pwInput = $("#user-form-pw");
  const errorBanner = $("#user-form-error");

  if (!modal) return;
  if (errorBanner) { errorBanner.hidden = true; errorBanner.textContent = ""; }

  if (user) {
    title.textContent = `Edit User: ${user.name || user.email}`;
    idInput.value = user.id;
    emailInput.value = user.email;
    emailInput.disabled = true;
    nameInput.value = user.name || "";
    roleSelect.value = user.role || "brand";
    brandInput.value = user.brand_name || "";
    pwInput.required = false;
    pwInput.placeholder = "(Leave blank to keep existing password)";
    pwInput.value = "";
  } else {
    title.textContent = "Create New User";
    idInput.value = "";
    emailInput.value = "";
    emailInput.disabled = false;
    nameInput.value = "";
    roleSelect.value = "brand";
    brandInput.value = "";
    pwInput.required = true;
    pwInput.placeholder = "At least 4 characters";
    pwInput.value = "";
  }
  modal.hidden = false;
}

function closeUserModal() {
  const modal = $("#user-modal");
  if (modal) modal.hidden = true;
}

async function handleUserFormSubmit(e) {
  e.preventDefault();
  const idInput = $("#user-form-id");
  const emailInput = $("#user-form-email");
  const nameInput = $("#user-form-name");
  const roleSelect = $("#user-form-role");
  const brandInput = $("#user-form-brand");
  const pwInput = $("#user-form-pw");
  const errorBanner = $("#user-form-error");
  const saveBtn = $("#btn-save-user");

  const isEdit = !!idInput.value;
  saveBtn.disabled = true;
  if (errorBanner) errorBanner.hidden = true;

  try {
    if (isEdit) {
      const payload = {
        name: nameInput.value.trim(),
        role: roleSelect.value,
        brand_name: brandInput.value.trim() || null,
      };
      if (pwInput.value.trim()) payload.password = pwInput.value.trim();
      await api(`/api/admin/users/${encodeURIComponent(idInput.value)}`, {
        method: "PUT",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(payload),
      });
    } else {
      const payload = {
        email: emailInput.value.trim(),
        name: nameInput.value.trim(),
        role: roleSelect.value,
        brand_name: brandInput.value.trim() || null,
        password: pwInput.value.trim(),
      };
      await api("/api/admin/users", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(payload),
      });
    }
    closeUserModal();
    await renderUsers();
  } catch (err) {
    if (errorBanner) {
      errorBanner.textContent = err.message || "Failed to save user";
      errorBanner.hidden = false;
    }
  } finally {
    saveBtn.disabled = false;
  }
}

// --- Tester assignment and blind review by login (FEAT-012) ---------------------------------------------------
// Admin: assign / unassign tester accounts per session (only users with role tester are offered) and read each
// tester's inputs next to the AI verdict. Tester: lands on the sessions assigned to them and opens the blind manual
// review only, through /api/tester/sessions/<id>/... (no AI score, verdict, explanation or prompt ever reaches them).
// Blanks render "not available".

function assigneeControl(x) {
  if (!isAdminUser()) return "";
  const na = "not available";
  const assigned = (x.assignees || []).map((a) => a.user_id).filter(Boolean);
  const free = (state.testerUsers || []).filter((u) => !assigned.includes(u.id));
  const sid = esc(x.id);
  return `<div class="assignees" data-assignees="${sid}"><b>Testers</b>
    ${assigned.length ? assigned.map((uid) => `<span class="chip tester">${esc(ownerLabel(uid))}<button class="chip-x" data-unassign="${esc(uid)}"
        data-sid="${sid}" title="Unassign" aria-label="Unassign ${esc(ownerLabel(uid))}">×</button></span>`).join(" ")
      : '<span class="hint">none assigned</span>'}
    ${free.length ? `<select data-assign-select="${sid}" aria-label="Tester to assign">${free.map((u) =>
        `<option value="${esc(u.id)}">${esc(u.name || u.email || u.id)}</option>`).join("")}</select>
      <button class="btn ghost small" data-assign-session="${sid}">Assign tester</button>`
      : `<span class="hint">${(state.testerUsers || []).length ? "every tester is assigned" : `tester accounts: ${na} (create one under Users)`}</span>`}
    <button class="btn ghost small" data-tester-inputs="${sid}">Tester inputs</button>
    <span class="hint" data-assign-msg="${sid}"></span>
    <div class="tester-inputs" data-tester-inputs-panel="${sid}" hidden></div></div>`;
}

async function assignTester(sid, btn) {
  const sel = main.querySelector(`[data-assign-select="${CSS.escape(sid)}"]`), msg = main.querySelector(`[data-assign-msg="${CSS.escape(sid)}"]`);
  if (!sel?.value) return;
  btn.disabled = true;
  try {
    await api(`/api/sessions/${encodeURIComponent(sid)}/assignees`, { method: "POST",
      headers: { "content-type": "application/json" }, body: JSON.stringify({ user_id: sel.value }) });
    state.openSessions.add(sid);
    await refreshSessionList();
  } catch (e) { btn.disabled = false; if (msg) msg.textContent = `Not assigned: ${e.message}`; }
}

async function unassignTester(sid, uid, btn) {
  const msg = main.querySelector(`[data-assign-msg="${CSS.escape(sid)}"]`);
  btn.disabled = true;
  try {
    await api(`/api/sessions/${encodeURIComponent(sid)}/assignees/${encodeURIComponent(uid)}`, { method: "DELETE" });
    state.openSessions.add(sid);
    await refreshSessionList();
  } catch (e) { btn.disabled = false; if (msg) msg.textContent = `Not unassigned: ${e.message}`; }
}

function testerInputsTable(t) {
  const na = "not available", u = t.user || {};
  const rows = (t.videos || []).map((v) => {
    const sh = v.sheet, last = (v.decisions || []).at(-1);
    return `<tr><td><code>${esc(v.video_id)}</code></td><td>${chip(v.ai_verdict)}</td>
      <td>${sh?.decision ? chip(sh.decision) : na}</td><td>${esc(sh?.reason || na)}</td>
      <td>${sh?.minutes_spent == null ? na : `${esc(sh.minutes_spent)} min`}</td><td>${sh ? (sh.submitted ? "submitted" : "draft") : na}</td>
      <td>${last?.human_verdict ? chip(last.human_verdict) : na}</td><td>${esc(last?.note || na)}</td>
      <td>${v.elapsed_ms == null ? na : `${(v.elapsed_ms / 1000).toFixed(1)} s`}</td></tr>`;
  }).join("");
  return `<div class="tester-inputs-block" data-tester-user="${esc(u.user_id || "")}">
    <h4>${esc(u.name || `${u.user_id || "?"} (deleted user)`)} ${t.assigned ? '<span class="chip">assigned</span>' : '<span class="chip muted">unassigned</span>'}</h4>
    <table class="users-table activity-table"><thead><tr><th>Video</th><th>AI verdict</th><th>Sheet decision</th><th>Reason</th>
      <th>Minutes</th><th>Sheet</th><th>Blind decision</th><th>Note</th><th>Elapsed</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

function testerInputsPanel(d) {
  const ts = d?.testers || [];
  return ts.length ? ts.map(testerInputsTable).join("") : '<p class="hint">No tester inputs yet: not available.</p>';
}

async function toggleTesterInputs(sid) {
  const el = main.querySelector(`[data-tester-inputs-panel="${CSS.escape(sid)}"]`);
  if (!el) return;
  if (!el.hidden) { el.hidden = true; el.innerHTML = ""; return; }
  el.hidden = false;
  el.innerHTML = '<p class="hint">Loading tester inputs…</p>';
  try { el.innerHTML = testerInputsPanel(await api(`/api/sessions/${encodeURIComponent(sid)}/tester-inputs`)); }
  catch (e) { el.innerHTML = `<p class="msg">Could not load tester inputs: ${esc(e.message)}</p>`; }
}

function testerSessionRow(x) {
  const na = "not available", mine = x.my_review;
  const st = !mine ? "not started" : mine.submitted_at ? `submitted ${localTime(mine.submitted_at)}` : `draft, ${plural(mine.rows || 0, "video")}`;
  return `<li class="tester-session"><b>${esc(x.name || x.id)}</b>
    <span class="hint">${esc(x.campaign?.brand || na)} · ${x.videos_in_form == null ? na : plural(x.videos_in_form, "video")} · ${esc(st)}</span>
    <button class="btn small" data-tester-open="${esc(x.id)}">${mine?.submitted_at ? "View my review" : "Start blind review"}</button></li>`;
}

async function renderTesterHome() {
  setView("tester");
  state.testerSid = null; state.mr = null;
  clearInterval(state.timerId);
  main.innerHTML = '<p class="empty">Loading…</p>';
  let list;
  try { list = await api("/api/sessions"); }
  catch (e) { main.innerHTML = `<p class="empty">Error: ${esc(e.message)}</p>`; return; }
  for (const x of list) state.sessionNames[x.id] = x.name;
  main.innerHTML = `<section class="panel tester-home"><h3>Sessions assigned to you</h3>
    <p class="hint">Blind manual review: decide each video from its signals and the clip only. The AI's score, verdict and
      explanation are never shown to you.</p>
    ${list.length ? `<ul class="tester-sessions">${list.map(testerSessionRow).join("")}</ul>`
      : '<p class="hint">No session is assigned to you yet. Ask an admin to assign one.</p>'}</section>`;
}

async function openTesterReview(sid) {
  state.testerSid = sid; state.mr = null; state.mrErrors = []; state.mrStart = {};
  setView("tester");
  main.innerHTML = `<div class="row"><button class="btn ghost small" id="tester-back">← Assigned sessions</button></div>
    <div id="eval-body"><p class="empty">Loading…</p></div>`;
  await renderManual();
}

// <video>/<img> cannot send the Authorization header, so the tester's clip and keyframes come in as blobs.
async function authBlobUrl(url) {
  try {
    const r = await fetch(url, { headers: { Authorization: `Bearer ${currentAuthToken}` } });
    return r.ok ? URL.createObjectURL(await r.blob()) : null;
  } catch (_) { return null; }
}

async function openTesterCard(vid) {
  let dlg = $("#testerdlg");
  if (!dlg) {
    dlg = document.createElement("dialog");
    dlg.id = "testerdlg"; dlg.className = "vdlg";
    dlg.addEventListener("click", (ev) => { if (ev.target === dlg || ev.target.closest("[data-testerclose]")) dlg.close(); });
    dlg.addEventListener("close", () => { (dlg._blobs || []).forEach((u) => URL.revokeObjectURL(u)); dlg._blobs = []; });
    document.body.append(dlg);
  }
  const na = "not available";
  dlg.innerHTML = '<div class="vdlg-in"><p class="empty">Loading…</p></div>';
  dlg.showModal();
  let c;
  try { c = await api(`/api/tester/sessions/${encodeURIComponent(state.testerSid)}/videos/${encodeURIComponent(vid)}/card`); }
  catch (e) { dlg.innerHTML = `<div class="vdlg-in"><p class="msg">Could not load: ${esc(e.message)}</p><button class="btn ghost small" data-testerclose>Close</button></div>`; return; }
  const clip = c.video_url ? await authBlobUrl(c.video_url) : null;
  const frames = (await Promise.all((c.frames || []).map(async (f) => ({ ...f, src: f.url ? await authBlobUrl(f.url) : null })))).filter((f) => f.src);
  dlg._blobs = [clip, ...frames.map((f) => f.src)].filter(Boolean);
  const raw = c.metrics?.raw || {};
  dlg.innerHTML = `<div class="vdlg-in"><h3 style="margin:0">${esc(vid)} · ${esc(c.creator || na)}</h3>
    ${clip ? `<video class="tester-clip" controls src="${clip}"></video>` : `<p class="hint">Clip: ${na}</p>`}
    <p>${esc(c.caption || "")}</p>
    <dl class="features">${Object.entries(raw).map(([k, v]) => `<dt>${esc(label(k))}</dt><dd>${v == null ? na : esc(int(v))}</dd>`).join("")}</dl>
    ${frames.length ? `<div class="tester-frames">${frames.map((f) => `<img src="${f.src}" alt="keyframe at ${esc(fmtTs(f.t_s))}">`).join("")}</div>` : ""}
    ${(c.transcript || []).length ? `<details><summary>Transcript</summary><p>${c.transcript.map((x) => esc(x.text)).join(" ")}</p></details>`
      : `<p class="hint">Transcript: ${na}</p>`}
    <div class="row" style="justify-content:flex-end"><button class="btn ghost small" data-testerclose>Close</button></div></div>`;
}

// --- Admin Trash (FEAT-017) ------------------------------------------------------------------------------------
// Every user delete (a session, selected runs, a whole collection) is one trash entry under uploads/_trash/. Admins
// list them, look inside one (what a restore would do: id conflicts, each run's parent, warnings), restore all or
// some items under their original ids, or purge an entry for good after typing its id. Brands and testers never
// see the tab and the routes refuse them.
const TRASH_KIND = { session: "Session", runs: "Runs of a collection", collection: "Collection" };
const fmtBytes = (n) => (n == null ? NA : n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB`
  : n < 1073741824 ? `${(n / 1048576).toFixed(1)} MB` : `${(n / 1073741824).toFixed(2)} GB`);
const trashNames = (m) => {
  const items = (m.items || []).map((i) => i.name || i.id).filter(Boolean);
  const coll = m.collection_snapshot?.name;
  return [coll ? `collection ${coll}` : "", ...items].filter(Boolean).join(", ") || NA;
};
const PARENT_STATUS = { live: "live", restored_with_entry: "restored with this entry", missing: "missing" };

function trashList(data, detail = "") {
  const entries = data?.entries || [], n = data?.count ?? entries.length;
  return `<div class="bento">
    <section class="panel tile pg t-8"><h1>${n ? `${n} ${n === 1 ? "entry" : "entries"} in the trash` : "The trash is empty"}</h1>
      <p>Disk usage <b>${esc(fmtBytes(data?.total_bytes))}</b></p>
      <p class="msg" id="trash-msg" role="status"></p></section>
    <section class="panel tile pg soft t-4"><h2>How the trash works</h2>
      <p>Deleted sessions, runs and collections stay here until an admin purges them. Restoring brings every file back
        under its original id; the restored session is not opened.</p></section>
    ${detail}</div>
    ${entries.length ? `<div class="bento">${entries.map((m) => `<section class="panel tile item${m.eid === state.trashEid ? " current" : ""}">
        <header><h3>${esc(trashNames(m))}</h3><p>${esc(TRASH_KIND[m.kind] || m.kind || NA)}</p></header>
        <dl class="facts"><dt>Items left</dt><dd>${m.pending == null ? NA : `${m.pending} of ${(m.items || []).length}`}</dd>
          <dt>Deleted by</dt><dd>${esc(whoLabel(m.deleted_by))}</dd><dt>When</dt><dd>${esc(localTime(m.deleted_at) || NA)}</dd>
          <dt>Reason</dt><dd>${m.reason ? esc(m.reason) : NA}</dd><dt>Size</dt><dd>${esc(fmtBytes(m.bytes))}</dd></dl>
        <footer><button class="btn line small" data-trash-open="${esc(m.eid)}">Open</button><code>${esc(m.eid)}</code></footer></section>`).join("")}</div>` : ""}`;
}

function trashParent(p) {
  if (!p) return "no collection";
  const st = PARENT_STATUS[p.status] || NA;
  const held = p.status === "missing"
    ? (p.held_by ? ` · held by trash entry <code>${esc(p.held_by)}</code>` : " · not in the trash any more (purged)") : "";
  return `<code>${esc(p.id || NA)}</code> · ${esc(st)}${held}${p.full ? ' · <span class="bad">full</span>' : ""}`;
}

function trashDetail(d) {
  const m = d?.entry || {}, p = d?.preview || {};
  const items = p.items || [], warnings = p.warnings || [], other = p.other_trash || [], blocked = p.blocked || [];
  const done = (m.items || []).filter((i) => i.restored_at);
  const missing = items.some((i) => i.parent?.status === "missing");
  const col = p.collection;
  return `<section class="panel tile" id="trash-detail"><h2>${esc(TRASH_KIND[m.kind] || m.kind || NA)} · <code>${esc(m.eid)}</code></h2>
    <dl class="features">
      <dt>Deleted by</dt><dd>${esc(whoLabel(m.deleted_by))} · ${esc(localTime(m.deleted_at) || NA)}</dd>
      <dt>Reason</dt><dd>${m.reason ? esc(m.reason) : NA}</dd>
      <dt>Size</dt><dd>${esc(fmtBytes(d?.bytes))}</dd>
      ${m.collection_snapshot ? `<dt>Collection</dt><dd>${esc(m.collection_snapshot.name || NA)} · <code>${esc(m.cid || NA)}</code>
        ${col?.action === "restore" ? ` · the parent is restored first${col.conflict ? ' · <span class="bad">id already in use</span>' : ""}`
          : m.kind === "collection" ? " · parent already restored" : ""}</dd>` : ""}
    </dl>
    ${items.length ? `<div class="tablewrap"><table class="trash-items"><tr><th><input type="checkbox" id="trash-all" checked aria-label="Select all items"></th>
      <th>Session</th><th>Run</th><th>Parent collection</th><th>Restore</th></tr>
      ${items.map((i) => `<tr><td><input type="checkbox" data-trash-item="${esc(i.id)}" checked aria-label="Restore ${esc(i.id)}"></td>
        <td>${esc(i.name || NA)}<div class="cap"><code>${esc(i.id)}</code></div></td><td>${esc(runNo(i.index))}</td>
        <td>${trashParent(i.parent)}</td>
        <td>${i.conflict ? '<span class="bad">id already in use</span>' : esc(i.action === "restore_standalone" ? "standalone" : "under its id")}</td></tr>`).join("")}</table></div>`
      : '<p class="hint">No item left to restore in this entry.</p>'}
    ${done.length ? `<p class="hint">Already restored: ${done.map((i) => `${esc(i.name || i.id)} (${esc(localTime(i.restored_at) || NA)})`).join(", ")}</p>` : ""}
    ${warnings.length ? `<ul class="warn-list">${warnings.map((w) => `<li><b>${esc(w.code || "warning")}</b> · <code>${esc(w.id || NA)}</code>: ${esc(w.message)}</li>`).join("")}</ul>` : ""}
    ${other.length ? `<p class="hint">Runs of this collection held elsewhere (restored separately): ${other.map((o) =>
      `<code>${esc(o.id)}</code> ${o.eid ? `in <code>${esc(o.eid)}</code>` : "(not in the trash)"}`).join(", ")}</p>` : ""}
    ${blocked.length ? `<ul class="bad">${blocked.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>` : ""}
    <div class="row">
      <button class="btn small" data-trash-restore="${esc(m.eid)}">Restore selected</button>
      ${missing ? `<button class="btn ghost small" data-trash-restore="${esc(m.eid)}" data-standalone="1"
        title="The parent collection is gone: bring the run back as a session on its own">Restore as standalone</button>` : ""}
      <button class="btn ghost small" data-trash-close>Close</button></div>
    <p class="msg" id="trash-detail-msg"></p>
    <div class="row trash-purge"><label><span>Type <b>${esc(m.eid)}</b> to purge for good</span>
      <input type="text" id="trash-purge-name" autocomplete="off" aria-label="Trash entry id to confirm purge"></label>
      <button class="btn danger small" data-trash-purge="${esc(m.eid)}" disabled>Purge for good</button></div></section>`;
}

async function openTrash() {
  if (!isAdminUser()) return renderHome();
  setView("trash");
  clearInterval(state.timerId);
  if (location.hash !== "#/trash") location.hash = "#/trash";
  return renderTrash();
}

async function renderTrash(msg = "") {
  if (!isAdminUser()) return renderHome();
  setView("trash");
  let data, d = null;
  try {
    [data] = await Promise.all([api("/api/admin/trash"), state.userNames ? null : loadUserNames()]);
    if (state.trashEid) d = await api(`/api/admin/trash/${encodeURIComponent(state.trashEid)}`).catch(() => (state.trashEid = null));
  } catch (e) { main.innerHTML = `<p class="empty">Error: ${esc(e.message)}</p>`; return; }
  if (state.view !== "trash") return;
  main.innerHTML = trashList(data, d ? trashDetail(d) : "");
  if (msg) $("#trash-msg").textContent = msg;
  const name = $("#trash-purge-name"), go = main.querySelector("[data-trash-purge]");
  name?.addEventListener("input", () => { go.disabled = name.value.trim() !== go.dataset.trashPurge; });
}

const trashSelected = () => [...main.querySelectorAll("[data-trash-item]")].filter((b) => b.checked).map((b) => b.dataset.trashItem);

// Session names and collections changed: what names them must show the new ones (Sessions reads its own on opening).
async function refreshLists() {
  const [list, colls] = await Promise.all([api("/api/sessions").catch(() => null), api("/api/collections").catch(() => null)]);
  if (colls) state.collections = colls;
  for (const x of list || []) state.sessionNames[x.id] = x.name;
}

async function restoreTrash(eid, standalone, btn) {
  const msg = $("#trash-detail-msg");
  if (btn) btn.disabled = true;
  try {
    const res = await api(`/api/admin/trash/${encodeURIComponent(eid)}/restore`, { method: "POST",
      headers: { "content-type": "application/json" }, body: JSON.stringify({ ids: trashSelected(), standalone: !!standalone }) });
    const gt = Object.entries(res.ground_truth || {});
    const failed = (res.results || []).filter((r) => !r.ok);
    const parts = [`Restored ${plural((res.restored || []).length, "session")}${res.collection_restored ? " and the collection" : ""}.`,
      gt.length && `Locked ground truth: ${gt.map(([sid, g]) => `${sid} ${g.match ? "unchanged" : "CHANGED"}`).join(", ")}.`,
      failed.length && `Not restored: ${failed.map((r) => `${r.id} (${r.error})`).join(", ")}.`,
      ...(res.warnings || []).map((w) => w.message)].filter(Boolean);
    if (res.entry_removed) state.trashEid = null;
    await refreshLists();
    await renderTrash(parts.join(" "));
  } catch (e) {
    if (btn) btn.disabled = false;
    if (msg) msg.textContent = `Not restored: ${e.message}`;     // 409 names the trash entry holding a missing parent
  }
}

async function purgeTrash(eid, btn) {
  const msg = $("#trash-detail-msg"), typed = $("#trash-purge-name")?.value.trim();
  if (typed !== eid) return;
  if (btn) btn.disabled = true;
  try {
    const res = await api(`/api/admin/trash/${encodeURIComponent(eid)}`, { method: "DELETE",
      headers: { "content-type": "application/json" }, body: JSON.stringify({ confirm: typed }) });
    state.trashEid = null;
    await renderTrash(`Purged ${eid} (${fmtBytes(res?.bytes)}).`);
  } catch (e) { if (btn) btn.disabled = false; if (msg) msg.textContent = `Not purged: ${e.message}`; }
}
// --- end Admin Trash

// --- Interactive Authentication Gateway (FEAT-008) --------------------------

async function initAuth() {
  const badge = $("#role-badge");
  const userDisplay = $("#user-display");
  const btnLogout = $("#btn-logout");
  const loginModal = $("#login-modal");
  const loginForm = $("#login-form");
  const loginError = $("#login-error");
  const loginIdent = $("#login-ident");
  const loginPw = $("#login-pw");
  const tabUsers = $("#tab-users");
  const tabPrompts = $("#tab-prompts");
  const tabReports = $("#tab-reports");
  const tabTrash = $("#tab-trash");
  const tabStopped = $("#tab-stopped");
  const tabEval = $("#tab-eval");

  function showLogin(show = true) {
    if (loginModal) loginModal.hidden = !show;
    if (show) {
      if (loginError) { loginError.hidden = true; loginError.textContent = ""; }
      loginIdent?.focus();
    }
  }

  function updateRoleUI() {
    if (!currentUser) {
      if (userDisplay) userDisplay.textContent = "";
      if (badge) { badge.textContent = "SIGN IN"; badge.className = "chip muted"; }
      if (tabPrompts) tabPrompts.hidden = true;
      if (tabReports) tabReports.hidden = true;
      if (tabUsers) tabUsers.hidden = true;
      if (tabTrash) tabTrash.hidden = true;
      if (tabStopped) tabStopped.hidden = true;
      if (tabEval) tabEval.hidden = true;
      if (btnLogout) btnLogout.hidden = true;
      document.querySelectorAll(".adminOnly").forEach((el) => { el.hidden = true; });
      return;
    }

    if (btnLogout) btnLogout.hidden = false;
    const nameStr = currentUser.name || currentUser.email;
    const brandStr = currentUser.brand_name ? ` (${currentUser.brand_name})` : "";
    if (userDisplay) userDisplay.textContent = `${nameStr}${brandStr}`;
    const initials = $("#user-initials");
    if (initials) initials.textContent = nameStr.split(/[\s.@_-]+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");

    if (badge) {
      badge.textContent = currentUser.role.toUpperCase();
      badge.className = `chip ${currentUser.role}`;
    }

    const isAdmin = currentUser.role === "admin";
    const tester = currentUser.role === "tester";      // reviewer = their login; no card/text mode, no AI views
    const revLabel = $("#reviewer")?.closest("label");
    if (revLabel) revLabel.hidden = tester;
    const modeSet = $("fieldset.mode");
    if (modeSet) modeSet.hidden = tester;
    document.querySelectorAll(".adminOnly").forEach((el) => { el.hidden = !isAdmin; });
    if (tabPrompts) tabPrompts.hidden = !isAdmin;
    if (tabReports) tabReports.hidden = !isAdmin;
    if (tabUsers) tabUsers.hidden = !isAdmin;
    if (tabTrash) tabTrash.hidden = !isAdmin;
    if (tabStopped) tabStopped.hidden = !isAdmin;
    if (tabEval) tabEval.hidden = !isAdmin;
  }

  async function handleLogin(ident, pw) {
    if (loginError) loginError.hidden = true;
    try {
      const res = await api("/api/auth/login", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ username: ident, password: pw }),
      });
      currentAuthToken = res.access_token;
      currentUser = res.user;
      try {
        localStorage.setItem("partgram_token", currentAuthToken);
        localStorage.setItem("partgram_user", JSON.stringify(currentUser));
        localStorage.setItem("partgram_user_id", currentUser.id);
      } catch (_) {}

      showLogin(false);
      updateRoleUI();

      routeFromHash();
      if (state.view === "home") renderHome();
      else if (state.view === "users") {
        if (currentUser.role === "admin") renderUsers();
        else renderHome();
      } else if (state.view === "prompts") {
        if (currentUser.role === "admin") openPromptLibrary();
        else renderHome();
      } else if (state.view === "reports") {
        if (currentUser.role === "admin") openReports(parseReportsRoute(location.hash));
        else renderHome();
      } else if (state.view === "trash") {
        if (currentUser.role === "admin") renderTrash();
        else renderHome();
      } else if (state.view === "stopped") {
        if (currentUser.role === "admin") renderStopped();
        else renderHome();
      } else if (!state.coll) {
        renderHome();
      }
    } catch (err) {
      if (loginError) {
        loginError.textContent = err.message || "Invalid credentials";
        loginError.hidden = false;
      }
    }
  }

  // Login form submit
  loginForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    handleLogin(loginIdent.value.trim(), loginPw.value.trim());
  });

  // Logout button
  btnLogout?.addEventListener("click", () => {
    currentAuthToken = "";
    currentUser = null;
    state.session = null;
    state.testerSid = null;
    state.openSessions.clear();
    try {
      localStorage.removeItem("partgram_token");
      localStorage.removeItem("partgram_user");
      localStorage.removeItem("partgram_user_id");
    } catch (_) {}
    updateRoleUI();
    showLogin(true);
    main.innerHTML = '<p class="empty">Please sign in to access PartGram.</p>';
  });

  // User modal dialog wiring
  $("#btn-close-user-modal")?.addEventListener("click", closeUserModal);
  $("#btn-cancel-user")?.addEventListener("click", closeUserModal);
  $("#user-form")?.addEventListener("submit", handleUserFormSubmit);

  // Check existing session
  if (currentAuthToken) {
    try {
      const me = await api("/api/auth/me");
      currentUser = me;
      try { localStorage.setItem("partgram_user", JSON.stringify(currentUser)); } catch (_) {}
      updateRoleUI();
      showLogin(false);
      routeFromHash();
      if (!state.coll && state.view !== "prompts" && state.view !== "users" && state.view !== "trash" && state.view !== "stopped" && state.view !== "reports") renderHome();
    } catch (_) {
      currentAuthToken = "";
      currentUser = null;
      try {
        localStorage.removeItem("partgram_token");
        localStorage.removeItem("partgram_user");
        localStorage.removeItem("partgram_user_id");
      } catch (_) {}
      updateRoleUI();
      showLogin(true);
      main.innerHTML = '<p class="empty">Please sign in to access PartGram.</p>';
    }
  } else {
    updateRoleUI();
    showLogin(true);
    main.innerHTML = '<p class="empty">Please sign in to access PartGram.</p>';
  }
}

initAuth();

// --- Admin Reports & All-Runs Evaluation Dashboard (FEAT-013, FEAT-021) -------------------------

const REP_TYPES = [
  ["all", "All sections"],
  ["classification", "Classification"],
  ["videos", "Per-video breakdown"],
  ["features", "Content features"],
  ["timing", "Pipeline timing"],
];
const REP_FORMATS = [
  ["markdown", "Markdown (.md)"],
  ["json", "JSON (.json)"],
  ["csv", "CSV (.csv)"],
];
const REP_NA = "not available";

function repDefaultState() {
  return {
    tab: "eval",
    sort: { key: null, dir: "desc" },
    filters: { campaign: "", collection_id: "", prompt_id: "", model: "", mode: "all", status: "", page: 1, limit: 25 },
    evalData: null,
    evalLoading: false,
    evalError: "",
    expanded: new Set(),
    gen: {
      scope: "session",
      sessionId: "",
      sessionIds: [],
      collectionId: "",
      promptId: "",
      type: "all",
      format: "markdown",
      loading: false,
      error: "",
      output: null,
      outputFormat: "markdown",
      url: "",
    },
    sessions: [],
    collections: [],
    prompts: null,
  };
}

function parseReportsRoute(hash) {
  const m = /^#\/reports(?:\?(.*))?$/.exec(hash || "");
  if (!m) return null;
  const p = new URLSearchParams(m[1] || "");
  const session = (p.get("session") || "").trim();
  const collection = (p.get("collection") || "").trim();
  const sessions = (p.get("sessions") || "").split(",").map((x) => x.trim()).filter(Boolean);
  const prompt_id = (p.get("prompt_id") || "").trim();
  const type = (p.get("type") || "").trim();
  const format = (p.get("format") || "").trim();
  const tabParam = (p.get("tab") || "").trim();
  const scope = collection ? "collection" : sessions.length ? "sessions" : session ? "session" : "";
  const tab = (tabParam === "gen" || tabParam === "eval")
    ? tabParam
    : (session || sessions.length || collection ? "gen" : "eval");
  return { scope, session, collection, sessions, prompt_id, type, format, tab };
}

function reportsRoute(gen) {
  const p = new URLSearchParams();
  if (gen?.scope === "collection" && gen.collectionId) p.set("collection", gen.collectionId);
  else if (gen?.scope === "session" && gen.sessionId) p.set("session", gen.sessionId);
  else if (gen?.scope === "sessions" && gen.sessionIds?.length) p.set("sessions", gen.sessionIds.join(","));
  const qs = p.toString();
  return `#/reports${qs ? `?${qs}` : ""}`;
}

function repEvalQuery(filters) {
  const f = filters || {};
  const p = new URLSearchParams();
  if (f.campaign && String(f.campaign).trim()) p.set("campaign", String(f.campaign).trim());
  if (f.collection_id) p.set("collection_id", f.collection_id);
  if (f.prompt_id) p.set("prompt_id", f.prompt_id);
  if (f.model) p.set("model", f.model);
  p.set("mode", f.mode || "all");
  if (f.status) p.set("status", f.status);
  p.set("page", String(Math.max(1, Number(f.page) || 1)));
  p.set("limit", String(Math.min(200, Math.max(1, Number(f.limit) || 25))));
  return p.toString();
}

function repReportUrl(gen, formatOverride = null, download = false) {
  const g = gen || {};
  const fmt = formatOverride || g.format || "markdown";
  const rtype = g.type || "all";
  let base;
  const p = new URLSearchParams();
  if (g.scope === "collection") {
    base = `/api/reports/collection/${encodeURIComponent(g.collectionId || "")}`;
  } else if (g.scope === "sessions") {
    base = "/api/reports/sessions";
    if (g.sessionIds?.length) p.set("ids", g.sessionIds.join(","));
  } else {
    base = `/api/reports/session/${encodeURIComponent(g.sessionId || "")}`;
  }
  if (g.promptId) p.set("prompt_id", g.promptId);
  p.set("type", rtype);
  p.set("format", fmt);
  if (download) p.set("download", "1");
  return `${base}?${p.toString()}`;
}

const repNaSpan = (txt = REP_NA) => `<span class="na">${esc(txt)}</span>`;
const repPctNum = (x) => (x == null || Number.isNaN(Number(x)) ? null : `${+(Number(x) * 100).toFixed(1)}%`);
const repPctCell = (x, naText = "—") => {
  const s = repPctNum(x);
  return s == null ? repNaSpan(naText) : esc(s);
};
const repSpreadPct = (mean, lo, hi) => {
  const m = repPctNum(mean);
  if (m == null) return repNaSpan("—");
  const l = repPctNum(lo), h = repPctNum(hi);
  return `<b>${esc(m)}</b>${l != null && h != null ? `<div class="cap">${esc(l)}–${esc(h)}</div>` : ""}`;
};
const repSpreadCount = (mean, lo, hi) => {
  if (mean == null || Number.isNaN(Number(mean))) return repNaSpan("—");
  const m = +Number(mean).toFixed(1);
  const sub = lo != null && hi != null ? `<div class="cap">${esc(lo)}–${esc(hi)}</div>` : "";
  return `<b>${esc(m)}</b>${sub}`;
};
function repBasisBadge(src) {
  if (src === "cac_outcome") return '<span class="chip SCALE" title="Measured against real CAC outcome">CAC outcome</span>';
  if (src === "expected_verdict") return '<span class="chip DEFER_TO_HUMAN" title="Real CAC not available; measured against expected verdict">Expected verdict</span>';
  return repNaSpan();
}
function repFalseScale(fs, rate, n) {
  if (!n || fs == null) return repNaSpan("—");
  const r = repPctNum(rate);
  return `${esc(fs)}${r != null ? ` <span class="hint">(${esc(r)})</span>` : ""}`;
}
function repWinners(wc, w, rate, n) {
  if (!n || !w || wc == null) return repNaSpan("—");
  const r = repPctNum(rate);
  return `${esc(wc)} / ${esc(w)}${r != null ? ` <span class="hint">(${esc(r)})</span>` : ""}`;
}
function repHumanCell(h) {
  if (!h || !h.n) return repNaSpan();
  const acc = repPctNum(h.accuracy) ?? "—";
  const rec = repPctNum(h.recall) ?? "—";
  const fs = h.false_scale != null ? String(h.false_scale) : "—";
  const who = h.reviewers?.length ? h.reviewers.map(esc).join(", ") : "";
  const mins = h.mean_minutes != null ? ` · ${esc(h.mean_minutes)}m` : "";
  return `<span>Acc ${esc(acc)} · Rec ${esc(rec)} · FS ${esc(fs)}</span>${who || mins ? `<div class="cap">${who}${mins}</div>` : ""}`;
}
function repProviderHtml(r) {
  const provs = r.providers?.length ? r.providers : (r.provider ? [r.provider] : []);
  const mods = r.models?.length ? r.models : (r.model ? [r.model] : []);
  const pHtml = provs.length ? esc(provs.join(" + ")) : repNaSpan();
  const mHtml = mods.length ? esc(mods.join(", ")) : repNaSpan();
  const mix = r.mixed ? ' <span class="chip mixed" title="Scored across multiple providers">mixed</span>' : "";
  return `${pHtml} / ${mHtml}${mix}`;
}
function repModeBadge(m) {
  if (m === "score_only") return '<span class="chip">Score-only</span>';
  if (m === "full") return '<span class="chip admin">Full</span>';
  return repNaSpan();
}
function repStatusBadge(st, reason) {
  if (!st) return repNaSpan();
  const cls = st === "done" ? "SCALE" : (st === "partial" || st === "stopped") ? "stopped" : st === "running" ? "DEFER_TO_HUMAN" : "muted";
  const tip = reason ? ` title="${esc(reason)}"` : "";
  return `<span class="chip ${cls}"${tip}>${esc(st)}</span>`;
}

function repHumanTimeTxt(h) {
  if (!h || !h.n) return null;
  const hasMins = h.mean_minutes != null && !Number.isNaN(Number(h.mean_minutes));
  const hasSecs = h.mean_s != null && !Number.isNaN(Number(h.mean_s));
  if (!hasMins && !hasSecs) return null;
  if (hasMins && hasSecs) return `${esc(h.mean_minutes)}m (${esc(dur(h.mean_s))})`;
  if (hasMins) return `${esc(h.mean_minutes)}m`;
  return esc(dur(h.mean_s));
}
function repTimeCellHtml(aiMeanS, aiMinS, aiMaxS, aiPerVideoS, human) {
  const aiSpread = aiMinS != null && aiMaxS != null ? ` <span class="hint">(${esc(dur(aiMinS))}–${esc(dur(aiMaxS))})</span>` : "";
  const aiPerVid = aiPerVideoS != null ? ` <span class="hint">· ${esc(dur(aiPerVideoS))}/vid</span>` : "";
  const aiLine = `<div><span class="hint">AI</span> ${aiMeanS != null ? `<b>${esc(dur(aiMeanS))}</b>${aiSpread}${aiPerVid}` : repNaSpan()}</div>`;
  const hTxt = repHumanTimeTxt(human);
  const humanLine = `<div><span class="hint">Human</span> ${hTxt ? `<b>${hTxt}</b>` : repNaSpan()}</div>`;
  return `<div class="rep-time-stack">${aiLine}${humanLine}</div>`;
}
function repMeterHtml(aiVal, humanVal) {
  const hasAi = aiVal != null && !Number.isNaN(Number(aiVal));
  const hasHum = humanVal != null && !Number.isNaN(Number(humanVal));
  if (!hasAi && !hasHum) return `<div class="cap">AI vs Human: ${repNaSpan()}</div>`;
  const clampPct = (v) => Math.max(0, Math.min(100, +(Number(v) * 100).toFixed(1)));
  const tracks = [
    hasAi ? `<div class="rep-meter-track" title="AI ${esc(repPctNum(aiVal))}"><div class="rep-meter-fill ai" style="width:${clampPct(aiVal)}%"></div></div>` : "",
    hasHum ? `<div class="rep-meter-track" title="Human ${esc(repPctNum(humanVal))}"><div class="rep-meter-fill human" style="width:${clampPct(humanVal)}%"></div></div>` : "",
  ].filter(Boolean).join("");
  return `<div class="rep-meter">${tracks}<div class="rep-meter-legend">
    <span>AI <b>${hasAi ? esc(repPctNum(aiVal)) : repNaSpan()}</b></span>
    <span>Human <b>${hasHum ? esc(repPctNum(humanVal)) : repNaSpan()}</b></span>
  </div></div>`;
}
function repSortCampaigns(camps, sort) {
  const list = [...(camps || [])];
  if (!sort?.key) return list;
  const key = sort.key;
  const dir = sort.dir === "asc" ? 1 : -1;
  const valOf = (c) => {
    const s = c?.summary || {};
    if (key === "campaign") return c?.campaign_name || c?.campaign_key || null;
    if (key === "accuracy") return s.mean_accuracy ?? s.accuracy ?? null;
    if (key === "precision") return s.mean_precision ?? s.precision ?? null;
    if (key === "recall") return s.mean_recall ?? s.recall ?? null;
    if (key === "f1") return s.mean_f1 ?? s.f1 ?? null;
    if (key === "false_scale_rate") return s.false_scale_rate ?? null;
    if (key === "winners_caught_rate") return s.winners_caught_rate ?? null;
    if (key === "mean_duration_s") return s.mean_duration_s ?? null;
    return null;
  };
  const isNil = (v) => v == null || v === "" || (typeof v === "number" && Number.isNaN(v));
  list.sort((a, b) => {
    const va = valOf(a), vb = valOf(b);
    const na = isNil(va), nb = isNil(vb);
    if (na && nb) return 0;
    if (na) return 1;
    if (nb) return -1;
    if (key === "campaign") return dir * String(va).localeCompare(String(vb), undefined, { sensitivity: "base" });
    return dir * (Number(va) - Number(vb));
  });
  return list;
}

function repByLlmHtml(data) {
  const byLlm = data?.by_llm || {};
  const mixedRuns = data?.mixed_runs || [];
  const entries = Object.entries(byLlm);
  const rows = entries.map(([name, m]) => `<tr>
    <td><b>${esc(name)}</b></td>
    <td class="num">${esc(m.runs_evaluated ?? 0)} / ${esc(m.runs_total ?? 0)}</td>
    <td class="num">${m.videos_scored == null ? repNaSpan() : esc(m.videos_scored)}</td>
    <td>${repBasisBadge(m.metric_source)}</td>
    <td class="num">${repSpreadPct(m.mean_accuracy, m.min_accuracy, m.max_accuracy)}</td>
    <td class="num">${repSpreadPct(m.mean_precision, m.min_precision, m.max_precision)}</td>
    <td class="num">${repSpreadPct(m.mean_recall, m.min_recall, m.max_recall)}</td>
    <td class="num">${repSpreadPct(m.mean_f1, m.min_f1, m.max_f1)}</td>
    <td class="num">${repFalseScale(m.false_scale, m.false_scale_rate, m.n)}</td>
    <td class="num">${repWinners(m.winners_caught, m.winners, m.winners_caught_rate, m.n)}</td>
    <td class="num">${m.mean_duration_s != null ? `<b>${esc(dur(m.mean_duration_s))}</b>${m.mean_per_video_s != null ? `<div class="cap">${esc(dur(m.mean_per_video_s))}/vid</div>` : ""}` : repNaSpan("—")}</td>
  </tr>`).join("");
  return `<h2>By Provider / Model (unmixed runs only)</h2>
    ${rows ? `<div class="rep-table-wrap"><table>
      <tr><th>Provider / Model</th><th>Runs</th><th>Videos</th><th>Basis</th><th class="num">Mean Acc</th><th class="num">Mean Prec</th><th class="num">Mean Rec</th><th class="num">Mean F1</th><th class="num">False SCALE</th><th class="num">Winners Caught</th><th class="num">Mean Run</th></tr>
      ${rows}</table></div>`
      : `<p class="hint">${repNaSpan("not available")} — no unmixed single-provider runs match the current filters.</p>`}
    ${mixedRuns.length ? `<p class="hint"><span class="chip mixed">mixed</span> <b>${esc(mixedRuns.length)}</b> mixed-provider ${mixedRuns.length === 1 ? "run" : "runs"} kept separate from single-provider/model means: <code>${mixedRuns.slice(0, 8).map(esc).join("</code>, <code>")}</code>${mixedRuns.length > 8 ? ` (+${mixedRuns.length - 8} more)` : ""}.</p>` : ""}`;
}

function repRunRowHtml(r) {
  const m = r.metrics;
  const src = m?.metric_source || null;
  const scoredTxt = r.videos_total != null ? `${r.videos_scored ?? repNaSpan()} / ${r.videos_total}` : (r.videos_scored != null ? String(r.videos_scored) : repNaSpan());
  const runTag = r.mode === "score_only"
    ? (r.bulk_job_id ? `<code>${esc(r.bulk_job_id)}</code>` : "score-only")
    : (r.run_n != null ? `run ${String(r.run_n).padStart(3, "0")}` : "full")
      + (r.companion ? ` <span class="hint" title="Answers cached in the same session, scored next to the run's own prompt">(also scored in this run)</span>` : "");
  const metricCells = m
    ? `<td class="num">${repPctCell(m.accuracy)}</td>
       <td class="num">${repPctCell(m.precision)}</td>
       <td class="num">${repPctCell(m.recall)}</td>
       <td class="num">${repPctCell(m.f1)}</td>
       <td class="num">${repFalseScale(m.false_scale, m.false_scale_rate, m.n)}</td>
       <td class="num">${repWinners(m.winners_caught, m.winners, m.winners_caught_rate, m.n)}</td>`
    : `<td colspan="6">${repNaSpan()}${r.why ? ` <span class="hint">(${esc(r.why)})</span>` : ""}</td>`;
  const links = [
    `<button type="button" class="btn ghost small" data-open-session="${esc(r.session_id)}" data-then="eval">Open session</button>`,
    r.collection_id ? `<a class="btn ghost small" href="#/collections/${esc(encodeURIComponent(r.collection_id))}">Collection</a>` : "",
  ].filter(Boolean).join(" ");
  return `<tr class="rep-run-row" data-run-id="${esc(r.run_id)}">
    <td><div>${esc(r.session_name || r.session_id)}</div>
      <div class="cap"><code>${esc(r.session_id)}</code> · ${runTag} · ${esc(scoredTxt)} scored</div></td>
    <td>${r.prompt_id ? `<b>${esc(r.prompt_id)}</b>` : repNaSpan()}<div>${repModeBadge(r.mode)} ${repStatusBadge(r.status, r.stop_reason)}</div></td>
    <td>${repProviderHtml(r)}<div class="cap">${repBasisBadge(src)}</div></td>
    ${metricCells}
    <td>${repHumanCell(r.human)}</td>
    <td>${repTimeCellHtml(r.duration_s, null, null, r.mean_per_video_s, r.human)}</td>
    <td><div class="pv-actions">${links}</div></td>
  </tr>`;
}

function repCampaignGroupHtml(c, expanded) {
  const s = c.summary || {};
  const isOpen = !!expanded?.has?.(c.campaign_key);
  const prompts = c.prompts?.length ? c.prompts.map(esc).join(", ") : repNaSpan();
  const modes = c.modes?.length ? c.modes.map(repModeBadge).join(" ") : repNaSpan();
  const mixTag = c.mixed_runs ? ` <span class="chip mixed">${esc(c.mixed_runs)} mixed</span>` : "";
  const header = `<tr class="rep-camp-row${isOpen ? " is-open" : ""}" data-campaign-key="${esc(c.campaign_key)}">
    <td><button type="button" class="rep-toggle" data-rep-toggle="${esc(c.campaign_key)}" aria-expanded="${isOpen}">${isOpen ? "▾" : "▸"}</button>
      <b>${esc(c.campaign_name || c.campaign_key)}</b>
      <div class="cap">${esc(c.runs_evaluated ?? 0)} / ${esc(c.runs_total ?? 0)} runs evaluated · ${c.videos_scored == null ? repNaSpan() : esc(c.videos_scored)} videos${mixTag}</div></td>
    <td><div>${prompts}</div><div class="cap">${modes}</div></td>
    <td>${repBasisBadge(s.metric_source)}<div class="cap">${c.providers?.length ? esc(c.providers.join(", ")) : repNaSpan()}</div></td>
    <td class="num">${repSpreadPct(s.mean_accuracy, s.min_accuracy, s.max_accuracy)}</td>
    <td class="num">${repSpreadPct(s.mean_precision, s.min_precision, s.max_precision)}</td>
    <td class="num">${repSpreadPct(s.mean_recall, s.min_recall, s.max_recall)}</td>
    <td class="num">${repSpreadPct(s.mean_f1, s.min_f1, s.max_f1)}</td>
    <td class="num">${s.n && s.false_scale != null ? `${repFalseScale(s.false_scale, s.false_scale_rate, s.n)}<div class="cap">mean ${repSpreadCount(s.mean_false_scale, s.min_false_scale, s.max_false_scale)}</div>` : repNaSpan("—")}</td>
    <td class="num">${s.n && s.winners ? `${repWinners(s.winners_caught, s.winners, s.winners_caught_rate, s.n)}<div class="cap">mean ${repSpreadCount(s.mean_winners_caught, s.min_winners_caught, s.max_winners_caught)}</div>` : repNaSpan("—")}</td>
    <td>${repHumanCell(s.human)}</td>
    <td>${repTimeCellHtml(s.mean_duration_s, s.min_duration_s, s.max_duration_s, s.mean_per_video_s, s.human)}</td>
    <td>${c.collection_ids?.length ? `<a class="btn ghost small" href="#/collections/${esc(encodeURIComponent(c.collection_ids[0]))}">Collection</a>` : ""}</td>
  </tr>`;
  const runRows = isOpen ? (c.runs || []).map(repRunRowHtml).join("") : "";
  return header + runRows;
}

function repActiveFilterChipsHtml(rep) {
  const f = rep.filters || {};
  const colls = rep.evalData?.available_filters?.collections || [];
  const collName = (id) => colls.find((c) => c.id === id)?.name || id;
  const chips = [];
  if (f.campaign && String(f.campaign).trim()) chips.push(["campaign", "Campaign", String(f.campaign).trim()]);
  if (f.collection_id) chips.push(["collection_id", "Collection", collName(f.collection_id)]);
  if (f.prompt_id) chips.push(["prompt_id", "Prompt", f.prompt_id]);
  if (f.model) chips.push(["model", "Provider/Model", f.model]);
  if (f.mode && f.mode !== "all") chips.push(["mode", "Mode", f.mode === "score_only" ? "Score-only" : f.mode === "full" ? "Full" : f.mode]);
  if (f.status) chips.push(["status", "Status", f.status]);
  if (!chips.length) return '<div class="rep-active-chips"></div>';
  return `<div class="rep-active-chips" aria-label="Active filters">${chips.map(([k, lbl, val]) =>
    `<span class="rep-filter-chip"><span>${esc(lbl)}: <b>${esc(val)}</b></span><button type="button" data-rep-clear-filter="${esc(k)}" aria-label="Clear ${esc(lbl)} filter" title="Clear ${esc(lbl)}">&times;</button></span>`
  ).join("")}</div>`;
}

function repEvalSectionHtml(rep) {
  const f = rep.filters || {};
  const d = rep.evalData;
  const af = d?.available_filters || {};
  const opt = (val, text, cur) => `<option value="${esc(val)}"${String(cur ?? "") === String(val) ? " selected" : ""}>${esc(text)}</option>`;
  const colls = af.collections || [];
  const prompts = af.prompts || [];
  const models = af.models || [];
  const providers = af.providers || [];
  const statuses = [...new Set(["done", "partial", "stopped", "running", ...(af.statuses || [])])];

  const filterBar = `<div class="rep-filters">
    <label>Campaign / brand / session
      <input id="rep-filter-campaign" type="text" value="${esc(f.campaign || "")}" placeholder="Search campaign or session…">
    </label>
    <label>Collection
      <select id="rep-filter-collection">
        ${opt("", "All collections", f.collection_id)}
        ${colls.map((c) => opt(c.id, `${c.name || c.id} (${c.id})`, f.collection_id)).join("")}
      </select>
    </label>
    <label>Prompt
      <select id="rep-filter-prompt">
        ${opt("", "All prompts", f.prompt_id)}
        ${prompts.map((p) => opt(p, p, f.prompt_id)).join("")}
      </select>
    </label>
    <label>Provider / Model
      <select id="rep-filter-model">
        ${opt("", "All providers & models", f.model)}
        ${providers.length ? `<optgroup label="Providers">${providers.map((p) => opt(p, p, f.model)).join("")}</optgroup>` : ""}
        ${models.length ? `<optgroup label="Models">${models.map((m) => opt(m, m, f.model)).join("")}</optgroup>` : ""}
      </select>
    </label>
    <label>Mode
      <select id="rep-filter-mode">
        ${opt("all", "All modes", f.mode || "all")}
        ${opt("full", "Full pipeline", f.mode)}
        ${opt("score_only", "Score-only bulk", f.mode)}
      </select>
    </label>
    <label>Status
      <select id="rep-filter-status">
        ${opt("", "All statuses", f.status)}
        ${statuses.map((s) => opt(s, s, f.status)).join("")}
      </select>
    </label>
    <label>Per page
      <select id="rep-filter-limit">
        ${[10, 25, 50, 100].map((n) => opt(n, `${n} campaigns`, f.limit || 25)).join("")}
      </select>
    </label>
    <div class="rep-filter-actions">
      <button type="button" class="btn small" id="rep-filter-apply">Apply</button>
      <button type="button" class="btn ghost small" id="rep-filter-reset">Reset</button>
    </div>
  </div>${repActiveFilterChipsHtml(rep)}`;

  let bodyHtml = "";
  if (rep.evalLoading && !d) {
    bodyHtml = '<p class="empty">Loading all-runs evaluations…</p>';
  } else if (rep.evalError) {
    bodyHtml = `<p class="err">Error loading evaluations: ${esc(rep.evalError)}</p>`;
  } else if (d) {
    const s = d.summary || {};
    const pg = d.pagination || { page: d.page || 1, total_pages: d.total_pages || 0, total_campaigns: d.total_campaigns || 0, total_runs: d.total_runs || 0 };
    const hTimeTxt = repHumanTimeTxt(s.human);
    const aiSpreadTxt = s.min_duration_s != null && s.max_duration_s != null ? `${esc(dur(s.min_duration_s))}–${esc(dur(s.max_duration_s))}` : null;
    const aiTimedTxt = s.timed_runs ? `${esc(s.timed_runs)} timed ${s.timed_runs === 1 ? "run" : "runs"}` : null;
    const revCountTxt = s.human?.reviewers?.length ? `${esc(s.human.reviewers.length)} reviewer${s.human.reviewers.length === 1 ? "" : "s"}` : null;
    const timeCap = [aiSpreadTxt, aiTimedTxt, revCountTxt].filter(Boolean).join(" · ") || repNaSpan();

    const cards = `<div class="bento rep-kpis">
      <div class="panel tile t-4 t-tall rep-kpi rep-kpi-accent">
        <div class="rep-kpi-head"><span class="k">Accuracy (AI vs Human)</span>${repBasisBadge(s.metric_source)}</div>
        <div class="v">${repPctCell(s.accuracy, REP_NA)}</div>
        <div class="cap">${s.mean_accuracy != null ? `mean ${esc(repPctNum(s.mean_accuracy))} (${esc(repPctNum(s.min_accuracy))}–${esc(repPctNum(s.max_accuracy))})` : repNaSpan()}</div>
        ${repMeterHtml(s.accuracy, s.human?.accuracy ?? null)}
      </div>
      <div class="panel tile t-4 rep-kpi">
        <div class="rep-kpi-head"><span class="k">Campaigns &amp; Runs</span></div>
        <div class="v">${esc(pg.total_campaigns)} · ${esc(pg.total_runs)}</div>
        <div class="cap">${esc(s.runs_evaluated ?? 0)} evaluated · ${s.videos_scored == null ? repNaSpan() : esc(s.videos_scored)} videos · ${esc(s.mixed_runs ?? d.mixed_runs?.length ?? 0)} mixed</div>
      </div>
      <div class="panel tile t-4 rep-kpi">
        <div class="rep-kpi-head"><span class="k">Precision · Recall · F1</span>${repBasisBadge(s.metric_source)}</div>
        <div class="v">${repPctCell(s.precision)} · ${repPctCell(s.recall)} · ${repPctCell(s.f1)}</div>
        <div class="cap">${s.mean_recall != null ? `Recall mean ${esc(repPctNum(s.mean_recall))} (${esc(repPctNum(s.min_recall))}–${esc(repPctNum(s.max_recall))})` : repNaSpan()}</div>
        ${repMeterHtml(s.recall, s.human?.recall ?? null)}
      </div>
      <div class="panel tile t-4 rep-kpi">
        <div class="rep-kpi-head"><span class="k">False SCALE &amp; Winners</span></div>
        <div class="v">${repFalseScale(s.false_scale, s.false_scale_rate, s.n)} · ${repWinners(s.winners_caught, s.winners, s.winners_caught_rate, s.n)}</div>
        <div class="cap">Human blind FS: ${s.human?.n && s.human.false_scale != null ? esc(s.human.false_scale) : repNaSpan("—")} · mixed: ${esc(s.mixed_runs ?? d.mixed_runs?.length ?? 0)}</div>
      </div>
      <div class="panel tile t-4 rep-kpi">
        <div class="rep-kpi-head"><span class="k">Review Time &amp; Run Duration</span></div>
        <div class="rep-time-stack">
          <div><span class="hint">AI mean run</span> ${s.mean_duration_s != null ? `<b>${esc(dur(s.mean_duration_s))}</b>${s.mean_per_video_s != null ? ` <span class="hint">(${esc(dur(s.mean_per_video_s))}/vid)</span>` : ""}` : repNaSpan()}</div>
          <div><span class="hint">Human blind</span> ${hTimeTxt ? `<b>${hTimeTxt}</b>` : repNaSpan()}</div>
        </div>
        <div class="cap">${timeCap}</div>
      </div>
    </div>`;

    const sort = rep.sort || { key: null, dir: "desc" };
    const sortTh = (label, key, num = false) => {
      const active = sort.key === key;
      const aria = active ? (sort.dir === "asc" ? "ascending" : "descending") : "none";
      return `<th${num ? ' class="num"' : ""}><button type="button" class="rep-sort" data-rep-sort="${esc(key)}" aria-sort="${aria}">${esc(label)}</button></th>`;
    };
    const camps = repSortCampaigns(d.campaigns || [], sort);
    const campTable = camps.length
      ? `<div class="tile-head">
           <h2>Campaigns &amp; Runs (${esc(pg.total_campaigns)} campaigns · ${esc(pg.total_runs)} runs)</h2>
           <div class="row">
             <button type="button" class="btn ghost small" id="rep-expand-all">Expand all</button>
             <button type="button" class="btn ghost small" id="rep-collapse-all">Collapse all</button>
           </div>
         </div>
         <div class="rep-table-wrap"><table>
           <tr>
             ${sortTh("Campaign / Run", "campaign")}
             <th>Prompt · Mode</th>
             <th>Basis · Provider / Model</th>
             ${sortTh("Accuracy", "accuracy", true)}
             ${sortTh("Precision", "precision", true)}
             ${sortTh("Recall", "recall", true)}
             ${sortTh("F1", "f1", true)}
             ${sortTh("False SCALE", "false_scale_rate", true)}
             ${sortTh("Winners Caught", "winners_caught_rate", true)}
             <th>Human (blind)</th>
             ${sortTh("Review Time / Duration", "mean_duration_s")}
             <th></th>
           </tr>
           ${camps.map((c) => repCampaignGroupHtml(c, rep.expanded)).join("")}
         </table></div>`
      : '<p class="hint">No runs match the current filters.</p>';

    const pager = `<div class="rep-pager">
      <span class="hint" style="margin:0">Page ${esc(pg.total_pages ? pg.page : 0)} of ${esc(pg.total_pages)} · ${esc(pg.total_campaigns)} campaigns · ${esc(pg.total_runs)} runs</span>
      <div class="row">
        <button type="button" class="btn ghost small" id="rep-page-prev"${pg.has_prev ? "" : " disabled"}>Prev</button>
        <button type="button" class="btn ghost small" id="rep-page-next"${pg.has_next ? "" : " disabled"}>Next</button>
      </div>
    </div>`;

    bodyHtml = `${cards}<section class="panel">${repByLlmHtml(d)}</section><section class="panel">${campTable}${pager}</section>`;
  }

  return `<section id="rep-eval-section">
    <div class="rep-head">
      <div><h2>All-Runs Evaluation Dashboard</h2>
        <p class="hint">Read-only evaluation across full pipeline runs and score-only bulk jobs. Blank or unlocked ground truth stays <code>not available</code> / <code>—</code>, never <code>0</code>.</p></div>
      <div class="row">
        <button type="button" class="btn ghost small" id="rep-export-csv"${d ? "" : " disabled"}>Download All-Runs CSV</button>
        <button type="button" class="btn ghost small" id="rep-export-md"${d ? "" : " disabled"}>Download All-Runs Markdown</button>
      </div>
    </div>
    ${filterBar}
    ${bodyHtml}
  </section>`;
}

function repParseMarkdown(md) {
  const lines = String(md ?? "").replace(/\r\n/g, "\n").split("\n");
  const out = [];
  let i = 0;
  const inline = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");   // escaped first
  const isSep = (ln) => /^\s*\|(?:\s*:?-+:?\s*\|)+\s*$/.test(ln);
  const splitPipe = (ln) => ln.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
  while (i < lines.length) {
    const ln = lines[i];
    if (!ln.trim()) { i++; continue; }
    const hm = /^(#{1,3})\s+(.*)$/.exec(ln);
    if (hm) { const tag = `h${hm[1].length}`; out.push(`<${tag}>${inline(hm[2])}</${tag}>`); i++; continue; }
    if (ln.trim().startsWith("|") && i + 1 < lines.length && isSep(lines[i + 1])) {
      const hdr = splitPipe(ln);
      i += 2;
      const body = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) { body.push(splitPipe(lines[i])); i++; }
      out.push(`<div class="tablewrap"><table><tr>${hdr.map((h) => `<th>${inline(h)}</th>`).join("")}</tr>${
        body.map((r) => `<tr>${hdr.map((_, idx) => `<td>${inline(r[idx] ?? "")}</td>`).join("")}</tr>`).join("")}</table></div>`);
      continue;
    }
    if (/^\s*[-*]\s+/.test(ln)) {
      const items = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        items.push(`<li>${inline(lines[i].replace(/^\s*[-*]\s+/, ""))}</li>`);
        i++;
      }
      out.push(`<ul>${items.join("")}</ul>`);
      continue;
    }
    out.push(`<p>${inline(ln)}</p>`);
    i++;
  }
  return `<div class="rep-md">${out.join("")}</div>`;
}

function repPreviewHtml(gen) {
  if (gen.loading) return '<p class="hint">Generating report…</p>';
  if (gen.error) return `<p class="err">Error: ${esc(gen.error)}</p>`;
  if (gen.output == null) return '<p class="hint">Pick a scope, type, and format, then click <b>Generate</b> to preview inline or download directly.</p>';
  const fmt = gen.outputFormat || gen.format;
  if (fmt === "json") {
    const txt = typeof gen.output === "string" ? gen.output : JSON.stringify(gen.output, null, 2);
    return `<div class="rep-preview"><pre class="text pv-pre">${esc(txt)}</pre></div>`;
  }
  if (fmt === "csv") {
    const txt = String(gen.output);
    const rows = parseDelimited(txt, ",", false);
    const tbl = rows.length
      ? `<div class="tablewrap"><table><tr>${rows[0].map((h) => `<th>${esc(h)}</th>`).join("")}</tr>${
          rows.slice(1).map((r) => `<tr>${rows[0].map((_, idx) => `<td>${esc(r[idx] ?? "")}</td>`).join("")}</tr>`).join("")}</table></div>`
      : "";
    return `<div class="rep-preview">${tbl}<details style="margin-top:8px"><summary>Raw CSV</summary><pre class="text pv-pre">${esc(txt)}</pre></details></div>`;
  }
  const txt = String(gen.output);
  return `<div class="rep-preview">${repParseMarkdown(txt)}<details style="margin-top:8px"><summary>Raw Markdown</summary><pre class="text pv-pre">${esc(txt)}</pre></details></div>`;
}

function repGeneratorSectionHtml(rep) {
  const g = rep.gen || {};
  const sessions = rep.sessions || [];
  const collections = rep.collections || [];
  const prompts = (rep.prompts?.versions || []).filter((v) => v.id !== rep.prompts?.baseline);
  const opt = (val, text, cur) => `<option value="${esc(val)}"${String(cur ?? "") === String(val) ? " selected" : ""}>${esc(text)}</option>`;
  const hasKnownSession = !g.sessionId || sessions.some((s) => s.id === g.sessionId);
  const hasKnownColl = !g.collectionId || collections.some((c) => c.id === g.collectionId);

  let targetControl = "";
  if (g.scope === "collection") {
    targetControl = `<label>Collection
      <select id="rep-gen-collection">
        ${opt("", "Select collection…", g.collectionId)}
        ${!hasKnownColl ? opt(g.collectionId, g.collectionId, g.collectionId) : ""}
        ${collections.map((c) => opt(c.id, `${c.name || c.id} (${c.children ?? 0} runs)`, g.collectionId)).join("")}
      </select>
    </label>`;
  } else if (g.scope === "session") {
    targetControl = `<label>Session
      <select id="rep-gen-session">
        ${opt("", "Select session…", g.sessionId)}
        ${!hasKnownSession ? opt(g.sessionId, g.sessionId, g.sessionId) : ""}
        ${sessions.map((s) => opt(s.id, `${s.name || s.id} (${s.id})`, g.sessionId)).join("")}
      </select>
    </label>`;
  }

  const sessSet = new Set(g.sessionIds || []);
  const multiSessBlock = g.scope === "sessions"
    ? `<div>
        <div class="row" style="justify-content:space-between;align-items:center">
          <span class="hint" style="margin:0">Sessions to compare (<span id="rep-gen-sess-count">${sessSet.size}</span> selected; leave empty for latest 20)</span>
          <div class="row">
            <button class="btn ghost small" id="rep-gen-sess-all">Select all</button>
            <button class="btn ghost small" id="rep-gen-sess-none">Clear</button>
          </div>
        </div>
        <div class="rep-gen-sessions">
          ${sessions.length ? sessions.map((s) => `<label class="rep-gen-sess"><input type="checkbox" data-rep-gen-sess="${esc(s.id)}"${sessSet.has(s.id) ? " checked" : ""}> <span><b>${esc(s.name || s.id)}</b> <span class="hint"><code>${esc(s.id)}</code></span></span></label>`).join("")
            : '<p class="hint" style="margin:0">No saved sessions found.</p>'}
        </div>
      </div>`
    : "";

  const needTarget = (g.scope === "session" && !g.sessionId) || (g.scope === "collection" && !g.collectionId);
  const scopeOpts = [
    ["session", "Single session"],
    ["sessions", "Multiple sessions"],
    ["collection", "Collection"],
  ];
  return `<section class="bento" id="rep-gen-section"><div class="panel tile t-4">
    <h2>Report Table Generator</h2>
    <p class="hint">Generate read-only evaluation tables for a session, multi-session comparison, or collection without switching the active session.</p>
    <div style="margin-top:12px">
      <div class="hint" style="margin:0 0 6px;font-weight:600;color:var(--heading)">Scope</div>
      <div class="rep-seg" role="group" aria-label="Report scope">
        ${scopeOpts.map(([k, lbl]) => {
          const active = (g.scope || "session") === k;
          return `<button type="button" class="rep-seg-btn${active ? " active" : ""}" data-rep-gen-scope="${k}" aria-pressed="${active ? "true" : "false"}">${lbl}</button>`;
        }).join("")}
      </div>
      <select id="rep-gen-scope" hidden aria-hidden="true">
        ${scopeOpts.map(([k, lbl]) => opt(k, lbl, g.scope || "session")).join("")}
      </select>
    </div>
    <div class="rep-gen-form">
      ${targetControl}
      <label>Prompt version
        <select id="rep-gen-prompt">
          ${opt("", "Default / run prompt", g.promptId)}
          ${prompts.map((p) => opt(p.id, `${p.id}${p.is_production ? " (production)" : ""}`, g.promptId)).join("")}
        </select>
      </label>
      <label>Report type
        <select id="rep-gen-type">
          ${REP_TYPES.map(([k, lbl]) => opt(k, lbl, g.type || "all")).join("")}
        </select>
      </label>
      <label>Format
        <select id="rep-gen-format">
          ${REP_FORMATS.map(([k, lbl]) => opt(k, lbl, g.format || "markdown")).join("")}
        </select>
      </label>
    </div>
    ${multiSessBlock}
    <div class="rep-gen-actions">
      <button type="button" class="btn ink small" id="rep-gen-run"${needTarget || g.loading ? " disabled" : ""}>Generate</button>
      <button type="button" class="btn ghost small" data-rep-dl="markdown"${needTarget ? " disabled" : ""}>Download .md</button>
      <button type="button" class="btn ghost small" data-rep-dl="csv"${needTarget ? " disabled" : ""}>Download .csv</button>
      <button type="button" class="btn ghost small" data-rep-dl="json"${needTarget ? " disabled" : ""}>Download .json</button>
    </div></div>
    <div class="panel tile t-8" id="rep-gen-preview">${repPreviewHtml(g)}</div>
  </section>`;
}

function reportsPageHtml(rep) {
  const tab = rep?.tab === "gen" ? "gen" : "eval";
  return `<div id="rep-root">
    <div class="rep-workspace-head">
      <div>
        <h1>Evaluations &amp; Reports</h1>
        <p>Compare AI scoring against blind human review across campaigns and runs, or build read-only report exports.</p>
      </div>
    <div class="rep-subtabs" role="tablist" aria-label="Reports workspace">
      <button type="button" class="rep-subtab${tab === "eval" ? " active" : ""}" data-rep-tab="eval" role="tab" aria-selected="${tab === "eval" ? "true" : "false"}">All-Runs Evaluation</button>
      <button type="button" class="rep-subtab${tab === "gen" ? " active" : ""}" data-rep-tab="gen" role="tab" aria-selected="${tab === "gen" ? "true" : "false"}">Report Builder</button>
    </div></div>
    <div id="rep-workspace" role="tabpanel">${tab === "gen" ? repGeneratorSectionHtml(rep) : repEvalSectionHtml(rep)}</div>
  </div>`;
}

function repCsvEscape(val) {
  const s = val == null ? REP_NA : String(val);
  return /[",\n\r]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
}

function repAllRunsCsv(data) {
  const hdr = [
    "campaign_name", "campaign_id", "brand", "run_id", "session_id", "session_name", "collection_id",
    "mode", "status", "prompt_id", "providers", "models", "mixed", "metric_source",
    "videos_scored", "videos_total", "accuracy", "precision", "recall", "f1",
    "false_scale", "false_scale_rate", "winners_caught", "winners", "winners_caught_rate",
    "human_accuracy", "human_recall", "human_mean_minutes", "duration_s", "mean_duration_s", "mean_per_video_s", "why",
  ];
  const rows = [hdr];
  for (const c of (data?.campaigns || [])) {
    for (const r of (c.runs || [])) {
      const m = r.metrics;
      const h = r.human;
      rows.push([
        c.campaign_name, c.campaign_id, c.brand, r.run_id, r.session_id, r.session_name, r.collection_id,
        r.mode, r.status, r.prompt_id, (r.providers || []).join("+") || r.provider, (r.models || []).join(",") || r.model,
        r.mixed ? "true" : "false", m?.metric_source ?? null,
        r.videos_scored, r.videos_total, m?.accuracy ?? null, m?.precision ?? null, m?.recall ?? null, m?.f1 ?? null,
        m?.false_scale ?? null, m?.false_scale_rate ?? null, m?.winners_caught ?? null, m?.winners ?? null, m?.winners_caught_rate ?? null,
        h?.accuracy ?? null, h?.recall ?? null, h?.mean_minutes ?? null,
        r.duration_s ?? null, r.mean_duration_s ?? c.summary?.mean_duration_s ?? null, r.mean_per_video_s ?? null, r.why ?? null,
      ]);
    }
  }
  return rows.map((row) => row.map(repCsvEscape).join(",")).join("\n");
}

function repAllRunsMarkdown(data) {
  const s = data?.summary || {};
  const na = (v) => (v == null ? REP_NA : String(v));
  const pc = (v) => (repPctNum(v) ?? REP_NA);
  const durTxt = (v) => (v == null ? REP_NA : dur(v));
  const minTxt = (v) => (v == null ? REP_NA : `${v}m`);
  const lines = [
    "# All-Runs Evaluation Dashboard",
    "",
    `- Campaigns: ${data?.total_campaigns ?? 0} · Runs: ${data?.total_runs ?? 0} · Evaluated: ${s.runs_evaluated ?? 0} · Videos scored: ${na(s.videos_scored)}`,
    `- Basis: ${na(s.metric_source)} · Accuracy: ${pc(s.accuracy)} · Precision: ${pc(s.precision)} · Recall: ${pc(s.recall)} · F1: ${pc(s.f1)}`,
    `- Timing: mean_duration_s=${durTxt(s.mean_duration_s)} · mean_per_video_s=${durTxt(s.mean_per_video_s)} · human_mean_minutes=${minTxt(s.human?.mean_minutes)}`,
    `- Mixed runs (excluded from by_llm means): ${data?.mixed_runs?.length ?? 0}`,
    "",
    "| Campaign | Run | Mode | Status | Prompt | Provider / Model | Basis | Accuracy | Precision | Recall | F1 | False SCALE | Winners Caught | duration_s | mean_duration_s | mean_per_video_s | human_mean_minutes |",
    "|:---|:---|:---|:---|:---|:---|:---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
  ];
  for (const c of (data?.campaigns || [])) {
    for (const r of (c.runs || [])) {
      const m = r.metrics;
      const pm = `${(r.providers || []).join(" + ") || na(r.provider)} / ${(r.models || []).join(", ") || na(r.model)}${r.mixed ? " (mixed)" : ""}`;
      lines.push(`| ${c.campaign_name || c.campaign_key} | ${r.run_id} | ${na(r.mode)} | ${na(r.status)} | ${na(r.prompt_id)} | ${pm} | ${na(m?.metric_source)} | ${pc(m?.accuracy)} | ${pc(m?.precision)} | ${pc(m?.recall)} | ${pc(m?.f1)} | ${na(m?.false_scale)} | ${m?.winners ? `${na(m?.winners_caught)}/${m.winners}` : REP_NA} | ${durTxt(r.duration_s)} | ${durTxt(r.mean_duration_s ?? c.summary?.mean_duration_s)} | ${durTxt(r.mean_per_video_s)} | ${minTxt(r.human?.mean_minutes)} |`);
    }
  }
  return lines.join("\n");
}

function repTriggerBlobDownload(content, filename, mimeType) {
  const blob = content instanceof Blob ? content : new Blob([content], { type: mimeType || "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function repRedrawRoot() {
  if (!state.rep) return;
  const root = $("#rep-root");
  if (root) root.outerHTML = reportsPageHtml(state.rep);
  else if (typeof main !== "undefined" && main) main.innerHTML = reportsPageHtml(state.rep);
}
function repRedrawEval() {
  const el = $("#rep-eval-section");
  if (el && state.rep) el.outerHTML = repEvalSectionHtml(state.rep);
}
function repRedrawGen() {
  const el = $("#rep-gen-section");
  if (el && state.rep) el.outerHTML = repGeneratorSectionHtml(state.rep);
}

async function repFetchEvaluations() {
  if (!state.rep || !isAdminUser()) return;
  const rep = state.rep;
  rep.evalLoading = true;
  rep.evalError = "";
  repRedrawEval();
  try {
    rep.evalData = await api(`/api/admin/evaluations?${repEvalQuery(rep.filters)}`);
  } catch (e) {
    rep.evalError = e.message || "Failed to load evaluations";
  } finally {
    rep.evalLoading = false;
    if (state.view === "reports") repRedrawEval();
  }
}

async function repGenerateReport() {
  if (!state.rep || !isAdminUser()) return;
  const g = state.rep.gen;
  const url = repReportUrl(g);
  g.loading = true;
  g.error = "";
  g.url = url;
  repRedrawGen();
  try {
    const out = await api(url);
    g.output = out;
    g.outputFormat = g.format || "markdown";
  } catch (e) {
    g.error = e.message || "Failed to generate report";
    g.output = null;
  } finally {
    g.loading = false;
    if (state.view === "reports") repRedrawGen();
  }
}

async function repDownloadReport(fmt) {
  if (!state.rep || !isAdminUser()) return;
  const g = state.rep.gen;
  const url = repReportUrl(g, fmt, true);
  g.error = "";
  const headers = currentAuthToken ? { Authorization: `Bearer ${currentAuthToken}` } : {};
  try {
    const r = await fetch(url, { headers });
    if (!r.ok) {
      let msg = r.statusText;
      try { msg = (await r.json()).detail || msg; } catch (_) {}
      throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    }
    const cd = r.headers.get("content-disposition") || "";
    const m = /filename="([^"]+)"/.exec(cd);
    const ext = fmt === "markdown" ? "md" : fmt;
    const fname = m ? m[1] : `report-${g.scope}.${ext}`;
    repTriggerBlobDownload(await r.blob(), fname);
  } catch (e) {
    g.error = e.message || "Download failed";
    if (state.view === "reports") repRedrawGen();
  }
}

function repHandleChange(t) {
  const rep = state.rep;
  if (!rep) return;
  if (t.id === "rep-filter-campaign") { rep.filters.campaign = t.value; return; }
  if (t.id === "rep-filter-collection") { rep.filters.collection_id = t.value; rep.filters.page = 1; return repFetchEvaluations(); }
  if (t.id === "rep-filter-prompt") { rep.filters.prompt_id = t.value; rep.filters.page = 1; return repFetchEvaluations(); }
  if (t.id === "rep-filter-model") { rep.filters.model = t.value; rep.filters.page = 1; return repFetchEvaluations(); }
  if (t.id === "rep-filter-mode") { rep.filters.mode = t.value || "all"; rep.filters.page = 1; return repFetchEvaluations(); }
  if (t.id === "rep-filter-status") { rep.filters.status = t.value; rep.filters.page = 1; return repFetchEvaluations(); }
  if (t.id === "rep-filter-limit") { rep.filters.limit = +t.value || 25; rep.filters.page = 1; return repFetchEvaluations(); }

  const g = rep.gen;
  if (t.id === "rep-gen-scope") { g.scope = t.value; g.error = ""; g.output = null; return repRedrawGen(); }
  if (t.id === "rep-gen-session") { g.sessionId = t.value; g.error = ""; return repRedrawGen(); }
  if (t.id === "rep-gen-collection") { g.collectionId = t.value; g.error = ""; return repRedrawGen(); }
  if (t.id === "rep-gen-prompt") { g.promptId = t.value; return; }
  if (t.id === "rep-gen-type") { g.type = t.value; return; }
  if (t.id === "rep-gen-format") { g.format = t.value; return; }
  if (t.dataset.repGenSess) {
    const id = t.dataset.repGenSess;
    const set = new Set(g.sessionIds || []);
    if (t.checked) set.add(id); else set.delete(id);
    g.sessionIds = [...set];
    if ($("#rep-gen-sess-count")) $("#rep-gen-sess-count").textContent = String(g.sessionIds.length);
  }
}

async function repHandleClick(t) {
  const rep = state.rep;
  if (!rep) return false;
  if (t.dataset.repTab === "eval" || t.dataset.repTab === "gen") {
    rep.tab = t.dataset.repTab;
    repRedrawRoot();
    return true;
  }
  if (t.dataset.repClearFilter) {
    const key = t.dataset.repClearFilter;
    if (key === "mode") rep.filters.mode = "all";
    else if (key in rep.filters) rep.filters[key] = "";
    rep.filters.page = 1;
    await repFetchEvaluations();
    return true;
  }
  if (t.dataset.repSort) {
    const key = t.dataset.repSort;
    const cur = rep.sort || { key: null, dir: "desc" };
    const firstDir = key === "campaign" ? "asc" : "desc";
    if (cur.key !== key) rep.sort = { key, dir: firstDir };
    else if (cur.dir === firstDir) rep.sort = { key, dir: firstDir === "desc" ? "asc" : "desc" };
    else rep.sort = { key: null, dir: "desc" };
    repRedrawEval();
    return true;
  }
  if (t.dataset.repGenScope) {
    const sc = t.dataset.repGenScope;
    if (sc === "session" || sc === "sessions" || sc === "collection") {
      rep.gen.scope = sc;
      rep.gen.error = "";
      rep.gen.output = null;
      repRedrawGen();
      return true;
    }
  }
  if (t.id === "rep-filter-apply") { rep.filters.page = 1; await repFetchEvaluations(); return true; }
  if (t.id === "rep-filter-reset") {
    rep.filters = { campaign: "", collection_id: "", prompt_id: "", model: "", mode: "all", status: "", page: 1, limit: rep.filters.limit || 25 };
    await repFetchEvaluations();
    return true;
  }
  if (t.dataset.repToggle != null) {
    const key = t.dataset.repToggle;
    if (rep.expanded.has(key)) rep.expanded.delete(key); else rep.expanded.add(key);
    repRedrawEval();
    return true;
  }
  if (t.id === "rep-expand-all") {
    for (const c of (rep.evalData?.campaigns || [])) rep.expanded.add(c.campaign_key);
    repRedrawEval();
    return true;
  }
  if (t.id === "rep-collapse-all") { rep.expanded.clear(); repRedrawEval(); return true; }
  if (t.id === "rep-page-prev" && rep.filters.page > 1) { rep.filters.page--; await repFetchEvaluations(); return true; }
  if (t.id === "rep-page-next" && rep.evalData?.pagination?.has_next) { rep.filters.page++; await repFetchEvaluations(); return true; }
  if (t.id === "rep-export-csv" && rep.evalData) {
    repTriggerBlobDownload(repAllRunsCsv(rep.evalData), "all-runs-evaluations.csv", "text/csv;charset=utf-8");
    return true;
  }
  if (t.id === "rep-export-md" && rep.evalData) {
    repTriggerBlobDownload(repAllRunsMarkdown(rep.evalData), "all-runs-evaluations.md", "text/markdown;charset=utf-8");
    return true;
  }
  if (t.id === "rep-gen-sess-all") {
    rep.gen.sessionIds = (rep.sessions || []).map((s) => s.id);
    repRedrawGen();
    return true;
  }
  if (t.id === "rep-gen-sess-none") { rep.gen.sessionIds = []; repRedrawGen(); return true; }
  if (t.id === "rep-gen-run") { await repGenerateReport(); return true; }
  if (t.dataset.repDl) { await repDownloadReport(t.dataset.repDl); return true; }
  return false;
}

main.addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && ev.target?.id === "rep-filter-campaign" && state.view === "reports" && state.rep) {
    ev.preventDefault();
    state.rep.filters.campaign = ev.target.value;
    state.rep.filters.page = 1;
    repFetchEvaluations();
  }
});

async function openReports(routeOpts = null) {
  if (!isAdminUser()) return renderHome();
  state.rep ||= repDefaultState();
  const g = state.rep.gen;
  if (routeOpts) {
    if (routeOpts.scope === "collection" && routeOpts.collection) {
      g.scope = "collection"; g.collectionId = routeOpts.collection; g.output = null; g.error = "";
    } else if (routeOpts.scope === "sessions" && routeOpts.sessions?.length) {
      g.scope = "sessions"; g.sessionIds = routeOpts.sessions; g.output = null; g.error = "";
    } else if (routeOpts.scope === "session" && routeOpts.session) {
      g.scope = "session"; g.sessionId = routeOpts.session; g.output = null; g.error = "";
    }
    if (routeOpts.prompt_id) g.promptId = routeOpts.prompt_id;
    if (routeOpts.type) g.type = routeOpts.type;
    if (routeOpts.format) g.format = routeOpts.format;
    state.rep.tab = (routeOpts.tab === "gen" || routeOpts.session || routeOpts.sessions?.length || routeOpts.collection)
      ? "gen"
      : "eval";
  } else {
    state.rep.tab = "eval";
  }
  setView("reports");
  clearInterval(state.timerId);
  const targetHash = routeOpts ? (location.hash.startsWith("#/reports") ? location.hash : reportsRoute(g)) : "#/reports";
  state.repHash = targetHash;
  if (location.hash !== targetHash) location.hash = targetHash;
  return renderReports();
}

async function renderReports() {
  if (!isAdminUser()) return renderHome();
  setView("reports");
  state.rep ||= repDefaultState();
  const rep = state.rep;
  rep.evalLoading = true;
  rep.evalError = "";
  main.innerHTML = reportsPageHtml(rep);

  const [evalRes, sessRes, collRes, promptRes] = await Promise.allSettled([
    api(`/api/admin/evaluations?${repEvalQuery(rep.filters)}`),
    api("/api/sessions"),
    api("/api/collections"),
    api("/api/prompts"),
  ]);
  if (state.view !== "reports") return;
  rep.evalLoading = false;
  if (evalRes.status === "fulfilled") rep.evalData = evalRes.value;
  else rep.evalError = evalRes.reason?.message || "Failed to load evaluations";
  if (sessRes.status === "fulfilled" && Array.isArray(sessRes.value)) rep.sessions = sessRes.value;
  if (collRes.status === "fulfilled" && Array.isArray(collRes.value)) rep.collections = collRes.value;
  if (promptRes.status === "fulfilled") rep.prompts = promptRes.value;
  main.innerHTML = reportsPageHtml(rep);
}
