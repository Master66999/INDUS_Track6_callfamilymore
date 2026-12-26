/* Sūtra Circle v2 — Home Frequency FM Analog Studio FX (zero backend coupling) */
(() => {
  'use strict';

  const DISPATCH_SFX = [
    { match: /prep|call|log|save/i, text: 'SIGNAL LOCKED ✦', cls: 'teal' },
    { match: /postcard|translate|starter|wish/i, text: 'AIR-MAIL DISPATCH ✉', cls: '' },
    { match: /speak|listen|play|audio/i, text: 'ON AIR 📻', cls: '' },
    { match: /voice|record|note|polaroid/i, text: 'TAPE REC ●', cls: 'coral' },
    { match: /journal|ask|search/i, text: 'ARCHIVE SCAN ⌕', cls: 'teal' },
  ];

  function spawnSfx(x, y, text, cls = '') {
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
    const el = document.createElement('div');
    el.className = `radio-sfx-pop ${cls}`;
    el.textContent = text;
    el.style.left = `${Math.max(100, Math.min(window.innerWidth - 100, x))}px`;
    el.style.top = `${Math.max(60, Math.min(window.innerHeight - 60, y))}px`;
    document.body.appendChild(el);
    setTimeout(() => el.remove(), 960);
  }

  function injectStudioBanner() {
    const pulse = document.getElementById('circle-pulse');
    if (!pulse || document.getElementById('radioStudioBanner')) return;
    const banner = document.createElement('section');
    banner.id = 'radioStudioBanner';
    banner.className = 'radio-studio-banner';
    banner.innerHTML = `
      <div class="radio-banner-left">
        <span class="radio-on-air-badge">
          <span class="radio-on-air-dot" aria-hidden="true"></span>
          ON AIR
        </span>
        <div>
          <div class="radio-kicker">Home Frequency · Shortwave &amp; Cassette Studio</div>
          <div class="radio-headline">Tune in to the voices that feel like home</div>
        </div>
      </div>
      <div class="radio-banner-right">
        <div class="radio-vu-meter" aria-hidden="true">
          <span class="radio-vu-bar"></span>
          <span class="radio-vu-bar"></span>
          <span class="radio-vu-bar"></span>
          <span class="radio-vu-bar"></span>
          <span class="radio-vu-bar"></span>
          <span class="radio-vu-bar"></span>
        </div>
        <div class="radio-tuner-chip">
          <span id="radioFreqLabel" class="radio-freq-readout">108.4 FM · CLEAR</span>
          <span id="radioStatsLabel" class="radio-tuner-sub">0 min broadcast this month</span>
        </div>
      </div>
    `;
    pulse.parentNode.insertBefore(banner, pulse);
  }

  function syncStudioHud() {
    const minsEl = document.getElementById('metric-minutes-count');
    const overdueEl = document.getElementById('metric-overdue-count');
    const freqEl = document.getElementById('radioFreqLabel');
    const statsEl = document.getElementById('radioStatsLabel');
    if (!minsEl || !freqEl || !statsEl) return;

    const mins = parseInt(minsEl.textContent, 10) || 0;
    const overdue = parseInt(overdueEl?.textContent, 10) || 0;

    freqEl.textContent = overdue > 0
      ? `108.4 FM · ${overdue} QUEUED`
      : '108.4 FM · ALL CLEAR';
    statsEl.textContent = `${mins} min broadcast this month`;
  }

  function wireStudioClicks() {
    document.addEventListener('click', (e) => {
      const btn = e.target.closest('button, .btn');
      if (!btn) return;
      const label = `${btn.id} ${btn.textContent}`.trim();
      const hit = DISPATCH_SFX.find((item) => item.match.test(label));
      if (hit) {
        const rect = btn.getBoundingClientRect();
        spawnSfx(rect.left + rect.width / 2, rect.top, hit.text, hit.cls);
      }
    });
  }

  function init() {
    injectStudioBanner();
    syncStudioHud();
    wireStudioClicks();

    const minsEl = document.getElementById('metric-minutes-count');
    const overdueEl = document.getElementById('metric-overdue-count');
    const obs = new MutationObserver(syncStudioHud);
    if (minsEl) obs.observe(minsEl, { childList: true, characterData: true, subtree: true });
    if (overdueEl) obs.observe(overdueEl, { childList: true, characterData: true, subtree: true });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
