// Browser preview using the released agent's offline calculations. No assistant
// requests, credentials or local MCP connections are made from this page.
const lab = {
  mode: "chat",
  assistant: "ChatGPT",
  host: "Codex",
  action: "learn",
  topic: "ensemble",
  peer: "AMD",
};
const kitURL =
  "https://github.com/barbarakotlan/MarketMind/releases/download/v1.0.0/MarketMind-Agent-v1.0.0.zip";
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

function labResult(stock, action = lab.action, peer = lab.peer) {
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
  if (action === "learn") {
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
  if (action === "quote") {
    const q = api.quote(stock);
    return {
      title: q.company,
      html: `<div class="reading">${money(q.price)} ${delta(q.changePct)}</div><p>Daily change from the previous close of ${money(stock.prices.at(-2))}. Returns use the starting price as the denominator.</p>`,
      prompt: `${symbol} closed at ${money(q.price)}, a daily change of ${pct(q.changePct)}. Show me how to derive the previous close, then let me try it.`,
    };
  }
  if (action === "evaluate") {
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
    ...(action === "compare" ? [api.sample(peer)] : []),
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

const assistants = {
  ChatGPT: "https://chatgpt.com/",
  Claude: "https://claude.ai/new",
  Gemini: "https://gemini.google.com/app",
  Other: null,
};
const agentGuide =
  "https://github.com/barbarakotlan/MarketMind/blob/v1.0.0/packages/agent/README.md";

function setupPanel() {
  const host = lab.host;
  const cli =
    host === "Codex"
      ? "codex mcp add marketmind"
      : "claude mcp add --scope user --transport stdio marketmind";
  const manual = host === "Other";
  const command = manual
    ? "node dist/marketmind.cjs setup"
    : cli + ' -- node "$PWD/dist/marketmind.cjs" mcp';
  const request = `Help me connect the read-only MarketMind demo to ${host} on this computer. Check for Node.js 20+ and the ${host} CLI. Explain any missing prerequisites. Download ${kitURL} and verify SHA-256 893b7d7d27eeb8349a0a29877c0981b507059aea1d99804756bb5e9820e32887 before extracting to a permanent user folder. Stop on a mismatch. Ask before modifying settings and preserve existing servers. Register the local MCP server with ${cli} -- node "<absolute path to dist/marketmind.cjs>" mcp. Use offline mode without keys. Verify registration and tell me how to restart and try marketmind_quote for NVDA.`;
  return `
    <h2>${icon("layers")}Use MarketMind inside your agent</h2>
    <p>Choose the assistant you use on your computer. The kit includes five read-only tools, a CLI and an agent skill. It runs offline with Node.js&nbsp;20+.</p>
    <div class="lab-actions">${["Codex", "Claude Code", "Other"].map((name) => `<button data-host="${name}" aria-pressed="${host === name}">${name}</button>`).join("")}</div>
    ${
      manual
        ? ""
        : `<p>Paste the setup request into ${host} on your computer. It asks your agent to check the download and confirm before changing settings.</p>
      <button id="setup-copy" class="agent-cta">Copy setup request for ${host}</button>
      <details><summary>Review the setup request</summary><textarea readonly aria-label="Setup request">${request}</textarea></details>`
    }
    <a class="link kit-download" href="${kitURL}">Download the agent kit · v1.0.0 ZIP ${icon("arrow-up-right")}</a>
    <details class="manual" ${manual ? "open" : ""}><summary>Set up manually</summary>
      <ol><li>Extract the ZIP to a permanent folder. Open the folder containing <strong>dist</strong>.</li>
      <li>Open a terminal in that folder${manual ? "" : " with the " + host + " CLI installed"}.
      <code>${command}</code><button id="command-copy" class="link">Copy command</button></li>
      <li>${manual ? "Add the printed server configuration to an assistant that supports local MCP over stdio. " : ""}Restart your assistant and ask it to use MarketMind to look up NVDA. The demo price is $187.62.</li></ol>
      <p>Check the version in the same folder.<code>node dist/marketmind.cjs --version</code> You should see 1.0.0.</p>
      <a href="${agentGuide}" class="link" target="_blank" rel="noopener">Full setup guide ${icon("arrow-up-right")}</a>
    </details>
    <div role="status" id="copied"></div>`;
}

function chatPanel(current, peers, result) {
  const tickers = (list) => Object.fromEntries(list.map((s) => [s, s]));
  const questions = {
    ensemble: "How are forecasts combined?",
    returns: "How do price returns work?",
    backtest: "What makes a backtest fair?",
    quote: "What was the previous close?",
    forecast: "How did we get this forecast?",
    compare: "How do two stocks compare?",
    evaluate: "Which strategy was closer?",
  };
  const question = lab.action === "learn" ? lab.topic : lab.action;
  return `
    <h2>${icon("sparkles")}What would you like to ask?</h2>
    <div class="lab-inputs">
      <label>Question<select id="lab-question">${agentOptions(questions, question)}</select></label>
      <label>Stock<select id="lab-stock">${agentOptions(tickers(MarketMindDemo.symbols), current)}</select></label>
      ${lab.action === "compare" ? `<label>Compare with<select id="lab-peer">${agentOptions(tickers(peers), lab.peer)}</select></label>` : ""}
    </div>
    <button class="link see-result" type="button">See the example ↓</button>
    <div class="destination">Choose your assistant</div>
    <div class="lab-actions">${Object.keys(assistants)
      .map(
        (name) =>
          `<button data-assistant="${name}" aria-pressed="${name === lab.assistant}">${name}</button>`,
      )
      .join("")}</div>
    <button id="copy-prompt" class="agent-cta">${assistants[lab.assistant] ? "Copy & open " + lab.assistant + " " + icon("arrow-up-right") : "Copy question and data"}</button>
    <div role="status" id="copied"></div>
    <p>Paste the copied question and sample data into your chat, then press Send. No account is linked.</p>
    <details><summary>Preview what you’ll copy</summary>
      <textarea aria-label="Question and data" readonly>MarketMind simulated example · Oct 31, 2025. ${result.prompt}</textarea>
    </details>`;
}

function renderAgent(focusId) {
  const current = selected.symbol;
  const peers = MarketMindDemo.symbols.filter((s) => s !== current);
  if (!peers.includes(lab.peer)) lab.peer = peers[0];
  const result = labResult(MarketMindDemo.sample(current));
  const chat = lab.mode === "chat";
  workspace.innerHTML = `
    <section class="lab agent-side">
      <div class="agent-modes">${["chat", "tools"].map((mode) => `<button data-mode="${mode}" aria-pressed="${mode === lab.mode}">${mode === "chat" ? "Ask in chat" : "Connect tools"}</button>`).join("")}</div>
      ${chat ? chatPanel(current, peers, result) : setupPanel()}
    </section>
    <section class="lab lab-output" tabindex="-1" aria-label="Sample result">
      ${
        chat
          ? `<h2>${logo(selected)}${selected.name} · ${current}</h2><h3>${result.title}</h3>${result.html}`
          : `<h2>${icon("brain-circuit")}Try it after connecting</h2>
       <p>Start a fresh chat with your agent and ask</p>
       <div class="math">Use MarketMind to compare NVDA and AMD. Show me how you calculated each projected return.</div>
       ${labResult(MarketMindDemo.sample("NVDA"), "compare", "AMD").html}
       <p>Once connected, ask for a quote, a forecast, a lesson or a backtest using the simulated data.</p>
       <button class="link" id="try-example">Try this example here ${icon("arrow-right")}</button>`
      }
    </section>`;
  for (const key of ["mode", "assistant", "host"]) {
    workspace.querySelectorAll("[data-" + key + "]").forEach(
      (button) =>
        (button.onclick = () => {
          lab[key] = button.dataset[key];
          renderAgent("[data-" + key + "][aria-pressed=true]");
        }),
    );
  }
  workspace.querySelectorAll(".lab select").forEach(
    (select) =>
      (select.onchange = () => {
        const val = select.value;
        if (select.id === "lab-stock")
          selected = stocks.find((s) => s.symbol === val);
        else if (select.id === "lab-peer") lab.peer = val;
        else if (Object.hasOwn(lessons, val)) {
          lab.action = "learn";
          lab.topic = val;
        } else lab.action = val;
        renderAgent("#" + select.id);
      }),
  );
  if (chat) {
    $(".see-result").onclick = () => {
      $(".lab-output").focus({ preventScroll: true });
      $(".lab-output").scrollIntoView({ block: "start" });
    };
    $("#copy-prompt").onclick = () =>
      copyAgentText($(".lab textarea"), assistants[lab.assistant]);
  } else {
    if ($("#setup-copy"))
      $("#setup-copy").onclick = () => copyAgentText($(".lab textarea"));
    $("#command-copy").onclick = () => copyAgentText($(".manual code"));
    $("#try-example").onclick = () => {
      Object.assign(lab, { action: "compare", mode: "chat", peer: "AMD" });
      choose("NVDA");
    };
  }
  if (focusId) $(focusId)?.focus({ preventScroll: true });
}

async function copyAgentText(field, url) {
  const status = $("#copied");
  const text = field.value ?? field.textContent;
  const name = lab.assistant;
  let copied = false;
  status.replaceChildren();
  try {
    await navigator.clipboard.writeText(text);
    copied = true;
    status.textContent = url
      ? "Copied. Paste in the new chat and press Send."
      : "Copied to clipboard.";
  } catch {
    field.closest("details").open = true;
    if (field.select) field.select();
    else {
      const range = document.createRange();
      range.selectNodeContents(field);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }
    status.textContent =
      "Select Copy on your device, then paste into the destination.";
  }
  if (url) {
    const link = document.createElement("a");
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.className = "link";
    link.textContent = "Open " + name + " ↗";
    status.append(link);
    if (copied && status.isConnected) link.click();
  }
}
