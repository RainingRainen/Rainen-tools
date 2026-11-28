# Rainen Tools

Fast, zero-install, browser-native micro-utilities for everyday productivity and data workflows. Everything runs locally in your browser &mdash; your data never leaves your device.

## Live Storefront

Published via GitHub Pages from the `/docs` directory.

## Project Layout

```text
.
├── docs/                  # Public static storefront & web utilities
│   ├── index.html         # Storefront homepage
│   ├── tools.json         # Public utility catalog
│   └── tools/<slug>/      # Standalone web utility pages
├── main.py                # Automation runner
├── factory.py             # Static utility builder & catalog generator
└── .github/workflows/     # Scheduled sync & deployment workflow
```

## Configuration (GitHub Secrets)

| Secret | Required | Description |
| :--- | :---: | :--- |
| `TELEGRAM_BOT_TOKEN` | Yes | Bot token for remote commands & notifications |
| `TELEGRAM_CHAT_ID` | Yes | Authorized numeric Chat ID |
| `GEMINI_API_KEY` | Yes | API key for build automation |
| `PAYMENT_LINK` | Optional | Checkout or support URL (e.g., Gumroad, LemonSqueezy, Buy Me a Coffee, Stripe) |
