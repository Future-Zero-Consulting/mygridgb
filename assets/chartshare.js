/* chartshare.js — download / share any Chart.js chart as a branded PNG card.
 *
 *   ChartShare.attach('my-canvas-id', {
 *     title:    'Chart headline',
 *     subtitle: 'optional one-liner',       // optional
 *     source:   'Source: NESO, National Gas' // optional
 *   });
 *
 * Uses the chart's own rendered pixels (chart.toBase64Image) so the export
 * matches the site exactly, then frames it with MyGridGB branding.
 */
(function () {
  // Fixed brand colours for the on-page Share/Download toolbar itself --
  // unlike the exported card (see theme() below), this always sits on
  // whichever page it's attached to, so it keeps one constant brand look.
  const UI_BRAND = '#1a4d7a';
  const UI_INK   = '#1f2937';
  const SERIF = "'DM Serif Display', Georgia, serif";
  const SANS  = "'DM Sans', system-ui, -apple-system, Arial, sans-serif";
  const SITE  = 'mygridgb.co.uk';

  // Read the site's current theme (light/dark) straight from its own CSS
  // variables, so the exported card matches whatever the page looks like
  // right now instead of always rendering as a fixed light-mode card.
  function theme() {
    const cs = getComputedStyle(document.documentElement);
    const v = name => cs.getPropertyValue(name).trim();
    return { BRAND: v('--brand'), INK: v('--text'), MUTED: v('--muted'), BG: v('--surface') };
  }

  const fmtDate = d => d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  const fmtDateTime = d => d.toLocaleString('en-GB', {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/London'
  }) + ' UK time';

  // Resolve the pixel source to draw for a given chart element + type.
  // Chart.js: draws straight from the live canvas. Plotly: renders a fresh
  // PNG via Plotly.toImage (Plotly draws to an internal canvas that isn't
  // reliably readable directly) and loads it into an <img>.
  async function resolveSource(id, opts) {
    const el = document.getElementById(id);
    if (!el) throw new Error('No chart found for #' + id);
    if (opts.type === 'plotly') {
      if (!window.Plotly) throw new Error('Plotly not loaded for #' + id);
      const rect = el.getBoundingClientRect();
      const cw = Math.round(rect.width) || el.clientWidth;
      const ch = Math.round(rect.height) || el.clientHeight;
      const dataUrl = await Plotly.toImage(el, { format: 'png', width: cw, height: ch, scale: 2 });
      const img = await new Promise((res, rej) => {
        const i = new Image();
        i.onload = () => res(i);
        i.onerror = rej;
        i.src = dataUrl;
      });
      return { src: img, cw, ch };
    }
    const chart = window.Chart && Chart.getChart(id);
    if (!chart) throw new Error('No chart found for #' + id);
    const rect = chart.canvas.getBoundingClientRect();
    const cw = Math.round(rect.width) || chart.canvas.width;
    const ch = Math.round(rect.height) || chart.canvas.height;
    // The export card now matches the page's current theme (see theme()
    // above), so the live chart's own colours -- already themed the same
    // way -- are already correct to capture as-is.
    return { src: chart.canvas, cw, ch };
  }

  // Draw the branded card and return a canvas.
  async function buildCard(source, opts) {
    if (document.fonts && document.fonts.ready) { try { await document.fonts.ready; } catch (e) {} }

    const { BRAND, INK, MUTED, BG } = theme();
    const { src, cw, ch } = source;

    // Optional side list (e.g. the homepage's per-fuel bars) drawn to the
    // right of the chart image, mirroring the on-page .fuel-list layout.
    const list = opts.sideList || null;
    const LIST_GAP = list ? 28 : 0;
    const LIST_W = list ? 250 : 0;
    const ROW_H = 27;
    const listH = list ? list.length * ROW_H : 0;
    const bodyH = Math.max(ch, listH);

    const PAD = 32;
    const rowWord = 34, rowTitle = opts.title ? 30 : 0, rowSub = opts.subtitle ? 22 : 0, gap = 18;
    const HEAD = PAD + rowWord + rowTitle + rowSub + gap;    // matches the draw cursor below
    const FOOT = 44;
    const W = cw + LIST_GAP + LIST_W + PAD * 2;
    const H = HEAD + bodyH + FOOT + PAD;
    const S = 2;                                             // retina scale

    const out = document.createElement('canvas');
    out.width = W * S;
    out.height = H * S;
    const g = out.getContext('2d');
    g.scale(S, S);

    // background
    g.fillStyle = BG;
    g.fillRect(0, 0, W, H);

    // ── header ──
    let y = PAD;
    g.textBaseline = 'alphabetic';
    g.font = `400 22px ${SERIF}`;
    g.fillStyle = BRAND;
    g.fillText('MyGridGB', PAD, y + 18);
    g.font = `500 13px ${SANS}`;
    g.fillStyle = MUTED;
    g.textAlign = 'right';
    g.fillText(SITE, W - PAD, y + 16);
    g.textAlign = 'left';
    y += rowWord;

    if (opts.title) {
      g.font = `600 19px ${SANS}`;
      g.fillStyle = INK;
      g.fillText(opts.title, PAD, y + 18, W - PAD * 2);
      y += rowTitle;
    }
    if (opts.subtitle) {
      g.font = `400 13px ${SANS}`;
      g.fillStyle = MUTED;
      g.fillText(opts.subtitle, PAD, y + 13, W - PAD * 2);
      y += rowSub;
    }
    y += gap;

    // ── chart ──
    g.drawImage(src, PAD, y + (bodyH - ch) / 2, cw, ch);

    // ── side list ──
    if (list) {
      const lx = PAD + cw + LIST_GAP;
      const barX = lx + 128, barW = 60;
      let ly = y + (bodyH - listH) / 2;
      list.forEach(item => {
        const cy = ly + ROW_H / 2;
        g.fillStyle = item.color;
        g.beginPath(); g.arc(lx + 5, cy, 5, 0, Math.PI * 2); g.fill();

        g.font = `600 12.5px ${SANS}`;
        g.fillStyle = INK;
        g.textAlign = 'left';
        g.fillText(item.gwLabel, lx + 16, cy + 4);
        const gwW = g.measureText(item.gwLabel).width;

        g.font = `400 12.5px ${SANS}`;
        g.fillStyle = MUTED;
        g.fillText(item.label, lx + 24 + gwW, cy + 4, barX - (lx + 24 + gwW) - 10);

        g.fillStyle = '#eef1f4';
        g.fillRect(barX, cy - 3, barW, 6);
        g.fillStyle = item.color;
        g.fillRect(barX, cy - 3, barW * Math.min(1, item.pct / 100), 6);

        g.font = `600 12.5px ${SANS}`;
        g.fillStyle = INK;
        g.textAlign = 'right';
        g.fillText(item.pct + '%', W - PAD, cy + 4);
        g.textAlign = 'left';

        ly += ROW_H;
      });
    }

    // ── footer ──
    const fy = HEAD + bodyH + PAD - 8;
    g.font = `400 12px ${SANS}`;
    g.fillStyle = MUTED;
    if (opts.source) g.fillText(opts.source, PAD, fy + 14, W - PAD * 2 - 160);
    g.textAlign = 'right';
    g.fillText('As of ' + (opts.timestamp ? fmtDateTime(new Date()) : fmtDate(new Date())), W - PAD, fy + 14);
    g.textAlign = 'left';

    return out;
  }

  // Combine several Chart.js canvases into one branded card, each with its
  // own small heading/total drawn above it (e.g. two side-by-side panels
  // that are normally compared together and should be shared as one image).
  async function buildMultiCard(panels, opts) {
    if (document.fonts && document.fonts.ready) { try { await document.fonts.ready; } catch (e) {} }

    const { BRAND, INK, MUTED, BG } = theme();
    const PAD = 32;
    const GAP = 28;
    const PANEL_HEAD = 46;
    const rowWord = 34, rowTitle = opts.title ? 30 : 0, rowSub = opts.subtitle ? 22 : 0, gap = 18;
    const HEAD = PAD + rowWord + rowTitle + rowSub + gap;
    const FOOT = 44;
    const bodyH = Math.max(...panels.map(p => p.ch));
    const totalChartW = panels.reduce((s, p) => s + p.cw, 0) + GAP * (panels.length - 1);
    const W = totalChartW + PAD * 2;
    const H = HEAD + PANEL_HEAD + bodyH + FOOT + PAD;
    const S = 2;

    const out = document.createElement('canvas');
    out.width = W * S;
    out.height = H * S;
    const g = out.getContext('2d');
    g.scale(S, S);

    g.fillStyle = BG;
    g.fillRect(0, 0, W, H);

    let y = PAD;
    g.textBaseline = 'alphabetic';
    g.font = `400 22px ${SERIF}`;
    g.fillStyle = BRAND;
    g.fillText('MyGridGB', PAD, y + 18);
    g.font = `500 13px ${SANS}`;
    g.fillStyle = MUTED;
    g.textAlign = 'right';
    g.fillText(SITE, W - PAD, y + 16);
    g.textAlign = 'left';
    y += rowWord;

    if (opts.title) {
      g.font = `600 19px ${SANS}`;
      g.fillStyle = INK;
      g.fillText(opts.title, PAD, y + 18, W - PAD * 2);
      y += rowTitle;
    }
    if (opts.subtitle) {
      g.font = `400 13px ${SANS}`;
      g.fillStyle = MUTED;
      g.fillText(opts.subtitle, PAD, y + 13, W - PAD * 2);
      y += rowSub;
    }
    y += gap;

    let x = PAD;
    panels.forEach(p => {
      if (p.color) {
        g.fillStyle = p.color;
        g.beginPath(); g.arc(x + 5, y + 7, 5, 0, Math.PI * 2); g.fill();
      }
      g.font = `600 13px ${SANS}`;
      g.fillStyle = MUTED;
      g.fillText((p.heading || '').toUpperCase(), x + (p.color ? 16 : 0), y + 12);
      if (p.total) {
        g.font = `600 20px ${SERIF}`;
        g.fillStyle = BRAND;
        g.fillText(p.total, x + (p.color ? 16 : 0), y + 36);
      }
      g.drawImage(p.src, x, y + PANEL_HEAD + (bodyH - p.ch) / 2, p.cw, p.ch);
      x += p.cw + GAP;
    });

    const fy = HEAD + PANEL_HEAD + bodyH + PAD - 8;
    g.font = `400 12px ${SANS}`;
    g.fillStyle = MUTED;
    if (opts.source) g.fillText(opts.source, PAD, fy + 14, W - PAD * 2 - 160);
    g.textAlign = 'right';
    g.fillText('As of ' + fmtDate(new Date()), W - PAD, fy + 14);
    g.textAlign = 'left';

    return out;
  }

  async function makeMultiImage(panelDefs, opts) {
    const panels = await Promise.all(panelDefs.map(async pd => {
      const source = await resolveSource(pd.canvasId, opts);
      return Object.assign({}, source, { heading: pd.heading, total: pd.total, color: pd.color });
    }));
    const card = await buildMultiCard(panels, opts);
    const blob = await canvasToBlob(card);
    return { blob, dataUrl: card.toDataURL('image/png') };
  }

  function canvasToBlob(canvas) {
    return new Promise(res => canvas.toBlob(res, 'image/png'));
  }

  async function makeImage(canvasId, opts) {
    const source = await resolveSource(canvasId, opts);
    const card = await buildCard(source, opts);
    const blob = await canvasToBlob(card);
    return { blob, dataUrl: card.toDataURL('image/png') };
  }

  function download(dataUrl, filename) {
    const a = document.createElement('a');
    a.href = dataUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  }

  async function copyToClipboard(blob) {
    if (!navigator.clipboard || !window.ClipboardItem) return false;
    try { await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]); return true; }
    catch (e) { return false; }
  }

  // Share the image directly (no download step): native share sheet where
  // available, otherwise copy the PNG to the clipboard to paste into a post.
  async function share(blob, opts) {
    const file = new File([blob], (opts.filename || 'mygridgb') + '.png', { type: 'image/png' });
    if (navigator.canShare && navigator.canShare({ files: [file] })) {
      try {
        await navigator.share({ files: [file], title: opts.title || 'MyGridGB', text: opts.title || '', url: location.href });
        return 'shared';
      } catch (e) { if (e.name === 'AbortError') return 'shared'; }
    }
    if (await copyToClipboard(blob)) return 'copied';
    return 'failed';
  }

  let toastEl;
  function toast(msg) {
    if (!toastEl) {
      toastEl = document.createElement('div');
      toastEl.className = 'chartshare-toast';
      document.body.appendChild(toastEl);
    }
    toastEl.textContent = msg;
    toastEl.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(() => toastEl.classList.remove('show'), 2600);
  }

  function injectStyles() {
    if (document.getElementById('chartshare-css')) return;
    const s = document.createElement('style');
    s.id = 'chartshare-css';
    s.textContent = `
      .chartshare { display:flex; gap:8px; justify-content:flex-end; margin:10px 0 0; }
      .chartshare button { font-family:${SANS}; font-size:12.5px; font-weight:600; cursor:pointer;
        border-radius:999px; padding:7px 15px; display:inline-flex; align-items:center; gap:6px;
        transition:background .15s,border-color .15s,opacity .15s; }
      .chartshare .cs-primary { color:#fff; background:${UI_BRAND}; border:1px solid ${UI_BRAND}; }
      .chartshare .cs-primary:hover { background:#15406a; }
      .chartshare .cs-secondary { color:${UI_BRAND}; background:#fff; border:1px solid #cbd8e6; }
      .chartshare .cs-secondary:hover { background:#eef4fa; border-color:#a8cce4; }
      .chartshare button[disabled] { opacity:.6; cursor:default; }
      .chartshare svg { width:14px; height:14px; }
      .chartshare-toast { position:fixed; left:50%; bottom:26px; transform:translate(-50%,12px);
        background:${UI_INK}; color:#fff; font-family:${SANS}; font-size:13.5px; font-weight:500;
        padding:11px 18px; border-radius:10px; box-shadow:0 6px 24px rgba(0,0,0,.25); z-index:9999;
        opacity:0; pointer-events:none; transition:opacity .2s, transform .2s; }
      .chartshare-toast.show { opacity:1; transform:translate(-50%,0); }
    `;
    document.head.appendChild(s);
  }

  const ICON_DL = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2"/></svg>';
  const ICON_SH = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="M8.6 13.5l6.8 4M15.4 6.5l-6.8 4"/></svg>';

  const ChartShare = {
    export: makeImage,
    attach(canvasId, opts) {
      opts = opts || {};
      opts.filename = opts.filename || canvasId;
      injectStyles();
      const canvas = document.getElementById(canvasId);
      if (!canvas) return;
      const wrap = canvas.parentElement || canvas;
      // dedupe: skip if a toolbar was already placed just after this chart
      const sib = wrap.nextElementSibling;
      if (!opts.container && sib && sib.classList && sib.classList.contains('chartshare')) return;
      const bar = document.createElement('div');
      bar.className = 'chartshare';
      const shBtn = document.createElement('button');
      shBtn.className = 'cs-primary';
      shBtn.innerHTML = ICON_SH + '<span>Share image</span>';
      const dlBtn = document.createElement('button');
      dlBtn.className = 'cs-secondary';
      dlBtn.innerHTML = ICON_DL + '<span>Download</span>';
      bar.appendChild(shBtn);
      bar.appendChild(dlBtn);
      if (opts.container) document.querySelector(opts.container).appendChild(bar);
      else wrap.insertAdjacentElement('afterend', bar);

      // Re-read data-share-* attributes at click time (not just at attach
      // time) so a later change — e.g. updating the subtitle to reflect
      // whichever date range is currently selected — is picked up.
      const liveOpts = () => Object.assign({}, opts, {
        title: canvas.dataset.shareTitle || opts.title || '',
        subtitle: canvas.dataset.shareSubtitle || opts.subtitle || '',
        source: canvas.dataset.shareSource || opts.source || '',
        filename: canvas.dataset.shareFilename || opts.filename,
      });

      shBtn.addEventListener('click', async () => {
        shBtn.disabled = true;
        try {
          const o = liveOpts();
          const { blob, dataUrl } = await makeImage(canvasId, o);
          const r = await share(blob, o);
          if (r === 'copied') toast('Image copied – paste it straight into your post');
          else if (r === 'failed') { download(dataUrl, o.filename + '.png'); toast('Image downloaded'); }
        } catch (e) { console.error(e); }
        shBtn.disabled = false;
      });
      dlBtn.addEventListener('click', async () => {
        dlBtn.disabled = true;
        try { const o = liveOpts(); const { dataUrl } = await makeImage(canvasId, o); download(dataUrl, o.filename + '.png'); }
        catch (e) { console.error(e); }
        dlBtn.disabled = false;
      });
    },

    exportMulti: makeMultiImage,

    // Attach one combined share/download toolbar covering several charts at
    // once (e.g. two panels meant to be read side by side) into `container`.
    // `panelDefs`: [{ canvasId, heading, totalId, color }, ...]. `opts.subtitle`
    // can be a function returning the live subtitle string (e.g. current
    // date range) instead of a fixed one.
    attachMulti(container, panelDefs, opts) {
      opts = opts || {};
      injectStyles();
      const host = typeof container === 'string' ? document.querySelector(container) : container;
      if (!host) return;
      const bar = document.createElement('div');
      bar.className = 'chartshare';
      const shBtn = document.createElement('button');
      shBtn.className = 'cs-primary';
      shBtn.innerHTML = ICON_SH + '<span>Share image</span>';
      const dlBtn = document.createElement('button');
      dlBtn.className = 'cs-secondary';
      dlBtn.innerHTML = ICON_DL + '<span>Download</span>';
      bar.appendChild(shBtn);
      bar.appendChild(dlBtn);
      host.appendChild(bar);

      const liveOpts = () => {
        const subtitle = typeof opts.subtitle === 'function' ? opts.subtitle() : opts.subtitle;
        return Object.assign({}, opts, { subtitle });
      };
      const livePanels = () => panelDefs.map(pd => ({
        canvasId: pd.canvasId,
        heading: pd.heading,
        color: pd.color,
        total: pd.totalId ? (document.getElementById(pd.totalId) || {}).textContent : pd.total,
      }));

      shBtn.addEventListener('click', async () => {
        shBtn.disabled = true;
        try {
          const o = liveOpts();
          const { blob, dataUrl } = await makeMultiImage(livePanels(), o);
          const r = await share(blob, o);
          if (r === 'copied') toast('Image copied – paste it straight into your post');
          else if (r === 'failed') { download(dataUrl, (o.filename || 'mygridgb') + '.png'); toast('Image downloaded'); }
        } catch (e) { console.error(e); }
        shBtn.disabled = false;
      });
      dlBtn.addEventListener('click', async () => {
        dlBtn.disabled = true;
        try {
          const o = liveOpts();
          const { dataUrl } = await makeMultiImage(livePanels(), o);
          download(dataUrl, (o.filename || 'mygridgb') + '.png');
        } catch (e) { console.error(e); }
        dlBtn.disabled = false;
      });
    },
  };

  window.ChartShare = ChartShare;

  // ── declarative auto-init ──
  // Any <canvas data-share data-share-title="..." data-share-subtitle="..."
  // data-share-source="..." data-share-filename="..."> gets a toolbar once its
  // Chart.js chart exists (charts are usually created after an async fetch).
  function waitAndAttach(cv) {
    const isPlotly = cv.dataset.shareType === 'plotly';
    let n = 0;
    const t = setInterval(() => {
      const ready = isPlotly ? !!(window.Plotly && cv.data) : !!(window.Chart && Chart.getChart(cv));
      if (ready) {
        clearInterval(t);
        ChartShare.attach(cv.id, {
          title: cv.dataset.shareTitle || '',
          subtitle: cv.dataset.shareSubtitle || '',
          source: cv.dataset.shareSource || '',
          filename: cv.dataset.shareFilename || cv.id,
          container: cv.dataset.shareContainer || null,
          type: isPlotly ? 'plotly' : 'chartjs',
        });
      } else if (++n > 150) { clearInterval(t); }   // give up after ~30s
    }, 200);
  }
  function autoInit() { document.querySelectorAll('[data-share]').forEach(waitAndAttach); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', autoInit);
  else autoInit();
})();
