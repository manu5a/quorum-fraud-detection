/* Shared helpers for every page. Plain JavaScript, no framework. */
const Q = (() => {
  const NAV = [
    ["/", "Dashboard"],
    ["/live", "Live scoring"],
    ["/history", "Transactions"],
    ["/fraud-alerts", "Fraud alerts"],
    ["/model", "Model"],
  ];

  function el(tag, props = {}, ...kids) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) {
      if (kid === null || kid === undefined || kid === false) continue;
      node.append(kid.nodeType ? kid : document.createTextNode(kid));
    }
    return node;
  }

  function shell(active) {
    const nav = el("nav", { "aria-label": "Main" },
      NAV.map(([href, label]) => el("a", { href, class: href === active ? "on" : "", "aria-current": href === active ? "page" : false, text: label })),
      el("a", { href: "/docs", class: "api", text: "API docs" }));
    document.getElementById("top").replaceWith(
      el("header", { class: "top" }, el("div", { class: "in" },
        el("div", { class: "brand" }, el("b", { text: "Quorum" }), el("span", { text: "Card fraud detection · synthetic data, no real customers" })),
        nav)));
    document.getElementById("foot").replaceWith(
      el("footer", { class: "foot", text: "Developed by Manoj · © 2026 Manoj. All rights reserved." }));
  }

  async function api(path, { method = "GET", body, params } = {}) {
    const url = new URL(path, location.origin);
    for (const [k, v] of Object.entries(params || {})) {
      if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
    }
    let res;
    try {
      res = await fetch(url, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
    } catch {
      throw new Error("Cannot reach the server. Check your connection and try again.");
    }
    const data = await res.json().catch(() => null);
    if (!res.ok) {
      const e = data && data.error;
      const msg = e ? (e.details && e.details.length ? e.details.map((d) => `${d.field}: ${d.message}`).join(" · ") : e.message) : `Request failed (${res.status})`;
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  const money = (v) => "€" + Number(v).toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const pct = (p, d = 1) => (p * 100).toFixed(d) + "%";
  const num = (n) => Number(n).toLocaleString("en-GB");
  const when = (iso) => new Date(iso).toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
  const whenLong = (iso) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" });
  const hourText = (h) => String(h).padStart(2, "0") + ":00";

  function riskBadge(level) {
    return level ? el("span", { class: "badge b-" + level.toLowerCase(), text: level }) : el("span", { class: "muted", text: "-" });
  }
  const STATUS_CLASS = { New: "s-new", "Under Review": "s-under", "Confirmed Fraud": "s-confirmed", "False Positive": "s-fp" };
  function statusBadge(status) {
    return el("span", { class: "badge " + STATUS_CLASS[status], text: status });
  }
  function resultBadge(flagged) {
    return el("span", { class: "badge " + (flagged ? "b-alert" : "b-ok"), text: flagged ? "ALERT" : "OK" });
  }

  function pager(box, data, go) {
    box.replaceChildren();
    if (!data.total) return;
    const from = (data.page - 1) * data.per_page + 1;
    const to = Math.min(data.total, data.page * data.per_page);
    box.append(
      el("span", { text: `${num(from)}–${num(to)} of ${num(data.total)}` }),
      el("div", {},
        el("button", { class: "ghost small", disabled: data.page <= 1, onclick: () => go(data.page - 1), text: "Previous" }),
        el("span", { text: `Page ${data.page} of ${data.pages}` }),
        el("button", { class: "ghost small", disabled: data.page >= data.pages, onclick: () => go(data.page + 1), text: "Next" })));
  }

  function showError(box, err) {
    box.replaceChildren(el("div", { class: "empty", role: "alert", text: err.message }));
  }

  function today() {
    return new Date().toISOString().slice(0, 10);
  }
  function daysAgo(n) {
    return new Date(Date.now() - n * 86400000).toISOString().slice(0, 10);
  }

  const PLOT = { displayModeBar: false, responsive: true };
  const COLORS = { green: "#2b3036", gold: "#8b929c", red: "#a8321f", mute: "#6a717b", okgreen: "#2f6b4f", blue: "#4a7aa6" };
  function layout(extra = {}) {
    const axis = { gridcolor: "#dcdfe4", zerolinecolor: "#dcdfe4", automargin: true };
    const { xaxis, yaxis, ...rest } = extra;
    return Object.assign({
      margin: { l: 56, r: 16, t: 10, b: 44 },
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "rgba(0,0,0,0)",
      font: { family: "IBM Plex Sans, system-ui, sans-serif", size: 12, color: "#1f2328" },
      legend: { orientation: "h", y: -0.25 },
      xaxis: { ...axis, ...xaxis },
      yaxis: { ...axis, ...yaxis },
    }, rest);
  }

  return { el, shell, api, money, pct, num, when, whenLong, hourText, riskBadge, statusBadge, resultBadge, pager, showError, today, daysAgo, PLOT, COLORS, layout };
})();
