# Promoting an existing signed OTA

The [signed phone images workflow](../.github/workflows/preview.yml) builds
all three phone platforms and validates QEMU preview and OTA. Monday's
automatic publishing gate still requires a successful full pipeline. On
other days, publication requires an explicit manual dispatch on main.

## Normal promotion

For a completed successful full build, enter its numeric Actions **run ID**
(not its run number) in `run_id`. Leave the other ID inputs empty. No
images are rebuilt.

## Retest and promote an already signed build

1. If all phone builds and signing checks passed but the VM tests failed,
   first correct the test issues on main. Do not modify any system/build
   inputs. A change to those inputs requires a fresh full build.
2. Dispatch the signed phone images workflow on main with `mode=qemu`,
   `retest_run_id=<source run ID>`, and both other IDs empty.
   The two VM jobs must reuse the exact source artifacts; a cache miss
   fails instead of silently building different images. They recheck the
   checksums and run the current tests. A normal automatic test-only run
   can also provide validation evidence if both images came from the same
   source run.
3. Once both VM tests and preflight pass, dispatch on main with
   `run_id=<source run ID>` and `validation_run_id=<successful retest run ID>`.
   Leave `retest_run_id` empty. The gate checks trusted run provenance,
   all three signed phone jobs, exact build fingerprints and resolved
   recipe pin, and the source VM artifact IDs and digests recorded after
   successful tests. The unchanged publishing script then verifies and
   publishes the original signed OTA assets.

Cross-run promotion only accepts first attempts, with matching retained
artifacts (14 days), from the same repository and main history. If a
scheduled build used a different resolved recipe revision it cannot be
retested against another revision. Older builds without recorded pin or
validation evidence cannot use this route; a successful full run still
supports normal promotion. No flash or OTA release is created by a retest.
