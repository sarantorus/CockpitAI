
// ╔══════════════════════════════════════════════════════════════════════╗
// ║  icons.js                                                          ║
// ╚══════════════════════════════════════════════════════════════════════╝
// icons.js — inline SVG icon set (stroke = currentColor)
const ICONS = {
  dashboard:'<svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/></svg>',
  inbox:'<svg viewBox="0 0 24 24"><path d="M3 13h4l2 3h6l2-3h4"/><path d="M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z"/></svg>',
  tasks:'<svg viewBox="0 0 24 24"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>',
  spark:'<svg viewBox="0 0 24 24"><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/></svg>',
  folder:'<svg viewBox="0 0 24 24"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
  book:'<svg viewBox="0 0 24 24"><path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M19 3v18"/></svg>',
  graph:'<svg viewBox="0 0 24 24"><circle cx="6" cy="7" r="2.5"/><circle cx="18" cy="6" r="2.5"/><circle cx="16" cy="18" r="2.5"/><path d="M8.2 8.3 14 10M16.5 8l-.8 7.5M8 9l7 8"/></svg>',
  radar:'<svg viewBox="0 0 24 24"><path d="M19.07 4.93A10 10 0 1 0 22 12"/><path d="M15.5 8.5A5 5 0 1 0 17 12"/><path d="M12 12 19 5"/></svg>',
  health:'<svg viewBox="0 0 24 24"><path d="M3 12h4l2 5 4-12 2 7h6"/></svg>',
  beaker:'<svg viewBox="0 0 24 24"><path d="M9 3h6M10 3v6L5 19a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-10V3"/><path d="M7.5 14h9"/></svg>',
  chat:'<svg viewBox="0 0 24 24"><path d="M21 12a8 8 0 0 1-8 8H5l-2 2V12a8 8 0 0 1 8-8h2a8 8 0 0 1 8 8z"/><path d="M8 11h8M8 15h5"/></svg>',
};

// ╔══════════════════════════════════════════════════════════════════════╗
// ║  components.js                                                     ║
// ╚══════════════════════════════════════════════════════════════════════╝
// components.js — shared primitives: helpers, score rings, badges, thumbnails
// ──────────────────────────────────────────────────────────────────────────
const $  = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const el = (t, c, h) => { const e = document.createElement(t); if (c) e.className = c; if (h != null) e.innerHTML = h; return e; };
const esc = s => String(s == null ? "" : s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
const clamp = (n, a, b) => Math.max(a, Math.min(b, n));

// Type → colour token + emoji + gradient (generative fallback system)
// Dim (classic twitter) family (2026-07-13, owner-picked):
// blue #1D9BF0 · sky #71C9F8 · purple #9B83E8 · green #00BA7C ·
// grey-blue #8B98A5 · gold #D9B23D · orange #E08A3C · muted #66757F
const TYPE = {
  skill:        { c:"var(--t-skill)",        g:"linear-gradient(135deg,#1D9BF0,#71C9F8)", e:"◆" },
  tool:         { c:"var(--t-tool)",         g:"linear-gradient(135deg,#71C9F8,#1D9BF0)", e:"⚙" },
  "local-model":{ c:"var(--t-local-model)",  g:"linear-gradient(135deg,#9B83E8,#5F4BB6)", e:"▣" },
  workflow:     { c:"var(--t-workflow)",     g:"linear-gradient(135deg,#00BA7C,#0E7A57)", e:"⟳" },
  library:      { c:"var(--t-library)",      g:"linear-gradient(135deg,#8B98A5,#66757F)", e:"❏" },
  technique:    { c:"var(--t-technique)",    g:"linear-gradient(135deg,#D9B23D,#A98A2E)", e:"✶" },
  research:     { c:"var(--t-research)",     g:"linear-gradient(135deg,#E08A3C,#B06A2A)", e:"✧" },
  product:      { c:"var(--t-product)",      g:"linear-gradient(135deg,#66757F,#38444D)", e:"◈" },
};
const typeOf = t => TYPE[t] || TYPE.product;

// Score → tier colour (0-100)
// Sequential 0→100 value ramp: hairline→grey→steel→sky→blue.
// Higher score = bluer/brighter. Encodes value, not just a tier.
function ringColor(v){ v = +v || 0;
  if(v >= 80) return "#1D9BF0";   // twitter blue
  if(v >= 60) return "#71C9F8";   // sky
  if(v >= 40) return "#7FA6BF";   // steel
  if(v >= 20) return "#66757F";   // grey
  return "#38444D";               // hairline (very low — dim by design)
}
// Normalise a raw trend_score (0..~300) into a 0-100 composite for the ring
function pct(v){ return clamp(Math.round((+v||0) / 3), 0, 100); }

// ── Score ring (SVG, fills clockwise from top) ────────────────────────────
function ring(value, size = 28, label) {
  value = clamp(Math.round(+value || 0), 0, 100);
  const sw = size <= 30 ? 3 : size <= 40 ? 3.5 : 4.5;
  const r = (size - sw) / 2;
  const c = 2 * Math.PI * r;
  const off = c * (1 - value / 100);
  const col = ringColor(value);
  const fs = size <= 30 ? 9 : size <= 44 ? 12 : 15;
  return `<div class="ring" style="width:${size}px;height:${size}px">
    <svg width="${size}" height="${size}">
      <circle cx="${size/2}" cy="${size/2}" r="${r}" fill="none" stroke="rgba(255,255,255,.09)" stroke-width="${sw}"/>
      <circle cx="${size/2}" cy="${size/2}" r="${r}" fill="none" stroke="${col}" stroke-width="${sw}"
        stroke-linecap="round" stroke-dasharray="${c.toFixed(2)}" stroke-dashoffset="${c.toFixed(2)}"
        style="--off:${off.toFixed(2)};animation:ringDraw .7s var(--ease) forwards .05s"/>
    </svg>
    <div class="rv" style="font-size:${fs}px;color:${col}">${value}${label?`<small>${esc(label)}</small>`:""}</div>
  </div>`;
}
// keyframe injected once (depends on per-call --off)
(function(){const s=document.createElement("style");
  s.textContent="@keyframes ringDraw{to{stroke-dashoffset:var(--off)}}";document.head.appendChild(s);})();

// ── Type badge ────────────────────────────────────────────────────────────
function typeBadge(t){ const ty = typeOf(t); return `<span class="tbadge" style="--td:${ty.c}">${esc(t||"?")}</span>`; }
function typeDot(t){ return `<span class="tdot" style="--td:${typeOf(t).c};background:${typeOf(t).c}"></span>`; }

// ── Image resolver + thumbnail (real image → gradient fallback) ───────────
function imgUrl(it){
  if (!it) return null;
  if (Array.isArray(it.media_urls) && it.media_urls[0]) return it.media_urls[0];
  return it.thumbnail || it.og_image || it._og_image || null;
}
function gradChip(type, size){
  const ty = typeOf(type);
  return `<div class="thumb" style="width:${size}px;height:${size}px;background:${ty.g};box-shadow:0 0 0 1px ${ty.c}55 inset">
    <span class="g" style="color:rgba(255,255,255,.9)">${ty.e}</span></div>`;
}
function thumb(it, type, size = 40){
  const u = imgUrl(it);
  const ty = typeOf(type);
  if (!u) return gradChip(type, size);
  return `<div class="thumb has-img" style="width:${size}px;height:${size}px;background-image:url('${esc(u)}');box-shadow:0 0 0 1px ${ty.c}4d inset">
    <img src="${esc(u)}" loading="lazy" style="display:none" onerror="this.closest('.thumb').classList.remove('has-img');this.closest('.thumb').style.backgroundImage='none';this.closest('.thumb').style.background='${ty.g}';this.closest('.thumb').innerHTML='<span class=g style=&quot;color:rgba(255,255,255,.9)&quot;>${ty.e}</span>'">
  </div>`;
}

// ── Progress bar ──────────────────────────────────────────────────────────
function progress(label, val, total){
  const p = total ? clamp(Math.round(val/total*100),0,100) : clamp(Math.round(val),0,100);
  return `<div class="prog"><div class="pt"><span>${esc(label)}</span><b>${total?`${val}/${total}`:p+"%"}</b></div>
    <div class="bar-track"><div class="bar-fill" style="width:${p}%;background:linear-gradient(90deg,var(--accent),var(--hot))"></div></div></div>`;
}
// labelled stat bar used in the inline-expand breakdown
function statBar(label, value, max = 100, color){
  const p = clamp(Math.round(value / max * 100), 0, 100);
  const col = color || ringColor(p);
  return `<div class="bar-row"><span class="bl">${esc(label)}</span>
    <div class="bar-track"><div class="bar-fill" style="width:${p}%;background:${col}"></div></div>
    <span class="bv">${Math.round(value)}</span></div>`;
}

// priority class helper
function prioClass(p){ p=(p||"").toLowerCase(); if(/p0|p1/.test(p))return"p1"; if(/p2/.test(p))return"p2"; return"p3"; }

// ── Toast ─────────────────────────────────────────────────────────────────
function toast(msg, bad){
  let t = $("#toast"); if(!t){ t = el("div"); t.id="toast"; t.className="toast"; document.body.appendChild(t); }
  t.className = "toast " + (bad ? "bad" : "ok"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(()=>t.classList.remove("show"), 3200);
}

// ╔══════════════════════════════════════════════════════════════════════╗
// ║  views.js                                                          ║
// ╚══════════════════════════════════════════════════════════════════════╝
// views.js — all list-column view renderers + the reader panel
// Relies on globals from app.js: DATA, STATE, render(), openPage(), reader helpers.
// ──────────────────────────────────────────────────────────────────────────

function headEl(eye, title, sub, right){
  const h = el("div","head");
  h.innerHTML = `<div><div class="eye">${esc(eye)}</div><h1>${esc(title)}</h1>${sub?`<div class="sub">${esc(sub)}</div>`:""}</div><div class="spacer"></div>`;
  if (right) h.appendChild(right);
  return h;
}
function tabsEl(view, labels){
  const t = el("div","tabs");
  labels.forEach((l,i)=>{ const b=el("button",STATE.tab[view]===i?"on":"",l); b.onclick=()=>{STATE.tab[view]=i;render();}; t.appendChild(b); });
  return t;
}
function setStagger(container){ $$(":scope > *",container).forEach((c,i)=>c.style.setProperty("--i",i)); }

// ═══ DASHBOARD ════════════════════════════════════════════════════════════
function viewDashboard(m){
  const s = DATA.summary;
  // Run-pipeline button (header right)
  const runBtn = el("button","btn primary"); runBtn.id="runPipeBtn";
  runBtn.innerHTML="▶ Run pipeline";
  runBtn.onclick=()=>actRunPipeline(runBtn);
  m.appendChild(headEl("Today",
    `The system is ${s.gate_ok?"healthy":"amber"} today.`,
    "Pipeline pulse first, then top signals and the inbox. Click any row to expand its score breakdown in place.",
    runBtn));

  // ── pulse + latest stats counter strip
  const st = s.stats||{};
  if(st.latest_added || st.latest_must_try){
    const sb = el("div","statbar");
    const cell=(label,obj,onclick)=>obj?`<div class="statcell"${onclick?` style="cursor:pointer" onclick="${onclick}"`:""}>
        <div class="sc-l">${esc(label)}</div>
        <div class="sc-v">${esc(niceTitle(obj.title||obj.slug||""))}</div>
        <div class="sc-a">${esc(obj.age||"")}${obj.bucket?` · ${esc(obj.bucket)}`:""}</div></div>`:"";
    // Pipeline pulse: PROVE the last unattended run happened (honest state —
    // after a month-long silent outage this cell is the trust anchor).
    const lr = s.last_run||{};
    const lrOk = lr.status==="ok";
    sb.innerHTML =
      `<div class="statcell">
        <div class="sc-l">Last pipeline run</div>
        <div class="sc-v" style="color:${lrOk?"var(--cyan)":lr.status==="failed"?"var(--amber)":"var(--ink-3)"}">${lrOk?"✓ completed":lr.status==="failed"?"✕ failed — see cron.log":"no run recorded"}</div>
        <div class="sc-a">${esc(lr.at||"")}</div></div>` +
      cell("Latest added", st.latest_added) +
      cell("Latest must-try", st.latest_must_try, st.latest_must_try?`gotoMustTry('${esc(st.latest_must_try.slug)}')`:"") +
      `<div class="statcell"><div class="sc-l">Assessed</div><div class="sc-v num">${st.assessed_total??"—"}</div><div class="sc-a">verdicts</div></div>` +
      `<div class="statcell"><div class="sc-l">Prepared</div><div class="sc-v num">${st.prepared_total??"—"}</div><div class="sc-a">packages</div></div>`;
    // Vault counts fold into the same strip (2026-07-13): one coherent pulse
    // row instead of a second band of oversized metric cards — the hero
    // signals earn the reclaimed viewport.
    const counts = (s.counts||{});
    sb.innerHTML +=
      `<div class="statcell"><div class="sc-l">Vault</div><div class="sc-v num">${s.k_pages}/${s.i_pages}</div><div class="sc-a">knowledge / impl</div></div>` +
      `<div class="statcell"><div class="sc-l">Open tasks</div><div class="sc-v num" style="color:var(--accent-2)">${counts.tasks ?? (DATA.tasks||[]).length}</div><div class="sc-a">in flight</div></div>` +
      `<div class="statcell"><div class="sc-l">Must-try</div><div class="sc-v num" style="color:var(--hot)">${s.m_pages ?? (DATA.mustTry.items||[]).length}</div><div class="sc-a">queued</div></div>`;
    m.appendChild(sb);
  }

  // ── Today hero (top 3)
  const eyebrow = el("div","head"); eyebrow.style.marginBottom="14px";
  eyebrow.innerHTML=`<div><div class="eye">Today · highest signal</div></div>`;
  m.appendChild(eyebrow);
  const strip = el("div","hero-strip stagger");
  // Top-3 highest-signal actionable items. Prefer live tasks (richest: type +
  // project fit + why); fall back to summary.top_scored / inbox in preview.
  let heroes = (s.top_scored||[]);
  if(!heroes.length && (DATA.tasks||[]).length){
    heroes = [...DATA.tasks].sort((a,b)=>(+b.owner_relevance||0)-(+a.owner_relevance||0)).slice(0,3)
      .map(t=>({ slug:t.source_slug||t.slug, title:t.title||t.recommended||t.slug,
        score:+t.owner_relevance||0, type:t.type||"research",
        why:t.recommended||"", project:t.top_project||(t.target_projects||[])[0]||"" }));
  }
  heroes.slice(0,3).forEach((it,i)=>strip.appendChild(heroCard(it,i)));
  if(!heroes.length) strip.appendChild(emptyEl("✦","No scored items yet."));
  m.appendChild(strip); setStagger(strip);

  // ── rest of inbox as compact rows
  const lh = el("div","head"); lh.style.margin="26px 0 12px";
  lh.innerHTML=`<div><div class="eye">Inbox feed</div></div><div class="spacer"></div>
    <span class="pill" style="cursor:pointer" onclick="go('inbox')">Open inbox →</span>`;
  m.appendChild(lh);
  const rows = el("div","rows stagger");
  DATA.inbox.items.slice(0,10).forEach((it,i)=>mountRow(rows, it, i));
  m.appendChild(rows); setStagger(rows);
}

function niceTitle(t){ t=String(t||""); return /^[a-z0-9]+(-[a-z0-9]+)+$/.test(t)?prettySlug(t):t; }
function heroCard(it, i){
  const u = imgUrl(it);
  const c = el("div","hero-card"+(u?"":" no-img"));
  c.innerHTML = `
    <div class="hero-bg" style="background:${u?`url('${esc(u)}')`:"linear-gradient(120deg,#1D9BF0,#15202B 70%)"}"></div>
    ${ring(it.score, 56)}
    <div class="hero-mid">
      <div class="hero-rank">${String(i+1).padStart(2,"0")} / TOP</div>
      <h3>${esc(niceTitle(it.title))}</h3>
      <p>${esc(it.why||"")}</p>
      <div class="hero-foot">
        ${typeBadge(it.type)}
        <span class="chip proj">${esc(it.project||"—")}</span>
        <button class="btn primary sm" onclick="event.stopPropagation();prepareFromHero('${esc(it.slug)}','${esc(it.project||"")}')">Prepare →</button>
      </div>
    </div>`;
  // Open the page if it exists in the vault; otherwise jump to the Tasks view
  // (these heroes are tasks) so the click always lands somewhere useful.
  c.onclick = ()=>{ const p = DATA.vault.pages[it.slug]; if(p) openPage(p); else go("tasks"); };
  return c;
}

// ═══ INBOX ════════════════════════════════════════════════════════════════
function viewInbox(m){
  m.appendChild(headEl("Owner curation inbox","Choose what becomes must-try",
    "Every tweet, article and bookmark — one scannable row. Click to expand the signal breakdown."));

  const wrap = el("div","rail-layout");
  const rail = el("aside","rail");
  const items = DATA.inbox.items;
  const trends = {}, sources = {};
  items.forEach(it=>{ trends[it.trend]=(trends[it.trend]||0)+1; sources[it.source]=(sources[it.source]||0)+1; });
  rail.appendChild(railSec("Type",[["all","All",items.length],["tweet","Tweets",null],["news","News / Reddit",null]],STATE.ibx.type,v=>{STATE.ibx.type=v;STATE.ibx.page=0;render();}));
  rail.appendChild(railSec("Source",[["","All",items.length],...Object.entries(sources).sort((a,b)=>b[1]-a[1]).map(([k,v])=>[k,k,v])],STATE.ibx.source||"",v=>{STATE.ibx.source=v||null;STATE.ibx.page=0;render();}));
  rail.appendChild(railSec("Trends",[["","All",items.length],...Object.entries(trends).sort((a,b)=>b[1]-a[1]).slice(0,12).map(([k,v])=>["#"+k,"#"+k,v])],STATE.ibx.trend?("#"+STATE.ibx.trend):"",v=>{STATE.ibx.trend=v?v.replace(/^#/,""):null;STATE.ibx.page=0;render();}));
  wrap.appendChild(rail);

  const right = el("div");
  let filtered = inboxFiltered();
  filtered = applySort(filtered, STATE.ibx.sort, {
    signal:(a,b)=>(+b.trend_score||0)-(+a.trend_score||0),
    added: (a,b)=>_ts(b.date)-_ts(a.date),
    source:(a,b)=>String(a.source||"").localeCompare(String(b.source||"")),
  });
  const pages = Math.max(1, Math.ceil(filtered.length/STATE.ibx.size));
  if (STATE.ibx.page>=pages) STATE.ibx.page=pages-1;
  const slice = filtered.slice(STATE.ibx.page*STATE.ibx.size, STATE.ibx.page*STATE.ibx.size+STATE.ibx.size);

  const meta = el("div","list-meta");
  meta.innerHTML=`<b>${filtered.length}</b> items
    <span class="legend"><span><i style="background:var(--t-tool)"></i>X</span>
    <span><i style="background:var(--t-local-model)"></i>News</span>
    <span><i style="background:var(--t-skill)"></i>bookmark</span></span>`;
  right.appendChild(meta);
  right.appendChild(sortBar(STATE.ibx.sort,[
    {id:"signal",label:"Signal"},{id:"added",label:"Recently added"},{id:"source",label:"Source"},
  ],v=>{STATE.ibx.sort=v;STATE.ibx.page=0;render();}));

  const rows = el("div","rows stagger");
  slice.forEach((it,i)=>mountRow(rows, it, i));
  right.appendChild(rows); setStagger(rows);
  right.appendChild(pager(STATE.ibx.page, pages, d=>{STATE.ibx.page+=d;render();}, `${filtered.length} items`));
  wrap.appendChild(right);
  m.appendChild(wrap);
}
function inboxFiltered(){
  return DATA.inbox.items.filter(it=>{
    if(STATE.ibx.trend && it.trend!==STATE.ibx.trend) return false;
    if(STATE.ibx.source && it.source!==STATE.ibx.source) return false;
    if(STATE.ibx.type==="tweet" && it.type!=="tweet") return false;
    if(STATE.ibx.type==="news" && !/news|reddit/i.test(it.source||"")) return false;
    return true;
  });
}

// One inbox row + its inline-expand panel
// Lazy-built bookmark lookup map (id → scored bookmark with media)
let _bmkMap = null;
function bmkMap(){
  if (!_bmkMap){
    _bmkMap = {};
    (DATA.bookmarks.items||[]).forEach(b=>{ if(b.id) _bmkMap[String(b.id)]=b; });
  }
  return _bmkMap;
}
// Enrich an inbox item with media fields from the scored bookmarks sidecar
function enrichWithMedia(it){
  const bm = bmkMap()[String(it.id)];
  if (!bm) return it;
  return Object.assign({}, it, {
    media_urls: bm.media_urls||[],
    thumbnail: bm.thumbnail||"",
    _og_image: bm.thumbnail||"",
    _relevance: bm.relevance,
    _mac_fit: bm.mac_fit,
    _engagement: bm.engagement,
    _gh_stars: bm.gh_stars,
    score_total: bm.score_total,
    bucket: bm.bucket,
  });
}

function mountRow(container, it, i){
  it = enrichWithMedia(it);
  const id = "ix-"+(it.id||i);
  const type = it._wtype || it.type;
  // Queue membership by title-slug (consistent with server promote), not id.
  const inMt = isPromoted(it.title) || (DATA.inbox.must_try||[]).some(x=>x.slug===it.mustTrySlug);
  const row = el("div","row"+(STATE.open===id?" open":""));
  row.innerHTML = `
    <div class="lead">${typeDot(type)}${thumb(it,type,40)}</div>
    <div class="body">
      <div class="ttl">${esc(it.summary||it.title)}</div>
      <div class="meta"><span class="au">${esc(it.label||it.source)}</span>·<span>#${esc(it.trend)}</span>·<span>${esc(it.date||"")}</span>${inMt?`<span class="chip bucket-must_try link" style="height:18px" title="Open in must-try" onclick="event.stopPropagation();gotoMustTry('${esc(it.mustTrySlug||toSlug(it.title))}')">must-try →</span>`:""}</div>
    </div>
    <div class="right">
      ${it._bucket?`<span class="chip bucket-${it._bucket}">${esc(it._bucket)}</span>`:""}
      ${ring(pct(it.trend_score),28)}
    </div>`;
  row.onclick = ()=>{ STATE.open = STATE.open===id ? null : id; render(); };
  container.appendChild(row);

  const exp = el("div","expand"); const inner = el("div","inner");
  if (STATE.open===id) inner.appendChild(inboxExpand(it, inMt));
  exp.appendChild(inner); container.appendChild(exp);
}

function inboxExpand(it, inMt){
  const st = it.stats||{};
  const asm = DATA.assessments[it.mustTrySlug] || DATA.assessments[it.id];
  const bm = bmkMap()[String(it.id)]; // scored bookmark enrichment
  const box = el("div","exp-body");
  // Use real score components if bookmark data available, else trend signal breakdown
  const scoreSection = bm ? `
      <div class="exp-label">Score breakdown</div>
      <div class="bars">
        ${statBar("Relevance",   bm.relevance||0,   100, "var(--cyan)")}
        ${statBar("mac_fit",     bm.mac_fit||0,     100, "var(--t-workflow)")}
        ${statBar("Engagement",  bm.engagement||0,  100, "var(--t-tool)")}
        ${statBar("GH stars",    bm.gh_stars||0,    100, "var(--t-skill)")}
        ${statBar("Total",       bm.score_total||0, 100, "var(--accent)")}
      </div>
      <div class="exp-label" style="margin-top:10px">Bucket</div>
      <span class="chip bucket-${bm.bucket}">${bm.bucket}</span>
      <span class="chip" style="margin-left:6px;color:var(--ink-3)">${Math.round((bm.bucket_confidence||0)*100)}% confidence</span>
  ` : `
      <div class="exp-label">Signal breakdown</div>
      <div class="bars">
        ${statBar("Relevance", pct(it.trend_score))}
        ${statBar("X mentions", st.x_mentions||0, 50, "var(--t-tool)")}
        ${statBar("Bookmarks", st.bookmark_mentions||0, 25, "var(--t-skill)")}
        ${statBar("News/Reddit", st.news_mentions||0, 15, "var(--t-local-model)")}
        ${statBar("Total", st.total_mentions||0, 80, "var(--accent)")}
      </div>
  `;
  const left = `
    <div>
      ${scoreSection}
      <div class="exp-label" style="margin-top:18px">Source</div>
      <div class="exp-src">${esc(it.summary||it.title)}</div>
      <div class="exp-src"><span class="au">${esc(it.label||"")}</span> · ${esc(it.source)} · ${esc(it.date||"")}${it._fav?` · ♥ ${it._fav}`:""}</div>
    </div>`;
  let fits = "";
  if (asm && asm.fit && asm.fit.length){
    fits = `<div class="exp-label">Project fit</div><div class="fitchips">` +
      asm.fit.map(f=>`<div class="fitchip"><b style="color:var(--accent-2)">${esc(f.project)}</b><span class="pct" style="color:${ringColor(f.score)}">${f.score}%</span></div>`).join("") +
      `</div><div class="fit-detail">${esc(asm.fit[0].why||"")}</div>`;
  } else {
    fits = `<div class="exp-label">Project fit</div><div class="fit-detail">No assessment yet — promote to must-try to score fit against the project registry.</div>`;
  }
  const mtSlug = it.mustTrySlug || toSlug(it.title);
  const promoteItem = Object.assign({}, it, {mustTrySlug: mtSlug});
  const actions = `<div class="exp-actions">
      ${inMt
        ? `<button class="btn" onclick="event.stopPropagation();gotoMustTry('${esc(mtSlug)}')">✓ In must-try →</button>`
        : `<button class="btn hot" onclick="event.stopPropagation();actPromote(${jsAttr(promoteItem)},this)">＋ Promote to must-try</button>`}
      <button class="btn" ${inMt?"":"disabled"} onclick="event.stopPropagation();actPrepareDocs('${esc(mtSlug)}',this)">📄 Prepare docs</button>
      ${it.url?`<a class="btn" href="${esc(it.url)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">Open source ↗</a>`:""}
    </div>`;
  box.innerHTML = `<div class="exp-grid"><div>${left}</div><div>${fits}${actions}</div></div>`;
  return box;
}
function jsAttr(o){ return "JSON.parse(decodeURIComponent('"+encodeURIComponent(JSON.stringify(o))+"'))"; }

// ═══ BOOKMARKS (500 scored bookmarks with real images) ════════════════════
function toSlug(t){ return (t||"").toLowerCase().replace(/https?:\/\/\S+/g,"").replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,"").slice(0,80); }
let _mtSet=null;
function mtSlugSet(){
  if(!_mtSet){
    _mtSet=new Set();
    (DATA.mustTry&&DATA.mustTry.items||[]).forEach(x=>{ if(x.slug) _mtSet.add(x.slug); });
    (DATA.inbox&&DATA.inbox.must_try||[]).forEach(x=>{ if(x.slug) _mtSet.add(x.slug); });
  }
  return _mtSet;
}
function isPromoted(title){ return mtSlugSet().has(toSlug(title)); }

function viewBookmarks(m){
  const items = (DATA.bookmarks.items||[]);
  m.appendChild(headEl("X Bookmarks",`${items.length} scored bookmarks`,
    "All 500 bookmarks scored by relevance, mac_fit, engagement, and GH stars. Images from tweets. Click to expand."));

  // filter controls
  const STATE_BM = STATE.bm = STATE.bm||{bucket:null,page:0,size:20,q:""};
  const buckets = ["knowledge","implementation","must_try"];
  const wrap = el("div","rail-layout");
  const rail = el("aside","rail");
  const allBuckets = [["","All",items.length],...buckets.map(b=>[b,b,items.filter(i=>i.bucket===b).length])];
  rail.appendChild(railSec("Bucket", allBuckets, STATE_BM.bucket||"", v=>{STATE_BM.bucket=v||null;STATE_BM.page=0;render();}));
  const scoreRanges = [["","All scores",items.length],["hi","Score ≥70",items.filter(i=>i.score_total>=70).length],["mid","40–69",items.filter(i=>i.score_total>=40&&i.score_total<70).length],["lo","<40",items.filter(i=>i.score_total<40).length]];
  rail.appendChild(railSec("Score", scoreRanges, STATE_BM.score||"", v=>{STATE_BM.score=v||null;STATE_BM.page=0;render();}));
  const hasMedia = items.filter(i=>i.media_urls&&i.media_urls[0]||i.thumbnail);
  rail.appendChild(railSec("Media",[["","All",items.length],["img","Has image",hasMedia.length]], STATE_BM.media||"", v=>{STATE_BM.media=v||null;STATE_BM.page=0;render();}));
  wrap.appendChild(rail);

  const right = el("div");
  const sb = el("div","searchbox"); sb.style.marginBottom="12px";
  sb.innerHTML=`<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="var(--ink-3)" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/></svg><input id="bmq" placeholder="Search bookmarks…" value="${esc(STATE_BM.q)}">`;
  right.appendChild(sb);

  let filtered = items.filter(it=>{
    if(STATE_BM.bucket && it.bucket!==STATE_BM.bucket) return false;
    if(STATE_BM.score==="hi" && it.score_total<70) return false;
    if(STATE_BM.score==="mid" && (it.score_total<40||it.score_total>=70)) return false;
    if(STATE_BM.score==="lo" && it.score_total>=40) return false;
    if(STATE_BM.media==="img" && !(it.media_urls&&it.media_urls[0]||it.thumbnail)) return false;
    if(STATE_BM.q){ const q=STATE_BM.q.toLowerCase(); if(!it.text.toLowerCase().includes(q)) return false; }
    return true;
  });
  const pages = Math.max(1, Math.ceil(filtered.length/STATE_BM.size));
  if(STATE_BM.page>=pages) STATE_BM.page=pages-1;
  const slice = filtered.slice(STATE_BM.page*STATE_BM.size, STATE_BM.page*STATE_BM.size+STATE_BM.size);

  const meta = el("div","list-meta");
  meta.innerHTML=`<b>${filtered.length}</b> bookmarks · <span style="color:var(--cyan)">${hasMedia.length} with images</span>`;
  right.appendChild(meta);

  const rows = el("div","rows stagger");
  slice.forEach((bm,i)=>{
    const id = "bm-"+bm.id;
    const u = imgUrl(bm);
    const row = el("div","row"+(STATE.open===id?" open":""));
    const scoreTot = Math.round(bm.score_total||0);
    row.innerHTML = `
      <div class="lead">${typeDot(bm.bucket==="must_try"?"skill":bm.bucket==="implementation"?"tool":"research")}${u
        ?`<div class="thumb has-img" style="width:40px;height:40px;border-radius:8px;background-image:url('${esc(u)}');background-size:cover;background-position:center;box-shadow:0 0 0 1px rgba(255,255,255,.1)"></div>`
        :gradChip(bm.bucket==="must_try"?"skill":bm.bucket==="implementation"?"tool":"research",40)
      }</div>
      <div class="body">
        <div class="ttl">${esc(bm.text)}</div>
        <div class="meta"><span class="au">${esc(bm.handle||"")}</span>·<span class="chip bucket-${bm.bucket}" style="height:16px;font-size:10px">${esc(bm.bucket)}</span>·<span style="font-family:var(--mono);font-size:10.5px;color:var(--cyan)">${Math.round(bm.relevance||0)}% rel</span>·<span style="font-family:var(--mono);font-size:10.5px;color:var(--t-workflow)">${Math.round(bm.mac_fit||0)}% mac</span></div>
      </div>
      <div class="right">${ring(scoreTot,28)}</div>`;
    row.onclick=()=>{ STATE.open=STATE.open===id?null:id; render(); };
    rows.appendChild(row);
    const exp = el("div","expand"); const inner = el("div","inner");
    if(STATE.open===id){
      const box = el("div","exp-body");
      box.innerHTML=`<div class="exp-grid"><div>
        <div class="exp-label">Score breakdown</div>
        <div class="bars">
          ${statBar("Relevance",bm.relevance||0,100,"var(--cyan)")}
          ${statBar("mac_fit",bm.mac_fit||0,100,"var(--t-workflow)")}
          ${statBar("Engagement",bm.engagement||0,100,"var(--t-tool)")}
          ${statBar("GH stars",bm.gh_stars||0,100,"var(--t-skill)")}
          ${statBar("Total",bm.score_total||0,100,"var(--accent)")}
        </div>
        ${u?`<div class="exp-label" style="margin-top:14px">Image</div><img src="${esc(u)}" loading="lazy" title="Click to view full size" style="width:100%;max-height:340px;object-fit:contain;border-radius:8px;margin-top:6px;cursor:zoom-in;background:rgba(0,0,0,.25)" onclick="event.stopPropagation();openImg('${esc(u)}')" onerror="this.style.display='none'">`:''}
      </div><div>
        <div class="exp-label">Tweet</div>
        <div class="exp-src">${esc(bm.text)}</div>
        <div class="exp-label" style="margin-top:14px">Classification</div>
        ${bm.bucket==="must_try"&&isPromoted(bm.text.slice(0,72))
          ? `<span class="chip bucket-must_try link" title="Open in must-try" onclick="event.stopPropagation();gotoMustTry('${esc(toSlug(bm.text.slice(0,72)))}')">${bm.bucket} →</span>`
          : `<span class="chip bucket-${bm.bucket}">${bm.bucket}</span>`}
        <span class="chip" style="margin-left:6px;color:var(--ink-3)">${Math.round((bm.bucket_confidence||0)*100)}% conf</span>
        <div style="margin-top:8px;color:var(--ink-3);font-size:12px">${esc(bm.bucket_reasoning||"")}</div>
        <div class="exp-actions" style="margin-top:16px">
          ${bm.url?`<a class="btn" href="${esc(bm.url)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">Open tweet ↗</a>`:''}
          ${isPromoted(bm.text.slice(0,72))
            ? `<button class="btn" onclick="event.stopPropagation();gotoMustTry('${esc(toSlug(bm.text.slice(0,72)))}')">✓ In must-try →</button>`
            : `<button class="btn hot" onclick="event.stopPropagation();actPromote(${jsAttr({mustTrySlug:toSlug(bm.text.slice(0,72)),title:bm.text.slice(0,72),source:'x',url:bm.url||'',label:bm.handle||'',date:'',trend:'',id:bm.id,summary:bm.text})})">＋ Promote to must-try</button>`}
        </div>
      </div></div>`;
      inner.appendChild(box);
    }
    exp.appendChild(inner); rows.appendChild(exp);
  });
  right.appendChild(rows); setStagger(rows);
  right.appendChild(pager(STATE_BM.page, pages, d=>{STATE_BM.page+=d;render();}, `${filtered.length} bookmarks`));
  wrap.appendChild(right); m.appendChild(wrap);

  const inp=$("#bmq"); if(inp) inp.oninput=e=>{STATE_BM.q=e.target.value;STATE_BM.page=0;render();const f=$("#bmq");if(f){f.focus();f.setSelectionRange(f.value.length,f.value.length);}};
}

// ═══ TASKS (Linear style, grouped by project, inline expand) ══════════════
// Tasks as a status board (owner-picked UX 2026-07-13, jira-style).
// Column = lifecycle stage, derived from feedback_outcome first (a recorded
// owner verdict beats pipeline state), then the pipeline status field.
function boardStage(t){
  const fb = String(t.feedback_outcome||"").toLowerCase();
  if (fb==="adopted"||fb==="useful") return "adopted";
  if (fb==="skipped"||fb==="not_useful") return "skipped";
  return (t.prepared || String(t.status).toLowerCase()==="prepared") ? "prepared" : "open";
}
const BOARD_COLS = [
  {id:"open",     label:"Open",     dot:"var(--accent)", hint:"assessed, no package yet"},
  {id:"prepared", label:"Prepared", dot:"var(--amber)",  hint:"package ready — decide"},
  {id:"adopted",  label:"Adopted",  dot:"var(--green)",  hint:"owner said yes"},
  {id:"skipped",  label:"Skipped",  dot:"var(--ink-3)",  hint:"owner passed"},
];
function viewTasks(m){
  const tasks = DATA.tasks||[];
  m.appendChild(headEl("Tasks","Status board",
    "Assessment-generated action items by lifecycle stage. Tap a card for fits, package and verdict buttons."));
  if (!tasks.length){ m.appendChild(emptyEl("✅","No tasks yet.")); return; }

  const byStage = {open:[],prepared:[],adopted:[],skipped:[]};
  tasks.forEach(t=>byStage[boardStage(t)].push(t));
  Object.values(byStage).forEach(list=>
    list.sort((a,b)=>(+b.owner_relevance||0)-(+a.owner_relevance||0)));

  const board = el("div","board");
  BOARD_COLS.forEach(col=>{
    const c = el("div","bcol");
    c.innerHTML = `<div class="bcol-head" title="${esc(col.hint)}">
      <span class="status-dot" style="background:${col.dot}"></span>
      <span class="bl">${col.label}</span><span class="cnt">${byStage[col.id].length}</span></div>`;
    byStage[col.id].forEach((t,i)=>{
      const id = "bk-"+(t.slug||t.source_slug||col.id+i);
      const isOpen = STATE.open===id;
      const card = el("div","bcard"+(isOpen?" open":"")+(col.id==="skipped"?" dim":""));
      const rel = +t.owner_relevance||0;
      card.innerHTML = `
        <div class="bc-ttl">${esc(niceTitle(t.title||t.slug||""))}</div>
        <div class="bc-meta">${typeBadge(t.type)}<span class="kind-badge">${esc(t.top_intervention||t.intervention||"—")}</span></div>
        <div class="bc-foot">
          <span class="bc-proj">${esc(t.top_project||"—")}</span>
          <span class="bc-rel" style="color:${ringColor(rel)}">${rel||"—"}</span>
        </div>`;
      card.onclick = ()=>{ STATE.open = isOpen ? null : id; render(); };
      c.appendChild(card);
      if (isOpen){ const ex = el("div","bcard-expand"); ex.onclick=e=>e.stopPropagation();
        ex.appendChild(taskExpand(t)); c.appendChild(ex); }
    });
    if (!byStage[col.id].length){
      const empty = el("div","bempty"); empty.textContent="—"; c.appendChild(empty);
    }
    board.appendChild(c);
  });
  m.appendChild(board);
}
function mountTaskRow(container, t, key){
  const id = "tk-"+(t.slug||key);
  const status = t.prepared ? "prepared" : (t.fits&&t.fits.length ? "assessed" : "draft");
  const rel = +t.owner_relevance||0;
  const row = el("div","trow"+(STATE.open===id?" open":""));
  row.innerHTML = `
    <div class="lead">${typeDot(t.type)}</div>
    <div class="body" style="min-width:0">
      <div class="t-ttl">${esc(t.title||t.slug)}</div>
      <div class="t-meta">${typeBadge(t.type)}<span class="kind-badge">${esc(t.top_intervention||t.intervention||"—")}</span></div>
    </div>
    <div class="t-right">
      ${ring(rel,28)}
      <span class="status-dot ${status}" title="${status}"></span>
    </div>`;
  row.onclick = ()=>{ STATE.open = STATE.open===id ? null : id; render(); };
  container.appendChild(row);
  const exp = el("div","expand"); const inner = el("div","inner");
  if (STATE.open===id) inner.appendChild(taskExpand(t));
  exp.appendChild(inner); container.appendChild(exp);
}
function taskExpand(t){
  const box = el("div","exp-body");
  const fits = (t.fits||[]);
  const left = `
    <div>
      <div class="exp-label">Recommended</div>
      <div class="fit-detail" style="margin-bottom:16px">${esc(t.recommended||"—")}</div>
      <div class="exp-label">Assessment</div>
      <div class="bars">
        ${statBar("Owner relevance", +t.owner_relevance||0)}
        ${fits.map(f=>statBar(f.project, f.fit_score, 100, "var(--accent-2)")).join("")}
      </div>
    </div>`;
  const fitCards = fits.map(f=>`
    <div class="fitchip" style="display:flex;flex-direction:column;align-items:stretch;gap:6px;width:100%">
      <div style="display:flex;align-items:center;gap:8px">
        <b style="color:var(--accent-2);font-size:12px">${esc(f.project)}</b>
        <span class="kind-badge">${esc(f.intervention)}</span>
        <span class="chip" style="margin-left:auto">${esc(f.effort)} effort</span>
        <span class="pct" style="color:${ringColor(f.fit_score)}">${f.fit_score}%</span>
      </div>
      <div style="color:var(--ink-2);font-size:11.5px;line-height:1.5">${esc(f.why)}</div>
    </div>`).join("");
  const actions = `<div class="exp-actions">
      <button class="btn primary" onclick="event.stopPropagation();${t.prepared&&t.package?`openDoc('${esc(t.package)}')`:`actPrepareTask('${esc(t.source_slug||t.slug)}','${esc(t.top_project||"")}',this)`}">${t.prepared?"📦 Open package":"⚡ Prepare task"}</button>
      ${t.prepared?`<button class="btn" onclick="event.stopPropagation();copyPrompt()">Copy prompt</button>`:""}
      ${t.source_url?`<a class="btn" href="${esc(t.source_url)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">Source ↗</a>`:""}
    </div>`;
  const fbSlug = esc(t.source_slug||t.slug), fbProj = esc(t.top_project||"");
  const feedback = t.feedback_outcome
    ? `<div class="exp-actions" style="margin-top:8px"><span class="chip ${/adopt|useful/.test(t.feedback_outcome)?'good':''}">✓ ${esc(t.feedback_outcome)}</span></div>`
    : `<div class="exp-actions" style="margin-top:8px;gap:6px">
        <span class="exp-label" style="margin:0;align-self:center">Outcome:</span>
        <button class="btn" onclick="event.stopPropagation();actTaskFeedback('${fbSlug}','adopted','${fbProj}')">👍 Adopted</button>
        <button class="btn" onclick="event.stopPropagation();actTaskFeedback('${fbSlug}','skipped','${fbProj}')">👎 Skipped</button>
        <button class="btn" onclick="event.stopPropagation();actTaskFeedback('${fbSlug}','not_useful','${fbProj}')">✕ Not useful</button>
      </div>`;
  box.innerHTML = `<div class="exp-grid"><div>${left}</div><div><div class="exp-label">Fits by project</div><div class="fitchips" style="flex-direction:column">${fitCards}</div>${actions}${feedback}</div></div>`;
  return box;
}

// ═══ MUST-TRY ═════════════════════════════════════════════════════════════
function viewMustTry(m){
  m.appendChild(headEl("Owner-approved queue","Must-try experiments",
    "Ideas you chose to prepare. The ring tracks artifacts ready; the edge colour is the type."));
  m.appendChild(sortBar(STATE.mt.sort,[
    {id:"score",label:"Score"},{id:"priority",label:"Priority"},
    {id:"added",label:"Recently added"},{id:"updated",label:"Last updated"},{id:"status",label:"Status"},
  ],v=>{STATE.mt.sort=v;render();}));
  const _prRank=p=>({p0:0,p1:1,p2:2,p3:3}[String(p||"").toLowerCase()]??9);
  const _mtStatusRank=s=>({launched:0,in_progress:1,prepared:2,backlog:3}[String(s||"").toLowerCase()]??9);
  const items = applySort(DATA.mustTry.items||[], STATE.mt.sort, {
    score:   (a,b)=>(parseInt(b.score)||0)-(parseInt(a.score)||0),
    priority:(a,b)=>_prRank(a.priority)-_prRank(b.priority)||((parseInt(b.score)||0)-(parseInt(a.score)||0)),
    added:   (a,b)=>_ts(b.created)-_ts(a.created),
    updated: (a,b)=>_ts(b.updated)-_ts(a.updated),
    status:  (a,b)=>_mtStatusRank(a.status)-_mtStatusRank(b.status),
  });
  const grid = el("div","cardgrid stagger");
  items.forEach(x=>{
    const a = x.artifacts||{};
    const ready = ["prd","design","plan","implementation"].filter(k=>a[k]&&a[k].exists).length;
    const type = guessType(x.title);
    const c = el("div","card click mt-card"); c.style.setProperty("--td", typeOf(type).c);
    c.innerHTML = `
      <div class="accent-edge"></div>
      <div class="mt-top">
        <div style="flex:1;min-width:0">
          <span class="prio ${prioClass(x.priority)}">${esc(x.priority||"P3")}</span>
          ${(() => { const t=Date.parse(x.created||""); return (!isNaN(t) && (Date.now()-t) < 2*86400000)
            ? `<span class="chip new" title="Promoted ${esc(x.created)}">✦ just promoted</span>` : ""; })()}
          <div class="mt-ttl" style="margin-top:8px">${esc(niceTitle(x.title))}</div>
          <div class="mt-path">${esc(x.path)}</div>
        </div>
        ${ring(parseInt(x.score)||0, 44)}
      </div>
      ${progress("Artifacts ready", ready, 4)}
      <div class="mt-foot">
        <span class="chip ${statusChip(x.status)}">${esc(x.status)}</span>
        <span class="ct">⌁ ${esc(x.mac_fit||"—")}</span>
        <span class="ct" style="margin-left:auto">${ready}/4 files</span>
      </div>`;
    c.onclick = ()=>openMustTry(x);
    grid.appendChild(c);
  });
  m.appendChild(grid); setStagger(grid);
}
function statusChip(s){ s=(s||"").toLowerCase(); if(/progress/.test(s))return"warn"; if(/done|complete|prepared|approved|launched/.test(s))return"good"; return""; }
function guessType(t){ t=(t||"").toLowerCase();
  if(/skill|gate|review/.test(t))return"skill"; if(/model|gemma|quant|parakeet|glm|llm/.test(t))return"local-model";
  if(/graph|tool|memory|directory/.test(t))return"tool"; if(/workflow|loop|pipeline/.test(t))return"workflow";
  if(/css|glass|ui|design/.test(t))return"technique"; return"research"; }

// ═══ PROJECTS ═════════════════════════════════════════════════════════════
function viewProjects(m){
  const projects = DATA.projects||[];
  m.appendChild(headEl("Projects","Owner project registry",
    "Thin profiles used to match incoming signals to the right codebase."));
  if(!projects.length){ m.appendChild(emptyEl("🗂️","No projects registered.")); return; }
  const grid = el("div","cardgrid stagger");
  projects.forEach(p=>{
    const c = el("div","card click proj-card");
    const badges = [["has_ui","🎨 ui"],["has_agents","🤖 agents"],["has_skills","⚙ skills"],["has_loops","🔁 loops"],["has_tests","✓ tests"]]
      .filter(([k])=>p[k]).map(([,l])=>`<span class="chip">${l}</span>`).join("");
    const ideas = tasksForProject(p.name);
    const openN = ideas.filter(t=>(t.status||"open")==="open").length;
    const ideaChip = ideas.length
      ? `<span class="chip" style="margin-left:auto;color:var(--accent-2);border-color:rgba(110,249,245,.25)">⚡ ${ideas.length} idea${ideas.length>1?"s":""}${openN?` · ${openN} open`:""}</span>`
      : `<span class="chip proj" style="margin-left:auto">${esc((p.last_active||"").slice(0,10)||"—")}</span>`;
    c.innerHTML = `
      <div class="pn">${esc(p.name)}${ideaChip}</div>
      <div class="pp">${esc(p.purpose||"(no purpose set)")}</div>
      <div class="badges">${(p.stack||[]).slice(0,4).map(s=>`<span class="chip">${esc(s)}</span>`).join("")}</div>
      ${(p.current_needs||[]).length?`<div style="font-family:var(--mono);font-size:10px;letter-spacing:.1em;color:var(--ink-3);text-transform:uppercase;margin-top:4px">Current needs</div>
        <div class="needs">${(p.current_needs||[]).slice(0,3).map(n=>`<div class="need">${esc(n)}</div>`).join("")}</div>`:""}
      <div class="badges" style="margin-top:auto;padding-top:10px;border-top:1px solid var(--line-2)">${badges}<span class="chip" style="margin-left:auto;color:var(--ink-3)">view →</span></div>`;
    c.onclick = ()=>openProject(p);
    grid.appendChild(c);
  });
  m.appendChild(grid); setStagger(grid);
}

// ═══ KNOWLEDGE (list → reader) ════════════════════════════════════════════
function viewKnowledge(m){
  const pages = Object.values(DATA.vault.pages||{});
  m.appendChild(headEl("Knowledge vault",`${pages.length} pages, connected by tags & backlinks`,
    "Select a page to read it in the panel. Backlinks are the durable graph."));
  const wrap = el("div","rail-layout"); const rail = el("aside","rail");
  const buckets = {}; pages.forEach(p=>buckets[p.bucket]=(buckets[p.bucket]||0)+1);
  rail.appendChild(railSec("Bucket",[["","All",pages.length],...Object.entries(buckets).map(([k,v])=>[k,k,v])],STATE.kn.bucket||"",v=>{STATE.kn.bucket=v||null;render();}));
  const tags = {}; pages.forEach(p=>(p.tags||[]).forEach(t=>tags[t]=(tags[t]||0)+1));
  rail.appendChild(railSec("Top tags",[["","All",null],...Object.entries(tags).sort((a,b)=>b[1]-a[1]).slice(0,14).map(([k,v])=>[k,"#"+k,v])],STATE.kn.tag||"",v=>{STATE.kn.tag=v||null;render();}));
  wrap.appendChild(rail);

  const right = el("div");
  const sb = el("div","searchbox");
  sb.innerHTML=`<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="var(--ink-3)" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/></svg><input id="kq" placeholder="Search ${pages.length} pages…" value="${esc(STATE.kn.q)}">`;
  right.appendChild(sb);

  let filtered = pages.filter(p=>{
    if(STATE.kn.bucket && p.bucket!==STATE.kn.bucket) return false;
    if(STATE.kn.tag && !(p.tags||[]).includes(STATE.kn.tag)) return false;
    if(STATE.kn.q){ const q=STATE.kn.q.toLowerCase();
      if(!((p.title||"").toLowerCase().includes(q)||(p.slug||"").includes(q)||(p.tags||[]).some(t=>t.includes(q)))) return false; }
    return true;
  });
  filtered = applySort(filtered, STATE.kn.sort, {
    backlinks:(a,b)=>(b.n_back-a.n_back)||((+b.score||0)-(+a.score||0)),
    score:    (a,b)=>(+b.score||0)-(+a.score||0),
    updated:  (a,b)=>_ts(b.updated)-_ts(a.updated),
    added:    (a,b)=>_ts(b.created)-_ts(a.created),
    title:    (a,b)=>String(a.title).localeCompare(String(b.title)),
  });
  right.appendChild(sortBar(STATE.kn.sort,[
    {id:"backlinks",label:"Backlinks"},{id:"score",label:"Score"},
    {id:"updated",label:"Last updated"},{id:"added",label:"Recently added"},{id:"title",label:"A–Z"},
  ],v=>{STATE.kn.sort=v;render();}));

  const rows = el("div","krows stagger");
  filtered.forEach(p=>{
    const r = el("div","krow"+(STATE.selPage===p.slug?" sel":""));
    r.innerHTML = `
      <div class="lead">${typeDot(p._gtype)}</div>
      <div class="body" style="min-width:0">
        <div class="kt">${esc(p.title)}</div>
        <div class="km">${p.bucket==="must_try"
          ? `<span class="chip bucket-must_try link" title="Open in must-try" onclick="event.stopPropagation();gotoMustTry('${esc(p.slug)}')">must_try →</span>`
          : `<span class="chip bucket-${p.bucket}">${esc(p.bucket)}</span>`}${(p.tags||[]).slice(0,2).map(t=>`<span class="chip">#${esc(t)}</span>`).join("")}</div>
      </div>
      <div class="klink" title="${p.n_out>0||p.n_back>0?`${p.n_out} out / ${p.n_back} back`:'pending wikilinks — not yet resolved'}">${
        p.n_out>0||p.n_back>0
          ? `→${p.n_out} ←${p.n_back}`
          : `<span style="color:var(--ink-3);font-size:10px">~${p.pending_wikilinks||0} wikilinks</span>`
      }</div>`;
    r.onclick = ()=>openPage(p);
    rows.appendChild(r);
  });
  right.appendChild(rows); setStagger(rows);
  if(!filtered.length) right.appendChild(emptyEl("🗂️","No pages match."));
  wrap.appendChild(right); m.appendChild(wrap);

  const inp = $("#kq");
  if(inp) inp.oninput = e=>{ STATE.kn.q=e.target.value; render(); const f=$("#kq"); if(f){f.focus();f.setSelectionRange(f.value.length,f.value.length);} };
}

// ═══ shared list bits ═════════════════════════════════════════════════════
function railSec(label, rows, active, cb){
  const s = el("div","rsec"); s.appendChild(el("div","sl",label));
  rows.forEach(([val,lbl,cnt])=>{ const b=el("button","rrow"+(active===val?" on":""));
    b.innerHTML=`<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(lbl)}</span>`+(cnt!=null?`<span class="rc">${cnt}</span>`:"");
    b.onclick=()=>cb(val); s.appendChild(b); });
  return s;
}
function pager(page, total, cb, label){
  const p = el("div","pager");
  p.innerHTML=`<button ${page<=0?"disabled":""}>← Prev</button><span>${esc(label)} · ${page+1}/${total}</span><button ${page>=total-1?"disabled":""}>Next →</button>`;
  p.children[0].onclick=()=>{ if(page>0) cb(-1); };
  p.children[2].onclick=()=>{ if(page<total-1) cb(1); };
  return p;
}
function emptyEl(ic,msg){ return el("div","empty",`<div class="e-ic">${ic}</div><p>${esc(msg)}</p>`); }

// ╔══════════════════════════════════════════════════════════════════════╗
// ║  mock-data.js                                                      ║
// ╚══════════════════════════════════════════════════════════════════════╝
// ─────────────────────────────────────────────────────────────────────────
// mock-data.js — preview-only fallback.
// Mirrors the EXACT shapes returned by ui/app.py so the cockpit renders
// identically whether it's wired to the live vault server or running as a
// static preview. When deployed, the real /api/* responses replace all of
// this (see app.js → loadAll, which only falls back to MOCK on fetch error).
// ─────────────────────────────────────────────────────────────────────────
(function (global) {
  // Authentic vault vocabulary pulled from the real corpus.
  const PROJECTS = ["xai", "hermes-agent", "jellyfin-stack", "TBMM", "field-theory"];
  const TYPES = ["skill","tool","local-model","workflow","library","technique","research","product"];
  const KINDS = ["adopt","integrate","experiment","try-model","learn","watch"];
  const INTV = ["introduce-loop","add-skill","add-agent","add-validation","integrate-tool","upgrade-component"];

  const AUTHORS = ["swyx","levelsio","mckaywrigley","rauchg","hwchase17","jerryjliu0","_akhaliq","altryne","skirano","ai_for_success"];

  // 40 real-flavoured inbox titles (tweets / articles / bookmarks).
  const INBOX_TITLES = [
    ["Claude Code builds custom harnesses dynamically at runtime","claude code","technique"],
    ["Gemma 4 12B 4-bit quantized runs on a 24GB MacBook","local","local-model"],
    ["Parakeet 0.6B v3 in Moshi beats Whisper large-turbo-v3","parakeet","local-model"],
    ["Adversarial subagent gate raises agent plan quality 30%","agent","skill"],
    ["AgentMemory: persistent memory across agent sessions","agentic","tool"],
    ["AutoResearch iteratively improves LLM skills 90% faster","skill","workflow"],
    ["CodeGraph: local symbol knowledge graph for agents","github","tool"],
    ["Hallmark — design skill for AI coding assistants","claude","skill"],
    ["Run GLM-4.6 free locally inside Claude Code","local","local-model"],
    ["Loops: pre-built agent workflow directory for Claude Code","claude code","library"],
    ["MTP speculative decoding on Gemma 4 12B via mlx-vlm","mlx","technique"],
    ["Nerfguard: 3x AI coding usage for the same spend","claude code","tool"],
    ["No-Mistakes skill for Claude Code post-change review","skill","skill"],
    ["Obsidian vault as an AI agent skills system","knowledge base","workflow"],
    ["Pi extensions: context prune, usage cache, graph","agent","tool"],
    ["Real CSS glass refraction effect for the web","vibe","technique"],
    ["SkillUI: reverse-engineer design systems into Claude skills","claude","skill"],
    ["UV scripts: OCR 30 models with one command each","local","tool"],
    ["Vercel composition patterns skill for React + LLM","claude","skill"],
    ["Symbolica hits SOTA on ARC-AGI-2 via neurosymbolic synthesis","benchmark","research"],
    ["Memory architecture compared across 9 major agent harnesses","harness","research"],
    ["Minimax M3 vs Claude Opus 4.8 — same bugs, 18x cost gap","models","research"],
    ["Nemotron-3 Ultra 550B fully open release","nemotron","local-model"],
    ["Cross-harness memory sync via shared knowledge graph","agent","technique"],
    ["Compound engineering plugin: hands-off browser QA","workflow","workflow"],
    ["Dotskills — versioned reusable skills replace prompts","skill","library"],
    ["DeepSeek V4 Pro agent: 100M tokens for $1.85","deepseek","local-model"],
    ["Unsloth dynamic GGUFs fix Gemma 4 QAT accuracy loss","unsloth","technique"],
    ["GPT-5.5 planner composes 25 subagents in a loop","gpt","workflow"],
    ["Topological sort as the foundation for agent workflows","agentic","technique"],
    ["Anthropic 33-page guide to building Claude skills","anthropic","skill"],
    ["Graphify converts code + docs into queryable graphs","github","tool"],
    ["Codex skill: multi-source work-queue triage agent","agent","skill"],
    ["minicpm5 1B agentic tool-use on 48GB hardware","local","local-model"],
    ["LiquidAI MLX model — 12GB footprint on M3 Mac","mlx","local-model"],
    ["Qwen 3.5 9B OptIQ 4-bit quant for MLX","qwen","local-model"],
    ["Loop engineering: designing systems that prompt agents","agentic","technique"],
    ["Persistent Codex memory via Obsidian folders","knowledge base","workflow"],
    ["Run Claude Code free locally via Ollama","ollama","local-model"],
    ["GStack: Garry Tan's Claude Code skill setup","claude code","skill"],
  ];

  function tweetId(i){ return String(2062000000000000000 + i * 137945) }
  function rid(seed){ let x = Math.sin(seed) * 10000; return x - Math.floor(x) }

  // ~45% of items carry a real image (Twitter photo / Reddit thumb / og:image).
  // Preview uses seeded picsum URLs so the image treatments actually render;
  // in production these are replaced by media_urls[] / thumbnail / og_image.
  function imageFor(i, hasImg){
    if(!hasImg) return {};
    const seed = "xai" + (i * 31 + 5);
    const u = `https://picsum.photos/seed/${seed}/640/420`;
    if(i % 3 === 0) return { media_urls:[u] };
    if(i % 3 === 1) return { thumbnail:u };
    return { og_image:u };
  }
  const inboxItems = INBOX_TITLES.map((row, i) => {
    const [title, trend, type] = row;
    const r = rid(i + 7);
    const trendScore = Math.round(40 + r * 260);                 // 40..300
    const xm = Math.round(3 + rid(i + 1) * 40);
    const bm = Math.round(rid(i + 2) * 22);
    const nm = Math.round(rid(i + 3) * 14);
    const bucket = ["knowledge","implementation","must_try"][Math.floor(rid(i+4)*3)];
    const author = AUTHORS[i % AUTHORS.length];
    const hasImg = (i % 9) < 4;   // ~44%
    return {
      id: tweetId(i),
      title,
      source: i % 4 === 0 ? "News" : "X",
      label: "@" + author,
      type: i % 4 === 0 ? "trend_context" : "tweet",
      trend,
      trend_score: trendScore,
      score: `${trendScore} trend score`,
      _wtype: type,
      _bucket: bucket,
      _author: author,
      _fav: Math.round(rid(i+5) * 1800),
      stats: { x_mentions: xm, bookmark_mentions: bm, news_mentions: nm, total_mentions: xm + bm + nm },
      date: "2026-06-0" + (8 - (i % 6)),
      url: i % 4 === 0 ? "https://news.ycombinator.com/item?id=" + (40000000 + i) : "https://x.com/" + author + "/status/" + tweetId(i),
      summary: title + ". " + LOREM(i),
      mustTrySlug: slugify(title),
      ...imageFor(i, hasImg),
    };
  });

  function LOREM(i){
    const bits = [
      "Owner-relevant because it tightens the local research loop and reduces token spend.",
      "Pairs cleanly with the existing skills system; low integration risk, high signal.",
      "Runs entirely on-device — fits the Mac-first constraint and the offline workflow.",
      "Mentioned across multiple high-signal accounts in the last 48 hours.",
      "Directly upgrades an existing pipeline component rather than adding new surface area.",
    ];
    return bits[i % bits.length];
  }
  function slugify(t){ return t.toLowerCase().replace(/https?:\/\/\S+/g,"").replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,"").slice(0,80) }

  // ── Must-try (real titles) ───────────────────────────────────────────────
  const MT = [
    ["adversarial-subagent-gate-raises-agent-plan-quality","Adversarial subagent gate raises agent plan quality","P1","in_progress",84,"82/100"],
    ["agentmemory-persistent-memory-across-agent-sessions","AgentMemory: persistent memory across agent sessions","P1","backlog",78,"74/100"],
    ["autoresearch-iteratively-improves-llm-skills-90-faster","AutoResearch iteratively improves LLM skills 90% faster","P2","backlog",71,"68/100"],
    ["codegraph-local-symbol-knowledge-graph-for-agents","CodeGraph: local symbol knowledge graph for agents","P1","backlog",80,"88/100"],
    ["gemma-4-12b-4-bit-quantized-runs-on-macbook-24gb","Gemma 4 12B 4-bit quantized runs on a MacBook 24GB","P0","in_progress",91,"95/100"],
    ["run-glm-46-free-locally-inside-claude-code","Run GLM-4.6 free locally inside Claude Code","P2","backlog",66,"72/100"],
    ["skillui-reverse-engineer-design-systems-into-claude-skills","SkillUI: reverse-engineer design systems into Claude skills","P1","backlog",77,"70/100"],
    ["real-css-glass-refraction-effect-for-web","Real CSS glass refraction effect for the web","P3","backlog",54,"60/100"],
    ["no-mistakes-skill-for-claude-code-post-change-review","No-Mistakes skill for Claude Code post-change review","P2","backlog",69,"76/100"],
    ["loops-pre-built-agent-workflow-directory-for-claude-code","Loops: pre-built agent workflow directory","P2","backlog",63,"65/100"],
    ["parakeet-06b-v3-in-moshi-beats-whisper-large-turbo-v3","Parakeet 0.6B v3 in Moshi beats Whisper turbo-v3","P1","backlog",74,"80/100"],
    ["mtp-speculative-decoding-on-gemma-4-12b-via-mlx-vlm","MTP speculative decoding on Gemma 4 12B via mlx-vlm","P2","backlog",61,"78/100"],
  ];
  function artifacts(slug, n){
    const have = ["prd","design","plan","implementation"].map((k,i)=>[k, i < n]);
    const o = {};
    have.forEach(([k,ok])=>o[k]={exists:ok, path:(k==="implementation"?"implementation/"+slug:"docs/"+({prd:"prds",design:"designs",plan:"planning"}[k])+"/"+slug+"-"+k.toUpperCase()+".md")});
    return o;
  }
  const mustTryItems = MT.map((m,i)=>({
    slug:m[0], title:m[1], status:m[3], priority:m[2], score:m[4], mac_fit:m[5],
    path:"must_try/"+m[0]+".md",
    artifacts: artifacts(m[0], (i%4===0)?4:(i%3===0)?2:1),
  }));

  // ── Tasks (real shapes) ──────────────────────────────────────────────────
  const TASKS_RAW = [
    ["claude-code-builds-custom-harnesses-dynamically","technique","xai","upgrade-component",88,true],
    ["adversarial-subagent-gate-raises-agent-plan-quality","skill","hermes-agent","add-validation",84,true],
    ["codegraph-local-symbol-knowledge-graph-for-agents","tool","xai","integrate-tool",80,false],
    ["agentmemory-persistent-memory-across-agent-sessions","tool","hermes-agent","integrate-tool",78,false],
    ["parakeet-06b-v3-in-moshi-beats-whisper","local-model","field-theory","upgrade-component",74,false],
    ["gpt-55-planner-composer-25-subagents-loop","workflow","xai","introduce-loop","72",false],
    ["cross-harness-memory-sync-via-shared-graph","technique","xai","add-validation",72,false],
    ["compound-engineering-hands-off-browser-qa","workflow","TBMM","integrate-tool",65,false],
    ["dotskills-versioned-reusable-skills","skill","TBMM","add-skill",62,false],
    ["unsloth-dynamic-ggufs-fix-gemma-4-qat","technique","field-theory","upgrade-component",58,false],
    ["topological-sort-foundation-for-agent-workflows","technique","hermes-agent","introduce-loop",55,false],
    ["loops-pre-built-agent-workflow-directory","library","xai","integrate-tool",51,false],
  ];
  function fitsFor(slug, type, prim, score){
    const others = PROJECTS.filter(p=>p!==prim).slice(0,2);
    const why = {
      xai:"Tightens the bookmark→assessment→task loop; directly upgrades the assessment layer.",
      "hermes-agent":"Slots into the existing skills directory with no new orchestration surface.",
      "jellyfin-stack":"Marginal — only the local-inference angle is relevant to the media pipeline.",
      TBMM:"Useful for the multi-source triage queue; medium effort to wire in.",
      "field-theory":"On-device model fit is strong; pairs with the MLX serving work already underway.",
    };
    return [prim, ...others].map((p,i)=>({
      project:p,
      fit_score: Math.max(20, Math.round(score - i*22 + (i?rid(i+1)*8:0))),
      intervention: i===0 ? INTV[Math.floor(rid(slug.length+i)*INTV.length)] : INTV[(i*3)%INTV.length],
      effort: ["low","medium","high"][i % 3],
      why: why[p] || "Relevant to the project's current needs.",
    }));
  }
  const tasks = TASKS_RAW.map((t,i)=>{
    const [slug,type,prim,intv,rel,prepared]=t;
    const relN = parseInt(rel)||0;
    const title = slug.replace(/-/g," ").replace(/\b\w/g,c=>c.toUpperCase());
    return {
      slug:"task-"+slug, source_slug:slug, type, top_project:prim, intervention:intv,
      top_intervention:intv, owner_relevance:relN, status:"open", created:"2026-06-08",
      title, target_projects:[prim],
      prepared, package: prepared ? "implementation/"+slug+"/PACKAGE.md" : null,
      recommended: prepared
        ? "Adopt into "+prim+" — package generated, ready to hand to Claude Code."
        : "Assess fit for "+prim+" then scope a minimal experiment.",
      source_url: "https://x.com/swyx/status/"+tweetId(i*3),
      fits: fitsFor(slug, type, prim, relN),
    };
  });

  // ── Assessments keyed by slug ────────────────────────────────────────────
  const assessments = {};
  tasks.forEach(t=>{
    assessments[t.source_slug] = {
      type:t.type, subtype:t.intervention, owner_relevance:t.owner_relevance,
      recommended_action:t.recommended,
      fit:t.fits.map(f=>({project:f.project,score:f.fit_score,why:f.why,action:f.intervention})),
      verdict:{type:t.type, top_intervention:t.top_intervention, fits:t.fits},
    };
  });

  // ── Projects registry ────────────────────────────────────────────────────
  const projects = [
    {name:"xai", path:"~/hermes-agent/xai", purpose:"Local read-only research cockpit — ingest bookmarks, assess fit, prepare tasks.", stack:["python","vanilla-js","obsidian"], domains:["agents","research","tooling"], keywords:["cockpit","assessment","pipeline"], current_needs:["Tighten assessment scoring","Surface every backend field in the UI","Health observability"], last_active:"2026-06-08T09:12:00", owner_edited:true, has_agents:true, has_skills:true, has_loops:true, has_tests:true},
    {name:"hermes-agent", path:"~/hermes-agent", purpose:"Parent agent harness orchestrating skills, loops and subagents.", stack:["python","claude-code"], domains:["agents","orchestration"], keywords:["harness","skills","loops"], current_needs:["Persistent memory","Adversarial plan gate"], last_active:"2026-06-08T07:40:00", owner_edited:true, has_agents:true, has_skills:true, has_loops:true, has_tests:false},
    {name:"field-theory", path:"~/code/field-theory", purpose:"On-device inference + ASR experiments on Apple Silicon (MLX).", stack:["python","mlx","swift"], domains:["local-models","asr"], keywords:["mlx","gemma","parakeet"], current_needs:["Speculative decoding","Quant accuracy recovery"], last_active:"2026-06-07T22:05:00", owner_edited:false, has_agents:false, has_skills:false, has_loops:false, has_tests:true},
    {name:"TBMM", path:"~/code/tbmm", purpose:"Multi-source triage + work-queue agent for daily ops.", stack:["typescript","node"], domains:["triage","automation"], keywords:["queue","triage"], current_needs:["Browser QA","Shared skills"], last_active:"2026-06-06T18:20:00", owner_edited:false, has_agents:true, has_skills:false, has_loops:false, has_tests:true},
    {name:"jellyfin-stack", path:"~/homelab/jellyfin", purpose:"Self-hosted media pipeline + automation on the homelab.", stack:["docker","bash"], domains:["homelab","media"], keywords:["media","docker"], current_needs:["Local transcription"], last_active:"2026-06-05T11:00:00", owner_edited:false, has_agents:false, has_skills:false, has_loops:true, has_tests:false},
  ];

  // ── Trends → radar columns ───────────────────────────────────────────────
  const TREND_SEED = [
    ["agent",289],["claude code",265],["local",240],["models",228],["skill",215],
    ["mlx",198],["agentic",190],["claude",182],["github",171],["gemma",160],
    ["harness",150],["unsloth",141],["deepseek",132],["benchmark",120],["parakeet",110],
    ["ollama",98],["qwen",90],["nemotron",82],["knowledge base",73],["mcp",61],
    ["rag",54],["voice",47],["embeddings",40],["distillation",33],
  ];
  function trendItem(kw, score, i){
    const xm=Math.round(score*0.55+rid(i)*20), bm=Math.round(score*0.2), nm=Math.round(score*0.12);
    return {keyword:kw, score, total_mentions:xm+bm+nm,
      stats:{x_mentions:xm,bookmark_mentions:bm,news_mentions:nm,total_mentions:xm+bm+nm},
      relevance:"High source fit", related_pages: i%3===0?["agents","skills","harness"].slice(0,(i%3)+1):[],
      first_seen:"2026-06-0"+(2+(i%5)), last_seen:"2026-06-08"};
  }
  const trends = {columns:{rising:[],fresh:[],durable:[],skipped:[]}};
  TREND_SEED.forEach((t,i)=>{
    const it=trendItem(t[0],t[1],i);
    const bucket = it.related_pages.length>1 ? "durable" : (i%7===0 ? "skipped" : (t[1]>180 ? "rising" : (i%2 ? "fresh":"rising")));
    trends.columns[bucket].push(it);
  });

  // ── Experiment board ─────────────────────────────────────────────────────
  const experiments = {columns:{candidate:[],ready:[],needs_bench:[],skipped:[],completed:[]}};
  mustTryItems.forEach((m,i)=>{
    const a=m.artifacts, hasImpl=a.implementation.exists, hasDocs=a.prd.exists&&a.design.exists;
    const item={slug:m.slug,title:m.title,fit:"High",risk:"Medium",score:m.score,type:"must_try",status:m.status,priority:m.priority,mac_fit:m.mac_fit,path:m.path};
    if(hasImpl) experiments.columns[i%2?"needs_bench":"completed"].push(item);
    else if(hasDocs) experiments.columns.ready.push(item);
    else experiments.columns.candidate.push(item);
  });
  experiments.columns.skipped.push({slug:"download-cricfy-tv-apk",title:"Download Cricfy TV APK cricket streaming app",fit:"Low",risk:"Low",score:8,reason:"Off-domain — not relevant to the research loop.",type:"skip"});
  experiments.columns.completed.push({slug:"obsidian-vault-as-skills",title:"Obsidian vault as an AI agent skills system",fit:"High",risk:"Low",score:81,result:"adopted",reason:"Shipped into hermes-agent.",type:"benchmark"});

  // ── Knowledge graph pages ────────────────────────────────────────────────
  const KP = [
    ["claude-code-dynamic-workflows-self-built-agent-harnesses","Claude Code dynamic workflows: self-built agent harnesses","knowledge",["agents","claude-code","harness"],"high",88,9,6],
    ["memory-architecture-compared-across-9-major-agent-harnesses","Memory architecture across 9 agent harnesses","knowledge",["agents","memory","research"],"high",84,7,8],
    ["loop-engineering-designing-systems-that-prompt-agents","Loop engineering: systems that prompt agents","knowledge",["agentic","loops"],"high",80,6,5],
    ["anthropic-33-page-guide-to-building-claude-skills","Anthropic 33-page guide to building Claude skills","knowledge",["skills","anthropic"],"high",86,5,11],
    ["hallmark-design-skill-for-ai-coding-assistants","Hallmark — design skill for AI coding assistants","knowledge",["skills","design","claude"],"medium",78,4,3],
    ["ui-skills-directory-for-design-engineers","ui-skills directory for design engineers","knowledge",["design","ui","skills"],"medium",72,3,2],
    ["cost-efficient-agents-thin-skills-code-workflows","Cost-efficient agents: thin skills, code workflows","knowledge",["agents","cost"],"high",81,5,4],
    ["minimax-m3-vs-claude-opus-48-same-bugs-18x-cost-gap","Minimax M3 vs Claude Opus 4.8 — 18x cost gap","knowledge",["models","benchmark"],"high",75,2,3],
    ["unsloth-dynamic-ggufs-fix-gemma-4-qat-accuracy-loss","Unsloth dynamic GGUFs fix Gemma 4 QAT accuracy","implementation",["mlx","gemma","unsloth"],"high",79,3,2],
    ["topological-sort-as-foundation-for-ai-agent-workflows","Topological sort as the foundation for agent workflows","knowledge",["agentic","workflows"],"medium",70,4,1],
    ["adversarial-subagent-gate-raises-agent-plan-quality","Adversarial subagent gate raises agent plan quality","must_try",["agents","validation"],"medium",84,2,5],
    ["codegraph-local-symbol-knowledge-graph-for-agents","CodeGraph: local symbol knowledge graph for agents","must_try",["tool","graph"],"medium",80,3,2],
    ["five-tips-for-running-claude-opus-autonomously","Five tips for running Claude Opus autonomously","knowledge",["claude","opus"],"medium",68,3,4],
    ["vercel-composition-patterns-react-patterns-as-agent-skill","Vercel composition patterns as an agent skill","knowledge",["react","skills"],"medium",66,2,2],
    ["compound-engineering-system-for-ai-builders","Compound engineering system for AI builders","knowledge",["workflow","engineering"],"high",74,4,3],
    ["self-contained-uv-scripts-for-ocr-and-ml-tasks","Self-contained uv scripts for OCR + ML tasks","knowledge",["tool","local"],"medium",62,2,1],
  ];
  const BODIES = {
    "hallmark-design-skill-for-ai-coding-assistants": `# Hallmark — design skill for AI coding assistants

> Source: [@nutlope](https://github.com/nutlope/hallmark) · ingested 2026-06-08

**Hallmark** packages opinionated design taste into a reusable skill that AI coding
assistants load before generating UI. Instead of bland default output, the agent
inherits a point of view: type scale, spacing rhythm, motion vocabulary and a bias
toward bold, considered layouts.

## Why it matters

The bottleneck for agent-generated interfaces isn't capability — it's *taste*. A
skill that encodes design first-principles lets the model commit to an aesthetic
direction instead of regressing to the mean SaaS dashboard.

- Encodes a **type system** and **spacing scale** as first-class tokens.
- Ships a **motion vocabulary** so transitions feel intentional, not random.
- Pairs with [[ui-skills-directory-for-design-engineers]] as a reference library.

## Fit for xai

Directly relevant to the cockpit redesign — the same first-principles approach
drives the Dim direction: classic twitter blue-grey, flat surfaces, blue accent.

## Related
- [[ui-skills-directory-for-design-engineers]]
- [[designmd-as-agent-visual-system-specification]]`,
  };
  function body(slug, title){
    if(BODIES[slug]) return BODIES[slug];
    return `# ${title}

> Source: ingested into the vault · 2026-06-08

This page captures a high-signal source assessed against the project registry.
The pipeline extracted the core claim, scored owner relevance, and linked it into
the knowledge graph via tags and backlinks.

## Core claim

${title} — the technique tightens the local research loop while keeping inference
on-device and token spend low.

## Why it's here

- Surfaced under a high-scoring trend across multiple accounts.
- Maps to a concrete project need in the registry.
- Low integration risk relative to the upgrade it unlocks.

## Related
- [[loop-engineering-designing-systems-that-prompt-agents]]
- [[cost-efficient-agents-thin-skills-code-workflows]]`;
  }
  const pages = {};
  KP.forEach((p,i)=>{
    const [slug,title,bucket,tags,conf,score,nout,nback]=p;
    const out = KP.filter((_,j)=>j!==i).slice(0,nout).map(x=>x[0]);
    const backs = KP.filter((_,j)=>j!==i).slice(2,2+nback).map(x=>x[0]);
    pages[slug]={slug,title,bucket,tags,confidence:conf,score,status:"current",
      n_out:nout,n_back:nback,out,backlinks:backs,_body:body(slug,title),
      type:KP[i][3][0]==="skills"?"skill":(bucket==="implementation"?"workflow":"research")};
  });
  // Assign a type per page for graph colouring
  Object.values(pages).forEach((p,i)=>{ p._gtype = TYPES[i % TYPES.length] });

  // ── Activity feed ────────────────────────────────────────────────────────
  const activity = {activity:[
    {timestamp:"2026-06-08 09:12", action:"create", subject:"Owner promoted must_try candidate gemma-4-12b-4-bit", bullets:["Source: x.com/.../status/2062561446","Path: must_try/gemma-4-12b-4-bit-quantized-runs-on-macbook-24gb.md","Promotion came from local cockpit owner action"]},
    {timestamp:"2026-06-08 08:55", action:"prepare", subject:"Docs prepared for adversarial-subagent-gate", bullets:["PRD → Design → Plan generated","Shell execution stays disabled"]},
    {timestamp:"2026-06-08 07:40", action:"assess", subject:"46 tasks generated from high-signal pages", bullets:["daily_process.py --with-assess","Sorted by owner relevance"]},
    {timestamp:"2026-06-08 07:02", action:"ingest", subject:"500 bookmarks ingested, 204 wiki pages indexed", bullets:["6/7 sources active (Reddit auth soft-warn)"]},
    {timestamp:"2026-06-07 22:05", action:"update", subject:"Project registry rescanned — field-theory updated", bullets:["scan_projects.py","owner_edited entries preserved"]},
    {timestamp:"2026-06-07 18:20", action:"approve", subject:"Owner approved design for codegraph-local-symbol-graph", bullets:["Decision: approved (cockpit reader)","Unlocks Prepare implementation"]},
  ]};

  // ── Designs ──────────────────────────────────────────────────────────────
  const designs = {designs:[
    {key:"01-mission-control", title:"Mission Control", meta:"inspiration deck · 01", path:"docs/design-inspiration/01-mission-control.md", points:["Split-pane cockpit","Score ring on every card","Inline expand, no drawers","Health ring in nav"]},
    {key:"02-command-palette", title:"Command Palette", meta:"inspiration deck · 02", path:"docs/design-inspiration/02-command-palette.md", points:["⌘K full-screen","3-section results","Keyboard first"]},
    {key:"03-knowledge-graph", title:"Knowledge Graph", meta:"inspiration deck · 03", path:"docs/design-inspiration/03-knowledge-graph.md", points:["Force-directed canvas","Nodes by type","Size = score"]},
    {key:"cockpit-design", title:"Read-only local research cockpit", meta:"docs/designs · draft", path:"docs/designs/read-only-local-research-cockpit-DESIGN.md", points:["Top status strip","Evidence rail","Local file readers"]},
  ]};

  // ── Summary ──────────────────────────────────────────────────────────────
  const summary = {
    ok:true,
    tldr:"Pipeline healthy. 500 bookmarks ingested, 204 pages indexed, 46 tasks queued. Reddit auth is the only soft-warn.",
    current_state:"v2026-07-13 — Dim cockpit retheme: classic twitter blue-grey + kanban tasks board.",
    k_pages:152, i_pages:34, m_pages:18, total_pages:204,
    gate_status:"green", gate_ok:true, timestamp:"2026-06-08 09:14",
    dh_issues:62, pending_links:118, low_confidence:9, is_dirty:true,
    readiness_score:86,
    last_run:"2026-06-08 09:12",
    counts:{inbox:inboxItems.length, tasks:tasks.length, must_try:mustTryItems.length, projects:projects.length, pages:Object.keys(pages).length},
    top_scored:[
      {slug:tasks[0].source_slug, title:"Claude Code builds custom harnesses dynamically", score:88, type:"technique", why:tasks[0].fits[0].why, project:tasks[0].top_project, og_image:"https://picsum.photos/seed/harness7/800/500"},
      {slug:mustTryItems[4].slug, title:"Gemma 4 12B 4-bit runs on a 24GB MacBook", score:91, type:"local-model", why:"On-device inference fits the Mac-first constraint; pairs with the MLX serving work underway.", project:"field-theory", media_urls:["https://picsum.photos/seed/gemma9/800/500"]},
      {slug:tasks[1].source_slug, title:"Adversarial subagent gate raises plan quality", score:84, type:"skill", why:tasks[1].fits[0].why, project:"hermes-agent"},
    ],
    health:{ingested_today:500, total_bookmarks:500, assessed:204, total_pages:204, prepared:Math.round(tasks.length*0.25), total_tasks:tasks.length},
    next_target:{title:mustTryItems[4].title, priority:"P0", state:"in_progress"},
  };

  global.MOCK = {
    summary,
    inbox:{ok:true, items:inboxItems, must_try:mustTryItems.map(m=>({slug:m.slug}))},
    tasks:{ok:true, tasks},
    assessments:{ok:true, assessments},
    projects:{ok:true, projects},
    mustTry:{ok:true, items:mustTryItems},
    trends:{ok:true, columns:trends.columns},
    experiments:{ok:true, columns:experiments.columns},
    graph:{ok:true, pages},
    activity:{ok:true, activity:activity.activity},
    designs:{ok:true, designs:designs.designs},
  };
})(window);

// ╔══════════════════════════════════════════════════════════════════════╗
// ║  app.js                                                            ║
// ╚══════════════════════════════════════════════════════════════════════╝
// app.js — orchestrator: data layer, nav, render loop, reader, graph, palette
// ══════════════════════════════════════════════════════════════════════════
let DATA = { summary:{}, inbox:{items:[],must_try:[]}, bookmarks:{items:[]}, tasks:[], assessments:{}, projects:[],
             mustTry:{items:[]}, trends:{columns:{}}, experiments:{columns:{}},
             vault:{pages:{}}, activity:{activity:[]}, designs:{designs:[]} };
let LIVE = false;
let _lastPrompt = "";

const STATE = {
  view:"dashboard",
  tab:{},
  open:null,                                  // expanded row id
  selPage:null,                               // selected knowledge page slug
  reader:{ mode:"empty", page:null },         // empty | page | graph
  ibx:{ page:0, size:14, trend:null, source:null, type:"all", sort:"signal" },
  kn:{ q:"", bucket:null, tag:null, sort:"backlinks" },
  tsk:{ sort:"relevance" },
  mt:{ sort:"score" },
  // Check-in: data is fetched lazily; draft holds in-progress answers so
  // re-renders never wipe what the owner typed. History lives SERVER-SIDE in
  // checkins/_checkins.json — it survives restarts and new sessions.
  ck:{ data:null, loading:false, draft:{}, editing:false, histOpen:null },
};

// ── Sort control ──────────────────────────────────────────────────────────────
const _ts = x => { const t = Date.parse(x||""); return isNaN(t)?0:t; };
function sortBar(cur, opts, cb){
  const s = el("div","sortbar");
  s.innerHTML = `<span class="sl">Sort</span>` +
    opts.map(o=>`<button class="sbtn${cur===o.id?' on':''}" data-id="${esc(o.id)}">${esc(o.label)}</button>`).join("");
  $$(".sbtn",s).forEach(b=>b.onclick=()=>cb(b.dataset.id));
  return s;
}
// Apply a named sort to a list given a map of id → comparator.
function applySort(list, id, cmps){ const c=cmps[id]; return c?[...list].sort(c):list; }

// 3-group nav (2026-07-09 trim, REVIVAL_SIMPLIFICATION_PLAN P2c): Today is the
// landing read, Pipeline is the work queue, Vault is the library. Check-in left
// the nav (its view + API routes stay intact; go('checkin') still works).
const NAV = [
  { grp:"Today" },
  { id:"dashboard", ic:"dashboard", label:"Today" },
  { grp:"Pipeline" },
  { id:"inbox",     ic:"inbox",     label:"Inbox",      cnt:()=>DATA.inbox.items.length },
  { id:"bookmarks", ic:"radar",     label:"Bookmarks",  cnt:()=>(DATA.bookmarks.items||[]).length },
  { id:"tasks",     ic:"tasks",     label:"Tasks",      cnt:()=>(DATA.tasks||[]).length },
  { id:"musttry",   ic:"beaker",    label:"Must-try",   cnt:()=>(DATA.mustTry.items||[]).length, hot:true },
  { id:"projects",  ic:"folder",    label:"Projects",   cnt:()=>(DATA.projects||[]).length },
  { grp:"Vault" },
  { id:"knowledge", ic:"book",      label:"Knowledge",  cnt:()=>Object.keys(DATA.vault.pages).length },
  { id:"graph",     ic:"graph",     label:"Graph" },
];

// ── Data layer ─────────────────────────────────────────────────────────────
const API = {
  get:(p)=>fetch(p).then(r=>r.json()),
  post:(p,b)=>fetch(p,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{})}).then(r=>r.json()),
};
async function loadAll(){
  try{
    const [summary,inbox,bookmarks,trends,experiments,mustTry,activity,designs,graph,projects,tasks,assess] =
      await Promise.all([
        API.get("/api/summary"),API.get("/api/inbox"),API.get("/api/bookmarks"),API.get("/api/trends"),
        API.get("/api/experiments"),API.get("/api/must-try"),API.get("/api/activity"),
        API.get("/api/designs"),API.get("/api/graph"),API.get("/api/projects"),
        API.get("/api/tasks"),API.get("/api/assessments"),
      ]);
    DATA = {
      summary, inbox,
      bookmarks: bookmarks && bookmarks.ok ? bookmarks : {items:[]},
      trends, experiments,
      mustTry, activity, designs,
      vault:{ pages:(graph&&graph.pages)||{} },
      projects:(projects&&projects.ok?projects.projects:[])||[],
      tasks:(tasks&&tasks.ok?tasks.tasks:[])||[],
      assessments:(assess&&assess.ok?assess.assessments:{})||{},
    };
    LIVE = true;
  }catch(e){
    // Preview / offline → fall back to the bundled sample vault.
    const M = window.MOCK;
    DATA = {
      summary:M.summary, inbox:M.inbox, bookmarks:{items:[]}, trends:M.trends, experiments:M.experiments,
      mustTry:M.mustTry, activity:M.activity, designs:M.designs,
      vault:{pages:M.graph.pages}, projects:M.projects.projects,
      tasks:M.tasks.tasks, assessments:M.assessments.assessments,
    };
    LIVE = false;
  }
  boot();
}
async function reload(){
  if(!LIVE) return render();
  try{
    const [mustTry,inbox,summary,activity,tasks,graph,assess,projects] = await Promise.all([
      API.get("/api/must-try"),API.get("/api/inbox"),API.get("/api/summary"),
      API.get("/api/activity"),API.get("/api/tasks"),API.get("/api/graph"),API.get("/api/assessments"),
      API.get("/api/projects")]);
    DATA.mustTry=mustTry; DATA.inbox=inbox; DATA.summary=summary; DATA.activity=activity;
    DATA.tasks=(tasks&&tasks.ok?tasks.tasks:DATA.tasks);
    DATA.projects=(projects&&projects.ok?projects.projects:DATA.projects);
    if(graph&&graph.ok&&graph.pages) DATA.vault={pages:graph.pages};   // refresh knowledge graph after new pages
    if(assess&&assess.ok) DATA.assessments=assess.assessments||DATA.assessments;
    _bmkMap = null; // invalidate media lookup cache
    _mtSet = null;  // invalidate must-try membership cache
    render();
  }catch(e){ toast("Refresh failed",true); }
}

// ── Boot ────────────────────────────────────────────────────────────────────
function boot(){
  const s = DATA.summary;
  $("#runTime").textContent = (s.last_run && s.last_run.at) || s.timestamp || "—";
  const gate = $("#gatePill");
  gate.className = "pill "+(s.gate_ok?"good":"warn");
  gate.querySelector("span:last-child").textContent = s.gate_ok?"Gate green":"Gate amber";
  if(!LIVE){ const p=el("span","pill"); p.style.cssText="color:var(--amber);border-color:rgba(245,158,11,.3)";
    p.innerHTML="◆ preview data"; $(".top").insertBefore(p,$("#gatePill")); }
  render();
  // Resume the pipeline banner if a run is already in progress (survives reloads).
  if(LIVE){ _pipeStartedAt=0; pollPipeOnce(); }
}

// ── Nav ──────────────────────────────────────────────────────────────────────
function renderNav(){
  const n = $("#nav"); n.innerHTML="";
  NAV.forEach(item=>{
    if(item.grp){ n.appendChild(el("div","grp",item.grp)); return; }
    const b = el("button","item"+(STATE.view===item.id?" on":""));
    b.innerHTML = `<span class="ic">${ICONS[item.ic]||""}</span><span>${item.label}</span>`+
      (item.cnt?`<span class="cnt"${item.hot?' style="color:var(--hot)"':''}>${item.cnt()}</span>`:"");
    b.onclick = ()=>go(item.id);
    n.appendChild(b);
  });
  n.appendChild(el("div","spring"));
  n.appendChild(healthCard());
}
function go(view){ STATE.view=view; STATE.open=null;
  if(view==="graph") STATE.reader.mode="graph";
  render();
}
// Jump to the Must-try view and open a specific item's drawer for next actions.
function gotoMustTry(slug){
  STATE.view="musttry"; STATE.open=null; render();
  const it=(DATA.mustTry.items||[]).find(x=>x.slug===slug);
  if(it){ openMustTry(it); }
  else { toast("In must-try — open it from the queue"); }
}

function healthCard(){
  const h = (DATA.summary.health)||{};
  const cl1 = x => Math.max(0, Math.min(1, x));   // ratios can't exceed 100%
  const a = cl1(h.total_bookmarks? h.ingested_today/h.total_bookmarks : .8);
  const b = cl1(h.total_pages? h.assessed/h.total_pages : .6);
  const c = cl1(h.total_tasks? h.prepared/h.total_tasks : .25);
  const card = el("div","health-card");
  card.title = "System readiness — a single 0-100 health score for the WHOLE vault "
    + "(gate status, data-health issues, unresolved links). It is global, so it's the "
    + "same on every view. The bars below are the data funnel: ingested→assessed→prepared.";
  card.innerHTML = `${healthRing([[a,"#00BA7C"],[b,"#71C9F8"],[c,"#1D9BF0"]],48)}
    <div class="h-meta">
      <b>${DATA.summary.readiness_score??"—"}<span style="font-size:10px;color:var(--ink-3)"> /100</span></b>
      <div>readiness · whole vault</div>
      <div class="health-legend">
        <span><i style="background:#00BA7C"></i>ingested ${Math.round(a*100)}%</span>
        <span><i style="background:#71C9F8"></i>assessed ${Math.round(b*100)}%</span>
        <span><i style="background:#1D9BF0"></i>prepared ${Math.round(c*100)}%</span>
      </div>
    </div>`;
  return card;
}
function healthRing(arcs, size){
  const cx=size/2, sw=4, gap=4;
  let circles="";
  arcs.forEach(([frac,col],i)=>{
    const r=(size-sw)/2 - i*(sw+gap);
    const c=2*Math.PI*r, off=c*(1-clamp(frac,0,1));
    circles+=`<circle cx="${cx}" cy="${cx}" r="${r}" fill="none" stroke="rgba(255,255,255,.08)" stroke-width="${sw}"/>
      <circle cx="${cx}" cy="${cx}" r="${r}" fill="none" stroke="${col}" stroke-width="${sw}" stroke-linecap="round"
        stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${c.toFixed(1)}" style="--off:${off.toFixed(1)};animation:ringDraw .9s var(--ease) forwards ${.1+i*.1}s"/>`;
  });
  return `<div class="ring" style="width:${size}px;height:${size}px"><svg width="${size}" height="${size}">${circles}</svg></div>`;
}

// ── Render loop ───────────────────────────────────────────────────────────────
function render(){
  renderNav();
  const m = $("#list"); m.innerHTML="";
  const V = STATE.view;
  if(V==="dashboard")      viewDashboard(m);
  else if(V==="inbox")     viewInbox(m);
  else if(V==="bookmarks") viewBookmarks(m);
  else if(V==="tasks")     viewTasks(m);
  else if(V==="musttry")   viewMustTry(m);
  else if(V==="checkin")   viewCheckin(m);
  else if(V==="projects")  viewProjects(m);
  else if(V==="knowledge") viewKnowledge(m);
  else if(V==="graph")     viewKnowledge(m);   // list = pages, reader = graph
  renderReader();
  if(STATE._projModal) renderProjectModal();   // keep an open project popup live
}

// ── Reader panel ──────────────────────────────────────────────────────────────
// Views that read documents / show the graph. List-only views (dashboard, inbox,
// bookmarks, tasks) expand inline and have nothing to put in the reader, so the
// panel is collapsed there — it opens only when there's something to read.
const READER_VIEWS = new Set(["knowledge", "graph", "musttry"]);
function emptyReaderHtml(){
  return `<div class="reader-empty">
    <div class="ic">${ICONS.book}</div>
    <div><div style="font-family:var(--display);font-size:15px;color:var(--ink-2)">Nothing open</div>
    <div style="font-size:12.5px;margin-top:5px;max-width:24ch">Select a knowledge page to read it here, or switch to the graph.</div></div>
  </div>`;
}
function closeReader(){ const R=STATE.reader; R.mode="empty"; R.page=null; R.slug=null; STATE.selPage=null; render(); }
function readerShowGraph(){ const R=STATE.reader; R._detail={mode:R.mode,slug:R.slug,page:R.page}; R.mode="graph"; render(); }
function readerBackToDoc(){ const R=STATE.reader; if(R.mode==="graph"){ const d=R._detail; if(d){ R.mode=d.mode;R.slug=d.slug;R.page=d.page; } else { R.mode=R.page?"page":"empty"; } } render(); }
function renderReader(){
  const r = $("#reader");
  const app = $("#app");
  const R = STATE.reader;
  const mode = R.mode;
  if(!READER_VIEWS.has(STATE.view)){
    app.classList.add("no-reader");
    r.classList.remove("open");
    r.innerHTML = "";
    return;
  }
  // Mobile: the reader is a full-screen overlay — only "open" when there is
  // real content (a page, a must-try drawer, or the graph). Desktop ignores
  // this class (grid keeps the panel visible either way).
  r.classList.toggle("open", mode!=="empty" && !(mode==="page" && !R.page));
  const isGraph = mode==="graph";
  const toggle = `<button class="reader-close" onclick="closeReader()" aria-label="Close reader">✕</button>
  <div class="reader-toggle">
    <button class="${!isGraph?"on":""}" onclick="readerBackToDoc()">Reader</button>
    <button class="${isGraph?"on":""}" onclick="readerShowGraph()">Graph</button>
  </div>`;
  app.classList.remove("no-reader");
  if(isGraph){ r.innerHTML=toggle; r.appendChild(graphView()); return; }
  // Detail panels look up FRESH data by slug every render → always live.
  let body;
  if(mode==="musttry"){
    const it=(DATA.mustTry&&DATA.mustTry.items||[]).find(x=>x.slug===R.slug);
    body = it ? mustTryReaderHtml(it) : emptyReaderHtml();
  } else if(mode==="page" && R.page){
    body = pageReader(R.page);
  } else {
    body = emptyReaderHtml();
  }
  r.innerHTML = toggle + body;
  bindReader();
}
function openPage(p){
  STATE.selPage=p.slug; STATE.reader={mode:"page",page:p};
  if(STATE.view==="graph")STATE.view="knowledge";
  render();
  // Lazily fetch the real markdown body (graph API only returns metadata).
  if(LIVE && p._body==null && p.bucket && p.slug){
    p._body=""; // mark in-flight so we don't refetch
    API.get("/api/file?path="+encodeURIComponent(p.bucket+"/"+p.slug+".md"))
      .then(r=>{ if(r&&r.ok&&r.content){ p._body=r.content; if(STATE.selPage===p.slug) render(); } })
      .catch(()=>{});
  }
}

function sourceLinks(sources){
  if(!sources||!sources.length) return "";
  const chips = sources.map(s=>{
    s=String(s); const ci=s.indexOf(":"); const kind=ci<0?s:s.slice(0,ci); const val=ci<0?"":s.slice(ci+1);
    let label=kind, href="";
    if(kind==="tweet"){ label="Tweet"; href="https://x.com/i/status/"+val; }
    else if(kind==="thread"){ label="Thread"; href=val.startsWith("http")?val:"https://x.com/i/status/"+val; }
    else if(kind==="repo"){ label="GitHub"; href=val.startsWith("http")?val:"https://github.com/"+val; }
    else if(kind==="article"){ label="Article"; href=val; }
    else if(kind==="paper"){ label="Paper"; href=val.startsWith("http")?val:"https://arxiv.org/abs/"+val; }
    else if(kind==="decision"){ label="Decision"; }
    else { label=kind; href=val.startsWith&&val.startsWith("http")?val:""; }
    return href?`<a class="src-chip" href="${esc(href)}" target="_blank" rel="noopener">${esc(label)} ↗</a>`
               :`<span class="src-chip">${esc(label)}</span>`;
  }).join("");
  return `<div class="rd-sources"><span class="sl">Source</span>${chips}</div>`;
}
// Show a spinner on the clicked button while an async action runs.
function btnBusy(btn,label){ if(!btn)return; btn.classList.add("busy"); btn.disabled=true; btn._html=btn.innerHTML; btn.innerHTML=`<span class="spinner"></span>${label}`; }
function btnDone(btn){ if(!btn)return; btn.classList.remove("busy"); btn.disabled=false; if(btn._html!=null) btn.innerHTML=btn._html; }
// Success flash — shows a ✓ pulse on the clicked button. The subsequent
// reload()→render() repaints the panel into its new state, so this is the
// hand-off animation between "working" and "done".
function btnOk(btn,label){ if(!btn)return; btn.classList.remove("busy"); btn.classList.add("ok"); btn.disabled=true; btn.innerHTML=(label||"✓ Done"); }

function pageReader(p){
  const u = imgUrl(p);
  const ty = typeOf(p._gtype);
  const header = u
    ? `<div class="rd-hero" style="background-image:url('${esc(u)}');cursor:zoom-in" title="Click to view full size" onclick="openImg('${esc(u)}')"></div>`
    : `<div class="rd-hero gradient" style="background:${ty.g}"><div class="rd-title-over">${esc(p.title)}</div></div>`;
  const asm = DATA.assessments[p.slug];
  // Context-aware action — artifact-aware so the button reflects real state and
  // updates live after prepare-docs runs (no more permanent "Prepare docs").
  const tasksArr = Array.isArray(DATA.tasks)?DATA.tasks:[];
  const hasTask = tasksArr.some(t=>t.slug===("task-"+p.slug)||t.source_slug===p.slug);
  const mtItem = (DATA.mustTry&&DATA.mustTry.items||[]).find(x=>x.slug===p.slug);
  const arts = (mtItem&&mtItem.artifacts)||{};
  const docKeys = ["prd","design","plan"];
  const docsHave = docKeys.filter(k=>arts[k]&&arts[k].exists).length;
  const sm = 'class="btn primary sm" style="width:100%;margin-top:10px;justify-content:center"';
  let actionBtn = "";
  if(p.bucket==="must_try"){
    if(docsHave>=docKeys.length){
      actionBtn = `<button ${sm} onclick="gotoMustTry('${esc(p.slug)}')">✓ Docs ready · open drawer →</button>`;
    } else if(docsHave>0){
      actionBtn = `<button ${sm} onclick="actPrepareDocs('${esc(p.slug)}',this)">⟳ Resume docs (${docsHave}/${docKeys.length})</button>`;
    } else {
      actionBtn = `<button ${sm} onclick="actPrepareDocs('${esc(p.slug)}',this)">📄 Prepare docs</button>`;
    }
  } else if(asm || hasTask){
    actionBtn = `<button ${sm} onclick="actPrepareTask('${esc(p.slug)}','',this)">⚡ Prepare task</button>`;
  } else {
    actionBtn = `<div style="margin-top:10px;font-size:11px;color:var(--ink-3);text-align:center">Not yet assessed</div>`;
  }
  const assessBlock = `
    <aside class="rd-assess">
      <div class="sl">Assessment</div>
      <div class="arow">${typeBadge(p._gtype)}${ring(p.score,40,"rel")}</div>
      ${(asm&&asm.verdict&&asm.verdict.fits&&asm.verdict.fits.length)
        ?asm.verdict.fits.slice(0,3).map(f=>`<div class="fitbar">${statBar(f.project+" · "+(f.intervention||"—"),f.fit_score||0,100,"var(--accent-2)")}</div>`).join("")
        :`<div class="fitbar">${statBar("owner fit",p.score)}</div>`}
      ${actionBtn}
    </aside>`;
  return `${header}<div class="rd-body">
    ${assessBlock}
    <div class="rd-crumb">Knowledge<span>/</span>${p.bucket==="must_try"
      ? `<b class="link" title="Open in must-try" onclick="gotoMustTry('${esc(p.slug)}')">${esc(p.bucket)} →</b>`
      : `<b>${esc(p.bucket)}</b>`}</div>
    ${sourceLinks(p.sources)}
    <div class="md">${p._body ? mdRender(p._body) : (p._body===""&&LIVE ? `<p style="color:var(--ink-3)"><span class="spinner"></span>Loading document…</p>` : mdRender("# "+p.title+"\n\nFull document loads from the vault when connected."))}</div>
    <div style="clear:both"></div>
    ${linkList("Backlinks", p.backlinks)}
    ${linkList("Links out", p.out)}
  </div>`;
}
function linkList(label, slugs){
  slugs = slugs||[];
  if(!slugs.length) return "";
  return `<div style="margin-top:22px"><div class="exp-label">${label} (${slugs.length})</div>
    <div style="display:flex;flex-direction:column;gap:4px">${slugs.map(s=>`<div class="row" style="grid-template-columns:1fr;padding:8px 11px" onclick="jumpSlug('${esc(s)}')"><span style="font-size:12.5px;color:var(--accent-2)">↔ ${esc(s)}</span></div>`).join("")}</div></div>`;
}
function bindReader(){ $$(".md .wl",$("#reader")).forEach(w=>w.onclick=()=>{ const t=w.textContent.trim().toLowerCase().replace(/[^a-z0-9]+/g,"-");
  const hit=Object.values(DATA.vault.pages).find(p=>p.slug.includes(t)||p.title.toLowerCase().includes(w.textContent.trim().toLowerCase())); if(hit)openPage(hit); }); }
function jumpSlug(slug){ const p=DATA.vault.pages[slug]; if(p){ STATE.view="knowledge"; openPage(p); } else toast("Page not indexed in preview"); }

// ── Force-directed graph ──────────────────────────────────────────────────────
function graphView(){
  const wrap = el("div","graph-wrap");
  const pages = Object.values(DATA.vault.pages||{});
  const W=660, H=720;

  // Bucket-based cluster anchors — spread wide so the three groups read as
  // distinct constellations, not one overlapping blob.
  const CLUSTER = {
    must_try:      { ax: W*0.50, ay: H*0.20 },   // top-center
    implementation:{ ax: W*0.20, ay: H*0.78 },   // bottom-left
    knowledge:     { ax: W*0.80, ay: H*0.78 },   // bottom-right
  };
  // Derive _gtype client-side as fallback if build_graph didn't set it
  function resolveGtype(p){
    if(p._gtype && p._gtype !== "product") return p._gtype;
    return guessType(p.title||p.slug||"");
  }
  const nodes = pages.map((p,i)=>{
    const cl = CLUSTER[p.bucket] || CLUSTER.knowledge;
    // Scatter within cluster using deterministic jitter from slug hash
    const h = p.slug.split("").reduce((a,c)=>((a<<5)-a+c.charCodeAt(0))|0, 0);
    const jx = ((h & 0xFF) / 255 - 0.5) * 200;
    const jy = (((h>>8) & 0xFF) / 255 - 0.5) * 200;
    return { p, x: clamp(cl.ax + jx, 20, W-20), y: clamp(cl.ay + jy, 20, H-20),
      vx:0, vy:0, r: Math.max(3, Math.min(8, 3.5+(+p.score||30)/16)) };
  });
  const idx = {}; nodes.forEach(n=>idx[n.p.slug]=n);
  const edges=[];
  const edgeSeen=new Set();
  const addEdge=(a,b)=>{ if(a===b)return; const k=[a.p.slug,b.p.slug].sort().join("|"); if(edgeSeen.has(k))return; edgeSeen.add(k); edges.push([a,b]); };
  // 1. Resolved wikilink edges (strong, but sparse in this vault)
  nodes.forEach(n=>(n.p.out||[]).forEach(t=>{ if(idx[t]) addEdge(n,idx[t]); }));
  // 2. Topical edges from SHARED DISTINCTIVE TAGS — generic tags (#ai, bucket
  //    names, priority) connect everything, so exclude them. Each node links to
  //    its ~3 most tag-similar peers → a real connected graph, not 3 blobs.
  const GENERIC = new Set(["ai","knowledge","implementation","must_try","other","priority-p0","priority-p1","priority-p2","priority-p3"]);
  const tagsOf = n => new Set((n.p.tags||[]).map(t=>String(t).toLowerCase()).filter(t=>!GENERIC.has(t)));
  const ntags = nodes.map(tagsOf);
  nodes.forEach((n,i)=>{
    const a=ntags[i]; if(!a.size) return;
    const sims=[];
    for(let j=0;j<nodes.length;j++){ if(j===i) continue;
      let s=0; ntags[j].forEach(t=>{ if(a.has(t)) s++; });
      if(s>0) sims.push([s,nodes[j]]);
    }
    sims.sort((x,y)=>y[0]-x[0]);
    sims.slice(0,2).forEach(([,m])=>addEdge(n,m));   // ≤2 edges/node — less hairball
  });

  // Force relaxation: repulsion + cluster gravity + edge attraction
  for(let it=0; it<170; it++){
    // Repulsion between all pairs — stronger + larger reach so nodes don't pack
    for(let i=0;i<nodes.length;i++) for(let j=i+1;j<nodes.length;j++){
      const a=nodes[i],b=nodes[j];
      let dx=a.x-b.x, dy=a.y-b.y, d=Math.hypot(dx,dy)||1;
      const minD = a.r + b.r + 12;
      if(d < minD*4){
        const f = 1100/(d*d); a.vx+=dx/d*f; a.vy+=dy/d*f; b.vx-=dx/d*f; b.vy-=dy/d*f;
      }
    }
    // Cluster gravity — gentle pull toward bucket centroid
    nodes.forEach(n=>{
      const cl = CLUSTER[n.p.bucket] || CLUSTER.knowledge;
      n.vx += (cl.ax - n.x) * 0.010;
      n.vy += (cl.ay - n.y) * 0.010;
    });
    // Edge attraction (gentle, longer rest length for airier layout)
    edges.forEach(([a,b])=>{ let dx=b.x-a.x,dy=b.y-a.y,d=Math.hypot(dx,dy)||1; const f=(d-85)*.02;
      a.vx+=dx/d*f; a.vy+=dy/d*f; b.vx-=dx/d*f; b.vy-=dy/d*f; });
    // Integrate
    nodes.forEach(n=>{
      n.x+=clamp(n.vx,-7,7); n.y+=clamp(n.vy,-7,7); n.vx*=.80; n.vy*=.80;
      n.x=clamp(n.x,18,W-18); n.y=clamp(n.y,18,H-18);
    });
  }

  // Selection focus: if a page is selected, its node + direct neighbors stay lit,
  // everything else dims. Neighbors = resolved out-links + backlinks.
  const sel = STATE.selPage;
  const neighborOf = {};
  if(sel && idx[sel]){
    neighborOf[sel]=true;
    edges.forEach(([a,b])=>{ if(a.p.slug===sel) neighborOf[b.p.slug]=true; if(b.p.slug===sel) neighborOf[a.p.slug]=true; });
  }
  const lit = s => !sel || !idx[sel] || neighborOf[s];

  // Gentle curved edges — quadratic arc with a slight bow, thin + faint so the
  // graph reads as an airy constellation, not a wire tangle.
  const lines = edges.map(([a,b])=>{
    const on = sel && (a.p.slug===sel || b.p.slug===sel);
    const col = on ? "var(--accent)" : "rgba(150,230,210,.9)";
    const w = on ? 1.6 : 0.8;
    const op = (!sel || !idx[sel]) ? (on?.9:.10) : (on ? .9 : .04);
    const mx=(a.x+b.x)/2, my=(a.y+b.y)/2;
    const dx=b.x-a.x, dy=b.y-a.y; const bow=0.12;       // perpendicular offset
    const cx2=mx - dy*bow, cy2=my + dx*bow;
    return `<path d="M${a.x.toFixed(1)} ${a.y.toFixed(1)} Q${cx2.toFixed(1)} ${cy2.toFixed(1)} ${b.x.toFixed(1)} ${b.y.toFixed(1)}" fill="none" stroke="${col}" stroke-width="${w}" stroke-opacity="${op}"/>`;
  }).join("");

  // Cluster label positions
  const clusterLabels = Object.entries(CLUSTER).map(([b,cl])=>{
    const bc = {"must_try":"var(--hot)","implementation":"var(--t-tool)","knowledge":"var(--t-research)"};
    return `<text x="${cl.ax.toFixed(0)}" y="${(cl.ay-90).toFixed(0)}" text-anchor="middle" fill="${bc[b]||'var(--ink-3)'}" font-size="10" font-family="JetBrains Mono,monospace" opacity=".5" letter-spacing="1">${b.toUpperCase()}</text>`;
  }).join("");

  const circles = nodes.map((n,i)=>{
    const gtype = resolveGtype(n.p);
    const c = typeOf(gtype).c;
    const isSel = sel && n.p.slug===sel;
    const on = lit(n.p.slug);
    const baseOp = Math.max(0.72, Math.min(1, 0.72 + (+n.p.score||30)/220));
    const opacity = on ? baseOp : 0.10;
    const r = isSel ? n.r+2.5 : n.r;
    const ring = isSel ? `<circle cx="${n.x.toFixed(1)}" cy="${n.y.toFixed(1)}" r="${(r+5).toFixed(1)}" fill="none" stroke="${c}" stroke-width="1.4" stroke-opacity=".9"/>` : "";
    // soft outer halo (no hard stroke) → cleaner, less clumsy dots
    return `<g class="graph-node" data-slug="${esc(n.p.slug)}" data-i="${i}" style="cursor:pointer">
      ${ring}<circle cx="${n.x.toFixed(1)}" cy="${n.y.toFixed(1)}" r="${r.toFixed(1)}"
        fill="${c}" fill-opacity="${opacity.toFixed(2)}"
        stroke="none"
        style="filter:${on?`drop-shadow(0 0 ${(r*0.9).toFixed(1)}px ${c}66)`:'none'}"/>
    </g>`;
  }).join("");

  const usedGtypes=[...new Set(nodes.map(n=>resolveGtype(n.p)))];
  const legend = `<div class="graph-legend">${usedGtypes.map(t=>`<span class="gl"><i style="background:${typeOf(t).c}"></i>${esc(t)}</span>`).join("")}</div>`;

  wrap.innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet">${clusterLabels}${lines}${circles}</svg>
    <div class="graph-tip" id="gtip"></div>${legend}`;
  // interactions
  setTimeout(()=>{
    const tip=$("#gtip",wrap);
    $$(".graph-node",wrap).forEach(g=>{
      const n=nodes[+g.dataset.i];
      g.onmousemove=e=>{ const rect=wrap.getBoundingClientRect();
        tip.style.left=(e.clientX-rect.left+12)+"px"; tip.style.top=(e.clientY-rect.top+12)+"px";
        tip.style.opacity="1"; tip.innerHTML=`<b style="font-family:var(--display)">${esc(n.p.title)}</b>
        <div style="color:var(--ink-3);font-family:var(--mono);font-size:10.5px;margin-top:3px">${esc(resolveGtype(n.p))} · ${esc(n.p.bucket)} · score ${n.p.score}</div>`; };
      g.onmouseleave=()=>tip.style.opacity="0";
      // First click focuses the node in the graph; clicking the focused node opens it.
      g.onclick=()=>{ if(STATE.selPage===n.p.slug){ openPage(n.p); } else { STATE.selPage=n.p.slug; render(); } };
    });
  },30);
  return wrap;
}

// ── Markdown renderer (compact) ───────────────────────────────────────────────
// slug → readable title ("claude-code-builds" → "Claude Code Builds")
function prettySlug(s){ return String(s||"").replace(/[-_]+/g," ").trim().replace(/\b\w/g,c=>c.toUpperCase()); }
// provenance token → external URL
function srcHref(kind,val){
  val=(val||"").trim();
  if(kind==="tweet"||kind==="thread") return val.startsWith("http")?val:"https://x.com/i/status/"+val;
  if(kind==="repo") return val.startsWith("http")?val:"https://github.com/"+val;
  if(kind==="paper") return val.startsWith("http")?val:"https://arxiv.org/abs/"+val;
  if(kind==="article") return val;
  return "";
}
function mdInline(s){ s=esc(s);
  s=s.replace(/`([^`]+)`/g,'<code>$1</code>');
  // [[wikilink]] or [[target|alias]] → clickable, readable label
  s=s.replace(/\[\[([^\]]+)\]\]/g,(m,x)=>{
    const parts=x.split("|"); const target=parts[0].split("/").pop().trim();
    const label=parts[1]?parts[1].trim():prettySlug(target);
    return `<span class="wl" onclick="openDocBySlug('${esc(target)}')" title="${esc(target)}">${esc(label)}</span>`;
  });
  // standard [text](url)
  s=s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g,'<a href="$2" target="_blank" rel="noopener">$1</a>');
  // bare provenance token [tweet:id] / [repo:..] / [paper:..] → labelled link
  s=s.replace(/\[(tweet|thread|repo|article|paper):([^\]]+)\]/g,(m,k,v)=>{
    const href=srcHref(k,v); const lab=k.charAt(0).toUpperCase()+k.slice(1);
    return href?`<a class="src-inline" href="${esc(href)}" target="_blank" rel="noopener">${lab} ↗</a>`:esc(m);
  });
  s=s.replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>');
  s=s.replace(/(^|[^*])\*([^*\n]+)\*/g,'$1<em>$2</em>');
  return s;
}
function mdRender(md){
  md=md.replace(/^---\n[\s\S]*?\n---\n?/,"");
  const lines=md.split("\n"); let html="",inUl=false,para=[],inCode=false,code=[];
  const flush=()=>{ if(para.length){ html+="<p>"+mdInline(para.join(" "))+"</p>"; para=[]; } };
  const closeUl=()=>{ if(inUl){ html+="</ul>"; inUl=false; } };
  for(let line of lines){
    // fenced code block ``` ... ```
    if(/^\s*```/.test(line)){
      if(inCode){ html+=`<pre><code>${esc(code.join("\n"))}</code></pre>`; code=[]; inCode=false; }
      else { flush();closeUl(); inCode=true; }
      continue;
    }
    if(inCode){ code.push(line); continue; }
    if(/^#{1,6}\s/.test(line)){ flush();closeUl(); const lv=line.match(/^#+/)[0].length;
      html+=`<h${lv}>${mdInline(line.replace(/^#+\s/,""))}</h${lv}>`; continue; }
    if(/^>\s?/.test(line)){ flush();closeUl(); html+=`<blockquote>${mdInline(line.replace(/^>\s?/,""))}</blockquote>`; continue; }
    // GitHub task-list checkbox: - [ ] / - [x]
    const cb=line.match(/^[-*]\s+\[([ xX])\]\s+(.*)$/);
    if(cb){ flush(); if(!inUl){html+="<ul class='md-tasks'>";inUl=true;}
      const done=cb[1].toLowerCase()==="x";
      html+=`<li class="md-task${done?' done':''}"><span class="cbx">${done?"☑":"☐"}</span>${mdInline(cb[2])}</li>`; continue; }
    if(/^[-*]\s/.test(line)){ flush(); if(!inUl){html+="<ul>";inUl=true;} html+=`<li>${mdInline(line.replace(/^[-*]\s/,""))}</li>`; continue; }
    if(!line.trim()){ flush();closeUl(); continue; }
    para.push(line);
  }
  if(inCode){ html+=`<pre><code>${esc(code.join("\n"))}</code></pre>`; }
  flush();closeUl(); return html;
}

// ── Document modal (real docs via /api/file) ──────────────────────────────────
function openImg(url){
  let lb=$("#imglb");
  if(!lb){ lb=el("div"); lb.id="imglb"; document.body.appendChild(lb);
    lb.style.cssText="position:fixed;inset:0;z-index:200;background:rgba(0,0,0,.88);display:none;align-items:center;justify-content:center;cursor:zoom-out;padding:32px";
    lb.onclick=()=>lb.style.display="none"; }
  lb.innerHTML=`<img src="${esc(url)}" style="max-width:96vw;max-height:92vh;object-fit:contain;border-radius:10px;box-shadow:0 20px 60px rgba(0,0,0,.6)">`;
  lb.style.display="flex";
}
async function openDoc(path){
  let modal=$("#docmodal");
  if(!modal){ modal=el("div"); modal.id="docmodal"; modal.className="pal"; document.body.appendChild(modal);
    modal.addEventListener("click",e=>{ if(e.target===modal) modal.classList.remove("open"); }); }
  modal.innerHTML=`<div class="pal-card" style="width:min(760px,94vw);max-height:84vh;display:flex;flex-direction:column">
    <div style="padding:16px 20px;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:12px">
      <div style="flex:1"><div class="exp-label" style="margin:0">Document</div>
      <div style="font-family:var(--mono);font-size:11px;color:var(--ink-3);margin-top:3px">${esc(path)}</div></div>
      <button class="btn sm" onclick="$('#docmodal').classList.remove('open')">Close</button></div>
    <div class="rd-body" id="docbody" style="overflow-y:auto;padding:22px 26px"><div class="empty"><div class="e-ic">◷</div><p>Loading…</p></div></div></div>`;
  modal.classList.add("open");
  let body="";
  if(LIVE){ try{ const r=await API.get("/api/file?path="+encodeURIComponent(path)); body=r&&r.ok?r.content:("# Not found\n\n"+(r&&r.error||"")); }catch(e){ body="# Error\n\n"+e.message; } }
  else body=`# ${path.split("/").pop().replace(/\.md$/,"")}\n\n> Preview mode — full document content loads when the cockpit is connected to the live vault server.\n\nThis modal renders the real markdown (PRD, design, plan, package) fetched from \`/api/file\` in production.`;
  const db=$("#docbody"); if(db) db.innerHTML=`<div class="md">${mdRender(body)}</div>`;
}
function openDocBySlug(slug){ const p=DATA.vault.pages[slug]; if(p) openDoc(p.bucket+"/"+slug+".md"); }

// ── Detail openers for must-try / projects ────────────────────────────────────
// Interventions that mean "adopt into an EXISTING project" rather than spin up a
// greenfield folder. Mirrors VALID_INTERVENTIONS in scripts/assess_source.py:
// everything except try-experiment routes into a project the owner already has.
const ADOPT_INTERVENTIONS = new Set([
  "upgrade-component","integrate-tool","add-validation","add-skill",
  "add-agent","add-subagent","add-orchestrator","introduce-loop"]);
function fitRoute(intv){ return ADOPT_INTERVENTIONS.has(intv) ? "adopt" : "launch"; }

// "Applies to" panel for the must-try drawer: reads the per-project fits the
// assessment computed and routes each one (adopt vs launch) by its intervention.
// Artifact-aware doc/impl pipeline buttons: the label reflects what already
// exists, so a prepared item never shows a misleading "Prepare docs".
function mtDocActions(x){
  const a=x.artifacts||{}; const has=k=>a[k]&&a[k].exists;
  const docsReady = has("prd")&&has("design")&&has("plan");
  const someDoc = has("prd")||has("design")||has("plan");
  const docBtn = docsReady
    ? `<button class="btn" onclick="openDoc('${esc((a.prd&&a.prd.path)||"")}')">✓ Docs ready · open</button>`
    : someDoc
      ? `<button class="btn primary" onclick="actPrepareDocs('${esc(x.slug)}',this)">⟳ Resume docs</button>`
      : `<button class="btn primary" onclick="actPrepareDocs('${esc(x.slug)}',this)">📄 Prepare docs</button>`;
  const implBtn = has("implementation")
    ? `<button class="btn" onclick="openDoc('${esc((a.implementation&&a.implementation.path)+"/README.md")}')">✓ Impl ready · open</button>`
    : `<button class="btn ${docsReady?"primary":""}" ${docsReady?"":'disabled title="Prepare docs first"'} onclick="actPrepareImpl('${esc(x.slug)}',this)">🛠 Prepare impl</button>`;
  // Master prompt: one copy-paste handoff to Claude Code. Available once the
  // item is routed — assessed with fits (adopt) or already launched (greenfield).
  const asm=DATA.assessments[x.slug];
  const routed=(asm&&asm.verdict&&(asm.verdict.fits||[]).length)||x.status==="launched";
  const mpBtn=routed?`<button class="btn" onclick="openMasterPrompt('${esc(x.slug)}')">📋 Master prompt</button>`:"";
  return `<div class="exp-actions">${docBtn}${implBtn}${mpBtn}</div>`;
}
// Owner override: pin this idea to a project the assessment missed (or
// under-scored). Adds an owner-assigned fit → Adopt/package/master-prompt all
// work for THAT project, and the override lands on the project's memory
// ledger so future assessments learn the owner's taste.
function mtAssignControl(slug, fits){
  const taken=new Set((fits||[]).map(f=>f.project));
  const opts=(DATA.projects||[]).map(p=>p.name).filter(n=>n&&!taken.has(n));
  if(!opts.length) return "";
  const ivs=["upgrade-component","integrate-tool","add-skill","add-validation","introduce-loop","try-experiment"];
  return `<div class="exp-actions" style="margin-top:10px;align-items:center;gap:6px">
      <select id="asg-p-${esc(slug)}" class="ck-input" style="width:auto;min-height:0;padding:6px 9px;font-size:12px">
        ${opts.map(o=>`<option value="${esc(o)}">${esc(o)}</option>`).join("")}</select>
      <select id="asg-i-${esc(slug)}" class="ck-input" style="width:auto;min-height:0;padding:6px 9px;font-size:12px">
        ${ivs.map(o=>`<option value="${esc(o)}">${esc(o)}</option>`).join("")}</select>
      <button class="btn sm" onclick="actAssignFit('${esc(slug)}',this)">＋ Assign</button>
      <span class="fit-detail" style="align-self:center">owner override — teaches future fits</span>
    </div>`;
}
async function actAssignFit(slug, btn){
  if(!LIVE){ toast("Assign (preview) — pins a fit when connected"); return; }
  const proj=($("#asg-p-"+slug)||{}).value, iv=($("#asg-i-"+slug)||{}).value||"upgrade-component";
  if(!proj){ toast("Pick a project",true); return; }
  btnBusy(btn,"Assigning…");
  const r=await API.post("/api/assign-fit",{slug,project:proj,intervention:iv});
  if(r.ok){ btnOk(btn,"✓"); toast("Pinned to "+proj+" — Adopt is now available; override recorded in "+proj+" memory"); await flashThen(reload); }
  else { btnDone(btn); toast("Assign failed: "+(r.error||""),true); }
}
function mtAppliesTo(x){
  const asm = DATA.assessments[x.slug];
  const fits = (asm && asm.verdict && asm.verdict.fits) ? asm.verdict.fits.slice() : [];
  fits.sort((a,b)=>(b.fit_score||0)-(a.fit_score||0));
  const docActions = mtDocActions(x);
  // Unassessed: you can't know greenfield-vs-adopt until fit is judged, so the
  // ONLY action is Assess. No "Launch" here — that's how an upgrade (e.g.
  // codegraph → adopt into xai) wrongly spawned a junk directory (ADR-0002).
  // The owner CAN bypass with an explicit assign (his call beats the rubric).
  if(!fits.length){
    const assessing = (window._assessSlug===x.slug);
    return `<div class="exp-label">Applies to</div>
      <div class="fit-detail">Not assessed yet — assess fit first. Most ideas <b>upgrade an existing project</b>; only assess can tell whether this is greenfield.</div>
      <div class="exp-actions" style="margin-top:8px">
        <button class="btn primary" ${assessing?"disabled":""} onclick="actAssess('${esc(x.slug)}',this)">${assessing?'<span class="spinner"></span>Assessing…':"⚡ Assess project fit"}</button>
      </div>
      ${mtAssignControl(x.slug, fits)}
      <div class="exp-label" style="margin-top:16px">Document pipeline</div>
      ${docActions}`;
  }
  // Assessed: route per fit. Adopt-interventions get an "Adopt →" into that
  // project. try-experiment / rejected fits get NO per-row launch (launching is
  // not project-specific). A single greenfield Launch appears below ONLY if no
  // project is a real adopt target.
  const hasAdopt = fits.some(f=>(f.fit_score||0)>=10 && fitRoute(f.intervention)==="adopt");
  const rows = fits.map(f=>{
    const reject = (f.fit_score||0) < 10;
    const action = (!reject && fitRoute(f.intervention)==="adopt")
      ? `<button class="btn primary sm" onclick="actPrepareTask('${esc(x.slug)}','${esc(f.project)}',this)">Adopt →</button>`
      : `<span class="chip">${reject?"— skip":"experiment"}</span>`;
    return `<div class="row" style="grid-template-columns:1fr auto auto;align-items:center;gap:8px;margin-bottom:8px">
        <div style="min-width:0">
          <b style="color:var(--accent-2)">${esc(f.project)}</b>
          <span class="kind-badge" style="margin-left:6px">${esc(f.intervention||"—")}</span>
          ${f.owner_assigned?'<span class="chip good" style="margin-left:6px;height:18px">owner</span>':""}
          <div class="fit-detail" style="margin-top:2px">${esc(f.why||"")}</div>
        </div>
        <span class="pct" style="color:${ringColor(f.fit_score||0)}">${f.fit_score||0}</span>
        ${action}
      </div>`;
  }).join("");
  // Greenfield only when nothing adopts it.
  const greenfield = hasAdopt ? "" : `<div class="exp-actions" style="margin-bottom:14px">
      <button class="btn" onclick="actLaunchProject('${esc(x.slug)}',this)">🚀 Launch new project</button>
      <span class="fit-detail" style="align-self:center">No existing project adopts this — greenfield is the fit.</span>
    </div>`;
  return `<div class="exp-label">Applies to <span style="color:var(--ink-3);font-weight:400">· project fit (${fits.length})${hasAdopt?" · upgrade":" · greenfield"}</span></div>
    <div style="margin-bottom:14px">${rows}</div>
    ${mtAssignControl(x.slug, fits)}
    ${greenfield}
    <div class="exp-label" style="margin-top:14px">Document pipeline</div>
    ${docActions}`;
}
// Must-try drawer is state-driven: openMustTry only records what's open, then
// renderReader() rebuilds the panel from FRESH DATA on every render. So any
// action (prepare docs/impl, adopt, launch) that calls reload()→render()
// re-paints the drawer with the new artifact/status — live, everywhere.
function openMustTry(x){
  STATE.view="musttry";
  STATE.reader={mode:"musttry",slug:x.slug,page:null};
  render();
}
function mustTryReaderHtml(x){
  const a=x.artifacts||{}; const files=["prd","design","plan","implementation"];
  const ready=files.filter(k=>a[k]&&a[k].exists).length;
  return `
   <div class="rd-hero gradient" style="background:${typeOf(guessType(x.title)).g}"><div class="rd-title-over">${esc(x.title)}</div></div>
   <div class="rd-body">
     <div class="rd-crumb">Must-try<span>/</span><b>${esc(x.priority||"P?")}</b><span>/</span><span class="chip ${statusChip(x.status)}">${esc(x.status)}</span></div>
     ${sourceLinks(x.sources)}
     <div class="exp-grid" style="grid-template-columns:1fr">
       <div>
         <div class="exp-label">Status</div>
         <div class="bars" style="margin-bottom:18px">
           ${statBar("Score",parseInt(x.score)||0)}
           ${statBar("Mac fit",parseInt(x.mac_fit)||0)}
           ${statBar("Artifacts",ready,4,"var(--accent)")}
         </div>
         <div class="exp-label">Artifacts <span style="color:var(--ink-3);font-weight:400">· ${ready}/4 ready</span></div>
         <div style="display:flex;flex-direction:column;gap:6px;margin-bottom:16px">
         ${files.map(k=>{ const f=a[k]||{};
            // implementation is a scaffold FOLDER, not a .md — open its README.md.
            const isDir = k==="implementation";
            const openPath = isDir ? (f.path+"/README.md") : f.path;
            const label = isDir ? "implementation/ (README.md)" : (k+".md");
            return `<div class="row" style="grid-template-columns:auto 1fr auto;cursor:${f.exists?'pointer':'default'}" ${f.exists?`onclick="openDoc('${esc(openPath)}')"`:""}>
            <span style="color:${f.exists?'var(--green)':'var(--ink-3)'}">${f.exists?'✓':'○'}</span>
            <span style="font-family:var(--mono);font-size:11.5px;color:var(--ink-2);overflow:hidden;text-overflow:ellipsis">${esc(label)}</span>
            <span class="chip ${f.exists?'good':''}">${f.exists?'ready':'missing'}</span></div>`; }).join("")}
         </div>
         ${mtAppliesTo(x)}
         <div id="launch-out" style="margin-top:10px"></div>
       </div>
     </div>
   </div>`;
}
// ── Project → upgrade-task mapping ───────────────────────────────────────────
// A project is "upgraded" (not launched) by the assessed ideas that fit it.
// A task fits a project if its top_project matches OR any of its per-project
// fits names it. Returns enriched task objects sorted best-fit first.
function tasksForProject(name){
  const arr = Array.isArray(DATA.tasks)?DATA.tasks:[];
  const scoreFor = t => {
    if(Array.isArray(t.fits)){ const f=t.fits.find(x=>x.project===name); if(f) return f.fit_score||0; }
    return t.top_project===name ? (t.owner_relevance||0) : -1;
  };
  return arr
    .map(t=>({t, fit: scoreFor(t)}))
    .filter(o=>o.fit>=0 || o.t.top_project===name)
    .map(o=>{ const f=Array.isArray(o.t.fits)?o.t.fits.find(x=>x.project===name):null;
      return Object.assign({}, o.t, {_fit: f?f.fit_score:(o.t.owner_relevance||0), _intv: f?f.intervention:(o.t.intervention||o.t.top_intervention||"—")}); })
    .sort((a,b)=>(b._fit||0)-(a._fit||0));
}

// ── Project detail modal (popup) ─────────────────────────────────────────────
// Click a project → popup: profile + stats + the ideas that upgrade it.
// Click an idea → jump to its detail page/drawer to study and implement.
function openProject(p){ STATE._projModal=p.name; renderProjectModal(); }
function closeModal(){ STATE._projModal=null; const m=$("#modal"); if(m) m.style.display="none"; }
function projTaskRowsHtml(name){
  const tasks = tasksForProject(name);
  if(!tasks.length) return `<div class="fit-detail" style="padding:10px 0">No ideas fit this project yet. New high-fit bookmarks will appear here as they're assessed.</div>`;
  return tasks.map(t=>{
    const src = t.source_slug || (t.slug||"").replace(/^task-/,"");
    const title = t.title || src.replace(/-/g," ");
    const st = (t.status||"open");
    return `<div class="prow" onclick="openIdeaFromModal('${esc(t.slug)}')">
      <div style="min-width:0">
        <div class="pr-title">${esc(title)}</div>
        <div class="pr-sub"><span class="kind-badge">${esc(t._intv)}</span><span class="chip ${statusChip(st)}" style="height:18px">${esc(st)}</span></div>
      </div>
      <span class="pct" style="color:${ringColor(t._fit||0)}">${t._fit||0}</span>
      <span class="pr-go">→</span>
    </div>`;
  }).join("");
}
function renderProjectModal(){
  const name = STATE._projModal; if(!name) return;
  const p = (DATA.projects||[]).find(x=>x.name===name); if(!p){ closeModal(); return; }
  let m=$("#modal");
  if(!m){ m=el("div"); m.id="modal"; document.body.appendChild(m); m.onclick=(e)=>{ if(e.target===m) closeModal(); }; }
  const tasks = tasksForProject(name);
  const byStatus = {}; tasks.forEach(t=>{ const s=(t.status||"open"); byStatus[s]=(byStatus[s]||0)+1; });
  const statChip=(n,l)=>`<div class="pmstat"><div class="pms-v">${n}</div><div class="pms-l">${l}</div></div>`;
  const signals=[["has_ui","🎨 ui"],["has_agents","🤖 agents"],["has_skills","⚙ skills"],["has_loops","🔁 loops"],["has_tests","✓ tests"]]
    .filter(([k])=>p[k]).map(([,l])=>`<span class="chip">${l}</span>`).join("")||'<span class="chip">none detected</span>';
  const surfaces=(p.surfaces||[]).length?`<div class="exp-label" style="margin-top:16px">UI surfaces</div>
    <div class="badges">${(p.surfaces||[]).map(s=>`<span class="chip">${esc(s)}/</span>`).join("")}</div>`:"";
  m.innerHTML = `<div class="modal-card">
    <div class="mc-head">
      <div><div class="mc-title">${esc(p.name)}</div>
        <div class="mc-stack">${(p.stack||[]).map(s=>`<span>${esc(s)}</span>`).join(" · ")||esc((p.languages||[]).join(" · "))}</div></div>
      <button class="mc-x" onclick="closeModal()">✕</button>
    </div>
    <div class="mc-body">
      <p class="mc-purpose">${esc(p.purpose||"(no purpose set)")}</p>
      <div class="pmstats">
        ${statChip(tasks.length,"upgrade ideas")}
        ${statChip(byStatus.open||0,"open")}
        ${statChip(byStatus.prepared||0,"prepared")}
        ${statChip(byStatus.adopted||0,"adopted")}
      </div>
      ${(p.current_needs||[]).length?`<div class="exp-label" style="margin-top:18px">Current needs</div>
        <div class="needs">${(p.current_needs||[]).map(n=>`<div class="need">${esc(n)}</div>`).join("")}</div>`:""}
      ${surfaces}
      <div class="exp-label" style="margin-top:16px">Signals</div>
      <div class="badges">${signals}</div>
      <div class="exp-label" style="margin-top:20px">Ideas that upgrade this project <span style="color:var(--ink-3);font-weight:400">· ${tasks.length}</span></div>
      <div class="prows">${projTaskRowsHtml(name)}</div>
    </div>
  </div>`;
  m.style.display="flex";
}
// Idea row click → always land on a studyable detail, in priority order:
//   1) live must-try drawer (artifacts + adopt/launch actions)
//   2) the source knowledge page (if indexed)
//   3) the task's own package .md (fits table + recommendation) — always exists
// Tweet-id sources have no readable page slug, so tier 3 is the reliable floor.
function openIdeaFromModal(taskKey){
  const arr=Array.isArray(DATA.tasks)?DATA.tasks:[];
  const t=arr.find(x=>x.slug===taskKey)||{};
  const src=t.source_slug||(taskKey||"").replace(/^task-/,"");
  closeModal();
  const mt=(DATA.mustTry&&DATA.mustTry.items||[]).find(x=>x.slug===src);
  if(mt){ gotoMustTry(src); return; }
  const page=DATA.vault&&DATA.vault.pages&&DATA.vault.pages[src];
  if(page){ STATE.view="knowledge"; STATE.reader={mode:"page",page}; openPage(page); return; }
  openDoc(t.path||("tasks/"+taskKey+".md"));
}

// ── Pipeline run (owner-triggered) — GLOBAL persistent status ──────────────────
// A single global poller + a fixed top-bar banner that survives view switches AND
// page reloads (state lives server-side at /api/run-status). The Run button just
// kicks it off; the banner is the source of truth for "is it working?".
let _pipePoll=null, _pipeStartedAt=0;
function pipeBanner(show, text, bad){
  let b=$("#pipeBanner");
  if(!show){ if(b) b.remove(); return; }
  if(!b){ b=el("div"); b.id="pipeBanner"; document.body.appendChild(b); }
  b.className="pipe-banner"+(bad?" bad":"");
  b.innerHTML=`${bad?"":'<span class="spinner"></span>'}<span>${esc(text)}</span>`;
}
// Generic operation banner — fixed, bottom-center, survives drawer re-renders.
// state: 'busy' | 'ok' | 'bad' | '' (hide). Every long action drives this so the
// owner always sees what's happening and when it finishes.
let _opTimer=null;
function opBanner(text, state){
  let b=$("#opBanner");
  if(!text){ if(b) b.remove(); return; }
  if(!b){ b=el("div"); b.id="opBanner"; document.body.appendChild(b); }
  b.className="pipe-banner op"+(state==="bad"?" bad":"")+(state==="ok"?" ok":"");
  const lead = state==="busy"?'<span class="spinner"></span>':state==="ok"?'<span class="op-ic">✓</span>':state==="bad"?'<span class="op-ic">⚠</span>':"";
  b.innerHTML=`${lead}<span>${esc(text)}</span>`;
  if(_opTimer){ clearTimeout(_opTimer); _opTimer=null; }
  if(state==="ok"||state==="bad"){ _opTimer=setTimeout(()=>opBanner(""), state==="ok"?2600:5000); }
}
// Owner-triggered single-item assessment, with live progress.
let _assessPoll=null;
async function actAssess(slug, btn){
  if(!LIVE){ toast("Assess (preview) — runs project-fit when connected"); return; }
  window._assessSlug=slug; btnBusy(btn,"Assessing…");
  opBanner("Assessing project fit for “"+slug+"”… ~2–3 min (reading each project)","busy");
  let r; try{ r=await API.post("/api/assess",{slug}); }catch(e){ r={ok:false,error:String(e)}; }
  if(!r.ok){ window._assessSlug=null; btnDone(btn); opBanner("Assess failed: "+(r.error||""),"bad"); return; }
  if(_assessPoll) clearInterval(_assessPoll);
  _assessPoll=setInterval(async()=>{
    let st; try{ st=await API.get("/api/assess-status"); }catch(e){ return; }
    if(!st||st.running) return;
    clearInterval(_assessPoll); _assessPoll=null; window._assessSlug=null;
    if(st.ok){ opBanner("Assessment ready — project fits updated","ok"); await reload(); }
    else { opBanner("Assess failed: "+(st.error||"unknown"),"bad"); }
  }, 2500);
}
async function pollPipeOnce(){
  let st; try{ st=await API.get("/api/run-status"); }catch(e){ return; }
  if(!st) return;
  if(st.running){
    if(!_pipeStartedAt) _pipeStartedAt=Date.now();
    const mins=Math.floor((Date.now()-_pipeStartedAt)/60000), secs=Math.floor(((Date.now()-_pipeStartedAt)%60000)/1000);
    pipeBanner(true, `Pipeline running — ingest → score → assess · ${mins}m ${secs}s`);
    if(!_pipePoll) _pipePoll=setInterval(pollPipeOnce, 4000);
  } else {
    clearInterval(_pipePoll); _pipePoll=null;
    const wasRunning=_pipeStartedAt>0; _pipeStartedAt=0;
    if(wasRunning){
      pipeBanner(true, st.ok?"Pipeline complete ✓ — vault refreshed":"Pipeline finished with errors", !st.ok);
      if(st.ok){ await reload(); }
      setTimeout(()=>pipeBanner(false), st.ok?4000:8000);
      toast(st.ok?"Pipeline done ✓":"Pipeline errored — check logs", !st.ok);
    } else { pipeBanner(false); }
  }
}
async function actRunPipeline(btn){
  if(!LIVE){ toast("Run pipeline (preview) — ingests + scores + assesses when connected"); return; }
  const r=await API.post("/api/run-pipeline",{count:25});
  if(!r.ok){ toast("Run failed: "+(r.error||""),true); return; }
  _pipeStartedAt=Date.now();
  toast("Pipeline started — runs ~2–5 min. Watch the banner; you can navigate away.");
  pollPipeOnce();   // immediately show banner + start global poll
}

// ── Write actions (preserved API contract) ────────────────────────────────────
async function actPromote(it, btn){
  if(!LIVE){ toast("Promoted (preview): "+(it.mustTrySlug||"")); DATA.inbox.must_try.push({slug:it.mustTrySlug}); render(); return; }
  btnBusy(btn,"Promoting…"); toast("Promoting to must-try…");
  const r=await API.post("/api/must-try",{item:it});
  if(r.ok){ btnOk(btn,"✓ Promoted"); toast("Promoted: "+(r.slug||"")); await flashThen(reload); } else { btnDone(btn); toast("Promote failed: "+(r.error||""),true); }
}
async function actPrepareDocs(slug, btn){
  if(!LIVE){ toast("Prepare docs (preview) — runs PRD→Design→Plan when connected"); return; }
  btnBusy(btn,"Drafting… ~30s"); opBanner("Drafting PRD → Design → Plan for “"+slug+"”… ~30s","busy");
  const r=await API.post("/api/prepare-docs",{slug});
  if(r.ok){ btnOk(btn,"✓ Docs ready"); opBanner("Docs ready for “"+slug+"”","ok"); await flashThen(reload); } else { btnDone(btn); opBanner("Prepare docs failed: "+(r.error||""),"bad"); }
}
async function actPrepareImpl(slug, btn){
  if(!LIVE){ toast("Prepare implementation (preview) — shell stays disabled"); return; }
  btnBusy(btn,"Scaffolding…"); opBanner("Scaffolding implementation for “"+slug+"”…","busy");
  const r=await API.post("/api/prepare-implementation",{slug});
  if(r.ok){ btnOk(btn,"✓ Scaffolded"); opBanner("Implementation scaffolded for “"+slug+"”","ok"); await flashThen(reload); } else { btnDone(btn); opBanner("Prepare impl failed: "+(r.error||""),"bad"); }
}
async function actPrepareTask(slug, project, btn){
  if(!LIVE){ toast("Prepare task (preview) — generates an adoption package via Opus (~30s)"); return; }
  btnBusy(btn,"Generating… ~30s"); opBanner("Generating adoption package"+(project?(" for "+project):"")+" (Opus)… ~30s","busy");
  const r=await API.post("/api/prepare-task",project?{slug,project}:{slug});
  if(r.ok){ btnOk(btn,"✓ Package ready"); opBanner("Adoption package ready"+(project?(" for "+project):""),"ok"); await flashThen(reload); if(r.prompt) _lastPrompt=r.prompt; openMasterPrompt(slug, project||r.project); }
  else { btnDone(btn); opBanner("Prepare task failed: "+(r.error||""),"bad"); }
}
// Hold the ✓ pulse briefly so it's perceptible before the panel repaints.
function flashThen(fn){ return new Promise(res=>setTimeout(async()=>{ await fn(); res(); },520)); }
let _lastLaunchCmd="";
async function actLaunchProject(slug, btn){
  if(!LIVE){ toast("Launch project (preview) — creates ~/projects/<slug>/ with docs+git+scoped perms"); return; }
  btnBusy(btn,"Launching… ~60s"); opBanner("Launching project “"+slug+"” (docs + git + scaffold)… ~60s","busy");
  const r=await API.post("/api/launch-project",{slug});
  const out=$("#launch-out");
  if(r.ok){
    _lastLaunchCmd=r.open_command||"";
    if(navigator.clipboard&&_lastLaunchCmd) navigator.clipboard.writeText(_lastLaunchCmd);
    opBanner("Project launched → "+(r.project_path||""),"ok");
    const sk=r.seeded_skills||[], lp=r.seeded_loops||[];
    const seedRow=(sk.length||lp.length)?`<div class="exp-label">Pre-wired</div>
      <div style="display:flex;flex-wrap:wrap;gap:5px;margin-bottom:10px">
        ${sk.map(s=>`<span class="chip">⚙ ${esc(s)}</span>`).join("")}
        ${lp.map(s=>`<span class="chip">🔁 ${esc(s)}</span>`).join("")}</div>`:"";
    if(out) out.innerHTML=`
      <div class="exp-label">Project ready ${r.git_initialized?"· git ✓":""} ${r.language?("· "+esc(r.language)):""}</div>
      <div class="row" style="grid-template-columns:1fr auto;align-items:center;margin-bottom:6px">
        <span style="font-family:var(--mono);font-size:11px;color:var(--ink-2);overflow:hidden;text-overflow:ellipsis">${esc(r.project_path||"")}</span>
        <span class="chip good">scaffolded</span></div>
      ${seedRow}
      <div class="exp-label">Open in Claude (copied)</div>
      <div class="row" style="grid-template-columns:1fr auto;align-items:center">
        <code style="font-size:11px;color:var(--accent);overflow:hidden;text-overflow:ellipsis">${esc(r.open_command||"")}</code>
        <button class="btn" onclick="copyLaunchCmd()">Copy</button></div>
      <div class="exp-actions" style="margin-top:8px">
        <button class="btn primary" onclick="openMasterPrompt('${esc(slug)}')">📋 Master prompt</button>
        <span class="fit-detail" style="align-self:center">one paste = scaffold docs + build order + rules</span></div>`;
    openMasterPrompt(slug);
  } else { btnDone(btn); opBanner("Launch failed: "+(r.error||""),"bad"); if(out) out.innerHTML=`<div class="chip" style="color:var(--hot)">${esc(r.error||"failed")}</div>`; }
}
function copyLaunchCmd(){ if(_lastLaunchCmd&&navigator.clipboard){ navigator.clipboard.writeText(_lastLaunchCmd); toast("Command copied"); } else toast("Launch a project first"); }
async function actTaskFeedback(slug, outcome, project){
  if(!LIVE){ toast("Feedback (preview): "+outcome+" → "+slug); return; }
  toast("Recording: "+outcome+"…");
  const r=await API.post("/api/task-feedback",{slug,outcome,project});
  if(r.ok){ toast("Recorded "+outcome+" — assessments will learn"); await reload(); }
  else toast("Feedback failed: "+(r.error||""),true);
}
function prepareFromHero(slug, project){ STATE.view="tasks"; render(); actPrepareTask(slug, project); }
function copyPrompt(){ if(_lastPrompt&&navigator.clipboard){ navigator.clipboard.writeText(_lastPrompt); toast("Prompt copied"); } else toast("Prepare a task first"); }

// ── Check-in view (ADR-0003: the loop asks, the owner answers) ───────────────
// Answers persist server-side in checkins/_checkins.json — restarting the
// local server or opening a new session never loses history. The view only
// holds an in-progress draft.
function ckFetch(force){
  const ck=STATE.ck;
  if(!LIVE || ck.loading || (ck.data && !force)) return;
  ck.loading=true;
  API.get("/api/checkin").then(r=>{ ck.loading=false; if(r&&r.ok) ck.data=r; render(); })
    .catch(()=>{ ck.loading=false; render(); });
}
function ckSetDraft(id,val){ STATE.ck.draft[id]=val; }
function ckChoice(id,val){ STATE.ck.draft[id]=val; render(); }
function ckQuestionHtml(q){
  const draft=STATE.ck.draft[q.id]??"";
  const tag = q.topic==="project" ? `<span class="kind-badge">${esc(q.project)}</span>`
            : q.topic==="followup" ? `<span class="kind-badge">follow-up</span>`
            : q.topic==="backlog" ? `<span class="kind-badge">backlog</span>` : "";
  let input;
  if(q.kind==="choice"){
    input=`<div class="ck-choices">${(q.choices||[]).map(c=>
      `<button class="btn sm${draft===c?" primary":""}" onclick="ckChoice('${esc(q.id)}','${esc(c)}')">${esc(c.replace(/_/g," "))}</button>`).join("")}</div>`;
  }else{
    input=`<textarea class="ck-input" rows="2" placeholder="…"
      oninput="ckSetDraft('${esc(q.id)}',this.value)">${esc(draft)}</textarea>`;
  }
  return `<div class="ck-q"><div class="ck-qt">${esc(q.question)} ${tag}</div>${input}</div>`;
}
async function actCheckinSubmit(btn){
  const ck=STATE.ck, data=ck.data; if(!data) return;
  const answers=(data.questions||[])
    .filter(q=>(ck.draft[q.id]||"").trim())
    .map(q=>({id:q.id,topic:q.topic,kind:q.kind,project:q.project,slug:q.slug,
              question:q.question,answer:ck.draft[q.id].trim()}));
  if(!answers.length){ toast("Answer at least one question",true); return; }
  btnBusy(btn,"Saving…");
  const r=await API.post("/api/checkin",{answers});
  if(r.ok){
    btnOk(btn,"✓ Saved");
    ck.draft={}; ck.editing=false;
    const b=r.bridges||{};
    toast("Check-in saved — "+(b.user_state?"pipeline biased, ":"")+(b.projects&&b.projects.length?("memory: "+b.projects.join(", ")):"history updated"));
    ckFetch(true);
    actRerank(null,true);  // state is freshest right now → recompute top picks
  } else { btnDone(btn); toast("Save failed: "+(r.error||""),true); }
}
async function actWeeklyDigest(btn,force){
  if(!LIVE){ toast("Weekly digest (preview) — generates when connected"); return; }
  btnBusy(btn,"Digesting… ~30s"); opBanner("Synthesizing weekly digest from your check-in history…","busy");
  const r=await API.post("/api/checkin/digest",force?{force:true}:{});
  if(r.ok){ btnDone(btn); opBanner(r.cached?"This week's digest already exists — opening":"Weekly digest ready","ok"); openDoc(r.path); ckFetch(true); }
  else { btnDone(btn); opBanner("Digest failed: "+(r.error||""),"bad"); }
}
// "Top picks for you now" — the re-ranked backlog (ADR-0003 item 3). Cached in
// tasks/_rerank.json; recomputed automatically right after a check-in is saved.
let _rerank=null, _reranking=false;
async function rerankFetch(){
  if(!LIVE||_rerank!==null) return;
  try{ const r=await API.get("/api/rerank"); _rerank=(r&&r.ok&&r.rerank)?r.rerank:false; }catch(e){ _rerank=false; }
  render();
}
async function actRerank(btn, silent){
  if(!LIVE){ toast("Re-rank (preview) — scores backlog against your week when connected"); return; }
  if(_reranking) return;
  _reranking=true; if(btn) btnBusy(btn,"Ranking… ~20s");
  if(!silent) opBanner("Re-ranking backlog against your week…","busy");
  let r; try{ r=await API.post("/api/rerank",{top:5}); }catch(e){ r={ok:false,error:String(e)}; }
  _reranking=false; if(btn) btnDone(btn);
  if(r.ok){ _rerank=r; if(!silent) opBanner("Top picks updated","ok"); render(); }
  else if(!silent) opBanner("Re-rank failed: "+(r.error||""),"bad");
}
function ckTopPicksHtml(){
  if(_rerank===null) return `<div class="fit-detail" style="padding:8px 0">Loading picks…</div>`;
  if(!_rerank||!(_rerank.items||[]).length)
    return `<div class="fit-detail" style="padding:8px 0">No picks yet — save a check-in and the backlog gets re-ranked against your week.</div>`;
  return _rerank.items.map(i=>{
    const t=(DATA.tasks||[]).find(x=>x.slug===i.slug);
    const title=(t&&t.title)||prettySlug((i.slug||"").replace(/^task-/,""));
    return `
    <div class="row" style="grid-template-columns:auto 1fr auto;align-items:center;gap:10px;cursor:pointer"
         onclick="STATE.view='tasks';STATE.open='tk-${esc(i.slug)}';render()">
      <span class="pct" style="color:${ringColor(i.score||0)}">${Math.round(i.score||0)}</span>
      <div style="min-width:0">
        <div class="pr-title">${esc(title)}</div>
        <div class="fit-detail" style="margin-top:2px">${esc(i.why_now||"")}</div>
      </div>
      <span class="kind-badge">${esc(i.project||"?")}</span>
    </div>`;}).join("");
}
function ckHistoryHtml(hist, today){
  const past=(hist||[]).filter(h=>h.date!==today);
  if(!past.length) return `<div class="fit-detail" style="padding:8px 0">No history yet — your answers accumulate here day by day (stored on disk, never lost on restart).</div>`;
  return past.map(h=>{
    const open=STATE.ck.histOpen===h.date;
    const rows=open?(h.answers||[]).map(a=>
      `<div class="ck-hrow"><div class="ck-hq">${esc(a.question||a.id)}</div><div class="ck-ha">${esc(a.answer)}</div></div>`).join(""):"";
    return `<div class="row" style="grid-template-columns:1fr;cursor:pointer" onclick="STATE.ck.histOpen=STATE.ck.histOpen==='${esc(h.date)}'?null:'${esc(h.date)}';render()">
      <div style="display:flex;align-items:center;gap:10px">
        <b style="font-family:var(--mono);font-size:12px;color:var(--accent-2)">${esc(h.date)}</b>
        <span class="chip">${(h.answers||[]).length} answers</span>
        <span style="color:var(--ink-3);font-size:11px;margin-left:auto">${open?"▾":"▸"}</span>
      </div>${rows?`<div style="margin-top:8px" onclick="event.stopPropagation()">${rows}</div>`:""}</div>`;
  }).join("");
}
function viewCheckin(m){
  m.appendChild(headEl("🜚","Daily check-in",
    "The loop asks, you answer — answers bias scoring, feed project memory, and close adoption feedback. History is on disk: nothing is lost between sessions.",""));
  if(!LIVE){
    m.appendChild(el("div","empty",`<div class="e-ic">📡</div><p>Preview mode — connect the live cockpit server to check in.</p>`));
    return;
  }
  const ck=STATE.ck;
  ckFetch();
  if(!ck.data){ m.appendChild(el("div","empty",`<div class="e-ic">◷</div><p>Loading questions…</p>`)); return; }
  const d=ck.data;
  const answeredToday=!!d.answered && !ck.editing;

  // status strip: streak + digest
  const strip=el("div","ck-strip");
  strip.innerHTML=`
    <span class="chip ${d.streak>0?"good":""}">🔥 streak ${d.streak||0}d</span>
    <span class="chip">${(d.history||[]).length} check-in(s) on record</span>
    <span class="spacer"></span>
    ${d.latest_digest?`<button class="btn sm" onclick="openDoc('${esc(d.latest_digest)}')">📰 Latest digest</button>`:""}
    <button class="btn sm" onclick="actWeeklyDigest(this${d.latest_digest?",true":""})">${d.latest_digest?"⟳ Regenerate digest":"📰 Generate weekly digest"}</button>`;
  m.appendChild(strip);

  const card=el("div","ck-card");
  if(answeredToday){
    const rows=(d.answered.answers||[]).map(a=>
      `<div class="ck-hrow"><div class="ck-hq">${esc(a.question||a.id)}</div><div class="ck-ha">${esc(a.answer)}</div></div>`).join("");
    card.innerHTML=`<div class="exp-label">Today · ${esc(d.date)} <span class="chip good" style="margin-left:8px">✓ checked in</span></div>
      ${rows}
      <div class="exp-actions" style="margin-top:12px">
        <button class="btn" onclick="STATE.ck.editing=true;(STATE.ck.data.answered.answers||[]).forEach(a=>STATE.ck.draft[a.id]=a.answer);render()">✎ Edit answers</button>
      </div>`;
  }else{
    card.innerHTML=`<div class="exp-label">Today · ${esc(d.date)} <span style="color:var(--ink-3);font-weight:400">· answer what's relevant, skip the rest</span></div>
      ${(d.questions||[]).map(ckQuestionHtml).join("")}
      <div class="exp-actions" style="margin-top:6px">
        <button class="btn primary" onclick="actCheckinSubmit(this)">Save check-in</button>
        ${ck.editing?`<button class="btn" onclick="STATE.ck.editing=false;STATE.ck.draft={};render()">Cancel</button>`:""}
      </div>`;
  }
  m.appendChild(card);

  // Top picks: the backlog re-ranked against this week's answers.
  rerankFetch();
  const picks=el("div");
  picks.innerHTML=`<div class="exp-label" style="margin-top:18px;display:flex;align-items:center;gap:8px">Top picks for you now
      <span style="color:var(--ink-3);font-weight:400">· backlog × your week${_rerank&&_rerank.generated_at?(" · "+esc(_rerank.generated_at.slice(0,16).replace("T"," "))):""}</span>
      <button class="btn sm" style="margin-left:auto" onclick="actRerank(this)">${_reranking?'<span class="spinner"></span>Ranking…':"⟳ Re-rank"}</button></div>
    ${ckTopPicksHtml()}`;
  m.appendChild(picks);

  const hist=el("div");
  hist.innerHTML=`<div class="exp-label" style="margin-top:18px">History <span style="color:var(--ink-3);font-weight:400">· checkins/_checkins.json · click a day</span></div>`;
  const list=el("div"); list.innerHTML=ckHistoryHtml(d.history,d.date);
  hist.appendChild(list);
  m.appendChild(hist);
  setStagger(m);
}

// ── Master prompt (copyable handoff to Claude Code) ───────────────────────────
let _masterPrompt="";
async function openMasterPrompt(slug, project){
  if(!LIVE){ toast("Master prompt (preview) — assembles all generated docs when connected"); return; }
  opBanner("Assembling master prompt…","busy");
  let r; try{ r=await API.get("/api/master-prompt?slug="+encodeURIComponent(slug)+(project?("&project="+encodeURIComponent(project)):"")); }
  catch(e){ r={ok:false,error:String(e)}; }
  if(!r.ok){ opBanner("Master prompt failed: "+(r.error||""),"bad"); return; }
  opBanner("");
  _masterPrompt=r.prompt||"";
  let modal=$("#mpmodal");
  if(!modal){ modal=el("div"); modal.id="mpmodal"; modal.className="pal"; document.body.appendChild(modal);
    modal.addEventListener("click",e=>{ if(e.target===modal) modal.classList.remove("open"); }); }
  modal.innerHTML=`<div class="pal-card" style="width:min(820px,94vw);max-height:86vh;display:flex;flex-direction:column">
    <div style="padding:16px 20px;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:12px">
      <div style="flex:1">
        <div class="exp-label" style="margin:0">Master prompt · ${esc(r.mode)} → ${esc(r.project||"")}</div>
        <div style="font-family:var(--mono);font-size:11px;color:var(--ink-3);margin-top:3px">${esc(r.path||"")} · paste into Claude Code at ${esc(r.project_path||"")}</div>
      </div>
      <button class="btn primary" onclick="copyMasterPrompt(this)">📋 Copy prompt</button>
      <button class="btn sm" onclick="$('#mpmodal').classList.remove('open')">Close</button></div>
    <pre class="mp-body">${esc(r.prompt||"")}</pre>`;
  modal.classList.add("open");
}
function copyMasterPrompt(btn){
  if(!_masterPrompt){ toast("Nothing to copy",true); return; }
  if(navigator.clipboard){ navigator.clipboard.writeText(_masterPrompt).then(()=>{ if(btn){btn.textContent="✓ Copied";setTimeout(()=>btn.textContent="📋 Copy prompt",1800);} toast("Master prompt copied — paste into Claude Code"); }); }
  else toast("Clipboard unavailable — select the text manually",true);
}

// ── Command palette ───────────────────────────────────────────────────────────
function openPalette(){
  let modal=$("#palette");
  if(!modal){ modal=el("div"); modal.id="palette"; modal.className="pal"; document.body.appendChild(modal);
    modal.addEventListener("click",e=>{ if(e.target===modal) closePalette(); }); }
  modal.innerHTML=`<div class="pal-card">
    <input id="palq" placeholder="Search tasks, pages, trends…" autocomplete="off">
    <div class="pal-list" id="pallist"></div>
    <div class="pal-foot"><span>↑↓ navigate</span><span>↵ open</span><span>esc close</span></div></div>`;
  modal.classList.add("open");
  const inp=$("#palq"); inp.focus();
  let sel=0, cur=[];
  const idx=paletteIndex();
  function run(q){
    q=(q||"").trim().toLowerCase();
    const items = q? idx.filter(x=>x._s.includes(q)) : idx;
    // group: Tasks | Wiki Pages | Bookmarks
    const groups=[["Tasks","task"],["Wiki Pages","page"],["Bookmarks","bookmark"],["Trends","trend"]];
    cur=[];
    let html="";
    groups.forEach(([label,kind])=>{
      const g=items.filter(x=>x.kind===kind).slice(0,6);
      if(!g.length) return;
      html+=`<div class="pal-sec">${label}</div>`;
      g.forEach(x=>{ const i=cur.length; cur.push(x);
        html+=`<div class="pal-row${i===sel?" on":""}" data-i="${i}">
          ${x.img?`<div class="pchip" style="background-image:url('${esc(x.img)}')"></div>`:`<div class="pchip" style="background:${typeOf(x.t).g}">${typeOf(x.t).e}</div>`}
          <span class="pl">${esc(x.label)}</span><span class="pk">${esc(x.meta||"")}</span></div>`; });
    });
    const l=$("#pallist"); l.innerHTML=html||`<div class="pal-empty">No matches</div>`;
    $$(".pal-row",l).forEach(r=>r.onclick=()=>{ cur[+r.dataset.i].go(); closePalette(); });
  }
  inp.oninput=e=>{ sel=0; run(e.target.value); };
  inp.onkeydown=e=>{
    if(e.key==="ArrowDown"){ sel=Math.min(sel+1,cur.length-1); run(inp.value); e.preventDefault(); }
    else if(e.key==="ArrowUp"){ sel=Math.max(sel-1,0); run(inp.value); e.preventDefault(); }
    else if(e.key==="Enter"){ if(cur[sel]){ cur[sel].go(); closePalette(); } }
    else if(e.key==="Escape"){ closePalette(); }
  };
  run("");
}
function closePalette(){ const m=$("#palette"); if(m) m.classList.remove("open"); }
function paletteIndex(){
  const out=[];
  (DATA.tasks||[]).forEach(t=>out.push({kind:"task",t:t.type,label:t.title||t.slug,meta:t.top_project,
    _s:((t.title||"")+" "+(t.slug||"")+" "+(t.top_project||"")).toLowerCase(), go:()=>{ STATE.view="tasks"; STATE.open="tk-"+t.slug; render(); }}));
  Object.values(DATA.vault.pages||{}).forEach(p=>out.push({kind:"page",t:p._gtype,label:p.title,meta:p.bucket,img:imgUrl(p),
    _s:((p.title||"")+" "+p.slug+" "+(p.tags||[]).join(" ")).toLowerCase(), go:()=>{ STATE.view="knowledge"; openPage(p); }}));
  (DATA.inbox.items||[]).forEach(it=>out.push({kind:"bookmark",t:it._wtype||it.type,label:it.title,meta:"#"+it.trend,img:imgUrl(it),
    _s:((it.title||"")+" "+(it.trend||"")).toLowerCase(), go:()=>{ STATE.view="inbox"; STATE.open="ix-"+it.id; render(); }}));
  Object.values(DATA.trends.columns||{}).flat().forEach(t=>out.push({kind:"trend",t:"research",label:t.keyword,meta:Math.round(t.score)+" score",
    _s:(t.keyword||"").toLowerCase(), go:()=>{ STATE.view="inbox"; STATE.ibx.trend=t.keyword; render(); }}));
  return out;
}

// ── Keys + start ──────────────────────────────────────────────────────────────
document.addEventListener("keydown",e=>{
  if((e.metaKey||e.ctrlKey)&&(e.key==="k"||e.key==="K")){ e.preventDefault(); openPalette(); }
  if(e.key==="Escape"){ closePalette(); const d=$("#docmodal"); if(d)d.classList.remove("open"); }
});
loadAll();
