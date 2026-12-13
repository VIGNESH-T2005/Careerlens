# CareerLens frontend

React + TypeScript (Vite) interface for the CareerLens API. It talks to the backend over `/api` only.

## Requirements

- Node.js 20.19 or newer (22 LTS recommended). Check with `node --version`.
- The backend running on port 8000 (from the project root: `uvicorn backend.main:app --port 8000`).

## Run it (Windows PowerShell)

```powershell
cd D:\Projects\CareerLens\frontend
npm install
npm run dev
```

Open http://localhost:5173. In development, Vite forwards `/api` requests to http://localhost:8000, so no CORS setup is needed.

## Checks

```powershell
npm run typecheck   # TypeScript, strict mode
npm test            # unit tests (formatting, request building, API client) and component render tests
npm run build       # production bundle in dist/
```

## Structure

```
src/
  api/types.ts        types that mirror backend/schemas.py
  api/client.ts       fetch wrapper: errors, cancellation, base URL
  lib/format.ts       percentages, dates, safe links, score breakdown
  lib/profile.ts      form state -> API request (limits match the backend)
  hooks.ts            debounced search, async data loading
  components/         JobCard, ResultsPanel, ProfileFormView, FiltersPanel, EvaluationView, ...
  App.tsx             page layout and state
tests/                node:test files, run with tsx
```

## Deploying

Build with the address of your deployed backend, then upload `dist/` to any static host:

```powershell
$env:VITE_API_URL = "https://your-backend.example.com"
npm run build
```

On the backend, allow the frontend's address: set `CAREERLENS_CORS_ORIGINS=https://your-frontend.example.com`.
