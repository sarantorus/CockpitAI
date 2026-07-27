# Security

## Reporting a vulnerability

Report privately through GitHub's [Security Advisories](https://github.com/sarantorus/CockpitAI/security/advisories/new)
— not a public issue, and not by email.

Expect an acknowledgement within 7 days. If a fix is warranted it lands on `main`
and the advisory is published with credit, unless you ask otherwise.

## Threat model — what this project is and is not

CockpitAI is a **local, single-user** pipeline. It runs on your machine, under
your account, against your own API credentials. It is not a hosted service, has
no server component, no multi-tenancy, and no authentication boundary of its own:
anyone who can run code as you can already read everything it touches.

That shapes what counts as a vulnerability here.

**In scope**
- Any path where **vault data leaves the machine** to a destination the operator
  did not configure (see *Data boundaries*).
- **Credential handling** — a secret written outside `.env`, logged, embedded in
  a URL query, or committed.
- **Untrusted input reaching a dangerous sink.** The ingest layer parses content
  the operator did not write (bookmarks, Reddit, web pages) and passes it to an
  LLM. Prompt injection that causes file writes outside the vault, shell
  execution, or exfiltration is in scope.
- Anything that causes the repo to **commit personal vault content** — see
  *Data boundaries*.

**Out of scope**
- The operator running untrusted code as themselves; a compromised host.
- LLM output being wrong, biased, or low quality. That is a quality bug.
- Missing authentication/rate-limiting on the local UI. It binds to localhost by
  design and is not intended to be exposed.

## Data boundaries

The **vault** — `knowledge/`, `checkins/`, `tasks/`, `projects/`, `must_try/`,
`implementation/`, `raw/assets/`, and the generated `docs/` subtrees — is personal
content and is **gitignored**. Only empty seed files are tracked, so a fresh clone
boots and passes the gate while carrying none of the operator's data.

That protection is an allowlist, which means it is only as good as its last
review: a tracked seed that quietly starts holding real data would be published on
the next push and the ignore rules would not notice. `scripts/check.py` should
keep asserting the seeds are empty, and any new tracked path under those trees
needs a deliberate decision.

## Egress

Network destinations are limited to the LLM backend the operator selects
(the `claude` CLI, or OpenRouter when `XAI_LLM_BACKEND=openrouter`) plus the
optional ingest and push integrations, each enabled only by setting its own
credential in `.env`: Reddit, X/Twitter bookmarks, Telegram.

**There is no developer-owned endpoint.** No telemetry, no analytics, no crash
upload, no phone-home, no remote config. A pull request that adds a fixed-host
call to a destination the operator did not configure is a breaking change to this
document and should be rejected or documented here in the same commit.

## Credentials

Secrets live in `.env`, which is gitignored; `.env.example` carries key names with
empty values and must never carry a real one. GitHub secret scanning and push
protection are enabled on this repository.

If you believe a credential was ever committed, treat it as public: rotate it
first, then worry about scrubbing history.
