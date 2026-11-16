# Funnel cancellation and clean editor actions — deployed

16 November 2026. All completed runtime work from this session is live. Laravel/member removal code was not changed or enabled.

## Installed release

- Application commit `7fc732d8340c0202f5b82f5e69cbae7635f4e662`, version `1.20261116.163154.dfb5640e77e5`. Includes funnel lifecycle/cancellation, the already deployed branch/Go to changes, and clean Save/Publish controls.
- Native Velocity image `sha256:bf318e453bda1df93be14bcd5cac31ccd265e4ff12419d7825bd3a5f73304680`; binary SHA256 `ea95999a7bcb2d558876feca75bf1bf002b97753d34c25685c2448ade871ddb9`; same source commit. Active installation `/root/velocity-releases/funnel-20261116-bf318e453bda`.
- The existing `family_first_nurture` entry tag is unchanged and remains the correct trigger. Removing that configured entry tag cancels its active run/pending work without completion actions. Contact deletion, other subscriptions and fresh idempotent re-entry are covered by the tested implementation. No contact backfill or queue replay ran.
- `add_funnel_participations` is recorded exactly once. The new participation/dispatch tables and queue run/cancellation columns were independently verified through a read-only production connection. Installed application source hashes match the exact candidate. All 14 expected application roles were independently verified running after handover.

## Recovery and controlled activation

The owner authorised the coordinated rollout and then explicitly included the Save/Publish work, superseding the earlier instruction to defer that UI change. The earlier no-backup request applied to the prior editor-only release; this schema/sender rollout used the existing standing pCloud approval.

Both stopped-state recovery checkpoints were encrypted in the existing pCloud repositories and independently restored/verified before their corresponding activation. Recovery data stayed on servers/pCloud; no full production backup was stored on the Mac.

- Native checkpoint: manifest `e42c76a08824b215c1ee3a2e6c256b07a81d078345813d14d1dc32e9d36d1408`, cloud snapshot `cde1ce0bf54c5927fb896671362b70f9df632a66d8502262172d4cfe9ec4f6eb`, 43,929,803 bytes. Local checkpoint `/root/velocity-fallback/funnel-7fc732d-checkpoint`.
- Application checkpoint: manifest `8fe7b87548166772185a3016619d0961b2fac017dba1e5e835c89a96e6065f21`, cloud snapshot `b97f0c7f666790f4f5a829b7e894b0e16168ccab53f7000b28e383f15645c899`, 1,131,830,441 bytes. Activation records `verified_pcloud`.

The native update first paused and drained the exact bulk/transactional consumer subscriptions and froze the init-backed scheduler. An independent scan verified no active children or orphaned grandchildren. New management sends were gated, existing connections/feedback drained, and the sender stopped with no send directories or outstanding feedback. Its old installation/container/image were retained. After native acceptance the exact management configuration was restored, the owned firewall rule removed and the original producer subscriptions resumed.

The supported application maintenance path then quiesced the application, captured and restore-verified its backup, ran only the approved pending migration and replaced application roles. Exact public assets were checked before producers resumed. Website maintenance lasted approximately 276.6 seconds (4 minutes 37 seconds). The final journal is `complete`, migration applied and producers resumed; it records no live-email acceptance test. No database restore, consent rewrite, job purge or replay was performed.

Application fallback is `4b624a2d6e6cf14663be8a21714a2589b0a55cf8`. The stopped native fallback is `edcom-velocity-original-63b6aa77de85`, image `sha256:3b84b1c0853562621f86469b1c0ab9b9c62a2e7e1211fe41bcc48c625fd39699`, installation `/root/velocity-releases/autonomy-20261108-3b84b1c08535`. Its automatic restart authority was removed after acceptance. Do not blindly restart stale spools or restore/replay pre-send data.

## Executed acceptance

- Full exact-candidate server backend/release/runtime gates passed, including 796 main backend tests and the additional private/transactional/runtime suites. Full frontend: 934 passed across 86 suites.
- Additional exact-candidate isolated API/fake-delivery tests: 116 passed, including funnel cancellation, fresh runs, queued/prepared/admitted work, stale receipts/workers, deletion, other subscriptions, publish migration, exit rules and clean editor state.
- Exact native build-stage `go test ./... -count=1` passed with network disabled, including actual fake SMTP cancellation proving no MAIL FROM and no retry. No acceptance email was sent to a real mailbox and no production contact was created or changed for testing.
- Before any settings POST, the new native image passed cold management readiness, unchanged recipient signing-key/configuration hashes and STARTTLS hostname/public-chain verification for both configured SMTP names. The certificate had 82 days remaining. No MAIL FROM was sent. The existing renewal helper accepted the new versioned installation/recovery chain. Native public HTTPS was independently reachable from the application host after ingress restoration.
- Read-only production Chrome: a separate tab loaded Follow-up: Scorecard (sencos), revision seven, with Save/Save dropdown and Publish disabled. This agrees with the independently computed backend `publication_pending: false`. Hard reload succeeded, console had zero messages, and the network filter showed zero non-success requests among 38. Only the review tab was closed; original user tabs were preserved. No production workflow was edited or published by acceptance.
- Independent postactivation public verification passed exact HTML/manifest and 25 runtime assets with correct MIME/digests; missing static assets returned 404. Native image/binary and removal of temporary restrictions were independently rechecked after application activation.

Guarded cleanup retained active plus immediate fallback and protected data/recovery evidence, retiring one obsolete checkout, ten old containers and five eligible images. The application server had 125.4 GB free afterwards, below the preferred 150 GB; protected recovery/data were not deleted to force the target.

## Retained diagnostics and boundary

A cleanup attempt during the active build correctly refused the build lock and later succeeded. The first sender drain helper still referenced the previous window's gate; its guard refused before stopping the sender. That reference was corrected, a separate attempt log retained, and the full guarded drain/checkpoint succeeded. The initial cold SMTP self-probe used the host's other source IP and was rejected by the temporary ingress rule; listeners were independently confirmed, then the same TLS probe was rerun with the explicitly permitted sender source address and passed. Neither failure was bypassed or erased.

Private application evidence is under `/root/edcom-git/diagnostics/funnel-release-20261116`, with the maintenance journal `/root/edcom-git/.edcom-deployment-state.json` and current identity `/root/edcom-git/routine-current.json`. Native evidence is `/root/velocity-funnel-7fc732d-staging`; guarded helpers are `/root/velocity-release-tools/funnel-7fc732d`. Keep the first attempts, original gateway bytes, backup/restore receipts and retained fallback identities.

Cancellation cannot recall an email already accepted by a delivery provider. The fake-delivery race tests verify that such a late receipt cannot advance or complete a cancelled run. No real-email/production-contact cancellation experiment was performed, as explicitly requested. EDCOM is now ready for the separately deferred Laravel integration work.
