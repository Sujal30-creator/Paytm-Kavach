---
inclusion: always
---

# Product: Paytm Kavach

## Vision
Paytm Kavach is an AI-powered financial trust and protection assistant. It helps users understand suspicious financial requests, review payments before they confirm them, and raise grievances afterwards. It is a hackathon prototype built on synthetic data. No real payments, no real money movement.

Hackathon theme: Problem Statement 7, Cross Cutting Plays.
- Primary sub-theme: Trust as a Product Feature.
- Secondary sub-theme: Conversations, not screens.

## Customer problems
- Users receive messages, calls or screenshots that demand a payment and cannot tell whether the demand is legitimate.
- Users enter a payment that differs from what they were told (amount, recipient, purpose) and do not notice.
- After a loss, users do not know how to document the case or write a complaint.

Target users: first-time digital payment users, senior citizens, regional-language users.

## Core differentiator: contextual payment verification
Kavach compares what the customer was told (message, screenshot or conversation) with what is actually entered in the simulated payment interface.

Example: a message says an electricity bill of INR 499 is due. The payment screen shows INR 4,999 to an individual recipient. Kavach reports the amount discrepancy, states that the recipient identity is unconfirmed, and helps the user review the payment.

## Product pillars
**PREVENT**
- Text message analysis
- Screenshot analysis
- Financial intent extraction
- Suspicious communication analysis

**PROTECT**
- Payment simulation
- Contextual payment comparison
- Explainable risk assessment
- Behavioural anomaly detection
- Optional trusted contact assistance

**RESOLVE**
- Grievance assistance
- Complaint generation
- Transaction evidence management
- Simulated complaint tracking

## Roadmap and MVP scope
1. Phase 1: Backend and AI foundation (config, health, AI provider interface, mock provider, DB base).
2. Phase 2: Payment simulation and contextual payment intelligence. This is the MVP core.
3. Phase 3: Protect and Resolve (incident assistance, complaint drafting, demo reference; real complaint submission and tracking are out of scope) and frontend integration.
4. Phase 4: Advanced ML (Isolation Forest anomaly detection), multilingual voice assistance, trusted contacts, RAG, AI evaluation.
5. Phase 5: Testing, deployment, presentation.

Phase 4 items are future features. Do not build them early.

## Explicit non-goals
- Real payment gateway, UPI, bank or Paytm integration.
- Moving, holding or modifying real money. Any balance is simulated.
- Letting an AI model authorise, approve or block a payment on its own authority.
- Declaring a payment or recipient "verified" or "guaranteed safe".
- Real KYC or storage of real personal data.
- Production-grade fraud detection or regulatory compliance claims.
- LangChain, LangGraph, Redis, Celery, vector databases, microservices (at this stage).

## Hackathon constraints
- Two developers, seven days. Developer 1: backend, database, AI/ML, API, integration, backend deployment. Developer 2: frontend, UI/UX, frontend integration and deployment.
- Backend-first. The backend and AI layer must be independently testable before frontend work starts.
- Prefer the simplest design that demonstrates the differentiator.
- Use synthetic data only.
