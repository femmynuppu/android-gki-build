"use strict";
const $ = id => document.getElementById(id);
const $$ = selector => [...document.querySelectorAll(selector)];
const repository = "femmynuppu/android-gki-build";
const github = "https://github.com/" + repository;
const api = "https://api.github.com/repos/" + repository + "/actions/";
const sourceBase = "https://android.googlesource.com/kernel/";
const families = ["5.10","5.15","6.1","6.6","6.12"];
const checks = $$(".feature-grid input");
const motionPreference = window.matchMedia("(prefers-reduced-motion: reduce)");
const releaseCode = row => row.android + "-" + row.family + "@" + row.patch;
const version = row => row.family + "." + row.sub;
const branch = row => row.android + "-" + row.family;
const scope = () => document.querySelector('input[name="scope"]:checked').value;
const mode = () => document.querySelector('input[name="mode"]:checked').value;
const featureKeys = () => checks.filter(box => box.checked).map(box => box.value);
const unique = arr => [...new Set(arr)];
const displayDate = d => new Date(d).toLocaleDateString("en-GB", {day:"numeric",month:"short",year:"numeric",timeZone:"UTC"});
const present = (node, visible) => { node.hidden = !visible; };
const readable = word => word.charAt(0).toUpperCase() + word.slice(1);
function make(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function glyph(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class","icon");
  svg.setAttribute("aria-hidden","true");
  const use = document.createElementNS(ns,"use");
  use.setAttribute("href","#" + name);
  svg.append(use);
  return svg;
}
function link(text, url, css = "text-link") {
  const el=make("a",text,css);
  el.href=url;
  return el;
}
function choose(el, items, selected) {
  el.replaceChildren(...items.map(([key, text]) => new Option(text, key)));
  if (items.some(([key])=> key === selected)) el.value = selected;
}
async function fetchJSON(url) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 16000);
  try {
    const r = await fetch(url,{credentials:"omit",cache:"no-cache",signal:controller.signal});
    if(!r.ok) throw new Error([403,429].includes(r.status) ? "limited" : "unavailable");
    return await r.json();
  } finally { clearTimeout(timeout); }
}
async function copy(text, status, element, label) {
  try {
    await navigator.clipboard.writeText(text);
    status.textContent=label+" copied.";
  } catch {
    if (!element) {
      const field=make("input");
      field.type="text";
      field.readOnly=true;
      field.value=text;
      field.setAttribute("aria-label",label);
      status.replaceChildren(document.createTextNode("Copy this link manually."),field);
      field.focus();
      field.select();
      return;
    }
    const range=document.createRange();
    range.selectNodeContents(element);
    const selection=window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    status.textContent="Selected. Use Copy on your device.";
  }
}

function theme() {
  const light=document.documentElement.dataset.theme==="light";
  const label=light?"Switch to dark theme":"Switch to light theme";
  $("theme").title=label;
  $("theme").setAttribute("aria-label",label);
  $("theme").replaceChildren(glyph(light?"moon":"sun"));
  document.querySelector('meta[name="theme-color"]').content=light?"#f1f3eb":"#101311";
}
$("theme").addEventListener("click",()=>{
  const html=document.documentElement;
  html.dataset.theme=html.dataset.theme==="dark"?"light":"dark";
  try { localStorage.setItem("gki-theme",html.dataset.theme); } catch { /* Optional storage. */ }
  theme();
});
theme();
present($("theme"),true);

// The rendered assembly is a real 3D scene. Only its matching caption is typed in the browser.
const video=$("animation");
const motion=$("motion");
const endCaption="Generic Kernel Image";
function playControl(state) {
  const text = {play:"Play animation",pause:"Pause",replay:"Replay",continue:"Continue"}[state];
  motion.replaceChildren(glyph(state==="pause"?"pause":state==="replay"?"reload":"play"),make("span",text));
  motion.setAttribute("aria-label",text+" · chip assembly");
}
function finish() {
  video.hidden=true;
  $("caption").textContent=endCaption;
  playControl("replay");
}
function caption() {
  const t=video.currentTime;
  const text=t<1.5?"ARM64":t<3.5?"Kernel layers":endCaption.slice(0,Math.ceil((t-3.5)*19));
  $("caption").textContent=text+(t>=3.5&&t<4.55?"_":"");
  if(!video.paused&&!video.ended) requestAnimationFrame(caption);
}
async function animate() {
  if(video.ended) video.currentTime=0;
  try {
    video.muted=true;
    await video.play();
    present(video,true);
    playControl("pause");
    caption();
  } catch {
    finish();
    if(video.error) present(motion,false);
    else playControl("play");
  }
}
motion.addEventListener("click",()=>{
  if(video.paused || video.ended) animate();
  else {video.pause();playControl("continue");}
});
video.addEventListener("ended",finish);
video.addEventListener("error",()=>{finish();present(motion,false);});
motionPreference.addEventListener("change",e=>{
  if(e.matches) { video.pause();video.currentTime=0;finish();playControl("play"); }
});
if(video.canPlayType("video/mp4") || video.canPlayType("video/webm")) {
  present(motion,true);
  if(!motionPreference.matches && !navigator.connection?.saveData) animate();
}

let catalog=[], selectedRows=[], currentInputs;
const fromURL=new URLSearchParams(location.search);
const singleRows = () => catalog.filter(row=>branch(row)===$("branch").value);
const byMonth = (a,b) => (a.patch==="lts")-(b.patch==="lts") || b.patch.localeCompare(a.patch);
function syncMonths(patch) {
  const rows=singleRows().filter(row=>version(row)===$("version").value).sort(byMonth);
  choose($("month"),rows.map(row=>[row.patch,row.patch==="lts"?"LTS snapshot":row.patch]),patch);
}
function syncVersions(row) {
  const rows=singleRows().sort(byMonth);
  const entries=unique(rows.map(version));
  entries.sort((a,b)=>b.localeCompare(a,"en",{numeric:true}));
  choose($("version"),entries.map(v=>[v,v+(rows.filter(row=>version(row)===v).every(row=>row.patch==="lts")?" · LTS":"")]),
    row?version(row):version(rows[0]));
  syncMonths(row?.patch);
}
function syncBranch(row) {
  const choices=unique(catalog.filter(item=>item.family===$("family").value).map(branch));
  choose($("branch"),choices.map(value=>[value,value]),row?branch(row):choices.at(-1));
  syncVersions(row);
}
function configure(family,row) {
  const one=scope()==="single";
  const choices=families.map(value=>[value,"Linux "+value]);
  if(!one) choices.unshift(["all","All series"]);
  choose($("family"),choices,family);
  present($("branch-box"),one);
  present($("version-box"),one);
  present($("month-box"),one);
  present($("range-box"),!one);
  present($("detect"),one);
  present($("batch-preview"),!one);
  if(one) syncBranch(row);
  update();
}
function selection() {
  if(scope()==="single") return singleRows().filter(row=>version(row)===$("version").value && row.patch===$("month").value);
  const rows=catalog.filter(row=>$("family").value==="all"||row.family===$("family").value);
  if($("range").value==="lts") return rows.filter(row=>row.patch==="lts");
  if($("range").value==="all") return rows;
  const seen=new Set();
  return rows.slice().sort(byMonth).filter(row=>{
    const group=branch(row);
    if(row.patch==="lts"||seen.has(group))return false;
    seen.add(group);return true;
  });
}
function fact(label,value) {
  const dd=make("dd");
  dd.append(value);
  $("facts").append(make("dt",label),dd);
}
function drawList(rows) {
  const items=rows.map(row=>{
    const item=make("li");
    const button=make("button",releaseCode(row)+" · "+version(row),"text-link");
    button.addEventListener("click",()=>{
      document.querySelector('input[name="scope"][value="single"]').checked=true;
      configure(row.family,row);
      $("family").focus();
    });
    item.append(button);
    return item;
  });
  $("batch-list").replaceChildren(...items);
}
function update() {
  selectedRows=selection();
  const row=selectedRows[0];
  if(!row) throw new Error("Missing release");
  const single=scope()==="single", plan=mode()==="plan";
  const flags=featureKeys();
  const selected=single?releaseCode(row):"";
  const family=$("family").value;
  const release=single?row.patch:$("range").value;
  for(const button of $("families").children)button.setAttribute("aria-pressed",String(single && button.value===family));
  $("facts").replaceChildren();
  $("feedback").textContent="";
  if(single) {
    $("chosen-label").textContent=readable(row.android.replace("android","Android "))+" / ARM64";
    $("chosen-title").textContent=version(row);
    fact("Branch",branch(row));
    fact("Source",row.patch==="lts"?"LTS snapshot":row.patch);
    fact("Kernel",link(row.commit.slice(0,12),sourceBase+"common/+/"+row.commit));
    fact("Manifest",link(row.manifest_commit.slice(0,12),sourceBase+"manifest/+/"+row.manifest_commit));
    $("release-note").textContent=row.branch==="" ?
      "Google removed this branch. Its superproject still pins the exact kernel commit." :
      row.branch.startsWith("deprecated/") ?
        "Google archived this branch. The build uses its recorded source commit." :
        row.patch==="lts"?"LTS tracks a moving branch. This build uses the recorded commit.":"The build follows the checked-out source’s release suffix. The month identifies the Google manifest.";
    $("eligibility").textContent=row.family==="6.12"&&row.sub==="38"&&row.patch==="2025-09"
      ?"This source uses the KMI Bypass profile and includes extra QEMU checks. Verify your device’s 4 KiB page size and android16-5 interface."
      :"The build records the actual release string and page size. Check both against the kernel your phone shipped with.";
  } else {
    $("chosen-label").textContent="ARM64 / "+(family==="all"?"All series":"Linux "+family);
    $("chosen-title").textContent=selectedRows.length+(selectedRows.length===1?" release":" releases");
    fact("Branches",String(unique(selectedRows.map(branch)).length));
    fact("Range",$("range").selectedOptions[0].textContent);
    fact("Monthly",String(selectedRows.filter(r=>r.patch!=="lts").length));
    fact("LTS",String(selectedRows.filter(r=>r.patch==="lts").length));
    drawList(selectedRows);
    $("release-note").textContent="Select an entry below to inspect just that release.";
    $("eligibility").textContent="Each release gets a separate job. The summary lists successful packages and failed jobs so you can retry individual sources.";
  }
  fact("Features",flags.length?checks.filter(b=>b.checked).map(b=>b.parentElement.querySelector("b").textContent).join(", "):"Source defaults");
  const args=single?"--selection "+selected:"--family "+family+" --release "+release;
  const options=" --features "+(flags.join(",")||"none");
  $("mode-info").textContent=plan?"Check the selection on GitHub without compiling or downloading kernel sources.":
    "This starts "+selectedRows.length+(selectedRows.length===1?" build":" builds")+" on GitHub. "+(single?"Save verified archives under ./out.":"Follow the run, then choose which packages to download.");
  $("command").textContent="python3 scripts/build-catalog.py "+args+options+(plan?" --plan --watch":single?" --download ./out":" --watch");
  currentInputs={family,release,selection:selected,mode:mode(),...Object.fromEntries(checks.map(f=>[f.value,String(f.checked)]))};
  $("enable-all").disabled=flags.length===checks.length;
  $("clear-all").disabled=flags.length===0;
}
function renderCatalog(rows) {
  if(!Array.isArray(rows))throw new Error("Invalid catalog");
  if(!rows.length)throw new Error("empty");
  const fingerprints=new Set();
  for(const r of rows) {
    if(!families.includes(r.family)||!/^android1[2-6]$/.test(r.android)||!/^\d+$/.test(r.sub)||
       !/^(lts|\d{4}-(0[1-9]|1[0-2]))$/.test(r.patch)||![r.commit,r.manifest_commit].every(s=>/^[a-f0-9]{40}$/.test(s))||
       typeof r.branch!=="string"||fingerprints.has(releaseCode(r))) throw new Error("Invalid release");
    fingerprints.add(releaseCode(r));
  }
  if(!families.every(v=>rows.some(r=>r.family===v)))throw new Error("Incomplete series");
  catalog=rows;
  const buttons=families.map(family=>{
    const subset=rows.filter(r=>r.family===family);
    const button=make("button");
    button.value=family;
    button.append(make("b",family),make("small",subset.length+" sources"));
    button.addEventListener("click",()=>{
      document.querySelector('input[name="scope"][value="single"]').checked=true;
      configure(family);
      $("family").focus({preventScroll:true});
      $("targets").scrollIntoView();
    });
    return button;
  });
  $("families").replaceChildren(...buttons);
  $("catalog-count").textContent=catalog.length+" sources · "+unique(rows.map(branch)).length+" branches";
  const target=rows.find(r=>releaseCode(r)===fromURL.get("source"));
  if(!target&&fromURL.get("batch")==="1") document.querySelector('input[name="scope"][value="batch"]').checked=true;
  const raw=fromURL.get("features");
  if(raw!==null&&(raw==="none"||raw.split(",").every(x=>checks.some(c=>c.value===x)))) for(const box of checks)box.checked=raw.split(",").includes(box.value);
  if(["all","latest","lts"].includes(fromURL.get("range")))$("range").value=fromURL.get("range");
  if(fromURL.get("mode")==="build") document.querySelector('input[name="mode"][value="build"]').checked=true;
  const choice=target?.family || (families.includes(fromURL.get("series"))?fromURL.get("series"):scope()==="batch"?"all":"6.12");
  configure(choice,target);
  present($("builder"),true);
  if(fromURL.has("source")&&!target) {
    $("catalog-state").textContent="The linked release could not be found. Select a source below.";
  } else present($("catalog-state"),false);
  if(location.hash==="#targets")$("targets").scrollIntoView({behavior:"instant"});
}
async function loadCatalog() {
  present($("catalog-state"),true);
  $("catalog-state").textContent="Loading Google source revisions…";
  present($("retry-catalog"),false);
  try { renderCatalog(await fetchJSON("google-releases.json")); }
  catch (e) {
    $("catalog-state").textContent=e.message==="empty"?"The catalog has no releases. Use the build guide to check the source.":"The release list is unavailable. Reload it or open the manual build guide.";
    present($("retry-catalog"),true);
  }
}
$("retry-catalog").addEventListener("click",loadCatalog);
$("scope").addEventListener("change",()=>configure(scope()==="batch"?"all":$("family").value==="all"?"6.12":$("family").value));
$("family").addEventListener("change",()=>{if(scope()==="single")syncBranch();update();});
$("branch").addEventListener("change",()=>{syncVersions();update();});
$("version").addEventListener("change",()=>{syncMonths();update();});
for(const node of [$("range"),$("month"),$("mode"),document.querySelector(".features")])node.addEventListener("change",update);
for(const id of ["enable-all","clear-all"])$(id).addEventListener("click",()=>{
  checks.forEach(box=>{box.checked=id==="enable-all";}); update();
  $(id==="enable-all"?"clear-all":"enable-all").focus({preventScroll:true});
});
$("detect").addEventListener("submit",event=>{
  event.preventDefault();
  const input=$("uname").value.trim();
  const match=input.match(/^(?:Linux version\s+)?(5\.10|5\.15|6\.1|6\.6|6\.12)\.(\d+)(?:[-+][\w.+-]+)?(?:\s+.*)?$/i);
  const android=input.toLowerCase().match(/-android(\d+)\b/);
  const rows=match?catalog.filter(r=>r.family===match[1] && r.sub===match[2] && (!android||r.android==="android"+android[1])).sort(byMonth):[];
  const hint=$("match-info");
  if(!rows.length) {
    $("uname").setAttribute("aria-invalid","true");
    hint.textContent="No matching Google source. Enter the full Linux version or choose a branch below.";
    return;
  }
  $("uname").removeAttribute("aria-invalid");
  configure(rows[0].family,rows[0]);
  hint.textContent=rows.length>1?rows.length+" sources match. The newest month is selected. Confirm the Android branch and date.":"One source matches. Verify the device KMI and page size separately.";
});
$("copy-command").addEventListener("click",()=>copy($("command").textContent,$("feedback"),$("command"),"Command"));
$("share").addEventListener("click",()=>{
  const args=scope()==="single"?{source:currentInputs.selection}:{batch:"1",series:currentInputs.family,range:currentInputs.release};
  const params=new URLSearchParams({...args,mode:mode(),features:featureKeys().join(",")||"none"});
  copy(location.origin+location.pathname+"?"+params+"#targets",$("feedback"),null,"Selection link");
});
$("export").addEventListener("click",()=>{
  const blob=new Blob([JSON.stringify(currentInputs,null,2)+"\n"],{type:"application/json"});
  const a=link("Download",URL.createObjectURL(blob));
  a.download="gki-inputs.json";
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1500);
  $("feedback").textContent="Saved inputs for gh workflow run build-catalog.yml --json.";
});
loadCatalog();

// Pair only files with the same run, Android branch, sublevel, month, profile
// and attempt. Older five-preset files had no month on their ZIP filenames.
function collectPackages(items, now = Date.now()) {
  const files=new Map();
  for(const item of items) {
    if(!Number.isSafeInteger(item.id) || !Number.isSafeInteger(item.run) ||
      !Number.isFinite(Date.parse(item.expires)) || Date.parse(item.expires)<=now ||
       !/^sha256:[0-9a-f]{64}$/.test(item.digest)|| !Number.isInteger(item.bytes) || item.bytes<=0)continue;
    files.set(item.run+"/"+item.name,item);
  }
  const packages=[];
  for(const spec of files.values()) {
    const result=spec.name.match(/^Specifications-(android1[2-6])-(5\.10|5\.15|6\.1|6\.6|6\.12)\.(\d+)-(\d{4}-\d\d|lts)(-KMI-Bypass)?-attempt-(\d+)$/);
    if(!result) continue;
    const [,android,family,sub,patch,kmi="",attempt]=result;
    const base=spec.run+"/BakaSU_kernel-"+android+"-"+family+"-"+sub;
    const suffix=kmi+(attempt==="1"?"":"-attempt-"+attempt);
    let key=base+"-"+patch+suffix;
    const dated=files.has(key+"-AnyKernel3");
    if(!dated) key=base+suffix;
    const installer=files.get(key+"-AnyKernel3");
    const evidence=files.get(key+"-BuildEvidence");
    if(!installer || (dated&&!evidence)) continue;
    const target=android+"-"+family+"."+sub;
    const title=target+" · "+patch;
    const all=[installer,spec,...(evidence?[evidence]:[])];
    const endDate=Math.min(...all.map(i=>Date.parse(i.expires)));
    packages.push({target,title,android,family,sub,patch,attempt,kmi,installer,spec,evidence,dated,endDate,run:spec.run});
  }
  // Keep the newest unexpired build for each source. Earlier attempts remain on GitHub.
  const seen=new Set();
  return packages.sort((a,b)=>b.run-a.run||Number(b.attempt)-Number(a.attempt)||a.title.localeCompare(b.title))
    .filter(row=>{ if(seen.has(row.title))return false;seen.add(row.title);return true; });
}
function simplify(raw) {
  return {name:raw.name,id:raw.id,digest:raw.digest,run:raw.workflow_run?.id,expires:raw.expires_at,bytes:raw.size_in_bytes};
}
const statuses={in_progress:"Running",queued:"Queued",waiting:"Waiting",pending:"Pending",success:"Passed",
  failure:"Failed",cancelled:"Cancelled",action_required:"Needs attention",timed_out:"Timed out"};
let available=[],limit=6,freshness="";
function fileLine(row, file, title) {
  const line=make("div",undefined,"file");
  const download=link(title,github+"/actions/runs/"+row.run+"/artifacts/"+file.id,"file-link");
  download.prepend(glyph("download"));
  download.setAttribute("aria-label","Download "+title+" for "+row.title);
  const size=make("span",file.bytes>1048576?(file.bytes/1048576).toFixed(2)+" MiB":Math.ceil(file.bytes/1024)+" KiB","size");
  const menu=make("div",undefined,"digest");
  const value=make("code",file.digest.slice(7));
  const note=make("small","ZIP SHA-256");
  note.setAttribute("role","status");
  const copyBtn=make("button");
  copyBtn.type="button";
  copyBtn.title="Copy "+title+" ZIP hash";
  copyBtn.setAttribute("aria-label","Copy "+title+" SHA-256 for "+row.title);
  copyBtn.append(glyph("copy"));
  copyBtn.addEventListener("click",()=>copy(value.textContent,note,value,"SHA-256"));
  const block=make("div");
  block.append(note,value);
  menu.append(block,copyBtn);
  line.append(download,size,menu);
  return line;
}
function packageRow(row) {
  const details=make("details",undefined,"package");
  const summary=make("summary");
  const label=make("span",version(row),"release-number");
  const who=make("span",row.android.replace("android","Android "),"series");
  const date=make("span",row.patch==="lts"?"LTS":row.patch,"source-date");
  summary.append(label,who,date,make("span",row.evidence?"3 files":"2 files","count"));
  const meta=make("div",undefined,"meta");
  meta.append(link("Run "+row.run,github+"/actions/runs/"+row.run),
    make("span", (row.kmi?"KMI Bypass · ":"")+"Attempt "+row.attempt+" · Expires "+displayDate(row.endDate)));
  const preview=make("button","Use this source","text-link");
  if(catalog.some(r=>r.android===row.android && r.family===row.family && r.sub===row.sub && r.patch===row.patch)) {
    preview.addEventListener("click",()=>{
      document.querySelector('input[name="scope"][value="single"]').checked=true;
      configure(row.family,row);
      $("targets").scrollIntoView();
      $("family").focus({preventScroll:true});
    });
    meta.append(preview);
  }
  details.append(summary,meta,fileLine(row,row.installer,"AnyKernel3"),fileLine(row,row.spec,"Specifications"));
  if(row.evidence)details.append(fileLine(row,row.evidence,"BuildEvidence"));
  return details;
}
function filterPackages(reset=true) {
  if(reset)limit=6;
  const family=$("filter-series").value;
  const terms=$("filter-builds").value.toLowerCase().trim().replace(/android\s+/g,"android").split(/\s+/);
  const matches=available.filter(row=>(family==="all"||row.family===family)&&
    terms.every(term=>(row.title+" "+row.run+row.kmi+" "+releaseCode(row)).toLowerCase().includes(term)));
  const visible=matches.slice(0,limit);
  const container=$("packages");
  if(reset)container.replaceChildren();
  const old=container.childElementCount;
  for(const row of visible.slice(old))container.append(packageRow(row));
  if(!reset && container.children[old])container.children[old].querySelector("summary").focus({preventScroll:true});
  $("results-info").textContent=(matches.length?
    "Showing "+visible.length+" of "+matches.length+" matching "+(matches.length===1?"source.":"sources."):"No packages match these filters.")+
    (freshness?" "+freshness:"");
  present($("more"),limit<matches.length);
}
function showRun(job) {
  const el=$("recent"),state=job.conclusion||job.status;
  const stateText=make("b",statuses[state]||"View on GitHub");
  stateText.dataset.status=state;
  el.replaceChildren(stateText,make("span","Run "+job.id+" · "+displayDate(job.created_at)));
  el.href=github+"/actions/runs/"+job.id;
}
async function recentRun() {
  const el=$("recent");
  try{
    const data=await fetchJSON(api+"workflows/build-catalog.yml/runs?branch=main&event=workflow_dispatch&per_page=30");
    const job=data.workflow_runs.find(j=>j.head_branch==="main"&&Number.isSafeInteger(j.id)&&
      j.display_title?.includes(" · build · "));
    if(job)showRun(job);
    else el.textContent="No recent builds. See run history";
  } catch {
    el.textContent="Check build status on GitHub";
    el.href=github+"/actions/workflows/build-catalog.yml";
  }
}
async function loadPackages() {
  if($("refresh").disabled)return;
  $("refresh").disabled=true;
  $("results").setAttribute("aria-busy","true");
  $("results-info").textContent="Checking package versions and expiration dates…";
  $("updated").textContent="";
  const job=recentRun();
  const saved=fetchJSON("downloads.json").then(r=>Array.isArray(r.items)?r:null).catch(()=>null);
  const live=[];
  let failed=false,limitHit=false,partial=false;
  try {
    // Bound requests per visit. Pages also ships a checked metadata snapshot
    // for older releases, offline use and GitHub API throttling.
    for(let page=1;page<=3;page++){
      const result=await fetchJSON(api+"artifacts?per_page=100&page="+page);
      if(!Array.isArray(result.artifacts))throw new Error("malformed");
      live.push(...result.artifacts.filter(row=>!row.expired && row.workflow_run?.head_branch==="main").map(simplify));
      if(result.artifacts.length<100||page*100>=result.total_count)break;
      if(page===3)partial=true;
    }
  } catch(error) {
    failed=true;
    limitHit=error.message==="limited";
  }
  const backup=await saved;
  const combine=backup?.checked && backup.items.length && (partial||failed);
  const used=combine?[...backup.items,...live]:live;
  available=collectPackages(used);
  freshness=failed?(limitHit?"GitHub rate limit reached.":"Live lookup failed."):"";
  if(combine)freshness+=(freshness?" ":"")+"Includes the saved index from "+displayDate(backup.checked)+".";
  if(!combine && partial)freshness="Only recent uploads are listed.";
  $("updated").textContent=!failed?"Checked "+new Date().toISOString().slice(11,16)+" UTC":"";
  present(document.querySelector(".download-controls"),available.length>0);
  if(available.length)filterPackages();
  else {
    $("packages").replaceChildren();
    present($("more"),false);
    $("results-info").textContent=failed?freshness+" Refresh to retry, or open GitHub below.":"No complete, unexpired packages are available. Check the run history for updates.";
  }
  await job;
  $("refresh").disabled=false;
  $("results").setAttribute("aria-busy","false");
}
choose($("filter-series"),[["all","All Linux versions"],...families.map(x=>[x,"Linux "+x])],"all");
$("filter-series").addEventListener("change",()=>filterPackages());
$("filter-builds").addEventListener("input",()=>filterPackages());
$("clear-search").addEventListener("click",()=>{
  $("filter-series").value="all";
  $("filter-builds").value="";
  filterPackages();
  $("filter-builds").focus();
});
$("more").addEventListener("click",()=>{limit+=12;filterPackages(false);});
$("refresh").addEventListener("click",loadPackages);
present($("refresh"),true);
loadPackages();
