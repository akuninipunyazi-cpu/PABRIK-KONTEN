# PHASE 0 Decision Log

The TAD and roadmap provide technical direction, but product-specific choices below still need owner input.

| ID | Decision | Status | Current proposal/finding | Needed from owner |
|---|---|---|---|---|
| D-01 | Users and approval owners | Open | Editor/owner approves script, video, and publication | Roles and reviewers |
| D-02 | Initial niche and audience | Open | No value inferred | Niche and audience need |
| D-03 | Brand language and voice | Open | Create guidelines after examples are provided | Language, tone, CTA, do/don't |
| D-04 | Content format and duration | Open | Video is in roadmap; 9:16 is only an example | Format, ratio, target duration |
| D-05 | First distribution platform | Open | One platform, chosen after account/API check | Platform and test account |
| D-06 | LLM provider/model | Open | Keep behind a model gateway | Provider, privacy, cost, region |
| D-07 | Application shape | Proposed | Modular monolith; FastAPI, PostgreSQL, LangGraph match TAD; LangGraph pause/resume locally validated | Approve architecture after persistent checkpoint check |
| D-08 | Job queue/worker | Approved in planning | Redis + minimal Celery worker for PHASE 1 | Revisit scaling only if measured workload needs it |
| D-09 | Object storage | Open | S3-compatible per budget and retention policy | Provider, region, retention |
| D-10 | Analytics/Learning in MVP | Proposed | Outside initial MVP; retain schema path for later phases | Confirm phase gate |
| D-11 | Paid/credentialed tests | Assumption | Local/mock first; live API only with access and explicit cost boundary | Account/test budget if needed |
| D-12 | MVP success targets | Open | Establish baseline before numerical targets | Time, quality, success-rate targets |
| D-13 | PHASE 1 source | Needs confirmation | No standalone PHASE 1 `.md` found; using roadmap section and TAD | Provide separate file if intended |

Do not present example values from the TAD as approved product decisions. Record decision owner, date, rationale, and MVP impact when each item is resolved.
