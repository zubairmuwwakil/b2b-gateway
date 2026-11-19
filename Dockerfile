# syntax=docker/dockerfile:1
#
# Multi-arch image for the gateway (linux/amd64 + linux/arm64).
#   Local (one arch, loaded into kind):  make image
#   Both arches, pushed to a registry:   make image-multiarch REGISTRY=...
#
# OpenShift-compatible: runs as a non-root numeric UID, never writes outside /tmp,
# so it also works when the platform assigns a random UID in group 0.

# ---- build stage -----------------------------------------------------------
# Runs on the build machine's own arch ($BUILDPLATFORM): the jar is arch-neutral,
# so there is no need to run Maven under slow CPU emulation for the other arch.
FROM --platform=$BUILDPLATFORM eclipse-temurin:25-jdk-noble AS build
WORKDIR /src

# Dependencies first, so editing source code doesn't re-download them.
COPY .mvn/ .mvn/
COPY mvnw pom.xml ./
RUN --mount=type=cache,target=/root/.m2 ./mvnw -B -q dependency:go-offline

COPY src/ src/
RUN --mount=type=cache,target=/root/.m2 ./mvnw -B -q package -DskipTests \
 && java -Djarmode=tools -jar target/b2b-gateway.jar extract --layers --launcher --destination target/app

# ---- runtime stage ---------------------------------------------------------
FROM eclipse-temurin:25-jre-noble
WORKDIR /app

# Layers ordered from least to most often changed, so a code change only ships the last one.
COPY --from=build /src/target/app/dependencies/ ./
COPY --from=build /src/target/app/spring-boot-loader/ ./
COPY --from=build /src/target/app/snapshot-dependencies/ ./
COPY --from=build /src/target/app/application/ ./

# App files stay root-owned and read-only; the process only needs /tmp (world-writable).
ENV HOME=/tmp
USER 1001
EXPOSE 8080

ENTRYPOINT ["java", "-XX:MaxRAMPercentage=75", "org.springframework.boot.loader.launch.JarLauncher"]
