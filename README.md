# Projukti Reels — Automated Tech Reels Studio (Mac Mini M1)

100% automated, copyright-safe vertical tech reel (`1080×1920`) pipeline built for Apple Silicon M1 (`8 GB Unified Memory`), featuring Bangla (`bn-BD`) + English (`en-US`) storytelling, DuckDB hook analytics, Gemini 4 / Ollama routing, Playwright motion cards, FFmpeg VideoToolbox rendering, pHash copyright guard, and a Next.js 16 studio dashboard.

## Architecture & Docs
- Master Design & Decision Log: [MASTER_PLAN.md](docs/MASTER_PLAN.md)
- Dashboard Design Tokens: [DESIGN.md](DESIGN.md)

## Quick Start

### 1. Configure `.env`
Edit `.env` (copied from `.env.example`) to add your `GEMINI_API_KEY`, optional `PEXELS_API_KEY`, and publishing credentials.

### 2. Start Backend API & Async Worker
```bash
uv run uvicorn api.main:app --host 127.0.0.1 --port 8000
```

### 3. Start Next.js 16 Studio Dashboard
```bash
cd dashboard && pnpm dev
```
Open `http://127.0.0.1:3000`.

### 4. CLI Pipeline Run (Optional)
```bash
uv run python -m scripts.run_pipeline --scrape --rank --produce --language bn
```
