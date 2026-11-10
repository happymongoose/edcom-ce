# Customer provider connections, stage 1, and unsubscribe contact

Status: implemented; release checks and deployment in progress. The full two-stage plan is in [customer provider connections plan](customer-provider-connections-plan-2026-11-10.md). The owner approved ntfy.sh and public self-hosted HTTPS servers, with tokens or username/password authentication. Stage 2 transport actions remain separate.

## Changes and limits

Customer Settings gains Postmark and ntfy connections. One connection per provider/customer is encrypted with a dedicated private key, bound to account/provider/ID/destination context. Secrets are write-only, omitted updates preserve them, context changes require re-entry, removal clears the ciphertext while retaining a revision barrier. Concurrent/stale updates cannot replace another customer's state. Requests are bounded and excluded from body logging; credential SQL writes suppress diagnostic tracing. Saving never contacts a provider or sends a message. Status is Saved / Not yet verified.

The additional Unsubscribe contact node acts only on the enrolled contact. Retained suppression, contact counters, consent withdrawal and active-journey exits use existing unsubscribe handling, in the same transaction as source acknowledgement. Stale claims and failed acknowledgement cannot commit a partial unsubscribe. Claimed concurrent steps retain their own acknowledgement authority and observe suppression on completion. The node is terminal, with an explicit explanation and ordinary graph/deletion behavior. No real customer suppression is mutated in acceptance.

The earlier Edit email draft spacing fix is bundled: 12px above its action and 8px below the button.

## Executed evidence

- Intended `add_customer_connections` migration alone applied locally through EDCOM Docker and independently verified installed. It is additive/repeatable and creates connections plus metadata-only audit storage.
- Focused storage/session tests: 24 passed before the last API-key/SQL-trace additions. Focused unsubscribe/exit/storage tests: 56 passed.
- Full frontend: 68 suites, 746 tests passed, 108.247 seconds. One previous failure was the exact expected menu list, updated to include the newly requested Unsubscribe contact action.
- First full backend: 2,971 passed, one route-inventory failure. The new `/settings/connections` route needed an account-settings workstream; the inventory mapping was extended without weakening assertions. Final complete run pending.
- Local synthetic browser: Postmark save/reload; ntfy token and password auth; omitted secret preservation/removal; required re-entry on server changes; server validation; stale revision protection; unsubscribe draft add/save/reload. No publication/sends, console errors or failed requests. Normal wide/narrow screenshots produced.
- Native Linux volume key fixture: root-owned mode 0600 key; expected deployed UID 0:0 with all capabilities dropped and read-only key/root can read; UID 65534 control cannot. Actual production API role independently inventoried as UID 0:0, all capabilities dropped, read-only root and read-only config bind mount.
- `vexp.verify_done` found no parse errors. Its two reported missing navigation exports are index/parser false positives: both unchanged `export const customerNavigation` and `export const adminNavigation` remain in the source; full Jest imported them successfully. A production build is also required before acceptance. Impacted runtime/consent/graph tests are included in the full suites.

## Deployment and recovery requirements

A new migration and private key require the supported maintenance path, not a schema-unchanged routine-release attestation. Provision the key without overwriting an existing key, retain a private configuration recovery copy, add only the intended migration to the private allowlist, build/test the committed candidate, and verify immutable assets for both candidate and fallback before traffic changes. The key must appear in the verified encrypted pCloud maintenance checkpoint and decrypt an isolated restored canary. Owner authorization for configured encrypted production database/private-file pCloud backups remains in force until withdrawn.

Preserve actual queues/data, prior hashed assets and fallback runtime. Do not automatically restore a database or replay queues. Verify actual deployed-role key access and customer HTTP save/readback, plus connected Chrome normal rendering, administrator/impersonated customer boundaries, direct URLs, history, secret replacement/removal and no sensitive fields in responses. Do not send real provider messages or execute a production unsubscribe as a side effect of stage 1 acceptance. Finish with owner credentials absent from the test workflow and hand Chrome back.
