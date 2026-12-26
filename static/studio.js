/* ==========================================================================
   Sūtra Circle v2 — Modular Studio Workspaces
   3. Voice Memory Jar (Saaras v4 Polaroid Wall)
   4. Festival & Birthday Calendar (+ 1-Click Wish Composer)
   5. Ask Family Journal (SQLite FTS5 RAG + Citations)
   6. Connection Warmth Analytics (16-Wk Heatmap + SVG Charts)
   ========================================================================== */

(() => {
  "use strict";

  const App = window.SutraApp;
  if (!App) return;

  const local = {
    memoryFilter: "all", // 'all' | 'active'
    memorySearch: "",
    expandedTranscripts: new Set(),
    pendingAudioFile: null,
    mediaRecorder: null,
    recordingChunks: [],
    recordingStartedAt: null,
    recordingTimerId: null,
    analyticsLoaded: false,
  };

  // =========================================================================
  // WORKSPACE 3: VOICE MEMORY JAR (POLAROID WALL)
  // =========================================================================
  function renderMemoryWall() {
    const wall = document.getElementById("memory-wall");
    const pill = document.getElementById("jar-count-pill");
    if (!wall) return;

    const active = App.state.contacts.find((c) => c.id === App.state.activeContactId);
    let items = App.state.memories || [];

    if (local.memoryFilter === "active" && active) {
      items = items.filter((m) => m.contact_id === active.id);
    }
    if (local.memorySearch.trim()) {
      const q = local.memorySearch.trim().toLowerCase();
      items = items.filter((m) =>
        `${m.title} ${m.recap} ${m.transcript} ${m.follow_up} ${m.contact_name}`.toLowerCase().includes(q)
      );
    }

    if (pill) pill.textContent = `${items.length} polaroid${items.length === 1 ? "" : "s"}`;

    if (!items.length) {
      wall.innerHTML = `<div class="empty-state" style="grid-column:1/-1;">No Polaroids match right now. Record a voice note or pin a quick written keepsake!</div>`;
      return;
    }

    wall.innerHTML = items
      .map((m) => {
        const tilt = Number(m.tilt_deg || 0);
        const tape = m.tape_color || "rgba(234, 88, 12, 0.26)";
        const isExpanded = local.expandedTranscripts.has(m.id);
        const srcBadge = m.source === "voice" ? "🎙 Voice Note" : m.source === "call" ? "📞 Call" : "✎ Note";
        return `
          <article class="polaroid-card" style="transform:rotate(${tilt}deg);">
            <span class="polaroid-tape" style="background:${App.escapeHtml(tape)};" aria-hidden="true"></span>
            <div class="polaroid-photo-frame">
              <div class="polaroid-meta">
                <span>${App.escapeHtml(m.contact_name || "Family")}</span>
                <span>${srcBadge}</span>
              </div>
              <p class="polaroid-recap">${App.escapeHtml(m.recap || m.transcript)}</p>
              ${
                m.follow_up
                  ? `<p class="polaroid-followup"><strong>Next call whisper:</strong> ${App.escapeHtml(m.follow_up)}</p>`
                  : ""
              }
            </div>
            <div class="polaroid-caption-row">
              <h3 class="polaroid-caption">${App.escapeHtml(m.title)}</h3>
              <span class="polaroid-date">${App.escapeHtml(App.formatShortDate(m.date_label || m.created_at))}</span>
            </div>
            <div class="polaroid-actions">
              <button type="button" class="tiny-link-btn" data-toggle-tr="${App.escapeHtml(m.id)}">
                ${isExpanded ? "Hide transcript" : "Read transcript"}
              </button>
              <button type="button" class="delete-mem-btn" data-del-mem="${App.escapeHtml(m.id)}">Remove</button>
            </div>
            ${
              isExpanded && m.transcript
                ? `<div class="polaroid-transcript-box">${App.escapeHtml(m.transcript)}</div>`
                : ""
            }
          </article>
        `;
      })
      .join("");

    wall.querySelectorAll("[data-toggle-tr]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.dataset.toggleTr;
        if (local.expandedTranscripts.has(id)) local.expandedTranscripts.delete(id);
        else local.expandedTranscripts.add(id);
        renderMemoryWall();
      });
    });

    wall.querySelectorAll("[data-del-mem]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await App.apiJson(`/api/memories/${btn.dataset.delMem}`, { method: "DELETE" });
          await App.refreshOverview();
          App.showToast("Polaroid removed from jar.");
        } catch (err) {
          App.showToast(err.message, "error");
        }
      });
    });
  }

  function setPendingAudio(file) {
    local.pendingAudioFile = file;
    const label = document.getElementById("selected-audio-label");
    const dz = document.getElementById("audio-dropzone");
    const btn = document.getElementById("transcribe-btn");
    if (file) {
      label.textContent = `Ready: ${file.name || "recorded-voice.webm"} (${Math.max(1, Math.round(file.size / 1024))} KB)`;
      dz.classList.add("has-file");
      btn.disabled = false;
    } else {
      label.textContent = "Drop a family voice note here (.wav, .mp3, .m4a, .webm)";
      dz.classList.remove("has-file");
      btn.disabled = true;
    }
  }

  async function toggleRecording() {
    const btn = document.getElementById("record-btn");
    const timer = document.getElementById("rec-timer");
    if (local.mediaRecorder && local.mediaRecorder.state === "recording") {
      local.mediaRecorder.stop();
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      App.showToast("Microphone recording is unavailable in this browser. Try uploading a clip.", "error");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      local.recordingChunks = [];
      const mr = new MediaRecorder(stream);
      local.mediaRecorder = mr;
      mr.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) local.recordingChunks.push(ev.data);
      };
      mr.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        window.clearInterval(local.recordingTimerId);
        btn.classList.remove("is-recording");
        btn.innerHTML = `<span class="mic-dot" aria-hidden="true"></span> Record Voice`;
        timer.hidden = true;
        const blob = new Blob(local.recordingChunks, { type: "audio/webm" });
        const file = new File([blob], `voice-note-${Date.now()}.webm`, { type: "audio/webm" });
        setPendingAudio(file);
        App.showToast("Voice clip captured — click Save Polaroid!", "success");
      };
      mr.start();
      local.recordingStartedAt = Date.now();
      btn.classList.add("is-recording");
      btn.textContent = "■ Stop Recording";
      timer.hidden = false;
      local.recordingTimerId = window.setInterval(() => {
        const secs = Math.floor((Date.now() - local.recordingStartedAt) / 1000);
        const mm = String(Math.floor(secs / 60)).padStart(2, "0");
        const ss = String(secs % 60).padStart(2, "0");
        timer.textContent = `● ${mm}:${ss}`;
      }, 400);
    } catch (err) {
      App.showToast("Could not access microphone: " + err.message, "error");
    }
  }

  async function handleTranscribeVoiceNote() {
    if (!local.pendingAudioFile) return;
    const btn = document.getElementById("transcribe-btn");
    const cid = document.getElementById("voice-contact-select").value;
    const contact = App.state.contacts.find((c) => c.id === cid);
    const hint = document.getElementById("voice-source-hint").value;

    const fd = new FormData();
    fd.append("file", local.pendingAudioFile);
    fd.append("source_hint", hint);
    fd.append("contact_id", cid || "");
    fd.append("contact_name", contact?.name || "Family");
    fd.append("save_memory", "true");

    App.setButtonLoading(btn, true);
    try {
      const data = await App.apiJson("/api/voice-note", { method: "POST", body: fd });
      setPendingAudio(null);
      await App.refreshOverview();
      App.showToast(`Polaroid saved: "${data.keepsake_title}"`, "success");
    } catch (err) {
      App.showToast(err.message, "error");
    } finally {
      App.setButtonLoading(btn, false);
    }
  }

  async function handleManualMemory() {
    const title = document.getElementById("manual-mem-title").value.trim();
    const recap = document.getElementById("manual-mem-recap").value.trim();
    const followUp = document.getElementById("manual-mem-followup").value.trim();
    const cid = document.getElementById("voice-contact-select").value;
    const contact = App.state.contacts.find((c) => c.id === cid);

    if (!title || !recap) {
      App.showToast("Add a short title and recap note to pin a Polaroid.", "error");
      return;
    }
    try {
      await App.apiJson("/api/memories", {
        method: "POST",
        body: JSON.stringify({
          contact_id: cid || null,
          title,
          transcript: recap,
          translation: recap,
          recap,
          follow_up: followUp,
          source: "note",
          language_code: contact?.language_code || "hi-IN",
        }),
      });
      document.getElementById("manual-mem-title").value = "";
      document.getElementById("manual-mem-recap").value = "";
      document.getElementById("manual-mem-followup").value = "";
      await App.refreshOverview();
      App.showToast("Keepsake Polaroid pinned to SQLite!", "success");
    } catch (err) {
      App.showToast(err.message, "error");
    }
  }

  // =========================================================================
  // WORKSPACE 4: FESTIVAL & BIRTHDAY CALENDAR
  // =========================================================================
  function renderOccasions() {
    const grid = document.getElementById("occasions-list");
    if (!grid) return;
    const list = App.state.occasions || [];
    if (!list.length) {
      grid.innerHTML = `<div class="empty-state">No upcoming milestones yet. Add a family birthday or festival!</div>`;
      return;
    }

    grid.innerHTML = list
      .map((o) => {
        const daysText =
          o.days_away === 0 ? "Today!" : o.days_away === 1 ? "Tomorrow" : `In ${o.days_away ?? "—"} days`;
        return `
          <article class="occasion-card">
            <div class="occ-top">
              <span class="occ-kind kind-${App.escapeHtml(o.kind)}">${App.escapeHtml(o.kind)}</span>
              <span class="occ-days">${App.escapeHtml(daysText)} · ${App.escapeHtml(o.date_md)}</span>
            </div>
            <h3 class="occ-title">${App.escapeHtml(o.title)}</h3>
            <p class="occ-meta">${App.escapeHtml(o.contact_name)} · ${App.escapeHtml(o.language_name || "Hindi")}</p>
            <p class="occ-note">${App.escapeHtml(o.reminder_note || "Send a warm call or spoken wish.")}</p>
            <div class="occ-actions">
              <button type="button" class="btn btn-primary btn-sm" data-wish-occ="${App.escapeHtml(o.id)}">
                <span class="btn-spinner" hidden></span>
                Compose Wish
              </button>
              <button type="button" class="delete-mem-btn" data-del-occ="${App.escapeHtml(o.id)}">Delete</button>
            </div>
          </article>
        `;
      })
      .join("");

    grid.querySelectorAll("[data-wish-occ]").forEach((btn) => {
      btn.addEventListener("click", () => handleComposeWish(btn.dataset.wishOcc, btn));
    });
    grid.querySelectorAll("[data-del-occ]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await App.apiJson(`/api/occasions/${btn.dataset.delOcc}`, { method: "DELETE" });
          await App.refreshOverview();
          App.showToast("Milestone deleted.");
        } catch (err) {
          App.showToast(err.message, "error");
        }
      });
    });
  }

  async function handleComposeWish(occasionId, btn) {
    const body = document.getElementById("wish-preview-body");
    App.setButtonLoading(btn, true);
    try {
      const data = await App.apiJson(`/api/occasions/${occasionId}/wish`, { method: "POST" });
      const langShort = App.LANGUAGES[data.language_code]?.short || "IN";
      body.innerHTML = `
        <div class="airmail-postcard">
          <div class="postcard-inner">
            <div class="postcard-top">
              <div>
                <span class="postcard-stamp-text">${App.escapeHtml(data.occasion.title.toUpperCase())}</span>
                <div class="postcard-to">For: <span class="handwritten-lg">${App.escapeHtml(data.occasion.contact_name)}</span></div>
              </div>
              <div class="postage-stamp" aria-hidden="true">
                <span class="stamp-lang">${App.escapeHtml(langShort)}</span>
                <span class="stamp-heart">♥</span>
                <span class="stamp-date">${App.escapeHtml(data.occasion.date_md)}</span>
              </div>
            </div>
            <div class="postcard-native">${App.escapeHtml(data.translated_text)}</div>
            <div class="roman-guide-box">
              <span class="roman-label">Pronunciation (Roman guide)</span>
              <p class="roman-text">${App.escapeHtml(data.transliterated_text || "—")}</p>
            </div>
            <p style="font-size:0.8rem;color:var(--muted-clay);margin:0;"><em>"${App.escapeHtml(data.wish_en)}"</em></p>
            <div class="postcard-footer">
              <button type="button" class="btn btn-teal btn-sm" id="wish-speak-btn">▶ Hear Wish</button>
              <button type="button" class="btn btn-paper btn-sm" id="wish-copy-btn">Copy WhatsApp</button>
            </div>
          </div>
        </div>
      `;

      document.getElementById("wish-speak-btn")?.addEventListener("click", () => {
        App.speakText(data.translated_text, data.language_code, data.occasion.speaker);
      });
      document.getElementById("wish-copy-btn")?.addEventListener("click", () => {
        const msg = `${data.translated_text}\n(${data.transliterated_text || ""})\n\n${data.wish_en}`;
        navigator.clipboard?.writeText(msg).then(() => App.showToast("Wish copied for WhatsApp!", "success"));
      });

      await App.refreshOverview();
      App.showToast(`Wish crafted in ${data.language_name} & saved to archive!`, "success");
    } catch (err) {
      App.showToast(err.message, "error");
    } finally {
      App.setButtonLoading(btn, false);
    }
  }

  // =========================================================================
  // WORKSPACE 5: ASK FAMILY JOURNAL (SQLITE FTS5 RAG)
  // =========================================================================
  async function handleAskJournal(question) {
    const q = (question || "").trim();
    if (!q) return;
    const btn = document.getElementById("journal-submit-btn");
    const box = document.getElementById("journal-results");
    const contactId = document.getElementById("journal-scope-select").value || null;

    App.setButtonLoading(btn, true);
    box.innerHTML = `<div class="empty-state">Searching your SQLite FTS5 family journal &amp; synthesizing with Sarvam 105B…</div>`;
    try {
      const data = await App.apiJson("/api/ask-journal", {
        method: "POST",
        body: JSON.stringify({ question: q, contact_id: contactId }),
      });

      const cites = (data.citations || [])
        .map(
          (ci) => `
          <button type="button" class="citation-card" data-cite-cid="${App.escapeHtml(ci.contact_id)}" data-cite-type="${App.escapeHtml(ci.entity_type)}">
            <div class="citation-head">
              <span>[${ci.index}] ${App.escapeHtml(ci.contact_name)}</span>
              <span style="text-transform:uppercase;">${App.escapeHtml(ci.entity_type)}</span>
            </div>
            <h4 class="citation-title">${App.escapeHtml(ci.title)}</h4>
            <p class="citation-snippet">${App.escapeHtml(ci.snippet)}</p>
          </button>
        `
        )
        .join("");

      box.innerHTML = `
        <div class="journal-answer-card">
          <div class="step-header" style="margin-bottom:8px;">
            <span class="whisper-label">Journal Assistant</span>
            <span class="model-tag">FTS5 BM25 · Sarvam 105B</span>
          </div>
          <p class="journal-answer-text">${App.escapeHtml(data.answer)}</p>
        </div>
        <h3 style="font-family:var(--font-display);font-size:1.02rem;margin:10px 0;">Cited Memories &amp; Calls</h3>
        <div class="citations-grid">${cites || `<div class="empty-state">No direct citations.</div>`}</div>
      `;

      box.querySelectorAll(".citation-card").forEach((card) => {
        card.addEventListener("click", () => {
          const cid = card.dataset.citeCid;
          const typ = card.dataset.citeType;
          if (cid) App.selectContact(cid);
          if (typ === "memory") App.switchTab("memories");
          else if (typ === "postcard") App.switchTab("studio");
          else if (typ === "occasion") App.switchTab("occasions");
          else App.switchTab("circle");
        });
      });
    } catch (err) {
      box.innerHTML = `<div class="empty-state">${App.escapeHtml(err.message)}</div>`;
      App.showToast(err.message, "error");
    } finally {
      App.setButtonLoading(btn, false);
    }
  }

  // =========================================================================
  // WORKSPACE 6: CONNECTION WARMTH ANALYTICS (HEATMAP + SVG CHARTS)
  // =========================================================================
  async function loadAnalytics() {
    try {
      const data = await App.apiJson("/api/analytics");
      renderAnalytics(data);
      local.analyticsLoaded = true;
    } catch (err) {
      App.showToast(err.message, "error");
    }
  }

  function renderAnalytics(data) {
    const s = data.summary || {};
    const kpiEl = document.getElementById("analytics-kpis");
    if (kpiEl) {
      kpiEl.innerHTML = `
        <div class="kpi-card"><strong>${s.total_calls || 0}</strong><span>Total calls logged</span></div>
        <div class="kpi-card"><strong>${s.total_minutes || 0}m</strong><span>Minutes with family</span></div>
        <div class="kpi-card"><strong>${s.avg_duration || 0}m</strong><span>Avg call warmth</span></div>
        <div class="kpi-card"><strong>${s.streak_weeks || 0} wk</strong><span>Weekly streak</span></div>
        <div class="kpi-card"><strong>${s.memory_count || 0}</strong><span>Polaroid keepsakes</span></div>
        <div class="kpi-card"><strong>${s.audio_cache_hits || 0}</strong><span>TTS cache replays</span></div>
      `;
    }

    // 16-week Call Cadence Heatmap
    const hmEl = document.getElementById("cadence-heatmap");
    if (hmEl) {
      const cells = (data.heatmap || [])
        .map(
          (cell) =>
            `<i class="hm-cell hm-l${cell.level}" title="${App.escapeHtml(cell.date)}: ${cell.count} call(s), ${cell.minutes} min"></i>`
        )
        .join("");
      hmEl.innerHTML = `<div class="hm-grid">${cells}</div>`;
    }

    // Minutes With Family SVG Bar Chart
    const barEl = document.getElementById("minutes-bar-chart");
    if (barEl) {
      const rows = data.minutes_by_contact || [];
      const maxMin = Math.max(10, ...rows.map((r) => r.minutes || 0));
      const rowH = 34;
      const svgH = Math.max(120, rows.length * rowH + 14);
      const bars = rows
        .map((r, i) => {
          const y = i * rowH + 10;
          const w = Math.max(6, Math.round(((r.minutes || 0) / maxMin) * 280));
          return `
            <g>
              <text x="0" y="${y + 15}" fill="var(--ink)" font-size="12" font-weight="600">${App.escapeHtml(r.name)}</text>
              <rect x="82" y="${y + 2}" width="280" height="18" rx="9" fill="var(--surface-biscuit)" />
              <rect x="82" y="${y + 2}" width="${w}" height="18" rx="9" fill="${App.escapeHtml(r.color || "#EA580C")}" />
              <text x="370" y="${y + 15}" fill="var(--muted-clay)" font-size="11.5" font-weight="600">${r.minutes}m (${r.calls})</text>
            </g>
          `;
        })
        .join("");
      barEl.innerHTML = `<svg viewBox="0 0 440 ${svgH}" role="img" aria-label="Minutes spent calling each family member">${bars}</svg>`;
    }

    // Relationship Balance SVG Donut Ring
    const balEl = document.getElementById("balance-ring-chart");
    if (balEl) {
      const groups = data.relationship_balance || [];
      const total = Math.max(1, groups.reduce((acc, g) => acc + g.minutes, 0));
      const r = 56;
      const circ = 2 * Math.PI * r;
      let offsetAcc = 0;
      const segs = groups
        .map((g) => {
          const len = (g.minutes / total) * circ;
          const seg = `<circle cx="76" cy="76" r="${r}" fill="none" stroke="${App.escapeHtml(g.color)}" stroke-width="20"
            stroke-dasharray="${len.toFixed(1)} ${circ.toFixed(1)}"
            stroke-dashoffset="${(-offsetAcc).toFixed(1)}" />`;
          offsetAcc += len;
          return seg;
        })
        .join("");
      const legend = groups
        .map(
          (g) =>
            `<div><span class="legend-dot" style="background:${App.escapeHtml(g.color)}"></span><strong>${App.escapeHtml(g.label)}</strong> · ${Math.round((g.minutes / total) * 100)}% (${g.minutes}m)</div>`
        )
        .join("");
      balEl.innerHTML = `
        <svg width="152" height="152" viewBox="0 0 152 152" style="transform:rotate(-90deg);" role="img" aria-label="Relationship balance ring">
          <circle cx="76" cy="76" r="${r}" fill="none" stroke="var(--surface-biscuit)" stroke-width="20" />
          ${segs}
        </svg>
        <div class="balance-legend">${legend}</div>
      `;
    }

    // Call Moods & Cache Stats
    const moodEl = document.getElementById("mood-summary");
    if (moodEl) {
      const pills = (data.moods || [])
        .map((m) => `<span class="mood-pill">${App.escapeHtml(m.mood)} <strong>${m.count}</strong></span>`)
        .join("");
      moodEl.innerHTML = `
        <div class="mood-pills">${pills || `<span class="empty-state">No moods logged yet.</span>`}</div>
        <div class="dossier-mini-box" style="margin-top:8px;">
          <span class="dossier-label">SQLite Bulbul v3 Audio Cache</span>
          <p class="dossier-value">${s.audio_cache_entries || 0} clips stored · ${s.audio_cache_hits || 0} instant replays saved</p>
        </div>
      `;
    }
  }

  // =========================================================================
  // WIRE EVENTS
  // =========================================================================
  function bindStudioEvents() {
    // Memories workspace
    document.getElementById("record-btn")?.addEventListener("click", toggleRecording);
    document.getElementById("audio-file-input")?.addEventListener("change", (e) => {
      const file = e.target.files?.[0];
      if (file) setPendingAudio(file);
    });
    const dz = document.getElementById("audio-dropzone");
    dz?.addEventListener("click", () => document.getElementById("audio-file-input")?.click());
    dz?.addEventListener("dragover", (e) => {
      e.preventDefault();
      dz.classList.add("is-dragover");
    });
    dz?.addEventListener("dragleave", () => dz.classList.remove("is-dragover"));
    dz?.addEventListener("drop", (e) => {
      e.preventDefault();
      dz.classList.remove("is-dragover");
      const file = e.dataTransfer?.files?.[0];
      if (file) setPendingAudio(file);
    });
    document.getElementById("transcribe-btn")?.addEventListener("click", handleTranscribeVoiceNote);
    document.getElementById("save-manual-mem-btn")?.addEventListener("click", handleManualMemory);

    document.getElementById("filter-all-btn")?.addEventListener("click", () => {
      local.memoryFilter = "all";
      document.getElementById("filter-all-btn").classList.add("is-active");
      document.getElementById("filter-active-btn").classList.remove("is-active");
      renderMemoryWall();
    });
    document.getElementById("filter-active-btn")?.addEventListener("click", () => {
      local.memoryFilter = "active";
      document.getElementById("filter-active-btn").classList.add("is-active");
      document.getElementById("filter-all-btn").classList.remove("is-active");
      renderMemoryWall();
    });
    document.getElementById("memory-search-input")?.addEventListener("input", (e) => {
      local.memorySearch = e.target.value;
      renderMemoryWall();
    });

    // Occasion modal
    document.getElementById("open-occasion-modal-btn")?.addEventListener("click", () => {
      document.getElementById("occasion-modal").hidden = false;
    });
    document.getElementById("close-occasion-modal")?.addEventListener("click", () => {
      document.getElementById("occasion-modal").hidden = true;
    });
    document.getElementById("of-cancel-btn")?.addEventListener("click", () => {
      document.getElementById("occasion-modal").hidden = true;
    });
    document.getElementById("occasion-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await App.apiJson("/api/occasions", {
          method: "POST",
          body: JSON.stringify({
            title: document.getElementById("of-title").value.trim(),
            date_md: document.getElementById("of-date-md").value.trim(),
            kind: document.getElementById("of-kind").value,
            contact_id: document.getElementById("of-contact").value || null,
            reminder_note: document.getElementById("of-note").value.trim(),
          }),
        });
        document.getElementById("occasion-form").reset();
        document.getElementById("occasion-modal").hidden = true;
        await App.refreshOverview();
        App.showToast("Milestone saved to calendar!", "success");
      } catch (err) {
        App.showToast(err.message, "error");
      }
    });

    // Ask Family Journal
    document.querySelectorAll(".prompt-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const q = chip.dataset.q || "";
        document.getElementById("journal-input").value = q;
        handleAskJournal(q);
      });
    });
    document.getElementById("journal-form")?.addEventListener("submit", (e) => {
      e.preventDefault();
      handleAskJournal(document.getElementById("journal-input").value);
    });
  }

  App.onStateChange((st) => {
    renderMemoryWall();
    renderOccasions();
    if (st.activeTab === "analytics") loadAnalytics();
  });

  document.addEventListener("DOMContentLoaded", () => {
    bindStudioEvents();
    renderMemoryWall();
    renderOccasions();
  });
})();
