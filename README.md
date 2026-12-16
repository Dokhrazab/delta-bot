# Delta bot

Reads ForexFactory's weekly calendar feed, finds the US high-impact **FOMC**, **CPI** and **Non-Farm Payroll** releases, and posts a simple Mongolian explainer for non-traders to Discord through a webhook. Runs hourly on GitHub Actions.

A release gets one post, when it is within the next 24 hours. The feed only has forecast and previous values, not the released result.

