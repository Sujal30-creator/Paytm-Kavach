# Phase 2 status checklist (contextual payment verification)

**Phase 2 is not complete.** Milestones 2.2 to 2.5 are implemented and verified offline and against a
disposable local database. Milestone 2.6 (Supabase security review, live verification, final
checkpoint) has not been started. Do not describe Phase 2 as finished until it is.

## Done and verified locally
- [x] Deterministic amount comparison with `Decimal`, significance thresholds, related-amount hints.
- [x] Payment context, candidate rules (`not_grounded` amounts are never selectable), customer
      confirmation and correction with provenance, idempotency and revisions.
- [x] Significant customer correction signal (review level, original reading kept).
- [x] Synthetic merchant directory (eight merchants) and recipient comparison.
- [x] Signals, outcomes, recommended actions and limitations, computed in Python only.
- [x] Warnings in English and Hindi from deterministic templates (no AI, no translation service).
- [x] Four endpoints: merchants, confirm, assess, saved assessment. Request bodies limited to 16 KiB.
- [x] In-memory and PostgreSQL payment repositories passing one shared contract suite.
- [x] Migration `0002` (upgrade, downgrade, re-upgrade, Phase 1 data kept) on the local `kavach_test`.
- [x] Concurrency: compare-and-swap confirmation writes, no duplicate current confirmation or revision.
- [x] Historical consistency: assessments are snapshots and never change when a confirmation is replaced.
- [x] Mock plus memory HTTP smoke run and mock plus local PostgreSQL smoke run (including restart).
- [x] Frontend guide, 22 generated examples with a drift test, and a demonstration script.

## Remaining (Milestone 2.6, needs your authorisation)
- [ ] Supabase security review (Task 15): Row Level Security on `payment_confirmations` and
      `payment_assessments`, the connection role, Data API exposure.
- [ ] Hosted migration `0002` on Supabase (after the review and a backup).
- [ ] Live verification (Task 16): Gemini analysis feeding the payment flow, on synthetic data only.
- [ ] Phase 2 completion checklist and final checkpoint (Task 17).

## Limitations to state in the demonstration
- **Synthetic merchants.** A directory match means "matches a synthetic demo directory entry". No
  merchant is verified and nothing is checked with a bank, UPI or Paytm.
- **Customer confirmation** records what the customer says. A screenshot amount is a reading, and
  confirming it does not make it a verified bill amount.
- **No real payment.** Nothing is executed, held, approved, blocked or refunded. Balances do not exist.
- **No validated fraud accuracy.** Thresholds (10 percent and INR 10) are demonstration settings.
  There are no precision, recall or detection figures.
- **Screenshot extraction** is a model reading. Amounts from images are always `not_checkable`, and an
  unreadable screenshot yields `insufficient_input`. Live extraction quality was measured only on
  small synthetic sets.
- **Hindi localisation** is a first draft of fixed templates, not reviewed by native speakers or
  user-tested. Only English and Hindi warnings exist. Codes and enums are not localised by the server.
- **Process-local rate limiting.** Limits reset on restart and do not add across workers.
- **Retention.** Records expire with the analysis (24 hours by default) and are hidden after that.
  Removing them is the manual `purge-expired` command, which cascades to the payment tables in PostgreSQL.
- **Local-only database verification.** All PostgreSQL results come from a disposable local database.
  The hosted Supabase database has not been migrated or reviewed.
- **Session id** is not authentication.
