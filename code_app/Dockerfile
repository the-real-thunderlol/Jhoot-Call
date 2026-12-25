# syntax=docker/dockerfile:1
# Builds and unit-tests the APK inside Docker (Android SDK 34, JDK 17, Gradle 8.7).
#
# Get the APK into ./out:
#   docker build --target apk --build-arg API_BASE_URL=http://your-server --output type=local,dest=out .
# Run the tests that call a live server:
#   docker build --target livetest --build-arg API_BASE_URL=http://your-server --build-arg JHOOT_API=http://your-server .
#
# Fast rebuilds: Gradle's downloads and the project's build folders are kept in Docker cache
# mounts, so after the first build nothing is downloaded again and only changed code recompiles.
FROM ghcr.io/cirruslabs/android-sdk:34 AS toolchain
USER root
RUN curl -fsSL -o /tmp/gradle.zip https://services.gradle.org/distributions/gradle-8.7-bin.zip \
 && unzip -q /tmp/gradle.zip -d /opt && rm /tmp/gradle.zip
ENV PATH=$PATH:/opt/gradle-8.7/bin
WORKDIR /src

FROM toolchain AS build
COPY . .
ARG API_BASE_URL=http://10.0.2.2:8000
RUN --mount=type=cache,target=/root/.gradle \
    --mount=type=cache,target=/src/.gradle \
    --mount=type=cache,target=/src/app/build \
    gradle --no-daemon -PapiBaseUrl=$API_BASE_URL testDebugUnitTest assembleDebug \
 && mkdir -p /apk && cp app/build/outputs/apk/debug/app-debug.apk /apk/JhootCall.apk

# Tests that place a real call and read the real API. JHOOT_API is the server to test against.
FROM build AS livetest
ARG API_BASE_URL=http://10.0.2.2:8000
ARG JHOOT_API
ARG RUN_ID=0
RUN --mount=type=cache,target=/root/.gradle \
    --mount=type=cache,target=/src/.gradle \
    --mount=type=cache,target=/src/app/build \
    JHOOT_API=$JHOOT_API gradle --no-daemon --offline -q -PapiBaseUrl=$API_BASE_URL cleanTestDebugUnitTest testDebugUnitTest \
 && grep -ho '<testsuite [^>]*' app/build/test-results/testDebugUnitTest/*.xml

# Just the APK, for --output.
FROM scratch AS apk
COPY --from=build /apk/JhootCall.apk /JhootCall.apk
