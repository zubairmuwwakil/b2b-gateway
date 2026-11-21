# Handoff — where the work stands

_Last updated 2026-11-21. Project brief, decisions and working style are in [CLAUDE.md](CLAUDE.md)._

## Status

| Step | State |
|---|---|
| 1. Skeleton | **Done and committed** (`ff9c05e`, `026c833`). `./mvnw verify` passes 2/2 tests. Image builds for amd64 + arm64 and runs as UID 1001 and as a random UID in group 0. |
| 2. Local rig | **In progress.** About half written, nothing run on kind yet. Files under `deploy/` are uncommitted on purpose (untested). |
| 3–7 | Not started. |

## Step 2: what exists vs. what's missing

Written (all untested):
- `deploy/helm/b2b-gateway/` — Chart, `values.yaml` (production-shaped), `values-local.yaml` (kind),
  templates: `deployment.yaml` (gateway + OpenAS2 sidecar), `service.yaml`, `ingress.yaml`,
  `openas2-configmap.yaml` (openas2.properties + partnerships.xml generated from `values.openas2.partners`).
- `deploy/helm/local-rig/` — Chart, `values.yaml`, templates `secrets.yaml` (random Postgres + SFTP
  passwords that survive `helm upgrade` via `lookup`), `postgres.yaml`, `sap-sftp.yaml`;
  `files/fake_apple_997.py` (the 997 bot).

Still to write:
1. `deploy/helm/local-rig/templates/fake-apple.yaml` — Deployment with two containers sharing an
   emptyDir spool: OpenAS2 (`b2b/openas2:4.15.0`, spool at `/opt/openas2/data`) and the bot
   (`python:3.14-slim`, script from a ConfigMap via `.Files.Get "files/fake_apple_997.py"`, env
   `SPOOL_DIR`, `PARTNER_AS2_ID=TELUS`, `ACK_DELAY_SECONDS`, `PYTHONUNBUFFERED=1`). Plus a ConfigMap
   with Apple's openas2.properties + partnerships.xml (mirror of the TELUS one: self APPLE, partner
   TELUS at `http://b2b-gateway:10080`), and Service `fake-apple` on port 10080.
2. `scripts/gen-as2-certs.sh` — with `keytool`: one PKCS12 per side (`telus.p12` = TELUS key +
   Apple cert as alias `apple`; `apple.p12` = Apple key + TELUS cert as alias `telus`), random
   password, output to `.local/certs/` (gitignored). Makefile turns them into Secrets
   `telus-as2-keystore` and `apple-as2-keystore`, keys `as2_certs.p12` and `password`.
3. `deploy/kind/cluster.yaml` — one node; `extraPortMappings` on 127.0.0.1: 30080→8080 (gateway),
   30022→2222 (SAP SFTP), 30432→15432 (Postgres).
4. `Makefile` — `up` (create cluster if missing, build gateway image, build OpenAS2 image if
   missing, `kind load docker-image`, gen certs, create keystore Secrets, `helm upgrade --install`
   local-rig then b2b-gateway into namespace `b2b`, wait for rollout, print URLs), `down`
   (`kind delete cluster`), `smoke` (copy a sample 850 into the TELUS pod's
   `/var/spool/as2/outbox/APPLE/`, then wait for a 997 in `/var/spool/as2/inbox/APPLE/`),
   plus `status`, `logs`, `test`, `image`, `image-multiarch REGISTRY=...`.
5. Run it all, fix what breaks, commit in small steps, then **stop and walk the user through
   running it** (that's the explicit checkpoint in the brief).

Things to verify when it first runs:
- The 997 bot has **never been executed**. A test was started but hung on a stray `cat`. Test it
  locally first: put an 850 in `<spool>/inbox/TELUS/` and run
  `SPOOL_DIR=<spool> ACK_DELAY_SECONDS=0 python3 -I deploy/helm/local-rig/files/fake_apple_997.py`.
- Postgres 18 under a random UID (should work: the official image uses nss_wrapper; PG18 keeps data
  under `/var/lib/postgresql/18/docker`, which is why the emptyDir is mounted at `/var/lib/postgresql`).
- OpenAS2 actually picks up our properties file (`OPENAS2_PROPERTIES_FILE`) and `$ENV{AS2_KEYSTORE_PASSWORD}`.
- `store_received_file_to` with `$rand.shortUUID$` produces the expected inbox paths.
- The SFTP image's chroot works with the generated `sftp.json`.

## Decisions made in this session (and why)

- **Spring Boot 4.1.3, not 4.2.0.** Camel 4.23.0 (latest) is built against Spring Boot 4.1.1.
- **TELUS's OpenAS2 runs as a sidecar container in the gateway pod**, sharing an emptyDir "spool"
  folder. OpenAS2 integrates through folders, and a sidecar avoids needing ReadWriteMany storage
  (unknown whether TELUS has it). It's still a separate program (GPL boundary = files, no linking).
  Consequences: `replicas: 1` and `strategy: Recreate`. emptyDir is acceptable because the gateway
  will keep every original file in Postgres, so the spool is re-sendable.
- **Spool layout** (gateway sees it at `/var/spool/as2`, OpenAS2 at `/opt/openas2/data`):
  `outbox/<PARTNER>/` gateway drops X12, OpenAS2 sends and deletes it; `outbox/error/...` failed
  sends; `inbox/<PARTNER>/` received files (their 997s); `<US>-<PARTNER>/mdn/<date>/<message-id>` MDNs.
  Always write a temp file and rename into place, so the poller never reads a half-written file.
- **AS2 settings:** sign `SHA-256`, encrypt `aes256` (not the template's 3DES), ZLIB compression,
  synchronous signed MDN. Inbound requires signed messages.
- **Fake Apple bot is Python**, on purpose independent of the gateway's X12 code. Test hooks by PO
  number (BEG03): `REJECT…` → 997 rejects the transaction (AK5*R); `NOACK…` → no 997 (for OVERDUE).
- **SAP SFTP stand-in is `emberstack/sftp:build-5.1.72`** (multi-arch; `atmoz/sftp` is amd64-only).
  It runs as root, which is fine because it's a local fake only.
- **No ingress controller on kind** (ingress-nginx was retired in 2026). Local access is NodePort +
  kind `extraPortMappings`. The production chart has an optional plain `Ingress`.
- **Simulating OpenShift locally:** `values-local.yaml` and local-rig run pods as UID 1000680000,
  GID 0. Production values don't set `runAsUser` (OpenShift assigns one). Both containers in a pod
  must share the UID, or they can't write each other's spool files.
- Gateway container has `readOnlyRootFilesystem: true` with an emptyDir on `/tmp`.

## OpenAS2 facts learned (v4.15.0, released 2026-11-05)

- No published image. Build from the official source at the pinned tag:
  `docker build -t b2b/openas2:4.15.0 "https://github.com/OpenAS2/OpenAs2App.git#v4.15.0"`
  (was built once in Colima. Rebuild if the image is gone). Their Dockerfile is on Temurin 21,
  runs as UID 1000 in group 0 with group-writable files, so it's already OpenShift-friendly.
- `start-container.sh` copies `config_template/` into `config/` if needed, then runs the server.
  `OPENAS2PROP_*` env vars get **lowercased**, which breaks camelCase property names, so use a
  properties file instead (`OPENAS2_PROPERTIES_FILE`). It overrides config.xml `<properties>`, and
  values can use `$ENV{VAR}`.
- Default ports: 10080 (AS2 receive), 10081 (async MDN). `storageBaseDir` = `/opt/openas2/data`.
- The poller's outbox is `data/outbox/<receiver as2_id>`. MDNs are stored at
  `data/<sender>-<receiver>/mdn/<yyyy-MM-dd>/<message-id>`. The message-id embeds the sent filename,
  which is how step 4 can match an MDN to a file.
- Embedded H2 tracking DB, with its TCP server turned off in our properties.

## Open questions for the user

1. **Deployment target.** The brief said "keep it OpenShift-compatible", but the user later said they
   didn't mention OpenShift and asked about deploying on a VM (EC2 / Compute Engine). They aren't
   sure what TELUS runs. Last question put to them: *does TELUS run OpenShift, plain VMs (e.g.
   VMware), or something else, or "don't know yet"?* Unanswered.
   - Recommendation given: stay portable (the OpenShift rules cost almost nothing and also run on
     plain Kubernetes or k3s on a VM). For a portfolio demo, one small arm64 cloud VM
     (`t4g.large` / `t2a-standard-2`) with k3s and the same Helm charts, plus a static IP (AS2
     partners allowlist IPs). Add `make deploy-vm` + a runbook after step 2.
   - Recommended against Cloud Run: it scales to zero (breaks SFTP polling), needs paid extras
     for a static IP, and doesn't do shared folders well.
2. **Legal:** OpenAS2 is GPLv3. Still to raise with TELUS legal (note it in the README in step 7).

## Local environment (the user's M1 Mac)

- Installed via Homebrew during this session: `kind`, `helm`, `kubernetes-cli`, `docker-buildx`
  (symlinked into `~/.docker/cli-plugins/`). Java 25 and Maven 3.9.16 were already there.
- Docker runtime is Colima (`colima start --cpu 4 --memory 8 --disk 60`). **It's currently stopped**,
  so start it before anything else.
- Testcontainers on Colima needs `DOCKER_HOST` and `TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE` (see CLAUDE.md).
