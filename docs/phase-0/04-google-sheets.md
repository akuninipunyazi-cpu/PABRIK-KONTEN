# Google Sheets Structure - Aligned to TAD

The TAD's sample columns are the starting contract. One row represents an idea. The roadmap's FastAPI payload uses spreadsheet ID and row ID; the database stores a canonical source row key for idempotency.

| Column | Field | Owner | Required | Meaning |
|---|---|---|---:|---|
| A | `Idea ID` | Contributor/system | Yes | Human-readable external idea reference, e.g. `IDEA-001`; uniqueness rule to agree. |
| B | `Content Idea` | Contributor | Yes | Raw idea text; maps to `content_ideas.raw_idea`. |
| C | `Category` | Contributor | Yes | Topic category; maps to `content_ideas.category`. |
| D | `Target Audience` | Contributor | Yes | Intended audience; maps to `content_ideas.target_audience`. |
| E | `Domain Knowledge` | Contributor | No | Expert context; maps to `content_ideas.domain_knowledge`. |
| F | `Platform` | Contributor/config | Optional in PHASE 1 | Requested target for later distribution; publishing platform remains undecided. |
| G | `Status` | Contributor/system | Yes | Contributor sets `READY` in one cell to trigger intake; backend then writes the workflow state here. |
| H | `Content ID` | System | After intake | Backend-created content UUID, populated after successful processing/creation. |
| I | `Processing Note` | System | No | Safe, short validation/retry note; never include credentials or sensitive traces. |
| J | `Output URL` | System | Later phase | Reserved for a rendered/published output; unused in PHASE 1. |

## Identity and idempotency

- `Idea ID` is a sheet/business reference; it is not the database UUID.
- `content_ideas.id` is the database idea UUID. `contents.id` is the Content ID UUID under the TAD model.
- Apps Script sends `sheet_id` and `row_id`, plus idea, category, audience, and domain knowledge as shown in TAD.
- Store `source = google_sheets` and a stable `sheet_row_id` that identifies spreadsheet, tab, and row. Enforce uniqueness on the source-row identity so duplicate webhook delivery does not create another idea.
- Update the sheet with status and Content ID only after backend persistence succeeds.
- Protect system-owned columns from manual edits when practical.

## Intake rules

- Process only after the single `Status` cell is changed to `READY`; the PHASE 1 edit trigger ignores multi-cell edits and bulk row pastes.
- Required intake values are `Content Idea`, `Category`, and `Target Audience`. `Idea ID` is the human-readable row reference (for example `IDEA-001`), distinct from the backend UUID `Content ID`.
- `Platform` is optional and is not sent to or stored by the PHASE 1 backend. Validate it against a configured allowlist in the phase that implements distribution; do not accept arbitrary API destinations.
- `Output URL` is reserved for a later production/distribution phase and remains blank in PHASE 1.
- Keep secrets, OAuth tokens, unnecessary personal information, and media files out of the sheet.
- Confirm final column labels, allowed category values, `Idea ID` ownership, and status vocabulary before implementation.
