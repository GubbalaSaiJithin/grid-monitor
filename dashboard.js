"use strict";

const $ = id => document.getElementById(id);
const fmt = x => Math.round(x).toLocaleString("en-US");
const signed = x => (x > 0 ? "+" : "") + fmt(x);
const pct = n => (100 * n).toFixed(2) + "%";
const monthNames = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
const at = h => new Date(Date.parse(data.start) + h * 3600000);
const day = h => at(h).getUTCDate() + " " + monthNames[at(h).getUTCMonth()];
const hour = h => String(at(h).getUTCHours()).padStart(2, "0") + ":00";
const stamp = h => day(h) + " · " + hour(h);
const yearHours = data.actual.length;
let model, threshold, episodes, selected, stats;
let first, last, chartX, chartY;

function update() {
  model = $("method").value;
  stats = data.metrics.quantiles[$("level").value];
  const metrics = stats.models[model];
  threshold = metrics.threshold_mwh;
  $("limit").textContent = "±" + fmt(threshold);
  $("hours").textContent = fmt(metrics.alert_hours);
  $("rate").textContent = pct(metrics.alert_rate) + " of " + fmt(yearHours) + " hours";
  $("mae").textContent = fmt(metrics.mae_mwh);
  $("count").textContent = fmt(metrics.episodes);

  episodes = [];
  for (let h = 0; h < yearHours; h++) {
    const error = data.actual[h] - data[model][h];
    if (Math.abs(error) <= threshold) continue;
    const prev = episodes[episodes.length - 1];
    if (!prev || prev.end !== h) {
      episodes.push({start: h, end: h + 1, peak: h, error});
    } else {
      prev.end++;
      if (Math.abs(error) > Math.abs(prev.error)) {
        prev.error = error;
        prev.peak = h;
      }
    }
  }
  queue();
  stress();
}

function queue() {
  const month = $("month").value;
  const items = episodes.filter(ep => month === "" || at(ep.peak).getUTCMonth() === +month);
  const duration = ep => ep.end - ep.start;
  if ($("order").value === "size") items.sort((a,b) => Math.abs(b.error) - Math.abs(a.error));
  if ($("order").value === "longest") items.sort((a,b) => duration(b) - duration(a));
  $("matches").textContent = items.length + " episodes";
  $("events").replaceChildren();
  $("events").scrollTop = 0;
  for (const ep of items) {
    const btn = document.createElement("button");
    btn.className = "entry";
    btn.dataset.hour = ep.peak;
    btn.innerHTML = "<span>" + stamp(ep.peak) + "<small>" + duration(ep) + " h duration</small></span>" +
      "<strong>" + signed(ep.error) + "<small>MWh</small></strong>";
    btn.onclick = () => {
      focusHour(ep.peak);
      if (window.innerWidth < 981) document.querySelector(".plot").scrollIntoView({block:"start"});
    };
    $("events").append(btn);
  }
  if (!items.length) $("events").textContent = "No episode peaks in this month.";
  focusHour(items.length ? items[0].peak : Date.UTC(2025, Number(month), 1, 12) / 3600000 - Date.parse(data.start) / 3600000);
}

function focusHour(h) {
  selected = h;
  for (const btn of document.querySelectorAll(".entry")) {
    btn.setAttribute("aria-pressed", String(+btn.dataset.hour === h));
  }
  draw();
}

function draw() {
  const chart = $("chart");
  const w = chart.clientWidth, height = chart.clientHeight;
  const length = +$("window").value;
  first = Math.max(0, Math.min(yearHours - length, selected - Math.floor(length/2)));
  last = first + length - 1;
  $("date").textContent = (day(first) === day(last) ? day(first) : day(first) + " – " + day(last)) + " 2025";
  const hours = Array.from({length}, (_,i) => i+first);
  const obs = h => data.actual[h], pred = h => data[model][h];
  const lower = h => pred(h) - threshold, upper = h => pred(h) + threshold;
  const min = Math.floor(Math.min(...hours.map(lower), ...hours.map(obs)) / 5000) * 5000;
  const max = Math.ceil(Math.max(...hours.map(upper), ...hours.map(obs)) / 5000) * 5000;
  const left = 44, right = w - 10, bottom = height - 33;
  const x = h => left + (h-first)/(last-first)*(right-left);
  const y = val => bottom - (val-min)/(max-min)*(bottom-13);
  chartX = x; chartY = y;
  const points = (f, hs=hours) => hs.map(h => x(h).toFixed(2)+","+y(f(h)).toFixed(2)).join(" ");
  let svg = "";
  const tick = Math.ceil((max-min)/25000)*5000;
  for (let val=min; val<=max; val+=tick) {
    svg += '<path d="M'+left+' '+y(val)+' H'+right+'" stroke="#e3ebe5"/>';
    svg += '<text x="'+(left-6)+'" y="'+(y(val)+4)+'" text-anchor="end">'+fmt(val)+'</text>';
  }
  const ticks = w < 500 ? 3 : 6;
  for (let i=0; i<ticks; i++) {
    const h = Math.round(first+(last-first)*i/(ticks-1));
    const align = i===0 ? "start" : i===ticks-1 ? "end" : "middle";
    svg += '<text x="'+x(h)+'" y="'+(bottom+15)+'" text-anchor="'+align+'">'+day(h)+'</text>' +
      '<text x="'+x(h)+'" y="'+(bottom+29)+'" text-anchor="'+align+'">'+hour(h)+'</text>';
  }
  svg += '<polygon points="'+points(upper)+' '+points(lower, hours.slice().reverse())+'" fill="#dfe4ff" opacity=".8"/>';
  svg += '<polyline points="'+points(pred)+'" stroke="#5162af" stroke-width="1.8" stroke-dasharray="4 4" fill="none"/>';
  svg += '<polyline points="'+points(obs)+'" stroke="#057462" stroke-width="2.3" stroke-linejoin="round" fill="none"/>';
  for (const h of hours) {
    if (Math.abs(obs(h)-pred(h)) > threshold)
      svg += '<circle cx="'+x(h)+'" cy="'+y(obs(h))+'" r="4.3" fill="#d85c24" stroke="white"/>';
  }
  chart.innerHTML = svg + '<g id="cursor"></g>';
  $("scrub").min = first;
  $("scrub").max = last;
  inspect(selected);
}

function inspect(h) {
  const obs = data.actual[h], pred = data[model][h], error = obs - pred;
  const warn = Math.abs(error) > threshold;
  $("scrub").value = h;
  $("scrub").setAttribute("aria-valuetext", stamp(h) + " UTC");
  $("cursor").innerHTML = '<path stroke="#607870" stroke-dasharray="3 3" d="M'+chartX(h)+' 10 V'+($("chart").clientHeight-33)+'"/>'+
    '<circle cx="'+chartX(h)+'" cy="'+chartY(obs)+'" r="6" fill="none" stroke="#173b32" stroke-width="1.5"/>';
  $("reading").innerHTML = "<span>" + stamp(h) + "</span><span>Actual " + fmt(obs) +
    "</span><span>Expected " + fmt(pred) + '</span><b class="'+(warn ? "warn" : "")+'">'+
    (warn ? "Alert " : "Δ ") + signed(error) + " MWh</b>";
}

function stress() {
  const shift = $("shock").value;
  $("bars").replaceChildren();
  for (const method of $("method").options) {
    const rate = stats.models[method.value].shock_detection[shift];
    const row = document.createElement("div");
    row.className = "bar-row";
    row.innerHTML = "<span>"+method.textContent+'</span><div class="track"><div style="width:'+
      (rate*100)+'%"></div></div><b>'+pct(rate)+"</b>";
    $("bars").append(row);
  }
  $("sample").textContent = "Detection rate across " + fmt(2*stats.quiet_hours) +
    " simulations. Add or subtract " + fmt(+shift) + " MWh once at each of " +
    fmt(stats.quiet_hours) + " hours left unflagged by all three models. Each trial keeps the real history. " +
    "The sample changes with the cutoff.";
}

monthNames.forEach((name, i) => $("month").add(new Option(name, String(i))));
$("chart").onpointermove = $("chart").onpointerdown = event => {
  const dx = event.clientX - $("chart").getBoundingClientRect().left - chartX(first);
  const h = first + Math.round(dx/(chartX(last)-chartX(first))*(last-first));
  inspect(Math.min(last, Math.max(first,h)));
};
$("scrub").oninput = e => inspect(+e.target.value);
$("shock").onchange = stress;
$("method").onchange = $("level").onchange = update;
$("month").onchange = $("order").onchange = queue;
$("window").onchange = draw;
window.addEventListener("resize", draw);
update();
