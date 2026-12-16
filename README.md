# Delta bot

Reads ForexFactory's weekly calendar feed, finds the US high-impact **FOMC**, **CPI** and **Non-Farm Payroll** releases, and posts a simple Mongolian explainer for non-traders to Discord through a webhook. Runs hourly on GitHub Actions.

A release gets one post, when it is within the next 24 hours. The feed only has forecast and previous values, not the released result.

## Secrets (never commit these)

| Name | Where it comes from |
|---|---|
| `DISCORD_WEBHOOK_URL` | Discord channel → Edit Channel → Integrations → Webhooks |
| `GEMINI_API_KEY` | aistudio.google.com → Get API key |

## Run locally

```bash
pip3 install -r requirements.txt
export DISCORD_WEBHOOK_URL="..."
export GEMINI_API_KEY="..."
python3 bot.py
```

If nothing is due in the next 24h it just prints a message. To force a test post, temporarily raise `LOOKAHEAD_HOURS` in `bot.py` (and empty `seen.json` to `[]`).

## Deploy

1. Push this folder to a **private** GitHub repo.
2. Repo → Settings → Secrets and variables → Actions → add the two secrets above.
3. Actions tab → Post Mongolian Finance News → Run workflow.
