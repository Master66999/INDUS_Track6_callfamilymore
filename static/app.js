/* ==========================================================================
   Sūtra Circle v2 — Core App, Circle Rings, Prism Advisor, Postcard Studio
   & ⌘K Command Palette (SQLite WAL + FTS5 + Sarvam AI Suite)
   ========================================================================== */

(() => {
  "use strict";

  const THEME_KEY = "sutra_circle_theme_v2";
  const LANGUAGES = {
    "hi-IN": { name: "Hindi", short: "HI" },
    "ta-IN": { name: "Tamil", short: "TA" },
    "te-IN": { name: "Telugu", short: "TE" },
    "ml-IN": { name: "Malayalam", short: "ML" },
    "bn-IN": { name: "Bengali", short: "BN" },
    "mr-IN": { name: "Marathi", short: "MR" },
    "kn-IN": { name: "Kannada", short: "KN" },
    "gu-IN": { name: "Gujarati", short: "GU" },
    "pa-IN": { name: "Punjabi", short: "PA" },
    "od-IN": { name: "Odia", short: "OD" },
  };
  const SPEAKER_LABELS = {
    priya: "Priya",
    roopa: "Roopa",
    shubh: "Shubh",
    anand: "Anand",
    kavitha: "Kavitha",
  };
  const FORMAT_LABELS = {
    video_call: "Video Call",
    voice_call: "Voice Call",
    audio_postcard: "Audio Postcard",
    whatsapp_note: "WhatsApp Note",
  };

  const state = {
    activeTab: "circle",
    circleFilter: "all",
    contacts: [],
    recentCalls: [],
    postcards: [],
    memories: [],
    occasions: [],
    stats: {},
    activeContactId: null,
    selectedSpeaker: "priya",
    currentPostcard: null,
    currentAudioBlob: null,
    currentAudioUrl: null,
    sarvamReady: false,
    prismData: null,
    paletteTimer: null,
  };

  const listeners = new Set();

  // ---------------- Utilities ----------------
  function escapeHtml(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function todayIso() {
    const d = new Date();
    return d.toISOString().slice(0, 10);
  }

  function formatShortDate(iso) {
    if (!iso) return "";
    const d = new Date(iso.slice(0, 10) + "T12:00:00");
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  }

  function stampDateToday() {
    return new Date().toLocaleDateString("en-IN", { day: "2-digit", month: "short" }).toUpperCase();
  }

  function formatTime(sec) {
    if (!Number.isFinite(sec) || sec < 0) return "0:00";
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function showToast(message, variant = "info") {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const el = document.createElement("div");
    el.className = `toast ${variant === "error" ? "is-error" : variant === "success" ? "is-success" : ""}`;
    el.textContent = message;
    container.appendChild(el);
    window.setTimeout(() => {
      el.style.opacity = "0";
      el.style.transition = "opacity 0.25s ease";
      window.setTimeout(() => el.remove(), 260);
    }, 3400);
  }

  function setButtonLoading(btn, isLoading) {
    if (!btn) return;
    btn.disabled = isLoading;
    const spinner = btn.querySelector(".btn-spinner");
    if (spinner) spinner.hidden = !isLoading;
  }

  async function apiJson(url, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    const resp = await fetch(url, { ...options, headers });
    let data = null;
    try {
      data = await resp.json();
    } catch {
      data = null;
    }
    if (!resp.ok) {
      const msg = (data && (data.detail || data.error)) || `Request failed (${resp.status})`;
      throw new Error(msg);
    }
    return data;
  }

  function getActiveContact() {
    return state.contacts.find((c) => c.id === state.activeContactId) || state.contacts[0] || null;
  }

  function notify() {
    listeners.forEach((fn) => {
      try {
        fn(state);
      } catch (err) {
        console.error(err);
      }
    });
  }

  function base64ToBlob(b64, contentType = "audio/wav") {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
    return new Blob([bytes], { type: contentType });
  }

  // ---------------- Theme ----------------
  function applyTheme(theme) {
    const t = theme === "lantern" ? "lantern" : "linen";
    document.documentElement.setAttribute("data-theme", t);
    try {
      localStorage.setItem(THEME_KEY, t);
    } catch {}
    const icon = document.getElementById("theme-toggle-icon");
    const label = document.getElementById("theme-toggle-label");
    if (icon) icon.textContent = t === "lantern" ? "☀" : "☾";
    if (label) label.textContent = t === "lantern" ? "Peach Linen" : "Evening Lantern";
  }

  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme") || "linen";
    applyTheme(cur === "lantern" ? "linen" : "lantern");
  }

  // ---------------- Tab Routing ----------------
  function switchTab(tab) {
    state.activeTab = tab;
    document.querySelectorAll(".ws-tab").forEach((b) => {
      b.classList.toggle("is-active", b.dataset.tab === tab);
    });
    document.querySelectorAll(".workspace-view").forEach((sec) => {
      const match = sec.id === `view-${tab}`;
      sec.hidden = !match;
      sec.classList.toggle("is-active", match);
    });
    notify();
  }

  // ---------------- Data Refresh ----------------
  async function loadHealth() {
    const pill = document.getElementById("api-status-pill");
    const txt = document.getElementById("api-status-text");
    try {
      const h = await apiJson("/api/health");
      state.sarvamReady = Boolean(h.sarvam_configured);
      if (state.sarvamReady) {
        pill?.classList.add("is-ready");
        pill?.classList.remove("is-warning");
        if (txt) txt.textContent = "Sarvam AI ready";
      } else {
        pill?.classList.add("is-warning");
        pill?.classList.remove("is-ready");
        if (txt) txt.textContent = "Set SARVAM_API_KEY";
      }
    } catch {
      pill?.classList.add("is-warning");
      if (txt) txt.textContent = "Backend offline";
    }
  }

  async function refreshOverview() {
    const data = await apiJson("/api/overview");
    state.contacts = data.contacts || [];
    state.recentCalls = data.recent_calls || [];
    state.postcards = data.postcards || [];
    state.memories = data.memories || [];
    state.occasions = data.occasions || [];
    state.stats = data.stats || {};

    if (!state.activeContactId || !state.contacts.some((c) => c.id === state.activeContactId)) {
      state.activeContactId = state.contacts[0]?.id || null;
    }

    renderPulse();
    renderCircleList();
    renderContactSelectors();
    renderDossier();
    renderStudioHero();
    renderPostcardArchive();
    notify();
  }

  // ---------------- Render: Pulse Strip ----------------
  function renderPulse() {
    const s = state.stats;
    document.getElementById("metric-circle-count").textContent = String(s.circle_count ?? state.contacts.length);
    document.getElementById("metric-overdue-count").textContent = String(s.overdue_count ?? 0);
    document.getElementById("metric-minutes-count").textContent = String(s.minutes_30d ?? 0);
    document.getElementById("metric-memory-count").textContent = String(s.memory_count ?? state.memories.length);

    const overdueBadge = document.getElementById("tab-badge-overdue");
    if (overdueBadge) {
      const ov = Number(s.overdue_count || 0);
      overdueBadge.textContent = String(ov);
      overdueBadge.hidden = ov === 0;
    }
    const memBadge = document.getElementById("tab-badge-memories");
    if (memBadge) memBadge.textContent = String(s.memory_count ?? state.memories.length);

    const headline = document.getElementById("pulse-headline");
    if (!headline) return;
    const overdueList = state.contacts.filter((c) => c.cadence?.status === "overdue");
    if (overdueList.length > 0) {
      const top = overdueList[0];
      headline.innerHTML = `<strong>${escapeHtml(top.name)}</strong> hasn't heard your voice in ${top.cadence.days_ago} days (${escapeHtml(top.cadence.label)}).`;
    } else if (state.contacts.length > 0) {
      headline.innerHTML = `Your whole circle feels warm today — ${s.calls_30d || 0} calls logged this month.`;
    } else {
      headline.textContent = "Add someone you love to start your warm calling rhythm.";
    }
  }

  // ---------------- Render: Circle List & Dossier ----------------
  function renderCircleList() {
    const el = document.getElementById("circle-list");
    if (!el) return;
    let list = state.contacts;
    if (state.circleFilter === "overdue") list = list.filter((c) => c.cadence?.status === "overdue");
    if (state.circleFilter === "soon") list = list.filter((c) => c.cadence?.status === "soon" || c.cadence?.status === "overdue");

    if (!list.length) {
      el.innerHTML = `<div class="empty-state">Everyone here is warmly caught up!</div>`;
      return;
    }

    const r = 22;
    const circ = 2 * Math.PI * r;
    el.innerHTML = list
      .map((c) => {
        const cad = c.cadence || { ratio: 0, status: "fresh", label: "Fresh" };
        const offset = circ * (1 - Math.min(1, Math.max(0.08, cad.ratio)));
        const activeCls = c.id === state.activeContactId ? "is-active" : "";
        const statusCls = cad.status === "overdue" ? "is-overdue" : cad.status === "soon" ? "is-soon" : "";
        const langShort = LANGUAGES[c.language_code]?.short || "IN";
        return `
          <div class="contact-card ${activeCls}" data-contact-id="${escapeHtml(c.id)}" role="listitem" tabindex="0">
            <div class="ring-avatar">
              <svg class="ring-svg" viewBox="0 0 52 52" aria-hidden="true">
                <circle class="ring-track" cx="26" cy="26" r="${r}" />
                <circle class="ring-progress ${statusCls}" cx="26" cy="26" r="${r}"
                  stroke-dasharray="${circ.toFixed(1)}"
                  stroke-dashoffset="${offset.toFixed(1)}" />
              </svg>
              <span class="ring-initial">${escapeHtml((c.name || "?").charAt(0).toUpperCase())}</span>
            </div>
            <div class="contact-meta">
              <div class="contact-top-row">
                <h3 class="contact-name">${escapeHtml(c.name)}</h3>
                <span class="lang-tag">${escapeHtml(langShort)}</span>
              </div>
              <p class="contact-relation">${escapeHtml(c.relation)}${c.city ? " · " + escapeHtml(c.city) : ""}</p>
              <div class="contact-status-line">
                <span class="cadence-badge ${statusCls}">${escapeHtml(cad.label)}</span>
                <button class="quick-log-btn" type="button" data-quick-log="${escapeHtml(c.id)}">✓ Log</button>
              </div>
            </div>
          </div>
        `;
      })
      .join("");

    el.querySelectorAll(".contact-card").forEach((card) => {
      card.addEventListener("click", (e) => {
        if (e.target.closest("[data-quick-log]")) return;
        selectContact(card.dataset.contactId);
      });
    });
    el.querySelectorAll("[data-quick-log]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        openLogModal(btn.dataset.quickLog);
      });
    });
  }

  function selectContact(contactId, loadPrism = false) {
    if (!contactId) return;
    state.activeContactId = contactId;
    const c = getActiveContact();
    if (c && SPEAKER_LABELS[c.speaker]) state.selectedSpeaker = c.speaker;
    renderCircleList();
    renderDossier();
    renderStudioHero();
    notify();
    if (loadPrism) fetchPrismUrgency(contactId);
  }

  async function renderDossier() {
    const c = getActiveContact();
    if (!c) return;
    document.getElementById("dossier-avatar").textContent = (c.name || "?").charAt(0).toUpperCase();
    document.getElementById("dossier-avatar").style.background = c.avatar_color || "var(--primary)";
    document.getElementById("dossier-name").textContent = c.name;
    document.getElementById("dossier-relation-pill").textContent = c.relation || "Family";
    document.getElementById("dossier-lang-pill").textContent = c.language_name || LANGUAGES[c.language_code]?.name || "Hindi";
    const cityPill = document.getElementById("dossier-city-pill");
    cityPill.textContent = c.city || "India";
    cityPill.hidden = !c.city;
    document.getElementById("dossier-cadence-note").textContent = c.cadence?.detail || "";
    document.getElementById("dossier-fav-topic").textContent = c.favourite_topic || "Ask about their week";
    document.getElementById("dossier-last-note").textContent = c.last_call_summary || c.notes || "No call note yet.";
    document.getElementById("dossier-stats").textContent =
      `${c.call_count || 0} calls · ${c.total_minutes || 0} min · ${c.memory_count || 0} polaroids`;
    document.getElementById("dossier-ask-name").textContent = c.name;

    const listEl = document.getElementById("dossier-calls-list");
    const calls = state.recentCalls.filter((cl) => cl.contact_id === c.id).slice(0, 6);
    if (!calls.length) {
      listEl.innerHTML = `<div class="empty-state">No calls logged for ${escapeHtml(c.name)} yet.</div>`;
      return;
    }
    listEl.innerHTML = calls
      .map(
        (cl) => `
        <div class="call-row">
          <span class="call-date">${escapeHtml(formatShortDate(cl.call_date))}</span>
          <span>${escapeHtml(cl.summary)}</span>
          <span class="call-meta-pill">${escapeHtml(cl.mood)} · ${cl.duration_min}m</span>
        </div>
      `
      )
      .join("");
  }

  function renderContactSelectors() {
    const opts = state.contacts
      .map((c) => `<option value="${escapeHtml(c.id)}">${escapeHtml(c.name)} (${escapeHtml(c.language_name)})</option>`)
      .join("");

    const studioSel = document.getElementById("studio-contact-select");
    if (studioSel) {
      studioSel.innerHTML = opts;
      if (state.activeContactId) studioSel.value = state.activeContactId;
    }
    const voiceSel = document.getElementById("voice-contact-select");
    if (voiceSel) {
      const prev = voiceSel.value;
      voiceSel.innerHTML = opts;
      voiceSel.value = state.contacts.some((c) => c.id === prev) ? prev : (state.activeContactId || "");
    }
    const occSel = document.getElementById("of-contact");
    if (occSel) occSel.innerHTML = `<option value="">Whole Circle</option>${opts}`;

    const jSel = document.getElementById("journal-scope-select");
    if (jSel) {
      const prev = jSel.value;
      jSel.innerHTML = `<option value="">Whole Circle</option>${opts}`;
      jSel.value = prev;
    }
  }

  // ---------------- Prism "Who to Call First" Spotlight ----------------
  async function fetchPrismUrgency(contactId = null) {
    const btn = document.getElementById("refresh-prism-btn");
    const body = document.getElementById("prism-spotlight-body");
    setButtonLoading(btn, true);
    try {
      const data = await apiJson("/api/prism/urgency", {
        method: "POST",
        body: JSON.stringify({ contact_id: contactId || null }),
      });
      state.prismData = data;
      renderPrismSpotlight(data);
    } catch (err) {
      if (body) body.innerHTML = `<div class="empty-state">${escapeHtml(err.message)}</div>`;
    } finally {
      setButtonLoading(btn, false);
    }
  }

  function renderPrismSpotlight(data) {
    const body = document.getElementById("prism-spotlight-body");
    if (!body || !data?.contact) return;
    const c = data.contact;
    const p = data.prism || {};
    const callProb = Math.round(((p.call_today?.probabilities?.true ?? (p.call_today?.answer ? 0.8 : 0.4)) * 100));
    const bestFmt = p.best_format?.answer || "voice_call";
    const priority = p.warmth_priority?.answer || "soon";
    const priorityPct = { relaxed: 25, gentle: 50, soon: 75, priority: 95 }[priority] || 65;

    body.innerHTML = `
      <div class="prism-grid">
        <div>
          <div class="prism-person-row">
            <div class="avatar-stamp" style="background:${escapeHtml(c.avatar_color || "#EA580C")};width:46px;height:46px;font-size:1.3rem;">
              ${escapeHtml((c.name || "?").charAt(0).toUpperCase())}
            </div>
            <div>
              <div class="studio-name-row">
                <strong style="font-family:var(--font-display);font-size:1.25rem;">${escapeHtml(c.name)}</strong>
                <span class="soft-pill pill-teal">${escapeHtml(FORMAT_LABELS[bestFmt] || bestFmt)}</span>
                <span class="soft-pill" style="text-transform:capitalize;">${escapeHtml(priority)}</span>
              </div>
              <p class="studio-cadence-note">${escapeHtml(c.relation)} · ${escapeHtml(c.cadence?.label || "")} · ${escapeHtml(c.language_name)}</p>
            </div>
          </div>
          <p class="prism-rationale">${escapeHtml(data.rationale || "")}</p>
          <div class="action-row">
            <button type="button" class="btn btn-primary btn-sm" id="prism-prep-cta">Prep Call with ${escapeHtml(c.name)} →</button>
            <button type="button" class="btn btn-teal btn-sm" id="prism-log-cta">✓ Log Call</button>
          </div>
          <span class="prism-note-tag">Engine: ${escapeHtml(data.prism_note || "Sarvam Prism")}</span>
        </div>

        <div class="prism-gauges">
          <div class="gauge-row">
            <div class="gauge-meta"><span>Call Today probability</span><span>${callProb}%</span></div>
            <div class="gauge-track"><div class="gauge-fill is-rose" style="width:${callProb}%"></div></div>
          </div>
          <div class="gauge-row">
            <div class="gauge-meta"><span>Warmth urgency tier</span><span style="text-transform:capitalize;">${escapeHtml(priority)}</span></div>
            <div class="gauge-track"><div class="gauge-fill" style="width:${priorityPct}%"></div></div>
          </div>
          <div class="gauge-row">
            <div class="gauge-meta"><span>Recommended format</span><span>${escapeHtml(FORMAT_LABELS[bestFmt] || bestFmt)}</span></div>
            <div style="font-size:0.75rem;color:var(--muted-clay);">Based on cadence gap, last mood &amp; upcoming family dates.</div>
          </div>
        </div>
      </div>
    `;

    document.getElementById("prism-prep-cta")?.addEventListener("click", () => {
      selectContact(c.id);
      switchTab("studio");
    });
    document.getElementById("prism-log-cta")?.addEventListener("click", () => openLogModal(c.id));
  }

  // ---------------- Workspace 2: Studio & Postcard ----------------
  function renderStudioHero() {
    const c = getActiveContact();
    if (!c) return;
    document.getElementById("active-avatar").textContent = (c.name || "?").charAt(0).toUpperCase();
    document.getElementById("active-avatar").style.background = c.avatar_color || "var(--primary)";
    document.getElementById("active-name").textContent = c.name;
    document.getElementById("active-relation-pill").textContent = c.relation || "Family";
    const langName = LANGUAGES[c.language_code]?.name || c.language_name || "Hindi";
    document.getElementById("active-lang-pill").textContent = langName;
    document.getElementById("active-cadence-note").textContent = c.cadence?.detail || "";
    document.getElementById("studio-language").value = c.language_code in LANGUAGES ? c.language_code : "hi-IN";
    document.getElementById("studio-last-topic").value = c.last_call_summary || c.notes || "";
    document.getElementById("translate-btn-label").textContent = `Translate to ${langName}`;
    document.getElementById("studio-contact-select").value = c.id;
    document.getElementById("filter-contact-name").textContent = c.name;
    syncSpeakerChips();
  }

  function syncSpeakerChips() {
    document.querySelectorAll("#speaker-chips .speaker-chip").forEach((chip) => {
      chip.classList.toggle("is-selected", chip.dataset.speaker === state.selectedSpeaker);
    });
  }

  async function handleGenerateStarters() {
    const c = getActiveContact();
    if (!c) return;
    const btn = document.getElementById("generate-starters-btn");
    const langCode = document.getElementById("studio-language").value;
    const occasion = document.getElementById("studio-occasion").value;
    const lastTopic = document.getElementById("studio-last-topic").value.trim();

    setButtonLoading(btn, true);
    try {
      const data = await apiJson("/api/starters", {
        method: "POST",
        body: JSON.stringify({
          contact_id: c.id,
          name: c.name,
          relation: c.relation,
          language_name: LANGUAGES[langCode]?.name || c.language_name,
          last_topic: lastTopic,
          occasion,
        }),
      });

      document.getElementById("starter-greeting-en").textContent = data.greeting_en || "";
      document.getElementById("starter-tip").textContent = data.reminder_tip ? `✦ ${data.reminder_tip}` : "";
      const list = document.getElementById("starters-list");
      list.innerHTML = (data.starters || [])
        .map(
          (st) => `
          <button type="button" class="starter-card" data-en="${escapeHtml(st.en)}">
            <span class="starter-tone">${escapeHtml(st.tone || "Warm")}</span>
            <p class="starter-text">${escapeHtml(st.en)}</p>
          </button>
        `
        )
        .join("");

      list.querySelectorAll(".starter-card").forEach((card) => {
        card.addEventListener("click", () => {
          document.getElementById("postcard-input-en").value = card.dataset.en || "";
          showToast("Loaded into your postcard!", "success");
        });
      });

      document.getElementById("starters-output").hidden = false;
      showToast(`Crafted ${data.starters.length} starters (grounded in ${data.grounded_calls || 0} calls)!`, "success");
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      setButtonLoading(btn, false);
    }
  }

  function renderPostcardPreview(pc) {
    state.currentPostcard = pc;
    const box = document.getElementById("postcard-preview");
    if (!box || !pc) return;
    const c = getActiveContact();
    document.getElementById("pc-to-name").textContent = pc.contact_name || c?.name || "Family";
    document.getElementById("pc-stamp-code").textContent = LANGUAGES[pc.language_code]?.short || "IN";
    document.getElementById("pc-stamp-date").textContent = stampDateToday();
    document.getElementById("pc-native-text").textContent = pc.translated_text || "";
    document.getElementById("pc-roman-text").textContent = pc.transliterated_text || "—";
    const noteEl = document.getElementById("pc-roman-note");
    if (pc.transliteration_note) {
      noteEl.textContent = pc.transliteration_note;
      noteEl.hidden = false;
    } else {
      noteEl.hidden = true;
    }
    document.getElementById("pc-english-echo").textContent = pc.text_en ? `"${pc.text_en}"` : "";
    box.hidden = false;
  }

  async function handleTranslatePostcard() {
    const c = getActiveContact();
    const textEn = document.getElementById("postcard-input-en").value.trim();
    if (!textEn) {
      showToast("Write a warm message first (or click a starter above).", "error");
      return;
    }
    const langCode = document.getElementById("studio-language").value;
    const gender = document.getElementById("speaker-gender").value || null;
    const occasion = document.getElementById("studio-occasion").value;
    const save = document.getElementById("save-postcard-check").checked;
    const btn = document.getElementById("translate-postcard-btn");

    setButtonLoading(btn, true);
    try {
      const data = await apiJson("/api/postcard", {
        method: "POST",
        body: JSON.stringify({
          contact_id: c?.id || null,
          text_en: textEn,
          target_language_code: langCode,
          speaker_gender: gender,
          occasion,
          save,
        }),
      });
      renderPostcardPreview({ ...data, text_en: textEn, contact_name: c?.name || "Family" });
      if (data.saved) await refreshOverview();
      showToast(`Translated to ${data.language_name}${data.saved ? " & archived!" : "!"}`, "success");
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      setButtonLoading(btn, false);
    }
  }

  function renderPostcardArchive() {
    const list = document.getElementById("postcard-archive-list");
    const pill = document.getElementById("archive-count-pill");
    if (pill) pill.textContent = `${state.postcards.length} saved`;
    if (!list) return;

    if (!state.postcards.length) {
      list.innerHTML = `<div class="empty-state">Your archived air-mail postcards will appear here.</div>`;
      return;
    }

    list.innerHTML = state.postcards
      .map(
        (pc) => `
        <article class="archive-card" data-pc-id="${escapeHtml(pc.id)}">
          <div class="archive-card-top">
            <span>To ${escapeHtml(pc.contact_name)} · ${escapeHtml(LANGUAGES[pc.language_code]?.name || pc.language_code)}</span>
            <span>${escapeHtml(formatShortDate(pc.created_at))}</span>
          </div>
          <p class="archive-native">${escapeHtml(pc.translated_text)}</p>
          <p class="archive-roman">${escapeHtml(pc.transliterated_text || pc.text_en)}</p>
          <div class="archive-actions">
            <button type="button" class="tiny-link-btn" data-load-pc="${escapeHtml(pc.id)}">Reload →</button>
            <button type="button" class="delete-mem-btn" data-del-pc="${escapeHtml(pc.id)}">Delete</button>
          </div>
        </article>
      `
      )
      .join("");

    list.querySelectorAll("[data-load-pc]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const pc = state.postcards.find((x) => x.id === btn.dataset.loadPc);
        if (!pc) return;
        document.getElementById("studio-language").value = pc.language_code;
        document.getElementById("postcard-input-en").value = pc.text_en;
        renderPostcardPreview(pc);
        showToast("Loaded postcard into studio!", "success");
      });
    });

    list.querySelectorAll("[data-del-pc]").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        try {
          await apiJson(`/api/postcards/${btn.dataset.delPc}`, { method: "DELETE" });
          await refreshOverview();
          showToast("Postcard removed.");
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    });
  }

  // ---------------- Bulbul v3 TTS (Audio Cached) ----------------
  function initWaveform() {
    const wf = document.getElementById("waveform-bars");
    if (!wf || wf.children.length) return;
    const heights = [35, 62, 48, 86, 54, 92, 68, 40, 78, 95, 58, 44, 84, 70, 50, 90, 64, 42, 74, 56, 82, 46, 66, 38];
    wf.innerHTML = heights
      .map((h, i) => `<span class="wave-bar" style="height:${h}%;animation-delay:${(i * 0.04).toFixed(2)}s"></span>`)
      .join("");
  }

  async function speakText(text, langCode, speakerOverride = null) {
    const speakTextVal = (text || "").trim();
    if (!speakTextVal) {
      showToast("Translate a postcard first so there is text to speak.", "error");
      return;
    }
    const speaker = speakerOverride || state.selectedSpeaker || "priya";
    const pace = Number(document.getElementById("speak-pace")?.value || 0.95);
    const btn = document.getElementById("speak-btn");
    const cacheBadge = document.getElementById("audio-cache-badge");

    setButtonLoading(btn, true);
    try {
      const data = await apiJson("/api/speak", {
        method: "POST",
        body: JSON.stringify({
          text: speakTextVal,
          language_code: langCode || document.getElementById("studio-language").value,
          speaker,
          pace,
        }),
      });
      if (state.currentAudioUrl) URL.revokeObjectURL(state.currentAudioUrl);
      state.currentAudioBlob = base64ToBlob(data.audio_base64, data.content_type || "audio/wav");
      state.currentAudioUrl = URL.createObjectURL(state.currentAudioBlob);

      const audio = document.getElementById("postcard-audio");
      audio.src = state.currentAudioUrl;
      document.getElementById("player-title").textContent =
        `Voice Postcard · ${SPEAKER_LABELS[speaker] || speaker}`;
      document.getElementById("voice-player-card").hidden = false;
      if (cacheBadge) cacheBadge.hidden = !data.cache_hit;
      initWaveform();
      await audio.play().catch(() => {});
      showToast(data.cache_hit ? "Replayed from SQLite audio cache!" : "Voice postcard ready!", "success");
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      setButtonLoading(btn, false);
    }
  }

  // ---------------- Modals: Contact CRUD & Log Call ----------------
  function openContactModal(contact = null) {
    document.getElementById("contact-modal-title").textContent = contact ? `Edit ${contact.name}` : "Add to Your Circle";
    document.getElementById("cf-id").value = contact?.id || "";
    document.getElementById("cf-name").value = contact?.name || "";
    document.getElementById("cf-relation").value = contact?.relation || "";
    document.getElementById("cf-language").value = contact?.language_code || "hi-IN";
    document.getElementById("cf-cadence").value = contact?.cadence_days || 7;
    document.getElementById("cf-city").value = contact?.city || "";
    document.getElementById("cf-birthday").value = contact?.birthday_md || "";
    document.getElementById("cf-last-called").value = contact?.last_called_date || todayIso();
    document.getElementById("cf-speaker").value = contact?.speaker || "priya";
    document.getElementById("cf-topic").value = contact?.favourite_topic || "";
    document.getElementById("cf-note").value = contact?.notes || "";
    document.getElementById("cf-delete-btn").hidden = !contact;
    document.getElementById("contact-modal").hidden = false;
  }

  function closeContactModal() {
    document.getElementById("contact-modal").hidden = true;
  }

  function openLogModal(contactId) {
    const c = state.contacts.find((x) => x.id === contactId) || getActiveContact();
    if (!c) return;
    document.getElementById("lf-contact-id").value = c.id;
    document.getElementById("lf-contact-name").textContent = c.name;
    document.getElementById("lf-duration").value = "15";
    document.getElementById("lf-mood").value = "Warm";
    document.getElementById("lf-note").value = "";
    document.getElementById("lf-pin-polaroid").checked = true;
    document.getElementById("log-modal").hidden = false;
  }

  function closeLogModal() {
    document.getElementById("log-modal").hidden = true;
  }

  // ---------------- ⌘K Command Palette ----------------
  function openPalette() {
    const modal = document.getElementById("palette-modal");
    const input = document.getElementById("palette-input");
    modal.hidden = false;
    input.value = "";
    renderPaletteResults("", []);
    window.setTimeout(() => input.focus(), 20);
  }

  function closePalette() {
    document.getElementById("palette-modal").hidden = true;
  }

  function renderPaletteResults(query, ftsHits) {
    const box = document.getElementById("palette-results");
    if (!box) return;
    const items = [];

    if (!query.trim()) {
      const quickJumps = [
        { title: "Go to Your Circle & Cadence Rings", sub: "View overdue rings & Prism spotlight", tag: "tab", action: () => switchTab("circle") },
        { title: "Go to Call Prep & Postcard Studio", sub: "Draft warm starters, translate & speak", tag: "tab", action: () => switchTab("studio") },
        { title: "Go to Voice Memory Jar", sub: "Record voice notes & browse Polaroid wall", tag: "tab", action: () => switchTab("memories") },
        { title: "Go to Festival & Birthday Calendar", sub: "Upcoming milestones & 1-click wishes", tag: "tab", action: () => switchTab("occasions") },
        { title: "Go to Ask Family Journal", sub: "Search memories with FTS5 RAG citations", tag: "tab", action: () => switchTab("journal") },
        { title: "Go to Warmth Analytics", sub: "16-week heatmap, charts & exports", tag: "tab", action: () => switchTab("analytics") },
        { title: "Toggle Peach Linen / Evening Lantern Theme", sub: "Switch warm daylight & night lantern palettes", tag: "action", action: toggleTheme },
      ];
      quickJumps.forEach((q) => items.push(q));
    } else {
      ftsHits.forEach((h) => {
        items.push({
          title: h.title || h.contact_name,
          sub: `${h.contact_name} — ${String(h.snippet || "").replace(/<[^>]+>/g, "")}`,
          tag: h.entity_type,
          action: () => {
            if (h.contact_id) selectContact(h.contact_id);
            if (h.entity_type === "memory") switchTab("memories");
            else if (h.entity_type === "postcard") switchTab("studio");
            else if (h.entity_type === "occasion") switchTab("occasions");
            else switchTab("circle");
          },
        });
      });
    }

    if (!items.length) {
      box.innerHTML = `<div class="empty-state">No family memories matched "${escapeHtml(query)}".</div>`;
      return;
    }
    box.innerHTML = items
      .map(
        (it, i) => `
        <button type="button" class="palette-item" data-pi="${i}">
          <div class="palette-item-left">
            <div class="palette-item-title">${escapeHtml(it.title)}</div>
            <div class="palette-item-sub">${escapeHtml(it.sub)}</div>
          </div>
          <span class="palette-tag">${escapeHtml(it.tag)}</span>
        </button>
      `
      )
      .join("");
    box.querySelectorAll("[data-pi]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const it = items[Number(btn.dataset.pi)];
        closePalette();
        if (it?.action) it.action();
      });
    });
  }

  // ---------------- Wire Events ----------------
  function bindEvents() {
    document.getElementById("theme-toggle-btn")?.addEventListener("click", toggleTheme);

    document.querySelectorAll(".ws-tab").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    document.querySelectorAll("[data-circle-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.circleFilter = btn.dataset.circleFilter;
        document.querySelectorAll("[data-circle-filter]").forEach((b) =>
          b.classList.toggle("is-active", b === btn)
        );
        renderCircleList();
      });
    });

    document.getElementById("pulse-cta-btn")?.addEventListener("click", () => {
      if (state.contacts.length) selectContact(state.contacts[0].id);
      switchTab("studio");
    });
    document.getElementById("dossier-prep-btn")?.addEventListener("click", () => switchTab("studio"));
    document.getElementById("dossier-log-btn")?.addEventListener("click", () => openLogModal(state.activeContactId));
    document.getElementById("dossier-ask-btn")?.addEventListener("click", () => {
      const c = getActiveContact();
      switchTab("journal");
      if (c) {
        const inp = document.getElementById("journal-input");
        if (inp) inp.value = `What should I remember and ask ${c.name} next?`;
      }
    });
    document.getElementById("log-call-btn")?.addEventListener("click", () => openLogModal(state.activeContactId));
    document.getElementById("edit-active-btn")?.addEventListener("click", () => openContactModal(getActiveContact()));
    document.getElementById("open-add-modal-btn")?.addEventListener("click", () => openContactModal(null));
    document.getElementById("circle-add-bottom-btn")?.addEventListener("click", () => openContactModal(null));
    document.getElementById("refresh-prism-btn")?.addEventListener("click", () => fetchPrismUrgency(null));

    document.getElementById("studio-contact-select")?.addEventListener("change", (e) => selectContact(e.target.value));
    document.getElementById("studio-language")?.addEventListener("change", (e) => {
      const name = LANGUAGES[e.target.value]?.name || "Hindi";
      document.getElementById("translate-btn-label").textContent = `Translate to ${name}`;
    });

    document.getElementById("generate-starters-btn")?.addEventListener("click", handleGenerateStarters);
    document.getElementById("use-greeting-btn")?.addEventListener("click", () => {
      const g = document.getElementById("starter-greeting-en").textContent;
      document.getElementById("postcard-input-en").value = g;
      showToast("Greeting copied into postcard box!", "success");
    });
    document.getElementById("translate-postcard-btn")?.addEventListener("click", handleTranslatePostcard);

    document.getElementById("copy-whatsapp-btn")?.addEventListener("click", () => {
      const pc = state.currentPostcard;
      if (!pc) return;
      const msg = `${pc.translated_text}\n(${pc.transliterated_text || ""})\n— Sent with love via Sūtra Circle`;
      navigator.clipboard?.writeText(msg).then(() => showToast("Copied for WhatsApp!", "success"));
    });
    document.getElementById("copy-roman-btn")?.addEventListener("click", () => {
      const pc = state.currentPostcard;
      if (!pc?.transliterated_text) return;
      navigator.clipboard?.writeText(pc.transliterated_text).then(() => showToast("Roman guide copied!", "success"));
    });

    document.querySelectorAll("#speaker-chips .speaker-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        state.selectedSpeaker = chip.dataset.speaker;
        syncSpeakerChips();
      });
    });
    document.getElementById("speak-pace")?.addEventListener("input", (e) => {
      document.getElementById("speak-pace-val").textContent = `${Number(e.target.value).toFixed(2)}×`;
    });
    document.getElementById("speak-btn")?.addEventListener("click", () => {
      const text = state.currentPostcard?.translated_text || document.getElementById("postcard-input-en").value.trim();
      const lang = state.currentPostcard?.language_code || document.getElementById("studio-language").value;
      speakText(text, lang);
    });

    // Audio player
    const audio = document.getElementById("postcard-audio");
    const playBtn = document.getElementById("audio-play-btn");
    const scrubber = document.getElementById("audio-scrubber");
    const wf = document.getElementById("waveform-bars");
    playBtn?.addEventListener("click", () => {
      if (audio.paused) audio.play().catch(() => {});
      else audio.pause();
    });
    audio?.addEventListener("play", () => {
      if (playBtn) playBtn.textContent = "❚❚";
      wf?.classList.add("is-playing");
    });
    audio?.addEventListener("pause", () => {
      if (playBtn) playBtn.textContent = "▶";
      wf?.classList.remove("is-playing");
    });
    audio?.addEventListener("ended", () => {
      if (playBtn) playBtn.textContent = "▶";
      wf?.classList.remove("is-playing");
    });
    audio?.addEventListener("timeupdate", () => {
      const dur = audio.duration || 0;
      if (scrubber && dur > 0) scrubber.value = String((audio.currentTime / dur) * 100);
      document.getElementById("player-time").textContent = `${formatTime(audio.currentTime)} / ${formatTime(dur)}`;
    });
    scrubber?.addEventListener("input", () => {
      if (audio.duration) audio.currentTime = (Number(scrubber.value) / 100) * audio.duration;
    });
    document.getElementById("download-audio-btn")?.addEventListener("click", () => {
      if (!state.currentAudioBlob) return;
      const a = document.createElement("a");
      a.href = state.currentAudioUrl;
      a.download = `sutra-postcard-${state.selectedSpeaker}.wav`;
      a.click();
    });

    // Contact Modal
    document.getElementById("close-contact-modal")?.addEventListener("click", closeContactModal);
    document.getElementById("cf-cancel-btn")?.addEventListener("click", closeContactModal);
    document.getElementById("contact-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const id = document.getElementById("cf-id").value;
      const payload = {
        name: document.getElementById("cf-name").value.trim(),
        relation: document.getElementById("cf-relation").value.trim() || "Loved One",
        language_code: document.getElementById("cf-language").value,
        cadence_days: Number(document.getElementById("cf-cadence").value) || 7,
        city: document.getElementById("cf-city").value.trim(),
        birthday_md: document.getElementById("cf-birthday").value.trim(),
        last_called_date: document.getElementById("cf-last-called").value || todayIso(),
        speaker: document.getElementById("cf-speaker").value,
        favourite_topic: document.getElementById("cf-topic").value.trim(),
        notes: document.getElementById("cf-note").value.trim(),
      };
      try {
        if (id) {
          await apiJson(`/api/contacts/${id}`, { method: "PATCH", body: JSON.stringify(payload) });
          showToast(`Updated ${payload.name}!`, "success");
        } else {
          const created = await apiJson("/api/contacts", { method: "POST", body: JSON.stringify(payload) });
          state.activeContactId = created.id;
          showToast(`Added ${payload.name} to your circle!`, "success");
        }
        closeContactModal();
        await refreshOverview();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
    document.getElementById("cf-delete-btn")?.addEventListener("click", async () => {
      const id = document.getElementById("cf-id").value;
      if (!id) return;
      try {
        await apiJson(`/api/contacts/${id}`, { method: "DELETE" });
        closeContactModal();
        await refreshOverview();
        showToast("Removed from your circle.");
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    // Log Call Modal
    document.getElementById("close-log-modal")?.addEventListener("click", closeLogModal);
    document.getElementById("lf-cancel-btn")?.addEventListener("click", closeLogModal);
    document.getElementById("log-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const cid = document.getElementById("lf-contact-id").value;
      try {
        await apiJson("/api/calls", {
          method: "POST",
          body: JSON.stringify({
            contact_id: cid,
            duration_min: Number(document.getElementById("lf-duration").value) || 15,
            mood: document.getElementById("lf-mood").value,
            summary: document.getElementById("lf-note").value.trim(),
            pin_polaroid: document.getElementById("lf-pin-polaroid").checked,
          }),
        });
        closeLogModal();
        await refreshOverview();
        fetchPrismUrgency(null);
        showToast("Call logged & cadence ring reset!", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    // Command Palette
    document.getElementById("open-palette-btn")?.addEventListener("click", openPalette);
    document.getElementById("palette-modal")?.addEventListener("click", (e) => {
      if (e.target.id === "palette-modal") closePalette();
    });
    document.getElementById("palette-input")?.addEventListener("input", (e) => {
      const q = e.target.value;
      window.clearTimeout(state.paletteTimer);
      if (!q.trim()) {
        renderPaletteResults("", []);
        return;
      }
      state.paletteTimer = window.setTimeout(async () => {
        try {
          const data = await apiJson(`/api/search?q=${encodeURIComponent(q)}&limit=12`);
          renderPaletteResults(q, data.results || []);
        } catch {}
      }, 150);
    });
    document.addEventListener("keydown", (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openPalette();
      } else if (e.key === "Escape") {
        closePalette();
        closeContactModal();
        closeLogModal();
        const om = document.getElementById("occasion-modal");
        if (om) om.hidden = true;
      }
    });
  }

  // ---------------- Public Bridge for studio.js ----------------
  window.SutraApp = {
    state,
    LANGUAGES,
    escapeHtml,
    formatShortDate,
    showToast,
    setButtonLoading,
    apiJson,
    refreshOverview,
    selectContact,
    switchTab,
    speakText,
    onStateChange: (fn) => listeners.add(fn),
  };

  // ---------------- Boot ----------------
  async function boot() {
    let savedTheme = "linen";
    try {
      savedTheme = localStorage.getItem(THEME_KEY) || "linen";
    } catch {}
    applyTheme(savedTheme);
    bindEvents();
    await loadHealth();
    try {
      await refreshOverview();
      fetchPrismUrgency(null);
    } catch (err) {
      showToast(`Could not load circle: ${err.message}`, "error");
    }
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
