# Protection resource review (Phase 3, Task 15.2)

**Date of review: 15 December 2026.** Public official web pages and PDFs only. No form was submitted, no complaint
started, no credential entered, no customer-specific page opened, and no AI API called. The reviewer was the agent,
using a fetch tool and plain HTTP requests from the developer's machine.

## What the review decided

| Resource | Before | After | Customer-visible |
|---|---|---|---|
| `cybercrime_portal` | verified | verified (unchanged) | yes, when applicable |
| `sanchar_saathi_chakshu` | verified | verified (unchanged) | yes, when applicable |
| `sanchar_saathi_trusted_contacts` | verified | verified (unchanged) | yes, when applicable |
| `paytm_app_upi_complaint` | verified | verified (unchanged, one open question below) | yes, when applicable |
| `rbi_awareness` | verified_excerpt | **verified** | **no**: no guidance action cites it, so no plan changes |
| `rbi_cms` | pending | pending (evidence recorded) | no |
| `npci_upi_dispute` | pending | pending | no |
| `rbi_liability_rules` | superseded | superseded (new RBI amendment noted) | no |

The registry `version` string was not changed during the review itself.

## Per-resource evidence

| Resource | Organisation | Sources read (content retrieved) | Purpose supported | Not established |
|---|---|---|---|---|
| `cybercrime_portal` | Ministry of Home Affairs, via Department of Telecommunications page | `sancharsaathi.gov.in` text: after a loss from financial fraud or cyber-crime, report to helpline 1930 or the cybercrime website. `www.cybercrime.gov.in` returned no readable text | Reporting a loss from cyber fraud | The portal's own pages. Not for ordinary payment mistakes. Recovery is not promised |
| `sanchar_saathi_chakshu` | Department of Telecommunications | `sancharsaathi.gov.in`: Chakshu reports suspected fraud communication by call, SMS or WhatsApp, and is "not a facility for reporting about financial fraud or cyber-crime cases" | Reporting a suspicious communication | Any action on a report |
| `sanchar_saathi_trusted_contacts` | Department of Telecommunications | `sancharsaathi.gov.in`: Trusted Contact Details helps verify official customer care numbers, toll-free numbers, email IDs and website links of banks and financial institutions | Finding an official contact | That a given contact is genuine. The module is the source |
| `paytm_app_upi_complaint` | Paytm | `paytm.com/support/upi/how-to-raise-upi-complaint-paytm`: Profile, Help & Support, describe the issue to the chat assistant, select the transaction, choose the issue, then raise a ticket if unresolved. Lists wrong UPI ID, unauthorised or suspicious transactions, failed or pending payments, refund or reversal issues | An in-app UPI complaint for a payment made through the Paytm app | No refund time. See the open question |
| `rbi_awareness` | Reserve Bank of India (Ombudsman and Consumer Education and Protection Department) | The full 39-page **BE(A)WARE** booklet PDF, text extracted and read. It states that bank officials, financial institutions and the RBI do not ask for OTP, PIN, CVV or passwords. It also covers UPI "request money" scams, screen-sharing apps and QR codes, and lists helpline 1930 and the cybercrime portal after a fraud | General awareness only | A publication date (none in the text). Not a complaint channel |
| `rbi_cms` | Reserve Bank of India | (1) RBI Complaints page, `rbi.org.in/Scripts/Complaints.aspx`: `cms.rbi.org.in` is where to file a complaint against a regulated entity (banks, NBFCs, system participants). (2) The BE(A)WARE booklet: file online complaints with the RBI Ombudsman there. (3) RBI press release 2021-2022/1184 of 12 November 2021: the Ombudsman scheme gives cost-free redress for deficiency in service if not resolved to the customer's satisfaction or not replied to within 30 days by the regulated entity. (4) The portal home text seen by the fetch tool: contact centre 14448 | The portal exists and what it is for | The **currently effective** scheme text (its PDF, linked from the Complaints page, returned a human-verification page). The portal page itself returned a human-verification page to plain HTTP. Contact centre hours differ between the 2021 press release and the portal text, so no phone is stored |
| `npci_upi_dispute` | NPCI | None. `www.npci.org.in` returned HTTP 403 Access Denied for the dispute redressal page, the home page, and product and FAQ pages | Nothing | Everything. Search snippets are not accepted as evidence |
| `rbi_liability_rules` | Reserve Bank of India | RBI page `BS_ViewMasDirections.aspx?id=13543`: Third Amendment Directions of 24 June 2026 (RBI/2026-27/167) substitute revised customer-protection instructions for electronic banking transactions undertaken on or after 1 January 2027 | Nothing is returned. It stays an internal "superseded" record | Any universal liability rule or timeline. None is stated to customers |

HTTP 200 alone was never treated as verification. Pages that answered 200 with a human-verification page, a
JavaScript shell or an empty body were recorded as unreadable. No attempt was made to solve a CAPTCHA or bypass
a block.

## Why `rbi_awareness` is verified and the other two are not

- `rbi_awareness`: the complete official booklet was read, and every claim in the registry maps to text in it. The
  entry's limitations say it is awareness material and not a complaint channel. The old title named "RBI Kehta
  Hai", a different RBI site that was not readable. The title now names the booklet.
- `rbi_cms`: the portal and the 30-day condition are confirmed from official RBI sources, but only from a 2021
  press release and not from the current scheme, and the portal could not be read. The registry loader only lets a
  `verified` entry carry a URL, and a customer-facing statement about eligibility would rest on a six-year-old
  summary. It stays `pending`. To promote it, someone must read the current scheme in a browser, then add claims
  and an `applies_to` entry and decide which guidance action cites it. That is new customer behaviour and needs
  approval.
- `npci_upi_dispute`: no primary content was retrievable.

## Open questions for the developer

1. **Paytm page and categories.** (Decided: kept as general support guidance, see below.) The page lists wrong-recipient and unauthorised transactions, failed and pending
   payments, and refund or reversal issues. It does not name "incorrect amount" or "duplicate payment" explicitly.
   `applies_to` includes both categories, and many captured examples depend on that. It was **not changed**,
   because narrowing would change customer-facing plans. Decide whether to keep it.
2. **Registry version.** Decided: bumped to `2026-12-15.2` (see the follow-up decisions below).
3. **Hindi text** in the registry is machine-authored and still needs human review.

## Sources consulted

- https://www.rbi.org.in/commonman/Upload/english/Content/PDFs/English%20BEAWARE.pdf (read in full)
- https://www.rbi.org.in/Scripts/Complaints.aspx (read)
- https://www.rbi.org.in/commonman/Upload/English/PressRelease/PDFs/PR1184ENG121121.pdf (read)
- https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=13543 (read, amendment of 24 June 2026)
- https://cms.rbi.org.in/ (short banner via the fetch tool, human-verification page via plain HTTP)
- https://rbidocs.rbi.org.in/rdocs/content/pdfs/RBIOOS01072026OB_E.pdf (human-verification page, not read)
- https://rbikehtahai.rbi.org.in/ (human-verification page, not read)
- https://www.npci.org.in/what-we-do/upi/dispute-redressal-mechanism, `/`, `/what-we-do/upi/faqs`, `/what-we-do/upi/product-overview` (HTTP 403)
- https://sancharsaathi.gov.in/ (read)
- https://www.cybercrime.gov.in/ (HTTP 200, no readable text)
- https://paytm.com/support/upi/how-to-raise-upi-complaint-paytm (read)

## Follow-up decisions (accepted with Task 15.2)

- `rbi_awareness` stays internal: no guidance action cites it, and no new awareness action was added.
- `rbi_cms` and `npci_upi_dispute` stay `pending` and disabled.
- `paytm_app_upi_complaint` is kept as general support guidance only. Its scope now says "general support" and
  follows the current page (Profile, Help & Support, then the steps for the transaction). Its limitation now says
  that raising an issue there does not mean it will be accepted or resolved. Its `applies_to` is unchanged.
- The registry metadata version moved from `2026-12-15.1` to `2026-12-15.2`, following the existing date-and-counter
  convention. The response schema is unchanged. Plans echo the new value in `meta.resources_version`, and the example
  files under `docs/examples/incidents/` were regenerated offline (in-process mock backend) to match.
