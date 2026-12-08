/*!
 * Masjid prayer-times widget.
 *
 * Paste on any web page:
 *   <div data-masjid-times></div>
 *   <script src="https://ahmedsyed22.pythonanywhere.com/masjid/static/widget.js" defer></script>
 *
 * Options (attributes on the div):
 *   data-view="today" (default) | "week" | "both"
 *   data-days="7"             days in the week table (1–31)
 *   data-theme="light" (default) | "dark"
 *   data-title="Prayer Times" heading (use data-title="" to hide it)
 *   data-clock="12" (default) | "24"
 *
 * The widget draws inside a shadow root, so the website's styles don't affect it and it
 * doesn't affect the website. Data refreshes every 10 minutes and the next prayer is
 * highlighted in the masjid's own timezone.
 */
(function () {
  "use strict";
  var script = document.currentScript;
  var base = script ? script.src.replace(/\/static\/widget\.js.*$/, "") : "";
  var FEED = base + "/api/v1/public/prayer-times";

  var CSS = [
    ":host{all:initial;display:block;font-family:system-ui,-apple-system,'Segoe UI',Roboto,Arial,sans-serif;",
    "--bg:#ffffff;--fg:#1c2b25;--muted:#5d6f67;--line:#e3ebe7;--accent:#0f5132;--accent-fg:#ffffff;--hl:#e8f3ee;--gold:#a67c1c}",
    ":host([data-theme=dark]){--bg:#0b2a20;--fg:#f3f6f4;--muted:#b6cbc2;--line:#1f4a3b;--accent:#e6c36a;--accent-fg:#0b2a20;--hl:#164535;--gold:#e6c36a}",
    ".card{background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:12px;padding:16px;max-width:560px;box-sizing:border-box}",
    "h2{margin:0 0 2px;font-size:20px;line-height:1.25;color:var(--accent)}",
    ".sub{color:var(--muted);font-size:13px;margin-bottom:12px}",
    ".next{background:var(--accent);color:var(--accent-fg);border-radius:8px;padding:8px 12px;font-weight:600;font-size:15px;margin-bottom:12px}",
    "table{width:100%;border-collapse:collapse;font-size:15px}",
    "th{font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);font-weight:600;text-align:right;padding:4px 8px}",
    "th:first-child,td:first-child{text-align:left}",
    "td{padding:8px;border-top:1px solid var(--line);text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}",
    "tr.hl td{background:var(--hl);font-weight:700}",
    "td.iq{font-weight:700}",
    ".jumuah{margin-top:10px;font-size:15px}.jumuah b{color:var(--gold);letter-spacing:.04em;margin-right:8px}",
    ".alert{margin-top:10px;font-size:13px;border-left:3px solid var(--gold);padding:6px 10px;background:var(--hl);border-radius:4px}",
    ".week{margin-top:16px;overflow-x:auto}.week table{font-size:13px}.week td,.week th{padding:6px}",
    ".week tr.today td{background:var(--hl);font-weight:700}",
    ".foot{margin-top:10px;font-size:11px;color:var(--muted)}",
    ".err{color:var(--muted);font-size:14px}"
  ].join("");

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function fmt(hhmm, clock24) {
    if (!hhmm) return "";
    var p = hhmm.split(":"), h = +p[0], m = p[1];
    if (clock24) return (h < 10 ? "0" : "") + h + ":" + m;
    return ((h % 12) || 12) + ":" + m + " " + (h < 12 ? "AM" : "PM");
  }
  function mins(hhmm) { var p = hhmm.split(":"); return +p[0] * 60 + +p[1]; }
  // Current date (YYYY-MM-DD) and minutes-of-day in the masjid's timezone, whatever the visitor's.
  function nowIn(tz) {
    try {
      var parts = new Intl.DateTimeFormat("en-CA", {
        timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit",
        hour: "2-digit", minute: "2-digit", hourCycle: "h23"
      }).formatToParts(new Date());
      var o = {};
      parts.forEach(function (x) { o[x.type] = x.value; });
      return { date: o.year + "-" + o.month + "-" + o.day, minutes: +o.hour * 60 + +o.minute };
    } catch (e) {
      var d = new Date();
      return { date: d.toISOString().slice(0, 10), minutes: d.getHours() * 60 + d.getMinutes() };
    }
  }
  function prettyDate(iso) {
    var d = new Date(iso + "T12:00:00Z");
    return d.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric", year: "numeric", timeZone: "UTC" });
  }
  function shortDate(iso) {
    var d = new Date(iso + "T12:00:00Z");
    return d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
  }

  // Next event today: Iqamah between Adhan and Iqamah, otherwise the next Adhan.
  function nextEvent(day, nowMin) {
    var best = null;
    day.prayers.forEach(function (p) {
      if (p.key === "sunrise") return;
      var replaced = p.key === "dhuhr" && day.dhuhr_replaced_by_jumuah;
      [["Adhan", p.adhan], ["Iqamah", replaced ? null : p.iqamah]].forEach(function (e) {
        if (!e[1]) return;
        var t = mins(e[1]);
        if (t > nowMin && (!best || t < best.t)) best = { t: t, key: p.key, label: p.name + " " + e[0], time: e[1] };
      });
    });
    if (day.dhuhr_replaced_by_jumuah) {
      day.jumuah.forEach(function (j) {
        var t = mins(j.khutbah);
        if (t > nowMin && (!best || t < best.t)) best = { t: t, key: "jumuah", label: j.label, time: j.khutbah };
      });
    }
    return best;
  }

  function render(el, data) {
    var clock24 = el.getAttribute("data-clock") === "24";
    var view = el.getAttribute("data-view") || "today";
    var title = el.hasAttribute("data-title") ? el.getAttribute("data-title") : "Prayer Times";
    var now = nowIn(data.timezone);
    var days = data.days || [];
    var today = days.filter(function (d) { return d.date === now.date; })[0] || days[0];
    var html = '<div class="card">';
    if (title) html += "<h2>" + esc(title) + "</h2>";
    if (!today) {
      el.shadowRoot.innerHTML = "<style>" + CSS + "</style>" + html + '<div class="err">Prayer times are not available right now.</div></div>';
      return;
    }
    html += '<div class="sub">' + esc(data.masjid) + " · " + esc(prettyDate(today.date)) +
      (today.hijri ? " · " + esc(today.hijri) + " AH" : "") + "</div>";

    if (view === "today" || view === "both") {
      var isToday = today.date === now.date;
      var nxt = isToday ? nextEvent(today, now.minutes) : null;
      if (nxt) {
        var left = nxt.t - now.minutes, h = Math.floor(left / 60), m = left % 60;
        html += '<div class="next">Next: ' + esc(nxt.label) + " at " + fmt(nxt.time, clock24) +
          " (in " + (h ? h + "h " : "") + m + "m)</div>";
      }
      var rm = today.ramadan;
      if (rm) html += '<div class="next">Ramadan Mubarak' + (rm.day ? " · Day " + rm.day + " of " + rm.of : "") + "</div>";
      if (today.eid) html += '<div class="next">Eid Mubarak' + (today.eid.times && today.eid.times.length ?
        " · Eid prayer " + today.eid.times.map(function (t) { return fmt(t, clock24); }).join(", ") : "") + "</div>";
      html += "<table><thead><tr><th>Prayer</th><th>Adhan</th><th>Iqamah</th></tr></thead><tbody>";
      if (rm && rm.imsak) html += "<tr><td>Suhoor ends (Imsak)</td><td>" + fmt(rm.imsak, clock24) + '</td><td class="iq"></td></tr>';
      today.prayers.forEach(function (p) {
        var replaced = p.key === "dhuhr" && today.dhuhr_replaced_by_jumuah;
        html += "<tr" + (nxt && nxt.key === p.key ? ' class="hl"' : "") + "><td>" + esc(p.name) + "</td><td>" +
          fmt(p.adhan, clock24) + '</td><td class="iq">' +
          (p.key === "sunrise" ? "" : replaced ? "Jumu'ah" : fmt(p.iqamah, clock24)) + "</td></tr>";
      });
      if (rm && rm.taraweeh) html += "<tr><td>Taraweeh</td><td></td><td class=\"iq\">" + fmt(rm.taraweeh, clock24) + "</td></tr>";
      html += "</tbody></table>";
      if (data.jumuah && data.jumuah.length) {
        html += '<div class="jumuah"><b>JUMU\'AH</b>' + data.jumuah.map(function (j) {
          return (data.jumuah.length > 1 ? esc(j.label) + " " : "") + fmt(j.time, clock24);
        }).join(" &nbsp;·&nbsp; ") + "</div>";
      }
      (data.upcoming_iqamah_changes || []).forEach(function (c) {
        html += '<div class="alert">' + esc(c.message) + "</div>";
      });
    }

    if (view === "week" || view === "both") {
      var n = Math.max(1, Math.min(31, parseInt(el.getAttribute("data-days") || "7", 10) || 7));
      html += '<div class="week"><table><thead><tr><th>Date</th>';
      ["Fajr", "Dhuhr", "Asr", "Maghrib", "Isha"].forEach(function (x) { html += "<th>" + x + "</th>"; });
      html += "</tr></thead><tbody>";
      days.slice(0, n).forEach(function (d) {
        html += "<tr" + (d.date === now.date ? ' class="today"' : "") + "><td>" + esc(shortDate(d.date)) + "</td>";
        d.prayers.forEach(function (p) {
          if (p.key === "sunrise") return;
          var replaced = p.key === "dhuhr" && d.dhuhr_replaced_by_jumuah;
          html += "<td>" + (replaced ? "Jumu'ah" : fmt(p.iqamah, clock24)) + "</td>";
        });
        html += "</tr>";
      });
      html += '</tbody></table></div><div class="foot">Week table shows Iqamah times.</div>';
    }
    html += "</div>";
    el.shadowRoot.innerHTML = "<style>" + CSS + "</style>" + html;
  }

  function load(el) {
    var days = el.getAttribute("data-days") || "7";
    fetch(FEED + "?days=" + encodeURIComponent(days), { credentials: "omit" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (data) { el.__masjidData = data; render(el, data); })
      .catch(function () {
        if (!el.__masjidData) {
          el.shadowRoot.innerHTML = "<style>" + CSS + '</style><div class="card"><div class="err">Prayer times could not be loaded.</div></div>';
        }
      });
  }

  function init() {
    var els = document.querySelectorAll("[data-masjid-times]");
    Array.prototype.forEach.call(els, function (el) {
      if (el.__masjidInit) return;
      el.__masjidInit = true;
      el.attachShadow({ mode: "open" });
      if (el.getAttribute("data-theme") === "dark") el.shadowRoot.host.setAttribute("data-theme", "dark");
      load(el);
      setInterval(function () { load(el); }, 10 * 60 * 1000);        // fresh data
      setInterval(function () { if (el.__masjidData) render(el, el.__masjidData); }, 60 * 1000); // countdown
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
