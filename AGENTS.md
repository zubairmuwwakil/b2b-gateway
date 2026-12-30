# b2b-gateway

In-house replacement for Seeburger, the B2B integration platform TELUS uses between vendors and SAP.
Starts as a portfolio project; the goal is for TELUS to actually use it.

**Before doing anything, read [HANDOFF.md](HANDOFF.md)** for where the work stands and what's next.

## Working with the user

- They're new to most of this stack. Explain new concepts in plain language, briefly.
- Give one firm recommendation, not a menu. Ask first if you need information to decide.
- Keep replies short.
- Commit in small, logical steps.

## The current setup being replaced

- About 50 active vendors (Apple, BMO, RBC, Samsung, Walmart…). Apple sends the most.
- Vendors exchange X12 (850, 856, 810) with Seeburger over AS2 and expect 997 acknowledgments.
- Seeburger exchanges flat IDoc files with SAP over SFTP. About 800 files a day.
- Mappings live in vendor source code.
- Pain points: sends/receives fail often and get retried or fixed by hand; file status is traced
  through error logs and scattered docs; too many redundant steps. Seeburger is unsupported and its
  team is retiring, so this must be easy for a new team to take over.
- Auth is LDAP.
- Compliance: CRA requires 6 years of readable electronic records; TELUS is under SOX. So: keep
  every file, ack and log for 7 years; make records tamper-evident; log who changed which mapping
  and when; separate whoever writes a mapping from whoever approves it.

## Decisions already made (from the original brief)

- Java 25, Spring Boot 4, Maven.
- Apache Camel for routing, SFTP polling, retries and dead-letter handling.
- StAEDI (`io.xlate:staedi`) to build, validate and read X12.
- Our own code parses the fixed-width ORDERS05 flat IDoc (EDI_DC40 control record), mapped through
  config files, not hard-coded logic.
- OpenAS2 as a separate AS2 server. It's GPLv3: **flag for legal**. It runs on Java 21; keep it there.
- Postgres with Flyway. An append-only event log per file, plus the original file and its SHA-256.
- Containers on Kubernetes (kind locally), deployed with Helm. Keep it OpenShift-compatible: non-root
  with arbitrary UIDs, ports above 1024, only standard objects (Deployment, Service, Ingress,
  ConfigMap, Secret), no Routes. *(See HANDOFF.md: the user isn't sure TELUS runs OpenShift.)*
- Multi-arch images (arm64 for the user's M1 Mac, amd64 for servers).

## File states (append-only events)

- Happy path: PICKED_UP → VALIDATED → TRANSLATED → SENT → DELIVERED (AS2 MDN) → ACKNOWLEDGED (997)
- Failures: INVALID, SEND_FAILED (retrying), REJECTED (997 rejects it), OVERDUE (no 997 in time)
- Manual: REPROCESSED, CLOSED

## First slice: outbound 850 to Apple

No real TELUS data. Use synthetic ORDERS05 IDocs and X12 004010 850s based on X12.org's public examples.

Build order:
1. Skeleton: Maven project, health endpoint, Postgres + Flyway, non-root multi-arch Dockerfile. **(done)**
2. Local rig on kind with Helm and a Makefile (`make up` / `make down`): Postgres, an SFTP server
   standing in for SAP, two OpenAS2 instances (TELUS and fake Apple), and a fake Apple that
   automatically returns a 997. **STOP after this and walk the user through running it.**
3. Sample data.
4. Camel pipeline: IDoc → mapping → StAEDI 850 → OpenAS2 → match the MDN and the 997.
5. Event log.
6. A simple dashboard listing files with their status timelines.
7. Unit tests, one end-to-end test, and a README with a Mermaid architecture diagram.

Out of scope for now: LDAP login, 810 and 856, inbound flows.

## Repo layout

- `src/` — the gateway (package `io.github.zubairmuwwakil.b2bgateway`)
- `Dockerfile` — gateway image (build stage on `$BUILDPLATFORM`, runtime as UID 1001)
- `deploy/helm/b2b-gateway/` — the chart that ships: gateway + TELUS OpenAS2 sidecar
- `deploy/helm/local-rig/` — local-only fakes: Postgres, SAP SFTP, fake Apple
- `deploy/kind/`, `scripts/`, `Makefile` — local rig plumbing (in progress)

## Commands

```bash
colima start --cpu 4 --memory 8 --disk 60      # Docker runtime on the Mac
export DOCKER_HOST=unix://$HOME/.colima/default/docker.sock \
       TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE=/var/run/docker.sock   # needed for Testcontainers on Colima
./mvnw verify                                   # build + tests (Testcontainers Postgres 18)
docker build -t b2b-gateway:dev .               # local-arch image
docker buildx build --platform linux/amd64,linux/arm64 -t b2b-gateway:multiarch .
```
