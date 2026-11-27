"""港股 K 線相似度比對系統 — Streamlit Community Cloud 免費雲端版."""

import datetime as dt
import hashlib
import json
import os
import time
from typing import Any, Dict, List, Optional, Tuple

import streamlit as st
import streamlit.components.v1 as components

from market_data import MarketDataCache, subtract_months
from sheet_loader import BreakoutSheetDB, COLUMN_LABELS, parse_sheet_date
from similarity import compute_similarity, extract_features

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data_cache")
os.makedirs(DATA_DIR, exist_ok=True)
DEFAULT_XLSX = os.path.join(BASE_DIR, "breakout_records.xlsx")
UPLOADED_XLSX = os.path.join(DATA_DIR, "uploaded_breakout_records.xlsx")


def hk_today_iso() -> str:
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)).date().isoformat()


@st.cache_resource(show_spinner="正在初始化股價快取資料庫...")
def get_market_cache() -> MarketDataCache:
    return MarketDataCache(DATA_DIR)


@st.cache_resource(show_spinner="正在載入突破記錄試算表...")
def load_sheet_db(xlsx_path: str, file_hash: str) -> BreakoutSheetDB:
    _ = file_hash  # cache-busting key when uploaded file changes
    return BreakoutSheetDB(xlsx_path)


def get_active_db() -> BreakoutSheetDB:
    path = UPLOADED_XLSX if os.path.exists(UPLOADED_XLSX) else DEFAULT_XLSX
    mtime = str(os.path.getmtime(path)) if os.path.exists(path) else "0"
    fhash = st.session_state.get("sheet_hash") or mtime
    return load_sheet_db(path, fhash)


def get_chart_pair(
    market: MarketDataCache,
    db: BreakoutSheetDB,
    ticker: str,
    end_date: str,
    after_trading_days: int = 0,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    stock_bars = market.get_window(
        ticker, end_date, months=3, after_trading_days=after_trading_days, force_refresh=force_refresh
    )
    hsi_after = after_trading_days + 5 if after_trading_days > 0 else 0
    hsi_bars = market.get_window(
        "^HSI", end_date, months=3, after_trading_days=hsi_after, force_refresh=force_refresh
    )
    hsi_by_date = {b["date"]: b for b in hsi_bars}
    aligned_hsi: List[Optional[Dict[str, Any]]] = []
    last_hsi = None
    for sb in stock_bars:
        d = sb["date"]
        if d in hsi_by_date:
            last_hsi = hsi_by_date[d]
            aligned_hsi.append(last_hsi)
        elif last_hsi is not None:
            aligned_hsi.append({**last_hsi, "date": d, "pct": 0.0})
        else:
            aligned_hsi.append(None)
    after_cnt = sum(1 for b in stock_bars if b["date"] > end_date)
    return {
        "ticker": ticker,
        "name": db.ticker_to_name.get(ticker, ticker),
        "start_date": subtract_months(end_date, 3),
        "end_date": stock_bars[-1]["date"] if stock_bars else end_date,
        "target_date": end_date,
        "after_days": after_cnt,
        "stock": stock_bars,
        "hsi": aligned_hsi if stock_bars else hsi_bars,
    }


def render_charts_html(
    query_payload: Optional[Dict[str, Any]],
    match_payload: Optional[Dict[str, Any]],
    view_mode: str,
    show_swings: bool,
) -> str:
    """Render synchronized High-DPI HTML5 Canvas charts matching exact user layout preferences."""
    cfg_json = json.dumps(
        {
            "query": query_payload,
            "match": match_payload,
            "viewMode": view_mode,
            "showSwings": show_swings,
        },
        ensure_ascii=False,
    )
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background: #0d1117;
    color: #e6edf3;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang HK", "Noto Sans TC", sans-serif;
    font-size: 12px;
  }}
  .legend {{
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
    font-size: 11px;
    margin-bottom: 8px;
    padding: 0 2px;
  }}
  .grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
  }}
  .grid.single {{ grid-template-columns: 1fr; }}
  @media (max-width: 900px) {{ .grid {{ grid-template-columns: 1fr; }} }}
  .col {{
    background: #161b22;
    border: 1px solid #2a3340;
    border-radius: 8px;
    padding: 9px 10px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .col-hdr {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    border-bottom: 1px solid #2a3340;
    padding-bottom: 5px;
    gap: 8px;
    flex-wrap: wrap;
  }}
  .col-title {{ font-weight: 700; font-size: 13px; color: #e6edf3; }}
  .col-sub {{ font-size: 11px; color: #8b949e; margin-top: 2px; }}
  .pill {{
    font-family: ui-monospace, monospace;
    font-weight: 700;
    font-size: 12px;
    padding: 2px 8px;
    border-radius: 999px;
    background: rgba(38,166,154,0.18);
    color: #5eead4;
  }}
  .box {{
    background: #0b0f14;
    border: 1px solid #222a35;
    border-radius: 6px;
    overflow: hidden;
  }}
  .infobar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 4px 9px;
    background: #111822;
    border-bottom: 1px solid #1e2733;
    min-height: 25px;
    gap: 8px;
    flex-wrap: wrap;
  }}
  .infobar .name {{ font-weight: 600; color: #cbd5e1; font-size: 11px; }}
  .readout {{
    font-family: ui-monospace, monospace;
    font-size: 12px;
    display: flex;
    gap: 8px;
  }}
  .up {{ color: #26a69a; font-weight: 600; }}
  .dn {{ color: #ef5350; font-weight: 600; }}
  canvas {{ display: block; width: 100%; cursor: crosshair; touch-action: pan-y; }}
</style>
</head>
<body>
<div class="legend">
  <span style="color:#26a69a">■ 升(綠)</span>
  <span style="color:#ef5350">■ 跌(紅)</span>
  <span style="color:#f59e0b">━ 10EMA</span>
  <span style="color:#38bdf8">━ 20EMA</span>
  <span style="color:#f8fafc">━ K</span>
  <span style="color:#f59e0b">━ D</span>
  <span style="color:#c084fc">━ J</span>
  <span style="color:#22d3ee">┆ 股頂</span>
  <span style="color:#4ade80">┆ 股底</span>
  <span style="color:#f472b6">┆ 市頂</span>
  <span style="color:#fb923c">┆ 市底</span>
</div>
<div class="grid" id="grid">
  <div class="col" id="qCol">
    <div class="col-hdr">
      <div>
        <div class="col-title" id="qTitle">目標個股（前 3 個月）</div>
        <div class="col-sub" id="qSub"></div>
      </div>
    </div>
    <div class="box">
      <div class="infobar">
        <span class="name" id="qSName">個股 K 線 · 10EMA · 20EMA · 成交量 · KDJ</span>
        <span class="readout" id="qSRead"></span>
      </div>
      <canvas id="qSCanvas"></canvas>
    </div>
    <div class="box">
      <div class="infobar">
        <span class="name">恒生指數 (^HSI) 同期走勢 · 10EMA · 20EMA · KDJ</span>
        <span class="readout" id="qHRead"></span>
      </div>
      <canvas id="qHCanvas"></canvas>
    </div>
  </div>

  <div class="col" id="mCol">
    <div class="col-hdr">
      <div>
        <div class="col-title" id="mTitle">歷史相似記錄（前 3 個月 + 後 10 交易日）</div>
        <div class="col-sub" id="mSub"></div>
      </div>
      <span class="pill" id="mPill" style="display:none;"></span>
    </div>
    <div class="box">
      <div class="infobar">
        <span class="name" id="mSName">個股 K 線 · 10EMA · 20EMA · 成交量 · KDJ</span>
        <span class="readout" id="mSRead"></span>
      </div>
      <canvas id="mSCanvas"></canvas>
    </div>
    <div class="box">
      <div class="infobar">
        <span class="name">恒生指數 (^HSI) 同期走勢 · 10EMA · 20EMA · KDJ</span>
        <span class="readout" id="mHRead"></span>
      </div>
      <canvas id="mHCanvas"></canvas>
    </div>
  </div>
</div>

<script>
const CFG = {cfg_json};
const PAD = {{ left: 8, right: 56, top: 8, bottom: 18 }};
const SHOW_SWINGS = Boolean(CFG.showSwings);

const STATE = {{
  query: {{ stockBars: [], hsiBars: [], markerDate: null, swings: [], hoverIdx: -1 }},
  match: {{ stockBars: [], hsiBars: [], markerDate: null, swings: [], hoverIdx: -1 }},
}};

function findRecentSwings(bars, endIdx) {{
  if (!bars || endIdx < 2) return [null, null];
  const limit = Math.min(endIdx, bars.length - 1);
  const findExt = (isPeak) => {{
    for (const hw of [4, 3, 2]) {{
      for (let i = limit - 1; i >= 1; i--) {{
        const b = bars[i];
        if (!b) continue;
        const win = [];
        for (let j = Math.max(0, i - hw); j <= Math.min(limit, i + hw); j++) if (bars[j]) win.push(bars[j]);
        if (win.length < 3) continue;
        if (isPeak ? b.high >= Math.max(...win.map(x => x.high)) : b.low <= Math.min(...win.map(x => x.low))) return i;
      }}
    }}
    let best = null;
    for (let i = Math.max(0, limit - 29); i <= limit; i++) {{
      if (!bars[i]) continue;
      if (best === null) {{ best = i; continue; }}
      if (isPeak ? bars[i].high > bars[best].high : bars[i].low < bars[best].low) best = i;
    }}
    return best;
  }};
  return [findExt(true), findExt(false)];
}}

function computeSwings(stockBars, hsiBars, markerDate) {{
  if (!stockBars || !stockBars.length) return [];
  let endIdx = stockBars.length - 1;
  if (markerDate) {{
    for (let i = 0; i < stockBars.length; i++) {{
      if (stockBars[i] && stockBars[i].date <= markerDate) endIdx = i;
    }}
  }}
  const out = [];
  const [sPk, sTr] = findRecentSwings(stockBars, endIdx);
  const [hPk, hTr] = findRecentSwings(hsiBars, endIdx);
  if (sPk !== null) out.push({{ idx: sPk, label: "股頂", color: "#22d3ee" }});
  if (sTr !== null) out.push({{ idx: sTr, label: "股底", color: "#4ade80" }});
  if (hPk !== null) out.push({{ idx: hPk, label: "市頂", color: "#f472b6" }});
  if (hTr !== null) out.push({{ idx: hTr, label: "市底", color: "#fb923c" }});
  return out;
}}

function drawLine(ctx, bars, xAt, yFn, color, width) {{
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.beginPath();
  let started = false;
  for (let i = 0; i < bars.length; i++) {{
    const b = bars[i];
    if (!b) {{ started = false; continue; }}
    const x = xAt(i), y = yFn(b);
    if (!started) {{ ctx.moveTo(x, y); started = true; }}
    else ctx.lineTo(x, y);
  }}
  ctx.stroke();
}}

function drawChart(canvas, bars, hoverIdx, isIndex, markerDate, swings) {{
  const dpr = window.devicePixelRatio || 1;
  const cssW = canvas.parentElement.clientWidth || 460;
  const cssH = isIndex ? 305 : 325;
  canvas.style.width = cssW + "px";
  canvas.style.height = cssH + "px";
  canvas.width = Math.round(cssW * dpr);
  canvas.height = Math.round(cssH * dpr);

  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);
  ctx.fillStyle = "#0b0f14";
  ctx.fillRect(0, 0, cssW, cssH);

  const valid = (bars || []).filter(Boolean);
  if (!valid.length) {{
    ctx.fillStyle = "#64748b";
    ctx.font = "12px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("暫無數據", cssW / 2, cssH / 2);
    return;
  }}

  const n = bars.length;
  const plotX = PAD.left;
  const plotW = cssW - PAD.left - PAD.right;
  const step = plotW / n;
  const candleW = Math.max(2, Math.min(9.5, step * 0.65));
  const usableH = cssH - PAD.top - PAD.bottom;
  const gap = 7;

  let priceTop = PAD.top, priceH, volTop = 0, volH = 0, kdjTop, kdjH;
  if (isIndex) {{
    priceH = Math.round((usableH - gap) * 0.75);
    kdjTop = priceTop + priceH + gap;
    kdjH = Math.max(24, usableH - priceH - gap);
  }} else {{
    priceH = Math.round((usableH - gap * 2) * 0.70);
    volTop = priceTop + priceH + gap;
    volH = Math.max(16, Math.round((usableH - gap * 2) * 0.12));
    kdjTop = volTop + volH + gap;
    kdjH = Math.max(20, usableH - priceH - volH - gap * 2);
  }}
  const xAt = i => plotX + (i + 0.5) * step;

  // Background vertical dotted lines BEHIND candles
  if (SHOW_SWINGS && swings && swings.length) {{
    const usedX = [];
    for (const m of swings) {{
      if (m.idx >= 0 && m.idx < n) {{
        const sx = Math.round(xAt(m.idx)) + 0.5;
        ctx.save();
        ctx.setLineDash([2, 4]);
        ctx.strokeStyle = m.color;
        ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(sx, PAD.top); ctx.lineTo(sx, cssH - PAD.bottom); ctx.stroke();
        ctx.restore();
        let tier = 0;
        for (const u of usedX) if (Math.abs(u.x - sx) < 28 && u.tier === tier) tier++;
        usedX.push({{ x: sx, tier }});
        ctx.fillStyle = m.color;
        ctx.font = "bold 9px sans-serif";
        ctx.textAlign = "left";
        ctx.fillText(m.label, sx + 2, PAD.top + 10 + tier * 11);
      }}
    }}
  }}

  if (markerDate) {{
    let mIdx = -1;
    for (let i = 0; i < n; i++) if (bars[i] && bars[i].date <= markerDate) mIdx = i;
    if (mIdx >= 0 && mIdx < n - 1) {{
      const mx = Math.round(xAt(mIdx)) + 0.5;
      ctx.save();
      ctx.setLineDash([1, 4]);
      ctx.strokeStyle = "#57534e";
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(mx, PAD.top); ctx.lineTo(mx, cssH - PAD.bottom); ctx.stroke();
      ctx.restore();
      ctx.fillStyle = "#a8a29e";
      ctx.font = "9px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("當日", mx, PAD.top + 8);
    }}
  }}

  // Price + EMA10 + EMA20
  let pMin = Infinity, pMax = -Infinity;
  for (const b of valid) {{
    pMin = Math.min(pMin, b.low, b.ema10, b.ema20);
    pMax = Math.max(pMax, b.high, b.ema10, b.ema20);
  }}
  const pPad = (pMax - pMin) * 0.06 || 1;
  pMin -= pPad; pMax += pPad;
  const yPrice = v => priceTop + (1 - (v - pMin) / (pMax - pMin)) * priceH;

  ctx.strokeStyle = "#1a222d";
  ctx.lineWidth = 1;
  ctx.fillStyle = "#64748b";
  ctx.font = "10px ui-monospace, monospace";
  ctx.textAlign = "left";
  for (let g = 0; g <= 4; g++) {{
    const val = pMin + ((pMax - pMin) * g) / 4;
    const y = Math.round(yPrice(val)) + 0.5;
    ctx.beginPath(); ctx.moveTo(plotX, y); ctx.lineTo(plotX + plotW, y); ctx.stroke();
    ctx.fillText(isIndex ? val.toFixed(0) : val.toFixed(2), plotX + plotW + 4, y + 3);
  }}

  for (let i = 0; i < n; i++) {{
    const b = bars[i];
    if (!b) continue;
    const x = xAt(i);
    const color = b.close >= b.open ? "#26a69a" : "#ef5350";
    ctx.strokeStyle = color; ctx.fillStyle = color; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x, yPrice(b.high)); ctx.lineTo(x, yPrice(b.low)); ctx.stroke();
    const yO = yPrice(b.open), yC = yPrice(b.close);
    ctx.fillRect(x - candleW / 2, Math.min(yO, yC), candleW, Math.max(1.2, Math.abs(yO - yC)));
  }}
  drawLine(ctx, bars, xAt, b => yPrice(b.ema10), "#f59e0b", 1.4);
  drawLine(ctx, bars, xAt, b => yPrice(b.ema20), "#38bdf8", 1.4);

  // Volume (stock only)
  if (!isIndex && volH > 0) {{
    ctx.strokeStyle = "#1e2733";
    ctx.beginPath(); ctx.moveTo(plotX, volTop - 3.5); ctx.lineTo(plotX + plotW, volTop - 3.5); ctx.stroke();
    let vMax = 1;
    for (const b of valid) vMax = Math.max(vMax, b.volume || 0);
    for (let i = 0; i < n; i++) {{
      const b = bars[i];
      if (!b) continue;
      const x = xAt(i);
      const h = ((b.volume || 0) / vMax) * Math.max(1, volH - 2);
      ctx.fillStyle = b.close >= b.open ? "rgba(38,166,154,0.68)" : "rgba(239,83,80,0.68)";
      ctx.fillRect(x - candleW / 2, volTop + volH - h, candleW, h);
    }}
    ctx.fillStyle = "#64748b"; ctx.textAlign = "left";
    ctx.fillText("VOL", plotX + plotW + 4, volTop + 9);
  }}

  // KDJ
  ctx.strokeStyle = "#1e2733";
  ctx.beginPath(); ctx.moveTo(plotX, kdjTop - 3.5); ctx.lineTo(plotX + plotW, kdjTop - 3.5); ctx.stroke();
  let kMin = 0, kMax = 100;
  for (const b of valid) {{
    kMin = Math.min(kMin, b.k, b.d, b.j);
    kMax = Math.max(kMax, b.k, b.d, b.j);
  }}
  const yKdj = v => kdjTop + (1 - (v - kMin) / Math.max(1, kMax - kMin)) * kdjH;
  ctx.save();
  ctx.setLineDash([3, 3]); ctx.strokeStyle = "#263244"; ctx.textAlign = "left";
  for (const lvl of [20, 50, 80]) {{
    if (lvl >= kMin && lvl <= kMax) {{
      const y = Math.round(yKdj(lvl)) + 0.5;
      ctx.beginPath(); ctx.moveTo(plotX, y); ctx.lineTo(plotX + plotW, y); ctx.stroke();
      ctx.fillStyle = "#64748b";
      ctx.fillText(String(lvl), plotX + plotW + 4, y + 3);
    }}
  }}
  ctx.restore();
  drawLine(ctx, bars, xAt, b => yKdj(b.k), "#f8fafc", 1.2);
  drawLine(ctx, bars, xAt, b => yKdj(b.d), "#f59e0b", 1.2);
  drawLine(ctx, bars, xAt, b => yKdj(b.j), "#c084fc", 1.2);

  // Dates
  ctx.fillStyle = "#64748b"; ctx.textAlign = "center";
  const ticks = Math.min(5, n);
  for (let t = 0; t < ticks; t++) {{
    const idx = Math.round((t * (n - 1)) / Math.max(1, ticks - 1));
    if (bars[idx]) ctx.fillText(bars[idx].date.slice(5), xAt(idx), cssH - 4);
  }}

  // Synchronized hover crosshair
  if (hoverIdx >= 0 && hoverIdx < n && bars[hoverIdx]) {{
    const cx = Math.round(xAt(hoverIdx)) + 0.5;
    ctx.save();
    ctx.setLineDash([4, 4]); ctx.strokeStyle = "rgba(226,232,240,0.72)"; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(cx, PAD.top); ctx.lineTo(cx, cssH - PAD.bottom); ctx.stroke();
    ctx.restore();
  }}
}}

function setReadout(el, bars, hoverIdx, isIndex) {{
  if (!bars || !bars.length) {{ el.innerHTML = ""; return; }}
  const idx = hoverIdx >= 0 && hoverIdx < bars.length ? hoverIdx : bars.length - 1;
  const b = bars[idx];
  if (!b) {{ el.innerHTML = ""; return; }}
  const cls = b.pct >= 0 ? "up" : "dn";
  const sign = b.pct >= 0 ? "+" : "";
  const p = isIndex ? b.close.toFixed(1) : b.close.toFixed(2);
  el.innerHTML = `<span style="color:#8b949e">${{b.date}}</span><span class="${{cls}}">${{p}}</span><span class="${{cls}}">(${{sign}}${{b.pct.toFixed(2)}}%)</span>`;
}}

function redraw(key) {{
  const s = STATE[key];
  const isQ = key === "query";
  drawChart(document.getElementById(isQ ? "qSCanvas" : "mSCanvas"), s.stockBars, s.hoverIdx, false, s.markerDate, s.swings);
  drawChart(document.getElementById(isQ ? "qHCanvas" : "mHCanvas"), s.hsiBars, s.hoverIdx, true, s.markerDate, s.swings);
  setReadout(document.getElementById(isQ ? "qSRead" : "mSRead"), s.stockBars, s.hoverIdx, false);
  setReadout(document.getElementById(isQ ? "qHRead" : "mHRead"), s.hsiBars, s.hoverIdx, true);
}}

function bindHover(key, c1, c2) {{
  const handle = (clientX, canvas) => {{
    const s = STATE[key];
    const n = s.stockBars.length;
    if (!n) return;
    const rect = canvas.getBoundingClientRect();
    const plotW = rect.width - PAD.left - PAD.right;
    if (plotW <= 0) return;
    const idx = Math.max(0, Math.min(n - 1, Math.floor(((clientX - rect.left - PAD.left) / plotW) * n)));
    if (s.hoverIdx !== idx) {{ s.hoverIdx = idx; redraw(key); }}
  }};
  const leave = () => {{ if (STATE[key].hoverIdx !== -1) {{ STATE[key].hoverIdx = -1; redraw(key); }} }};
  [document.getElementById(c1), document.getElementById(c2)].forEach(c => {{
    c.addEventListener("mousemove", e => handle(e.clientX, c));
    c.addEventListener("mouseleave", leave);
    c.addEventListener("touchmove", e => {{ if (e.touches && e.touches[0]) handle(e.touches[0].clientX, c); }}, {{ passive: true }});
    c.addEventListener("touchend", leave);
  }});
}}

if (CFG.viewMode === "single") {{
  document.getElementById("grid").classList.add("single");
  document.getElementById("qCol").style.display = "none";
}}

if (CFG.query) {{
  document.getElementById("qTitle").textContent = CFG.query.title;
  document.getElementById("qSub").textContent = CFG.query.subtitle;
  document.getElementById("qSName").textContent = CFG.query.stockLabel;
  STATE.query.stockBars = CFG.query.stock || [];
  STATE.query.hsiBars = CFG.query.hsi || [];
  STATE.query.swings = computeSwings(STATE.query.stockBars, STATE.query.hsiBars, null);
}}
if (CFG.match) {{
  document.getElementById("mTitle").textContent = CFG.match.title;
  document.getElementById("mSub").textContent = CFG.match.subtitle;
  document.getElementById("mSName").textContent = CFG.match.stockLabel;
  if (CFG.match.simBadge) {{
    const p = document.getElementById("mPill");
    p.style.display = "inline-block";
    p.textContent = CFG.match.simBadge;
  }}
  STATE.match.stockBars = CFG.match.stock || [];
  STATE.match.hsiBars = CFG.match.hsi || [];
  STATE.match.markerDate = CFG.match.markerDate || null;
  STATE.match.swings = computeSwings(STATE.match.stockBars, STATE.match.hsiBars, STATE.match.markerDate);
}}

bindHover("query", "qSCanvas", "qHCanvas");
bindHover("match", "mSCanvas", "mHCanvas");
redraw("query");
redraw("match");
window.addEventListener("resize", () => {{ redraw("query"); redraw("match"); }});
</script>
</body>
</html>"""


def main() -> None:
    st.set_page_config(
        page_title="港股 K 線相似度比對系統",
        page_icon="📈",
        layout="wide",
        initial_sidebar_state="collapsed",
    )

    st.markdown(
        """
        <style>
        .block-container { padding-top: 1rem; padding-bottom: 1.5rem; }
        div[data-testid="stExpander"] details summary p { font-weight: 600; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    market = get_market_cache()
    db = get_active_db()

    if "feature_cache" not in st.session_state:
        st.session_state["feature_cache"] = {}
    if "search_results" not in st.session_state:
        st.session_state["search_results"] = []
    if "query_chart" not in st.session_state:
        st.session_state["query_chart"] = None
    if "query_meta" not in st.session_state:
        st.session_state["query_meta"] = None
    if "selected_idx" not in st.session_state:
        st.session_state["selected_idx"] = 0

    all_tickers = db.get_all_unique_tickers()
    cached_set = set(market.get_cached_tickers())
    cached_cnt = sum(1 for t in all_tickers if t in cached_set)
    dates = [r["date"] for r in db.records]
    min_d, max_d = (min(dates), max(dates)) if dates else ("", "")

    # ==================== Header Bar ====================
    h1, h2, h3 = st.columns([3.2, 1.3, 1.5])
    with h1:
        st.markdown(f"### 📈 港股 K 線相似度比對系統")
        st.caption(f"試算表：{len(db.records):,} 筆（{min_d} ~ {max_d}） ｜ 伺服器股價快取：{cached_cnt} / {len(all_tickers)} 隻")
    with h2:
        if st.button("⬇️ 預先下載全部股價快取", use_container_width=True, help="下載全部港股及恒指歷史數據，之後比對只需約 1 秒"):
            prog = st.progress(0, text="正在下載全部港股歷史數據...")
            tickers_to_load = ["^HSI"] + all_tickers

            def on_prog(done: int, total: int, cur: str, failed: int) -> None:
                pct = min(1.0, done / max(1, total))
                prog.progress(pct, text=f"下載快取中：{done}/{total} ({cur})  失敗: {failed}")

            res = market.prefetch_tickers(tickers_to_load, max_workers=8, progress_cb=on_prog)
            prog.empty()
            st.success(f"快取完成！成功 {res['done'] - res['failed']} / {res['total']} 隻。")
            st.rerun()
    with h3:
        with st.popover("📤 上傳更新版 Excel (.xlsx)", use_container_width=True):
            up = st.file_uploader("選擇更新後嘅 Google Sheet Excel 檔案", type=["xlsx"], key="xlsx_uploader")
            if up is not None:
                raw = up.getvalue()
                h = hashlib.md5(raw).hexdigest()
                if h != st.session_state.get("sheet_hash"):
                    tmp_path = UPLOADED_XLSX + ".tmp"
                    with open(tmp_path, "wb") as f:
                        f.write(raw)
                    try:
                        test_db = BreakoutSheetDB(tmp_path)
                        if not test_db.records:
                            raise ValueError("找不到有效記錄（請確認包含 Master 及 股票編號 分頁）")
                        os.replace(tmp_path, UPLOADED_XLSX)
                        st.session_state["sheet_hash"] = h
                        st.session_state["feature_cache"] = {}
                        st.session_state["search_results"] = []
                        st.success(f"已更新試算表！共 {len(test_db.records):,} 筆記錄。")
                        st.rerun()
                    except Exception as e:
                        if os.path.exists(tmp_path):
                            os.remove(tmp_path)
                        st.error(f"匯入失敗：{e}")

    # ==================== Query Bar ====================
    q1, q2, q3, q4, q5, q6 = st.columns([1.3, 1.8, 2.0, 0.9, 1.0, 1.1])
    with q1:
        q_date_str = st.text_input("查詢日期 (前 3 個月)", value=hk_today_iso(), help="支援 YYYY-MM-DD 或 YYYY,MM,DD")
    with q2:
        q_stock_str = st.text_input("股票編號 / 名稱", value="0700", placeholder="如 0700、9988、騰訊")
    with q3:
        mode_map = {
            "綜合形態 (價格+EMA+KDJ+成交量)": "composite",
            "近期加權 (最後 20 日重點比對)": "recent_weighted",
            "純 K 線走勢 (收市價與高低點)": "price_only",
        }
        mode_label = st.selectbox("相似度算法", list(mode_map.keys()))
        mode = mode_map[mode_label]
    with q4:
        top_n = st.selectbox("顯示筆數", [30, 50, 100, 200], index=2)
    with q5:
        st.write("")
        st.write("")
        exclude_same = st.checkbox("排除同股同日", value=False)
    with q6:
        st.write("")
        st.write("")
        run_clicked = st.button("🔍 開始比對", type="primary", use_container_width=True)

    # ==================== Filter Panel (Columns A, C-K, Q-Y, AA-AF) ====================
    filters: Dict[str, Any] = {}
    with st.expander("🎛️ 條件篩選（Google Sheet Column A、C–K、Q–Y、AA–AF）", expanded=False):
        if st.button("清除全部篩選", key="reset_all_filters"):
            for k in list(st.session_state.keys()):
                if k.startswith("flt_"):
                    del st.session_state[k]
            st.rerun()

        tabs = st.tabs([g["title"] for g in db.filter_meta])
        for tab, group in zip(tabs, db.filter_meta):
            with tab:
                fields = group["fields"]
                for i in range(0, len(fields), 3):
                    cols_ui = st.columns(3)
                    for col_ui, f in zip(cols_ui, fields[i : i + 3]):
                        col = f["col"]
                        ftype = f["type"]
                        title = f"[{col}] {f['label']}"
                        with col_ui:
                            if ftype == "date_range":
                                st.markdown(f"**{title}**")
                                d_txt = st.text_area(
                                    "指定日期（每行一個，如 2024,03,21）",
                                    height=82,
                                    key=f"flt_{col}_dates",
                                    placeholder="2024,03,21\n2026,01,02",
                                )
                                rc1, rc2 = st.columns(2)
                                d_start = rc1.text_input("開始日期", key=f"flt_{col}_start", placeholder=f["min"])
                                d_end = rc2.text_input("結束日期", key=f"flt_{col}_end", placeholder=f["max"])
                                if d_txt.strip() or d_start.strip() or d_end.strip():
                                    filters[col] = {
                                        "dates": d_txt.strip(),
                                        "start": d_start.strip(),
                                        "end": d_end.strip(),
                                    }
                            elif ftype == "multi_select":
                                opts = [o["value"] for o in f["options"]]
                                count_map = {o["value"]: o["count"] for o in f["options"]}
                                if f.get("empty_count", 0) > 0:
                                    opts.append("__EMPTY__")
                                    count_map["__EMPTY__"] = f["empty_count"]
                                if col == "K":
                                    kb1, kb2, kb3 = st.columns(3)
                                    for btn_col, pfx in ((kb1, "+ve"), (kb2, "eq"), (kb3, "-ve")):
                                        if btn_col.button(f"{pfx} 全選", key=f"qk_{pfx}", use_container_width=True):
                                            cur = set(st.session_state.get("flt_K", []))
                                            pvals = [v for v in opts if v.startswith(pfx)]
                                            if all(v in cur for v in pvals):
                                                cur -= set(pvals)
                                            else:
                                                cur |= set(pvals)
                                            st.session_state["flt_K"] = list(cur)
                                            st.rerun()
                                sel = st.multiselect(
                                    title,
                                    options=opts,
                                    format_func=lambda v, cm=count_map: f"{'(空白)' if v == '__EMPTY__' else v} ({cm.get(v, 0)})",
                                    key=f"flt_{col}",
                                )
                                if sel:
                                    filters[col] = sel
                            elif ftype in ("number_range", "percent_range"):
                                unit = "%" if ftype == "percent_range" else ""
                                st.markdown(f"**{title}** ({f['min']}{unit} ~ {f['max']}{unit})")
                                rc1, rc2 = st.columns(2)
                                v_min = rc1.text_input("最小", key=f"flt_{col}_min", placeholder=str(f["min"]))
                                v_max = rc2.text_input("最大", key=f"flt_{col}_max", placeholder=str(f["max"]))
                                if v_min.strip() or v_max.strip():
                                    filters[col] = {"min": v_min.strip(), "max": v_max.strip()}
                            elif ftype == "text":
                                st.markdown(f"**{title}**")
                                t_val = st.text_input("關鍵字搜尋", key=f"flt_{col}_txt")
                                ne_val = st.checkbox(
                                    f"只顯示有填寫 Note ({f.get('non_empty_count', 0)} 筆)",
                                    key=f"flt_{col}_ne",
                                )
                                if t_val.strip() or ne_val:
                                    filters[col] = {"text": t_val.strip(), "non_empty_only": ne_val}

        try:
            preview_matched = db.filter_records(filters)
            uniq_s = len(set(r["ticker"] for r in preview_matched))
            st.info(f"目前條件符合：**{len(preview_matched):,}** / {len(db.records):,} 筆（涵蓋 {uniq_s} 隻港股）")
        except ValueError as ve:
            st.warning(f"篩選格式提示：{ve}")

    # ==================== Run Search ====================
    if run_clicked:
        iso_date = parse_sheet_date(q_date_str.strip())
        if not iso_date:
            st.error("請輸入有效日期，例如 `2026-11-27` 或 `2026,11,27`。")
        else:
            ticker, disp_name = db.resolve_query_ticker(q_stock_str.strip().split(" ")[0])
            if not ticker:
                st.error(f"找不到股票編號或名稱：「{q_stock_str}」")
            else:
                t0 = time.time()
                try:
                    candidates = db.filter_records(filters)
                except ValueError as ve:
                    st.error(f"篩選條件格式錯誤：{ve}")
                    candidates = []

                if candidates:
                    is_today = iso_date >= hk_today_iso()
                    with st.spinner(f"正在獲取 {ticker} ({disp_name}) 最新三個月數據並計算相似度..."):
                        try:
                            q_pair = get_chart_pair(market, db, ticker, iso_date, after_trading_days=0, force_refresh=is_today)
                        except Exception as e:
                            st.error(f"無法獲取 {ticker} 數據：{e}")
                            q_pair = None

                    if q_pair:
                        if len(q_pair["stock"]) < 15:
                            st.error(f"{ticker} ({disp_name}) 於 {iso_date} 前三個月內交易日不足（僅 {len(q_pair['stock'])} 日）。")
                        else:
                            q_feat = extract_features(q_pair["stock"])
                            needed = sorted(set(r["ticker"] for r in candidates))
                            uncached = [t for t in (["^HSI"] + needed) if t not in set(market.get_cached_tickers())]
                            if uncached:
                                prog = st.progress(0, text=f"首次下載 {len(uncached)} 隻未快取股票數據...")
                                market.prefetch_tickers(
                                    uncached,
                                    max_workers=10,
                                    progress_cb=lambda d, tot, cur, fail: prog.progress(
                                        min(1.0, d / max(1, tot)), text=f"下載未快取股票 {d}/{tot} ({cur})..."
                                    ),
                                )
                                prog.empty()

                            feat_cache = st.session_state["feature_cache"]
                            scored = []
                            for rec in candidates:
                                if exclude_same and rec["ticker"] == ticker and rec["date"] == iso_date:
                                    continue
                                key = (rec["ticker"], rec["date"])
                                if key in feat_cache:
                                    feat = feat_cache[key]
                                else:
                                    bars = market.get_window(rec["ticker"], rec["date"], months=3)
                                    feat = extract_features(bars) if bars else None
                                    feat_cache[key] = feat
                                if not feat or not q_feat:
                                    continue
                                sc, sub = compute_similarity(q_feat, feat, mode=mode)
                                scored.append((sc, sub, rec))

                            scored.sort(key=lambda x: x[0], reverse=True)
                            top_items = [
                                {"rank": i, "similarity": sc, "sub_scores": sb, "record": rc}
                                for i, (sc, sb, rc) in enumerate(scored[:top_n], start=1)
                            ]
                            st.session_state["query_chart"] = q_pair
                            st.session_state["query_meta"] = {
                                "ticker": ticker,
                                "name": disp_name,
                                "date": iso_date,
                                "evaluated": len(scored),
                                "matched_total": len(candidates),
                                "elapsed": round(time.time() - t0, 2),
                            }
                            st.session_state["search_results"] = top_items
                            st.session_state["selected_idx"] = 0
                else:
                    st.warning("目前篩選條件下沒有符合的歷史記錄。")

    # ==================== Main Results + Charts Layout ====================
    results = st.session_state.get("search_results") or []
    q_chart = st.session_state.get("query_chart")
    q_meta = st.session_state.get("query_meta")

    if not q_chart:
        st.info("輸入日期同股票編號（或中文名稱）後按「🔍 開始比對」；查詢今日日期會自動抓取盤中最新即時 K 線。")
        return

    left_col, right_col = st.columns([1.15, 2.35], gap="medium")

    with left_col:
        st.caption(
            f"已比對 {q_meta['evaluated']:,} / {q_meta['matched_total']:,} 筆，顯示前 {len(results)} 筆（耗時 {q_meta['elapsed']}s）"
        )
        if not results:
            st.warning("沒有可顯示的比對結果。")
        else:
            table_rows = []
            for item in results:
                rec = item["record"]
                c = rec["cols"]
                table_rows.append(
                    {
                        "#": item["rank"],
                        "相似度": f"{item['similarity']:.1f}%",
                        "日期": rec["date"],
                        "股票": f"{rec['stock_name']} ({rec['ticker'].replace('.HK', '')})",
                        "賺/蝕": c.get("K", ""),
                        "P0": c.get("M", ""),
                        "P1": c.get("N", ""),
                        "P5": c.get("O", ""),
                        "量": c.get("C", ""),
                    }
                )
            event = st.dataframe(
                table_rows,
                use_container_width=True,
                height=640,
                hide_index=True,
                on_select="rerun",
                selection_mode="single-row",
                key="results_df",
            )
            sel_rows = event.selection.rows if event and hasattr(event, "selection") else []
            if sel_rows:
                st.session_state["selected_idx"] = sel_rows[0]

            # Quick selector dropdown for mobile/keyboard convenience
            opt_labels = [
                f"#{it['rank']} · {it['similarity']:.1f}% · {it['record']['date']} {it['record']['stock_name']}"
                for it in results
            ]
            cur_i = min(st.session_state["selected_idx"], len(results) - 1)
            picked = st.selectbox("快速切換歷史記錄", range(len(results)), index=cur_i, format_func=lambda i: opt_labels[i])
            if picked != st.session_state["selected_idx"]:
                st.session_state["selected_idx"] = picked
                st.rerun()

    with right_col:
        c_opt1, c_opt2 = st.columns([1.4, 1.6])
        with c_opt1:
            show_swings = st.checkbox("顯示股頂/股底/市頂/市底", value=True, key="chk_show_swings")
        with c_opt2:
            view_label = st.radio("圖表檢視", ["並排對比", "只看歷史放大"], horizontal=True, label_visibility="collapsed")
            view_mode = "single" if view_label == "只看歷史放大" else "compare"

        query_payload = {
            "title": f"目標：{q_meta['name']} ({q_meta['ticker']})",
            "subtitle": f"{q_chart['start_date']} ~ {q_chart['end_date']} ({len(q_chart['stock'])}日)",
            "stockLabel": f"{q_meta['name']} ({q_meta['ticker']}) — K線 · 10EMA · 20EMA · 成交量 · KDJ",
            "stock": q_chart["stock"],
            "hsi": q_chart["hsi"],
        }

        match_payload = None
        selected_item = None
        if results:
            idx = min(st.session_state["selected_idx"], len(results) - 1)
            selected_item = results[idx]
            rec = selected_item["record"]
            sub = selected_item["sub_scores"]
            m_pair = get_chart_pair(market, db, rec["ticker"], rec["date"], after_trading_days=10)
            match_payload = {
                "title": f"#{selected_item['rank']} {rec['stock_name']} ({rec['ticker']})",
                "subtitle": f"{m_pair['start_date']} ~ {m_pair['end_date']} (當日 {rec['date']} +後{m_pair['after_days']}日) | 價{sub['price']}% · EMA{sub['ema']}% · KDJ{sub['kdj']}%",
                "stockLabel": f"{rec['stock_name']} ({rec['ticker']}) — K線 · 10EMA · 20EMA · 成交量 · KDJ",
                "simBadge": f"相似度 {selected_item['similarity']:.1f}%",
                "stock": m_pair["stock"],
                "hsi": m_pair["hsi"],
                "markerDate": rec["date"],
            }

        chart_html = render_charts_html(query_payload, match_payload, view_mode=view_mode, show_swings=show_swings)
        components.html(chart_html, height=745, scrolling=False)

        if selected_item:
            rec = selected_item["record"]
            c = rec["cols"]
            with st.expander(f"📋 Google Sheet 記錄詳情（第 {rec['id']} 列）— {rec['date']} {rec['stock_name']}", expanded=True):
                keys = ["C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "AA", "AC", "AD", "AE", "AF", "AG", "AH"]
                kv_items = [f"**[{k}] {COLUMN_LABELS.get(k, k)}**：{c[k]}" for k in keys if c.get(k)]
                st.markdown("　｜　".join(kv_items))
                if c.get("Z"):
                    st.markdown(f"**[Z] 賺蝕原因定性**：{c['Z']}")
                if c.get("AB"):
                    st.markdown(f"**[AB] Note**：{c['AB']}")
                if c.get("AI"):
                    st.markdown(f"**[AI] 事後補充**：{c['AI']}")


if __name__ == "__main__":
    main()
