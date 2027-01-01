"use strict";
// ---------------- charts (vanilla SVG; tap a chart for its table) ----------------
function lineChart(series, { yMax, yMin = 0, ref, fmtv = (v) => fmt(v, 2), unit = "run " } = {}) {
  const W = 340, H = 150, L = 30, R = 46, T = 10, B = 20;
  const n = Math.max(...series.map((s) => s.values.length));
  if (n < 1) return `<p class="muted">Aún no hay datos: aparecerán tras la primera ejecución.</p>`;
  const vals = series.flatMap((s) => s.values).filter((v) => v !== null && v !== undefined).concat(ref ? [ref.v] : []);
  const hi = yMax ?? (Math.max(...vals) * 1.1 || 1), lo = yMin;
  const x = (i) => L + (n === 1 ? (W - L - R) / 2 : i * (W - L - R) / (n - 1));
  const y = (v) => T + (H - T - B) * (1 - (v - lo) / ((hi - lo) || 1));
  let g = "";
  for (let k = 0; k <= 4; k++) { const v = lo + (hi - lo) * k / 4; g += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--grid)"/><text x="${L - 4}" y="${y(v) + 3}" text-anchor="end">${fmtv(v)}</text>`; }
  if (ref) g += `<line x1="${L}" x2="${W - R}" y1="${y(ref.v)}" y2="${y(ref.v)}" stroke="var(--crit)" stroke-dasharray="4 3"/><text x="${W - R + 3}" y="${y(ref.v) + 3}">${esc(ref.label)}</text>`;
  for (const s of series) {
    const pts = s.values.map((v, i) => (v === null || v === undefined) ? null : [x(i), y(v)]).filter(Boolean);
    if (!pts.length) continue;
    g += `<polyline fill="none" stroke="${s.color}" stroke-width="2" ${s.dash ? 'stroke-dasharray="5 4"' : ""} stroke-linejoin="round" points="${pts.map((p) => p.join(",")).join(" ")}"/>`;
    const lp = pts[pts.length - 1];
    g += `<circle cx="${lp[0]}" cy="${lp[1]}" r="4" fill="${s.color}" stroke="var(--surface)" stroke-width="2"/>`;
  }
  g += `<text x="${L}" y="${H - 4}">${unit}1</text><text x="${W - R}" y="${H - 4}" text-anchor="end">${unit}${n}</text>`;
  const legend = series.length > 1 ? `<div class="legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)} </span>`).join("")}</div>` : "";
  const rows = Array.from({ length: n }, (_, i) => `<tr><td>${i + 1}</td>${series.map((s) => `<td>${fmtv(s.values[i])}</td>`).join("")}</tr>`).join("");
  return `${legend}<svg class="chart" viewBox="0 0 ${W} ${H}" role="img">${g}</svg>
    <details><summary>Ver tabla</summary><table><tr><th>Run</th>${series.map((s) => `<th>${esc(s.name)}</th>`).join("")}</tr>${rows}</table></details>`;
}
function hbars(items, { max, color = "var(--s1)", fmtv = (v) => fmt(v, 2), center } = {}) {
  if (!items.length) return `<p class="muted">Sin datos todavía.</p>`;
  const m = max ?? (Math.max(...items.map((i) => Math.abs(i.v))) || 1);
  return `<div class="bars" style="grid-template-columns:120px 1fr 40px">${items.map((i) => {
    if (center !== undefined) {
      const d = i.v - center, w = Math.min(Math.abs(d) / m * 50, 50);
      return `<span>${esc(i.k)}</span><div class="bar" style="position:relative"><i style="position:absolute;${d >= 0 ? "left:50%" : `left:${50 - w}%`};width:${w}%;background:${d >= 0 ? "var(--good)" : "var(--crit)"};border-radius:4px"></i></div><span>${fmtv(i.v)}</span>`;
    }
    return `<span>${esc(i.k)}</span><div class="bar"><i style="width:${Math.max(2, i.v / m * 100)}%;background:${color}"></i></div><span>${fmtv(i.v)}</span>`;
  }).join("")}</div>`;
}

// ---------------- markdown (escaped first, then minimal formatting) ----------------
function md(text) {
  const out = []; let tbl = false, lst = false;
  for (const line of text.split("\n")) {
    let e = esc(line).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`(.+?)`/g, "<code>$1</code>");
    if (line.startsWith("|")) {
      if (/^[|\-\s]+$/.test(line)) continue;
      if (!tbl) { out.push("<table>"); tbl = true; }
      out.push("<tr>" + e.replace(/^\||\|$/g, "").split("|").map((c) => `<td>${c.trim()}</td>`).join("") + "</tr>"); continue;
    }
    if (tbl) { out.push("</table>"); tbl = false; }
    if (/^(- |\d+\. )/.test(line)) { if (!lst) { out.push("<ul>"); lst = true; } out.push("<li>" + e.replace(/^(- |\d+\. )/, "") + "</li>"); continue; }
    if (lst) { out.push("</ul>"); lst = false; }
    if (line.startsWith("# ")) out.push(`<h1>${e.slice(2)}</h1>`);
    else if (line.startsWith("## ")) out.push(`<h2>${e.slice(3)}</h2>`);
    else if (line.startsWith("> ")) out.push(`<p class="muted">${e.slice(5)}</p>`);
    else if (line.trim()) out.push(`<p>${e}</p>`);
  }
  if (tbl) out.push("</table>"); if (lst) out.push("</ul>");
  return out.join("");
}

