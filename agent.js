// Browser preview using the released agent's offline calculations. No assistant
// requests, credentials or local MCP connections are made from this page.
const lab = {
  action: "learn",
  topic: "ensemble",
  peer: "AMD",
};
const kitURL =
  "https://github.com/barbarakotlan/MarketMind/releases/download/agent-v0.1.0/MarketMind-Agent-v0.1.0.zip";
const agentActions = {
  learn: "Learn",
  quote: "Quote",
  forecast: "Forecast",
  compare: "Compare",
  evaluate: "Backtest",
};
const lessons = {
  ensemble: "Ensemble weights",
  returns: "Price returns",
  backtest: "Backtesting",
};

function agentOptions(labels, active) {
  return Object.entries(labels)
    .map(
      ([key, name]) =>
        `<option value="${key}" ${active === key ? "selected" : ""}>${name}</option>`,
    )
    .join("");
}

function labResult(stock) {
  const api = MarketMindDemo;
  const symbol = stock.symbol;
  const table = (head, rows) =>
    `<div class="measurements">${[head, ...rows].map((row) => `<div>${row.map((value) => `<span>${value}</span>`).join("")}</div>`).join("")}</div>`;
  const weightsTable = (parts) =>
    table(
      ["Model", "Weight", "Nov 11"],
      parts.map((c) => [
        c.model,
        Math.round(c.weight * 100) + "%",
        money(c.target),
      ]),
    );
  if (lab.action === "learn") {
    const lesson = api.lesson(lab.topic, stock);
    return {
      title: lessons[lab.topic],
      html: `<p>${lesson.concept}</p>${lesson.components ? weightsTable(lesson.components) : ""}
        <div class="math">${lesson.example}</div>
        <div class="exercise"><strong>Try it</strong><p>${lesson.question}</p>
        <details><summary>Show answer</summary><p>${lesson.answer}</p></details></div>`,
      prompt: `Teach me ${lessons[lab.topic].toLowerCase()} using ${symbol}. ${lesson.example} ${lesson.components ? "XGBoost has a 30% weight. " : ""}Ask me this and wait for my attempt. ${lesson.question}`,
    };
  }
  if (lab.action === "quote") {
    const q = api.quote(stock);
    return {
      title: q.company,
      html: `<div class="reading">${money(q.price)} ${delta(q.changePct)}</div><p>Daily change from the previous close of ${money(stock.prices.at(-2))}. Returns use the starting price as the denominator.</p>`,
      prompt: `${symbol} closed at ${money(q.price)}, a daily change of ${pct(q.changePct)}. Show me how to derive the previous close, then let me try it.`,
    };
  }
  if (lab.action === "evaluate") {
    const e = api.evaluate(stock);
    return {
      title: "Which forecast was closer?",
      html: `<p>Two one-session strategies · Oct 6–31, 2025 · ${e.days} sessions</p>
      ${table(
        ["Strategy", "MAE", "Direction"],
        e.scores.map((r) => [
          r.model,
          money(r.mae),
          r.directionalAccuracyPct + "%",
        ]),
      )}
      <p>Mean absolute error (MAE) measures the average dollar miss. Direction counts how often the forecast got the direction right.</p>
      <div class="math">On Oct 31 the average predicted ${money(e.lastExample.average)} and momentum predicted ${money(e.lastExample.momentum)}. The close was ${money(e.lastExample.actual)}.</div>
      <p>These results cover only the two strategies above. They do not measure the seven-session ensemble.</p>`,
      prompt: `For ${symbol}, compare these two one-session baselines over ${e.days} sessions. ${e.scores.map((r) => r.model + " had MAE " + money(r.mae) + " and directional accuracy " + r.directionalAccuracyPct + "%.").join(" ")} How can the two measures lead to different choices? Keep this separate from the seven-session ensemble.`,
    };
  }
  const forecasts = [
    stock,
    ...(lab.action === "compare" ? [api.sample(lab.peer)] : []),
  ].map((s) => {
    const f = api.forecast(s),
      target = f.predictions.at(-1).predictedClose;
    return { ...f, target, move: api.round((target / f.close - 1) * 100) };
  });
  const f = forecasts[0];
  const compare = forecasts.length === 2;
  return {
    title: compare ? "Compare projected returns" : "Seven-session forecast",
    html: `<p>Oct 31 → Nov 11, 2025 · Weighted ensemble</p>
    ${
      compare
        ? table(
            ["Stock", "Close → estimate", "Move"],
            forecasts.map((r) => [
              r.symbol,
              money(r.close) + " → " + money(r.target),
              delta(r.move),
            ]),
          )
        : `<div class="reading">${money(f.target)} ${delta(f.move)}</div>${weightsTable(f.components)}`
    }
    <p>Each move is measured from the Oct 31 close. The estimates illustrate how a forecast works and do not establish accuracy.</p>`,
    prompt: `${forecasts.map((r) => r.symbol + " close " + money(r.close) + ", Nov 11 estimate " + money(r.target) + " (" + pct(r.move) + ").").join(" ")} ${compare ? "Compare the projected percentage moves." : "Explain the weighted estimate. " + f.components.map((c) => c.model + " " + c.weight * 100 + "% at " + money(c.target)).join(", ")} What evidence would be needed to judge accuracy?`,
  };
}

function renderAgent(focusId) {
  const symbols = MarketMindDemo.symbols;
  const current = selected.symbol;
  const peers = symbols.filter((s) => s !== current);
  if (!peers.includes(lab.peer)) lab.peer = peers[0];
  const tickers = (list) => Object.fromEntries(list.map((s) => [s, s]));
  const result = labResult(MarketMindDemo.sample(current));
  const command = [
    lab.action,
    lab.action === "learn" && lab.topic,
    current,
    lab.action === "compare" && lab.peer,
  ]
    .filter(Boolean)
    .join(" ");
  workspace.innerHTML = `
  <section class="lab">
    <h2>${icon("sparkles")} Try the agent tools</h2>
    <p>Run an example here using the offline kit’s data. No assistant is connected.</p>
    <div class="lab-actions">${Object.entries(agentActions)
      .map(
        ([key, name]) =>
          `<button id="action-${key}" data-action="${key}" aria-pressed="${lab.action === key}">${name}</button>`,
      )
      .join("")}</div>
    <div class="lab-inputs">
      <label>Stock<select id="lab-stock">${agentOptions(tickers(symbols), current)}</select></label>
      ${lab.action === "learn" ? `<label>Lesson<select id="lab-topic">${agentOptions(lessons, lab.topic)}</select></label>` : ""}
      ${lab.action === "compare" ? `<label>Compare with<select id="lab-peer">${agentOptions(tickers(peers), lab.peer)}</select></label>` : ""}
    </div>
    <div class="lab-output" aria-live="polite">
      <h3>${result.title}</h3>${result.html}
      <code>node dist/marketmind.cjs ${command}</code>
    </div>
  </section>
  <div class="agent-side">
    <section>
      <h2>${icon("brain-circuit")} Ask your assistant</h2>
      <p>Paste this example into any chat to keep exploring.</p>
      <textarea aria-label="Prompt for your assistant" readonly>MarketMind simulated example · Oct 31, 2025. ${result.prompt}</textarea>
      <button class="agent-cta" id="copy-prompt">Copy prompt ${icon("arrow-right")}</button>
      <span role="status" id="copied"></span>
    </section>
    <section>
      <h2>${icon("layers")} Connect with MCP</h2>
      <p>Use the tools directly in a local assistant that supports MCP over stdio.</p>
      <ol><li>Download and extract the kit. Use Node.js 20+.</li>
        <li>In the extracted folder, run <code>node dist/marketmind.cjs setup</code></li>
        <li>Add the printed server configuration to your assistant and restart the connection.</li></ol>
      <a href="${kitURL}" class="agent-cta">Download agent kit ${icon("arrow-up-right")}</a>
      <a href="https://github.com/barbarakotlan/MarketMind/blob/agent-v0.1.0/packages/agent/README.md" class="link" target="_blank" rel="noopener">Setup &amp; skill guide ${icon("arrow-up-right")}</a>
    </section>
  </div>`;
  workspace.querySelectorAll("[data-action]").forEach(
    (button) =>
      (button.onclick = () => {
        lab.action = button.dataset.action;
        renderAgent(button.id);
      }),
  );
  workspace.querySelectorAll(".lab select").forEach(
    (select) =>
      (select.onchange = () => {
        if (select.id === "lab-stock")
          selected = stocks.find((s) => s.symbol === select.value);
        else if (select.id === "lab-topic") lab.topic = select.value;
        else lab.peer = select.value;
        renderAgent(select.id);
      }),
  );
  const preview = $(".agent-side textarea");
  preview.style.height = preview.scrollHeight + 3 + "px";
  $("#copy-prompt").onclick = async () => {
    const prompt = $(".agent-side textarea"),
      status = $("#copied");
    try {
      await navigator.clipboard.writeText(prompt.value);
      status.textContent = "Prompt copied.";
    } catch {
      prompt.select();
      status.textContent =
        "Use your device’s Copy action on the selected prompt.";
    }
  };
  if (focusId) document.getElementById(focusId)?.focus({ preventScroll: true });
}
