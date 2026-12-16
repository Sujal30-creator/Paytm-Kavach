# Paytm Kavach frontend

Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS. This is a demo on **synthetic data only**: no real
payment is made and no real OTP or PIN should be entered.

Read `AGENTS.md` first: this Next.js version differs from older releases, and its documentation is installed in
`node_modules/next/dist/docs/`.

## Requirements

Node.js 20.9 or later (checked with Node 24 and npm 11) and a running Kavach backend (see `../backend/README.md`).

## Install

```bash
cd frontend
npm ci
```

Use `npm ci` (not `npm install`) so the install matches `package-lock.json`. It should finish with no `ERESOLVE`
peer-dependency warning. ESLint is pinned to the 9.x line because `eslint-config-next` and its plugins
(`eslint-plugin-import`, `-jsx-a11y`, `-react`) do not yet accept ESLint 10. Never use `--force` or
`--legacy-peer-deps`. `npm ls eslint` must report no `invalid` entries.

## Configure

The API address comes from `NEXT_PUBLIC_API_BASE_URL` (default `http://localhost:8000`). Put an override in
`frontend/.env.local` (git-ignored). The backend must allow your frontend origin in `CORS_ORIGINS`
(default `http://localhost:3000`). The mock backend needs no credentials:

```bash
cd backend && uv run uvicorn app.main:create_app --factory   # AI_PROVIDER=mock, PERSISTENCE_MODE=memory by default
```

## Run

```bash
npm run dev      # http://localhost:3000
```

## Verify

Run these from `frontend/`, in this order. They work on a fresh clone: `typecheck` generates the Next.js route types
first (`LayoutProps`, `PageProps`), so no prior build is needed.

```bash
npm ci
npm run lint        # ESLint
npm run typecheck   # next typegen && tsc --noEmit
npm run build       # production build, includes its own type check
```

Why `typecheck` runs `next typegen` first: the global `LayoutProps` type used by `src/app/layout.tsx` is generated into
`.next/types` (git-ignored) by `next dev`, `next build` or `next typegen`. A bare `tsc --noEmit` on a clean checkout
fails with `TS2304: Cannot find name 'LayoutProps'`.

## Screenshot preview

The selected screenshot is kept as the original `File` and sent unchanged to `POST /api/v1/analysis/image`. The
preview uses a browser `blob:` object URL that is created when the file is chosen and revoked when the file is
replaced or removed, when the demo is reset, and when the page unmounts. The preview stays a native `<img>` (with a
scoped lint exception) because the source is a local blob that never leaves the browser.

## Manual check of the screenshot preview (mock backend)

1. Start the mock backend and `npm run dev`. Open the app, choose **Start payment review**, then **Screenshot**.
2. Choose a PNG: the preview appears. Choose another: the preview changes.
3. Choose **Remove**: the preview disappears. Choose the same file again: the preview returns.
4. Switch to **Type / paste** and back: the preview is still there.
5. Choose **Understand my payment**: the app moves to the next step. Choose **New session**: you return to Home.
6. Open the browser console: there should be no errors.
