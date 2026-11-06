# Deliverability audit baseline

These are **diagnostic safety probes**, kept outside normal test discovery.
Failures identify unfulfilled safety requirements in the current implementation;
they are not accepted behavior or passing compliance checks. Convert them into
regular regression coverage with each focused fix. Do not weaken the assertions.

No application runtime code is modified. Contact probes refuse to run without
`EDCOM_DISPOSABLE_VOLUME_CHECK=1`; use the isolated runner below, never a live
or ordinary development database. The runner creates fresh PostgreSQL/Redis on
an internal Docker network, seeds test records and destroys only those fixtures.
It runs the existing relevant tests before the separate audit probes.

Run through an existing Docker CLI driver, mounting the checkout at its actual
host path and mounting the Docker socket. Example (from the repository's host):

```sh
docker run --rm \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD:$PWD:ro" -v /private/tmp:/private/tmp \
  -w "$PWD" --entrypoint bash \
  edcom-build/deployment-cli-tests dev/deliverability_audit/run.sh
```

The runner uses the locally available dev DB/API images and Redis. The Go image
is `golang:1.26-alpine3.24`; Go probes have no external dependencies and run with
network disabled. They exercise unchanged production function bodies with
stubbed dependencies. They do not validate a full Velocity binary, encryption,
SMTP delivery, DKIM cryptography or real provider behavior.

Expected audit baseline: existing selected tests pass; contact safety probes
and Velocity safety probes fail. The runner returns nonzero when either audit
probe fails and labels each stage. Inspect output for unexpected fixture/build
errors before interpreting failures as findings.
