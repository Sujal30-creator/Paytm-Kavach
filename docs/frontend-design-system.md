# Frontend design system (Prompt 6A.2)

Applies to `frontend/` on branch `feature/kavach-frontend-redesign`. All styling is in `src/app/globals.css` with the class prefix `k-`. There is no UI library and no animation dependency. `@import "tailwindcss"` is kept only so the unused legacy components (`AnalysisSummary`, `AssessmentResult`) still compile.

## Tokens (CSS custom properties in `:root`)

| Group | Tokens |
| --- | --- |
| Brand | `--color-navy-900` #071D3B, `--color-navy-700` #002970, `--color-navy-600`, `--color-blue-500` #00BAF2 (decorative and on dark only), `--color-blue-100` |
| Surface and text | `--color-bg` #F4F7FB, `--color-surface`, `--color-surface-muted`, `--color-text` #10233F, `--color-text-muted` #52647A, `--color-text-on-dark(-muted)` |
| Borders | `--color-border`, `--color-border-strong` |
| Actions | `--color-action-primary(-hover)`, `--color-action-secondary-border`, `--color-action-link`, `--color-disabled-bg/text` |
| Focus | `--color-focus` (light surfaces), `--color-focus-on-dark` |
| State | `info`, `warning`, `critical`, `positive`, each with `-text`, `-bg`, `-border` |
| Type | `--font-sans` (system stack with Noto Sans Devanagari), `--text-xs`..`--text-3xl`, `--leading-tight/normal/hindi` |
| Space | `--space-1`..`--space-12` (4 px base), `--target` 2.75rem (44 px) |
| Shape | `--radius-sm/md/lg/full`, `--shadow-sm/md`, `--duration-fast/base`, `--ease` |
| Layout | `--container` 70rem, `--container-narrow` 45rem |

Light cyan is never used as text on white. Body text on white uses `--color-text` or `--color-text-muted`. State text uses the darker `-text` variants.

## Typography

System and local fonts only. Hindi uses `--leading-hindi` (1.7) so matras are not clipped. Amounts use `font-variant-numeric: tabular-nums lining-nums` and `white-space: nowrap`, so a figure never splits across lines.

## Layout

- Mobile first, one column. Home becomes two columns at 60rem (left: intro, check card, privacy; right: help card, coverage).
- Comparison cells stack below 26rem so seven-digit amounts fit at 320 px.
- Header: brand button, EN | हिन्दी segmented control, overflow menu (sound switch, New session). The "paytm" prefix is hidden below 26rem.
- The demo strip sits under the header. Backend mode sits in the footer.

## Components

| Path | Role |
| --- | --- |
| `components/KavachApp.tsx` | Shell. Owns language, sound, view (`home` or `payment`), journey key, dirty flag, readiness. |
| `components/shell/AppHeader.tsx`, `BackendMode.tsx` | Header, overflow menu, backend mode text. |
| `components/home/HomeScreen.tsx` | Home: actions, samples, help entry (disabled until Phase 3), coverage, privacy. |
| `components/payment/PaymentJourney.tsx` | Journey state and API calls. Remounted by `key` to reset. |
| `components/payment/{RequestStep,AnalysisStep,CheckoutStep,ResultStep,JourneyProgress}.tsx` | The four steps (Request, Analysis, Payment, Result) and contextual progress (`aria-current="step"`). |
| `components/payment/request/{MessageComposer,SamplePicker,ScreenshotUploader}.tsx` | Message field with counter, clear, explicit clipboard paste and voice; collapsed sample list; drop zone, preview, replace, remove, enlarged view. |
| `components/payment/AnalysisLoading.tsx` | Loading state for an analysis: spinner, plain status text, Cancel. No progress figures. |
| `components/payment/analysis/{AmountSummary,RequestDetails,InsightLists,DisclosurePanels}.tsx` | The "Here's what Kavach understood" sections: amount and source, request details, amount breakdown, explanation, facts and concerns, next steps, evidence, transparency. |
| `components/ui/{Button,Alert,ConfirmDialog,Amount,Spinner}.tsx` | Primitives. `ConfirmDialog` uses native `<dialog>`, cancel focused first. |
| `hooks/{useVoiceInput,useScreenshotPreview,useCooldown}.ts` | Voice with consent, blob-URL lifecycle, Retry-After countdown. |
| `lib/copy.ts` | Typed EN and HI strings. Hindi is machine-authored and not reviewed by a native speaker. |
| `lib/money.ts` | Strict amount parser (below). |
| `lib/samples.ts` | The synthetic samples. Texts are copied exactly from `docs/mock-fixture-catalogue.md`, and a test checks that. |
| `lib/requestInput.ts` | Message and screenshot limits (4,000 code points, PNG/JPEG/WebP up to 5 MiB), counter state, mock sample match key. |
| `lib/analysisView.ts` | Turns an `AnalysisResponse` into what the analysis screen shows. Never picks, adds or compares amounts. |
| `lib/requestRun.ts` | "Latest request" tracker so cancelled or late answers are ignored. |
| `lib/kavach.ts` | API client: per-request timeout, abort, error kinds, readiness. |
| `lib/alerts.ts`, `lib/labels.ts`, `lib/types.ts` | Error-to-copy mapping, sample labels, types. |

## Money input rules

`parseMoney` validates grouping before removing any comma and returns `{ok:false, reason}` on failure. Reasons: `empty`, `format`, `grouping`, `decimals`, `leading_zero`, `zero`, `too_large`.

- Accepted: `499`, `499.00`, `499.5`, `₹499`, `₹ 499.00`, `1,500`, `12,345.67`, `1,00,000`, `12,34,567.89`.
- Rejected: `499,00`, `4,99`, `49,99`, `1,,000`, `1,2,3`, `1.234`, `-499`, `+499`, `1e3`, `0`, `NaN`, `Infinity`, blank, `499.`, `.5`, leading zeros.
- Cap 10,000,000.00 (equals the backend default; hard-coded in the frontend).
- The payment amount and the customer correction use the same parser. Invalid input sends no request. Amounts are decimal strings, never numbers.

## API client

`requestApi` takes `timeoutMs` and an optional `signal`. Defaults: 15 s for quick calls, 75 s for AI analysis. Failures carry a `kind`: timeout, unavailable, validation, expired, rate_limit, provider, unexpected. `Retry-After` is honoured with a disabled button during the wait. Mutations are never retried automatically. `GET /api/v1/health/ready` is read once on load, and again only after an unavailable failure. It reports the mode only and does not claim a live model will succeed.

## Voice

Speech recognition starts only after the user presses Speak and accepts a notice that the browser may use an external speech service. Acceptance is remembered in memory for that journey. Final results only, non-continuous, `en-IN` or `hi-IN`. With an empty message box the transcript is inserted. Otherwise a review panel offers Add, Replace or Discard. New session aborts recognition.

## Financial wording

The backend is authoritative: the result screen shows `warning.headline` and `warning.body` when the language matches. The UI never says safe, verified, fraud-confirmed, money transferred, refund guaranteed or complaint submitted. Amount provenance is shown: Found in the message text, Confirmed by you, Corrected by you (with the original reading). No mismatch is shown in a neutral tone, not green.

## Accessibility

Skip link, one `h1` per screen that receives focus on screen change, labelled controls, `aria-pressed` on toggles, `role="switch"` for sound, `role="alert"` for critical results and errors, 44 px targets, visible 3 px focus ring, `prefers-reduced-motion` and `forced-colors` rules, and the document `lang` follows the language switch.

## Tests

`npm test` runs Node's built-in runner (`node --test "src/**/*.test.ts"`): money parser, API client, request input rules, sample catalogue match, analysis presentation and the request tracker. It needs Node 24 type stripping, hence `allowImportingTsExtensions` in `tsconfig.json`. Browser checks used throwaway scripts in `/tmp` and are not part of the repository.

## Request and analysis screens (6A.3)

- The request screen has one primary action, "Analyse request", with "Analysing only reads the request" under it. Nothing is analysed while typing or after choosing a sample, and the clipboard is read only on the explicit button.
- Text over 4,000 characters is refused, never truncated. The counter counts Unicode code points like the backend.
- In mock mode the screen says whether the text is a documented sample (same match key as the backend: NFC, whitespace collapsed, case-folded).
- A refused screenshot (type, size, empty) is reported inline and the previously chosen screenshot stays. The original `File` is sent through `FormData`.
- The analysis screen shows exactly `result.requested_amount`. Its source label comes from `requested_amount_grounding` and `input_type`: found in the message, read from the screenshot (confirm), written in words (confirm), not matched (confirm), more than one amount (confirmation needed), or none found. With `amount_ambiguity` no amount is chosen and the candidates are labelled "Possible amount".
- The breakdown lists `result.amounts` in backend order with the backend role. "Already paid" carries "The message says this was paid. Kavach cannot confirm it." Nothing is summed or subtracted.
- Receipts (`informational` with an already-paid amount and no requested amount), unrelated messages, sensitive requests (OTP, verification, reward), unclear and insufficient results each get their own neutral notice. None is described as fraud.
- Evidence states "Found in your message" only when `found_in_input` is true. The transparency panel uses `meta` only (mock or live, external processing, persistence) and the created/expires timestamps.
- A new analysis clears the previous confirmation, assessment and the amount and recipient typed at checkout. Changing the interface language changes no data and sends no request.

## Known limits

Phase 3 screens are not built. The checkout and results screens are only lightly redesigned (Prompt 6A.4). Backend explanations, evidence and next steps are shown in the language the backend wrote them in, so an English interface can show a Hindi explanation for a Hindi request (a note says so). `AnalysisSummary` and `AssessmentResult` are unused. Hindi copy needs native review.
