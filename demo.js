// Simulated prices and projections. No account credentials or market API calls.
const $ = (s) => document.querySelector(s);
const icon = (name) =>
  `<svg aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${icons[name]}</svg>`;
document
  .querySelectorAll("[data-i]")
  .forEach((el) => (el.outerHTML = icon(el.dataset.i)));
const money = (n) =>
  "$" +
  n.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
const pct = (n) => (n > 0 ? "+" : "") + n.toFixed(2) + "%";
const tone = (n) => (n >= 0 ? "up" : "down");
const date = (d) =>
  d.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
const days = [];
const holidays = [
  "11-28",
  "12-25",
  "01-01",
  "01-09",
  "01-20",
  "02-17",
  "04-18",
  "05-26",
  "06-19",
  "07-04",
  "09-01",
];
for (let t = Date.UTC(2024, 9, 1); t <= Date.UTC(2025, 10, 11); t += 86400000) {
  const d = new Date(t);
  if (d.getUTCDay() % 6 && !holidays.includes(d.toISOString().slice(5, 10)))
    days.push(d);
}
const historyDays = days.slice(0, -7),
  futureDays = days.slice(-7);
const instruments = [
  [
    "NVDA",
    "NVIDIA",
    "nvidia",
    "#76b900",
    187.62,
    2.84,
    5.68,
    125,
    141.22,
    "Semiconductors",
    "Demand for data center accelerators is the main theme in this example.",
    "A slowdown in infrastructure spending could put the recent gains under pressure.",
  ],
  [
    "AAPL",
    "Apple",
    "apple",
    "#11151a",
    269.43,
    0.92,
    1.74,
    50,
    224.2,
    "Consumer electronics",
    "A product refresh lifts the sample price, with a smaller move projected ahead.",
    "Watch for slower device upgrades and pressure on margins.",
  ],
  [
    "TSLA",
    "Tesla",
    "tesla",
    "#df233b",
    411.35,
    -2.16,
    -3.23,
    18,
    428.16,
    "Automobiles",
    "The sample shows a pullback after a sharp rally. The projected path stays volatile.",
    "Changes in delivery volumes and pricing can amplify daily moves.",
  ],
  [
    "META",
    "Meta Platforms",
    "meta",
    "#1474f7",
    648.22,
    1.35,
    3.47,
    13,
    602.31,
    "Digital advertising",
    "The sample recovery coincides with a stronger advertising outlook.",
    "Large infrastructure budgets could squeeze free cash flow.",
  ],
  [
    "AMD",
    "Advanced Micro Devices",
    "amd",
    "#17191c",
    246.18,
    3.21,
    4.18,
    46,
    198.54,
    "Semiconductors",
    "This example reflects growing interest in AI chips and a rising price trend.",
    "Competition and the timing of new chips can change the outlook quickly.",
  ],
  [
    "NFLX",
    "Netflix",
    "netflix",
    "#e50914",
    1089.51,
    -0.78,
    -1.63,
    6,
    1113.61,
    "Streaming",
    "The sample price has softened after a strong run. The forecast points to a mild decline.",
    "Slower membership growth or higher content costs could weigh on earnings.",
  ],
];
const ranges = { "1W": 5, "1M": 22, "3M": 65, "6M": 128, "1Y": 252 };
const models = [
  "Ensemble",
  "Linear regression",
  "Random forest",
  "Gradient boosting",
  "XGBoost",
  "AutoARIMA",
];
const weights = [0.15, 0.2, 0.2, 0.3, 0.15];
const round = (n) => Math.round(n * 100) / 100;
const stocks = instruments.map(
  (
    [
      symbol,
      name,
      brand,
      color,
      price,
      change,
      projection,
      shares,
      cost,
      sector,
      summary,
      risk,
    ],
    i,
  ) => {
    let seed = 99 + i * 547;
    const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647 - 0.5;
    const prices = historyDays.map((d, j) => {
      const k = historyDays.length - 1 - j;
      const trend = [
        0, 0.048, 0.022, 0.075, 0.084, 0.044, 0.076, 0.105, 0.157, 0.126, 0.153,
        0.191, 0.174, 0.208, 0.215, 0.179, 0.215, 0.244, 0.264, 0.211, 0.235,
        0.283,
      ];
      const f = k / 6,
        l = Math.floor(f);
      const drift =
        k < 120
          ? trend[l] + (trend[l + 1] - trend[l]) * (f - l)
          : 0.235 + 0.001 * (k - 120);
      const v =
        i === 0
          ? 1 - drift
          : 1 -
            0.0008 * k +
            Math.sin(k / 9 + i) * 0.062 +
            Math.cos(k / 3 + i) * 0.023 -
            0.03;
      return round(price * (v + rnd() * 0.044));
    });
    prices[prices.length - 1] = price;
    prices[prices.length - 2] = round(price / (1 + change / 100));
    const paths = weights.map((w, m) =>
      [0.2, 0.44, 0.3, 0.65, 0.8, 0.71, 1].map((v, j) =>
        round(
          price *
            (1 +
              (projection * v +
                ([-1.4, 0.6, -0.45, 1.1, -1][m] * (j + 1)) / 7 +
                rnd() * 0.48) /
                100),
        ),
      ),
    );
    paths.unshift(
      futureDays.map((_, j) =>
        round(paths.reduce((sum, path, m) => sum + path[j] * weights[m], 0)),
      ),
    );
    return {
      symbol,
      name,
      brand,
      color,
      price,
      change,
      prices,
      paths,
      shares,
      cost,
      sector,
      summary,
      risk,
    };
  },
);
let selected = stocks[0],
  period = "3M",
  model = 0,
  projected = true,
  question = 0;
const workspace = $("#workspace"),
  dialog = $("dialog");
const logo = (s) =>
  `<span class="logo" style="color:${s.color}">${icon(s.brand)}</span>`;
const delta = (n) => `<span class="${tone(n)}">${pct(n)}</span>`;
function spark(s) {
  const p = s.prices.slice(-30),
    min = Math.min(...p),
    max = Math.max(...p);
  return `<svg class="spark ${tone(s.change)}" viewBox="0 0 94 34" aria-hidden="true"><polyline points="${p.map((v, i) => i * 3.2 + "," + (31 - (28 * (v - min)) / (max - min))).join(" ")}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>`;
}
function watchlist() {
  return `<section class="watch"><div class="row"><h2>Watchlist</h2><button class="icon" data-do="find" aria-label="Find a stock">${icon("search")}</button></div><div class="stocks">${stocks.map((s) => `<button class="stock" data-stock="${s.symbol}" aria-pressed="${selected === s}">${logo(s)}<span class="identity"><strong>${s.symbol}</strong><small>${s.name}</small></span>${spark(s)}<span class="num">${money(s.price)}${delta(s.change)}</span></button>`).join("")}</div></section>`;
}
const rangeButtons = () =>
  `<div class="ranges">${Object.keys(ranges)
    .map(
      (r) =>
        `<button data-period="${r}" aria-pressed="${period === r}">${r}</button>`,
    )
    .join("")}</div>`;
function priceChart(forecasts) {
  const s = selected,
    change = s.price - s.prices.at(-2);
  return `<section class="chart"><div class="row"><div class="company">${logo(s)}<h2>${s.name}</h2><span class="ticker">${s.symbol}</span></div>
    ${forecasts ? `<select id="model" aria-label="Forecast model">${models.map((m, i) => `<option value="${i}" ${model === i ? "selected" : ""}>${m}</option>`).join("")}</select>` : `<button class="toggle" data-do="project" aria-pressed="${projected}">Forecast <span></span></button>`}</div>
    <div class="quote">${money(s.price)} <span class="badge ${tone(change)}">${icon(change > 0 ? "trending-up" : "trending-down")}${pct(s.change)}</span><small>${change < 0 ? "−" : "+"}${money(Math.abs(change))} · 1D</small></div>
    <div class="row controls">${rangeButtons()}<div class="key">Close ${forecasts || projected ? "<span>Forecast</span>" : ""}</div></div>
    <div class="plot" tabindex="0" aria-label="${s.symbol} price history. Use arrow keys to inspect daily values."></div>
    <div class="stats">${[
      [
        "Period change",
        delta((s.price / s.prices.at(-ranges[period] - 1) - 1) * 100),
      ],
      ["Period high", money(Math.max(...s.prices.slice(-ranges[period] - 1)))],
      ["Period low", money(Math.min(...s.prices.slice(-ranges[period] - 1)))],
      ["Previous close", money(s.prices.at(-2))],
    ]
      .map(([k, v]) => `<div><small>${k}</small><strong>${v}</strong></div>`)
      .join("")}</div>
    ${forecasts || projected ? `<a href="#agent" id="weight-lesson" class="link">Calculate the ${money(s.paths[0].at(-1))} forecast ${icon("arrow-right")}</a>` : ""}
    </section>`;
}
function draw() {
  const box = $(".plot");
  if (!box) return;
  const portfolio = page() === "portfolio",
    future = !portfolio && (projected || page() === "forecasts");
  const n = ranges[period] + 1,
    history = (portfolio ? balances : selected.prices).slice(-n);
  const values = history.concat(
    future ? selected.paths[page() === "forecasts" ? model : 0] : [],
  );
  const dates = historyDays.slice(-n).concat(future ? futureDays : []);
  const w = box.clientWidth,
    h = box.clientHeight,
    W = w - (portfolio ? 68 : 49),
    H = h - 32;
  const min = Math.min(...values),
    max = Math.max(...values),
    pad = (max - min) * 0.12 || 1;
  const low = min - pad,
    high = max + pad,
    split = future ? W * (n < 10 ? 0.5 : 0.78) : W;
  const x = (i) =>
    i < n ? (i * split) / (n - 1) : split + ((W - split) * (i - n + 1)) / 7;
  const y = (v) => 8 + ((high - v) * H) / (high - low);
  const line = (start, end) =>
    values
      .slice(start, end)
      .map(
        (v, j) =>
          (j ? "L" : "M") + x(start + j).toFixed(1) + " " + y(v).toFixed(1),
      )
      .join(" ");
  const count = Math.min(n - 1, 5, Math.max(1, Math.floor(split / 60)));
  const ticks = Array.from({ length: count + 1 }, (_, i) =>
    Math.round(((n - 1) * i) / count),
  );
  if (future) {
    if (W - split < 52) ticks.pop();
    ticks.push(n + 6);
  }
  const label = (n) =>
    "$" + (portfolio ? (n / 1000).toFixed(1) + "k" : Math.round(n));
  box.innerHTML = `<svg viewBox="0 0 ${w} ${h}" aria-hidden="true">
    <defs><linearGradient id="fade" x1="0" x2="0" y1="0" y2="1"><stop stop-color="var(--accent)" stop-opacity=".26"/><stop offset="1" stop-color="var(--accent)" stop-opacity="0"/></linearGradient></defs>
    ${[0, 1, 2, 3, 4].map((j) => `<path d="M0 ${8 + (j * H) / 4}h${W}" stroke="var(--border)" stroke-dasharray="3 4"/><text x="${w - 1}" y="${12 + (j * H) / 4}" text-anchor="end">${label(high - (j * (high - low)) / 4)}</text>`).join("")}
    ${ticks.map((i, j) => `<text x="${x(i)}" y="${h - 3}" text-anchor="${j ? "middle" : "start"}">${date(dates[i])}</text>`).join("")}
    <path d="${line(0, n)} L${split} ${H + 8} L0 ${H + 8}Z" fill="url(#fade)"/>
    <path d="${line(0, n)}" fill="none" stroke="var(--accent)" stroke-width="2.6" stroke-linejoin="round"/>
    ${future ? `<rect x="${split}" y="8" width="${W - split}" height="${H}" fill="var(--forecast)" opacity=".065"/><path d="M${split} 8v${H}" stroke="var(--forecast)" stroke-dasharray="4 5" opacity=".48"/><path d="${line(n - 1)}" stroke="var(--forecast)" fill="none" stroke-width="2.5" stroke-dasharray="6 5" stroke-linecap="round"/><circle cx="${W}" cy="${y(values.at(-1))}" r="4" fill="var(--forecast)"/>` : ""}
    <circle cx="${split}" cy="${y(history.at(-1))}" r="9" fill="var(--accent)" opacity=".18"/><circle cx="${split}" cy="${y(history.at(-1))}" r="4.5" fill="var(--accent)" stroke="var(--panel)" stroke-width="1.5"/></svg>
    <div class="cursor" hidden></div><output hidden></output>`;
  const tip = box.querySelector("output"),
    cursor = box.querySelector(".cursor");
  let idx = n - 1;
  function show(i) {
    idx = Math.max(0, Math.min(i, values.length - 1));
    tip.textContent =
      date(dates[idx]) +
      " · " +
      (idx >= n ? "Forecast " : "") +
      money(values[idx]);
    tip.hidden = cursor.hidden = false;
    tip.style.left =
      Math.max(0, Math.min(x(idx) - tip.offsetWidth / 2, w - tip.offsetWidth)) +
      "px";
    tip.style.top = Math.max(0, y(values[idx]) - 48) + "px";
    cursor.style.left = x(idx) + "px";
  }
  box.onpointermove = box.onpointerdown = (e) => {
    const p = e.clientX - box.getBoundingClientRect().left;
    show(
      Math.round(
        p <= split || !future
          ? (p * (n - 1)) / split
          : n - 1 + (7 * (p - split)) / (W - split),
      ),
    );
  };
  box.onblur = box.onpointerleave = () => {
    tip.hidden = cursor.hidden = true;
  };
  box.onkeydown = (e) => {
    if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
      e.preventDefault();
      show(idx + (e.key === "ArrowRight" ? 1 : -1));
    }
  };
}

const cash = 12000;
const balances = historyDays.map((_, j) =>
  round(stocks.reduce((v, s) => v + s.prices[j] * s.shares, cash)),
);
const total = balances.at(-1);
const page = () =>
  ["portfolio", "forecasts", "agent"].includes(location.hash.slice(1))
    ? location.hash.slice(1)
    : "overview";
function brief() {
  const s = selected,
    path = s.paths[0],
    change = (path.at(-1) / s.price - 1) * 100;
  const answers = [
    `${s.summary} The sample ensemble ends at <strong>${money(path.at(-1))}</strong> after seven sessions, ${Math.abs(change).toFixed(2)}% ${change > 0 ? "above" : "below"} the last close.`,
    `${s.risk} The five sample models span ${money(Math.min(...s.paths.slice(1).map((p) => p.at(-1))))} to ${money(Math.max(...s.paths.slice(1).map((p) => p.at(-1))))} on Nov 11. The actual price could fall outside this range.`,
    `The paper portfolio holds ${s.shares} shares of ${s.symbol} at an average cost of ${money(s.cost)}. They account for ${((100 * s.shares * s.price) / total).toFixed(1)}% of portfolio value. A 1% price move changes its value by ${money(s.shares * s.price * 0.01)}.`,
  ];
  return `<section class="brief"><div class="row"><h2>${icon("sparkles")}MarketMind AI</h2><span class="sample">Sample response</span></div>
    <div class="pills">${["Outlook", "Key risks", "Portfolio impact"].map((q, i) => `<button data-question="${i}" aria-pressed="${question === i}">${q}</button>`).join("")}</div><p><strong>${s.symbol}</strong> · ${answers[question]}</p><a class="link" href="#agent" id="ask-agent">Ask your assistant about ${s.symbol} ${icon("arrow-right")}</a></section>`;
}
function forecastSummary() {
  const s = selected,
    end = s.paths[0].at(-1);
  return `<section class="summary"><div class="row"><h2>${icon("chart-no-axes-combined")}7-session forecast</h2><small>${s.symbol}</small></div>
    <div class="target">${money(end)} ${delta((end / s.price - 1) * 100)}</div>
    <small>Nov 11, 2025 · Weighted ensemble</small><button class="link" data-do="forecasts">Compare models ${icon("arrow-right")}</button></section>`;
}
function table() {
  const s = selected;
  return `<section class="table"><h2>Model comparison</h2><p>Choose a row to plot that model’s forecast for ${s.symbol}. Each weight sets how much the estimate contributes to the ensemble.</p>
    <div class="scroll"><table><thead><tr><th>Model</th><th>Weight</th>${futureDays.map((d) => `<th>${date(d)}</th>`).join("")}<th>Change</th></tr></thead>
    <tbody>${s.paths.map((path, i) => `<tr class="${i === model ? "active" : ""}" data-model="${i}"><td><button aria-pressed="${i === model}">${models[i]}</button></td><td>${i ? weights[i - 1] * 100 + "%" : "100%"}</td>${path.map((p) => `<td>${money(p)}</td>`).join("")}<td>${delta((path.at(-1) / s.price - 1) * 100)}</td></tr>`).join("")}</tbody></table></div></section>`;
}
function portfolio() {
  const basis = stocks.reduce((t, s) => t + s.cost * s.shares, cash);
  return `<section class="chart"><h2>Portfolio value</h2><div class="quote">${money(total)} ${delta((total / basis - 1) * 100)} <small>since purchase</small></div>
    <div class="controls">${rangeButtons()}</div><div class="plot" tabindex="0" aria-label="Portfolio history. Use arrow keys to inspect daily values."></div>
    <div class="stats">${[
      ["Cash", cash],
      ["Invested value", total - cash],
      ["Cost basis", basis - cash],
      ["Unrealized P/L", total - basis],
    ]
      .map(
        ([k, v]) =>
          `<div><small>${k}</small><strong>${money(v)}</strong></div>`,
      )
      .join("")}</div></section>
    <section class="watch"><h2>Allocation</h2><div class="stocks">${[...stocks, { symbol: "Cash", price: cash, shares: 1 }].map((s) => `<div class="allocation"><strong>${s.symbol}</strong><div><span style="width:${((s.price * s.shares) / total) * 100}%"></span></div>${(((s.price * s.shares) / total) * 100).toFixed(1)}%</div>`).join("")}</div></section>
    <section class="table"><h2>Paper holdings</h2><p>Choose a stock to view its chart and analysis.</p><div class="scroll"><table><thead><tr><th>Symbol</th><th>Shares</th><th>Average cost</th><th>Latest close</th><th>Market value</th><th>Return</th></tr></thead><tbody>${stocks.map((s) => `<tr data-stock="${s.symbol}"><td><button>${s.symbol}</button></td><td>${s.shares}</td><td>${money(s.cost)}</td><td>${money(s.price)}</td><td>${money(s.price * s.shares)}</td><td>${delta((s.price / s.cost - 1) * 100)}</td></tr>`).join("")}</tbody></table></div></section>`;
}
function render() {
  const mode = page();
  document
    .querySelectorAll("nav a")
    .forEach((a) =>
      a.hash === "#" + mode
        ? a.setAttribute("aria-current", "page")
        : a.removeAttribute("aria-current"),
    );
  $("h1").textContent = {
    overview: "Market overview",
    forecasts: "Price forecasts",
    portfolio: "Paper portfolio",
    agent: "Connect your agent",
  }[mode];
  if (mode === "agent") {
    renderAgent();
    return;
  }
  workspace.innerHTML =
    mode === "portfolio"
      ? portfolio()
      : priceChart(mode === "forecasts") +
        watchlist() +
        (mode === "forecasts" ? table() : brief() + forecastSummary());
  draw();
}
function choose(stock) {
  selected = stocks.find((s) => s.symbol === stock);
  if (dialog.open) dialog.close();
  if (page() === "portfolio") location.hash = "overview";
  else render();
  if (innerWidth <= 850) scrollTo(0, 0);
}
function openDialog(searching) {
  $("#modal").innerHTML =
    `<div class="row"><h2 id="dialogTitle">${searching ? "Search stocks" : "About this demo"}</h2><button class="icon" aria-label="Close" id="close">${icon("x")}</button></div>` +
    (searching
      ? `<input type="search" placeholder="Company or symbol" aria-label="Company or symbol"><div id="results"></div>`
      : `<p>Explore six companies in a simulated market as of October 31, 2025. All prices, holdings and model forecasts are fictional.</p><p>Pick a stock, inspect its chart and compare five sample models. The AI panel shows prewritten examples. Connect your agent runs local exercises and lets you copy a prompt or download the agent kit. The paper portfolio is read-only.</p><p>This page makes no market or AI requests and saves no account data. It does not provide investment advice.</p><a class="link" target="_blank" rel="noopener" href="https://github.com/barbarakotlan/MarketMind">Explore the full project ${icon("arrow-up-right")}</a>`);
  $("#close").onclick = () => dialog.close();
  dialog.showModal();
  if (!searching) return;
  const input = $("#modal input");
  input.oninput = () => {
    const found = stocks.filter((s) =>
      (s.symbol + " " + s.name)
        .toLowerCase()
        .includes(input.value.trim().toLowerCase()),
    );
    $("#results").innerHTML =
      found
        .map(
          (s) =>
            `<button class="stock" data-stock="${s.symbol}">${logo(s)}<strong>${s.symbol}</strong>${s.name}</button>`,
        )
        .join("") || "<p>No matching demo stocks.</p>";
  };
  input.onkeydown = (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      $("#results button")?.click();
    }
  };
  input.oninput();
  input.focus();
}
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-stock],[data-model],button");
  if (e.target.closest("#weight-lesson")) {
    Object.assign(lab, { mode: "chat", action: "learn", topic: "ensemble" });
  }
  if (e.target.closest("#ask-agent")) {
    lab.mode = "chat";
    lab.action = "forecast";
  }
  if (!el) return;
  const data = el.closest("[data-stock],[data-model]")?.dataset || el.dataset;
  if (data.stock) return choose(data.stock);
  if (el.id === "search" || data.do === "find") return openDialog(true);
  if (el.id === "about") return openDialog(false);
  if (el.id === "theme") {
    const light = document.body.classList.toggle("light");
    el.innerHTML = icon(light ? "moon" : "sun");
    return;
  }
  if (data.do === "forecasts") {
    location.hash = "forecasts";
    return;
  }
  if (data.do === "project") projected = !projected;
  else if (data.period) period = data.period;
  else if (data.question != null) question = +data.question;
  else if (data.model != null) model = +data.model;
  else return;
  const buttons = [...workspace.querySelectorAll("button")],
    i = buttons.indexOf(el);
  render();
  if (i >= 0)
    workspace.querySelectorAll("button")[i]?.focus({ preventScroll: true });
});
workspace.onchange = (e) => {
  if (e.target.id === "model") {
    model = +e.target.value;
    render();
    $("#model").focus({ preventScroll: true });
  }
};
window.onkeydown = (e) => {
  if (e.key === "/" && !dialog.open) {
    e.preventDefault();
    openDialog(true);
  }
};
window.onhashchange = () => {
  render();
  scrollTo(0, 0);
};
window.onresize = draw;
render();
