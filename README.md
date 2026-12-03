# ThreadScout Frontend

Complete Next.js App Router frontend for **ThreadScout**, a customer discovery SaaS that finds potential buyers on Reddit from your website URL and target audience description.

## Getting Started

1. Install dependencies:
   ```bash
   npm install
   ```
2. Configure environment variables (already seeded in `.env.local` for Demo Mode):
   ```bash
   cp .env.example .env.local
   ```
3. Run the development server:
   ```bash
   npm run dev
   ```
4. Run type-checking and linting:
   ```bash
   npm run typecheck
   npm run lint
   npm run build
   ```

## Architecture Overview

- **Brand Configuration (`src/config/brand.ts`)**: Centralizes brand name (`ThreadScout`), pricing ($2.99 private / $2.49 anonymized showcase), and 4-factor scoring weights.
- **Public Marketing Site (`/`, `/privacy`, `/terms`)**: Editorial light-theme landing page with interactive hero preview, 3-step workflow, expandable sample results, transparent pricing with explicit unchecked consent, and FAQ.
- **Workspace (`/app`, `/app/new`, `/app/runs/[runId]`)**:
  - **Dashboard (`/app`)**: Welcome screen, demo run list, and empty state preview.
  - **New Research (`/app/new`)**: Website URL validation/normalization, auto-expanding audience textarea with character counter, optional context, and explicit-consent pricing selector.
  - **Execution & Results (`/app/runs/[runId]`)**: Simulated checkout (when in demo mode), 6-stage progress tracker, `log.md` viewer, and 3-tab Results Workspace (`results.csv` via Papa Parse with search/tier/intent/date filters + detail drawer + 4-factor breakdown + review warnings; `results.md` sanitized Markdown report with TOC & print styles; `log.md` readable/raw log + ZIP download).
- **Integrations**:
  - **Backend Adapter (`src/lib/api/research.ts`, `src/lib/api/client.ts`)**: Proxied via `/api/research`. Update endpoint paths once the backend contract is finalized.
  - **Dodo Payments (`src/lib/api/payments.ts`, `/api/checkout`)**: Uses official `dodopayments` SDK server-side when credentials are set; falls back to a clearly labelled mock checkout in demo mode.
  - **Supabase (`src/lib/supabase/client.ts`, `src/lib/supabase/server.ts`)**: SSR-ready browser, server, and service-role clients with graceful null fallback when credentials are unconfigured.
