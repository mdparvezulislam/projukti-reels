# Projukti Reels — Automated Tech Reels Studio (Mac Mini M1)

100% automated, copyright-safe vertical tech reel (`1080×1920`) pipeline built for Apple Silicon M1 (`8 GB Unified Memory`), featuring Bangla (`bn-BD`) + English (`en-US`) storytelling, DuckDB hook analytics, Gemini 4 / Ollama routing, Playwright motion cards, FFmpeg VideoToolbox rendering, pHash copyright guard, and a Next.js 16 studio dashboard.

## Architecture & Docs
- Master Design & Decision Log: [MASTER_PLAN.md](docs/MASTER_PLAN.md)
- Dashboard Design Tokens: [DESIGN.md](DESIGN.md)

## Quick Start

### 1. Configure `.env`
Edit `.env` (copied from `.env.example`) to add your `GEMINI_API_KEY`, optional `PEXELS_API_KEY`, and publishing credentials.

### 2. Start & Stop Everything in One Command
```bash
./start.sh          # Starts FastAPI (127.0.0.1:8000) + Next.js (127.0.0.1:3000)
./start.sh --open   # Starts both and opens http://127.0.0.1:3000 in browser
./stop.sh           # Gracefully stops both backend and frontend
```

Or run them manually in separate terminals:
```bash
uv run python -m api.serve          # host/port from .env (API_HOST / API_PORT)
cd dashboard && pnpm dev
```
Open `http://127.0.0.1:3000`.

Production / pre-flight gate:
```bash
./start.sh --prod    # Next.js production build + next start
./start.sh --check   # ruff + pytest + eslint + tsc, then boot
```

### 4. CLI Pipeline Run (Optional)
```bash
uv run python -m scripts.run_pipeline --scrape --rank --produce --language bn
```
