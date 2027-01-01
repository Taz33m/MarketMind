# MarketMind interactive demo

[Open the read-only demo](https://taz33m.github.io/MarketMind/) · [Full application](https://github.com/barbarakotlan/MarketMind)

Try [a worked forecast](https://taz33m.github.io/MarketMind/#forecasts), [watch the film](https://youtu.be/0USu8dRtBpk) or [see how the production models performed on historical prices](https://github.com/barbarakotlan/MarketMind/tree/v1.0.0/docs/benchmarks).

Choose a stock or press `/` to search. Inspect daily values by moving over the chart or using the arrow keys. Compare five forecasts and their weighted ensemble, explore the sample research notes, or select a holding in the paper portfolio.

All prices, projections and positions are illustrative. The AI answers are prewritten. The demo never asks for credentials, submits orders or calls a market data or AI service.

## Run locally

Open `index.html` in a browser. The site includes its font and icons and uses relative paths for GitHub Pages. No server, database, package installation or API key is needed.

## Credits

Based on [MarketMind](https://github.com/barbarakotlan/MarketMind). See [LICENSE](LICENSE) and [notices for Inter, Lucide and Simple Icons](NOTICES.txt).

## Connect your agent

[Try the tools](https://taz33m.github.io/MarketMind/#agent) to explore the offline exercises, compare symbols or copy a question with the current results and open ChatGPT, Claude or Gemini. Visitors paste and send the question themselves. Connect tools offers a setup request for Codex or Claude Code and a manual setup path for local assistants. The browser never launches a local server. The [downloadable v1.0.0 kit](https://github.com/barbarakotlan/MarketMind/releases/download/v1.0.0/MarketMind-Agent-v1.0.0.zip) provides the CLI, stdio MCP server and skill.

The browser module uses the [v1.0.0 demo source](https://github.com/barbarakotlan/MarketMind/blob/v1.0.0/packages/agent/src/demo.mjs). From this directory, with the main repository checked out alongside it and agent dev dependencies installed, regenerate it with

```sh
../MarketMind/packages/agent/node_modules/.bin/esbuild ../MarketMind/packages/agent/src/demo.mjs --bundle --global-name=MarketMindDemo --outfile=agent-data.js
```
