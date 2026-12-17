# Promoting an existing signed OTA

The [signed phone images workflow](../.github/workflows/preview.yml) builds
all three phone platforms and validates QEMU preview and OTA. Monday's
automatic publishing gate still requires a successful full pipeline. On
other days, publication requires an explicit manual dispatch on main.

## Building a regular Preview

Phone system changes on main normally trigger a full build. Use a normal
commit or merge message for hardware fixes and application updates.
Reserve the literal `[test-image-only]` marker for an explicit request to
suppress the public Preview. It skips the release job even when all the
images build successfully. Rerunning that push preserves its message.

| Goal | Mode | Run IDs | Result after successful checks |
| --- | --- | --- | --- |
| Build a new regular Preview manually on main | `full` | All three empty | Public Preview downloads, unchanged OTA feeds |
| Publish an existing eligible Preview | `full` | Only `run_id` set to the source | OTA promotion without rebuilding |
| Scheduled Monday run | Automatic full build | No inputs | Automatic OTA after the weekly checks pass |

Check existing runs first. Never submit a second full build while an
equivalent regular build is already running. A test image without a
release cannot be used for normal promotion. A new regular build has its
own run ID and must be verified separately. Test-only changes can still
use the existing QEMU checks.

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

## Publishing from ChatGPT

Say **Publish** when one specific successful Tuxphone build is in context,
or name the Preview number. Resolve it to the Actions run ID and full source
commit. Do not infer the request from the newest workflow run. Check the
workflow, head repository, main branch, conclusion, jobs, release target
and prior promotions before requesting publication.

The connected GitHub tools can create issues, inspect jobs, artifacts and
logs, and retry failed jobs. They expose neither a general REST client nor
a workflow dispatch operation. The [public app registration](https://api.github.com/apps/chatgpt-codex-connector)
lists Actions, Issues, Contents and Workflows write. The connector does not
expose its effective per-token grants. Installation settings required
GitHub reauthentication during setup. This workflow uses GitHub's own
short-lived job tokens. No connector changes, personal token, signing secret or webhook
server are needed.

### Setup and invocation

Keep Issues and Actions enabled, with the workflow on the default branch
`main`. The connector needs Issues write as the owner, Actions read and
Contents read. The owner opens a **public** issue with no body and exactly
this title, replacing both placeholders:

```text
ota publish <numeric-source-run-id> <full-lowercase-source-commit>
```

Only a new issue from account ID 1267594 in repository ID 1493714087 is
accepted. The sender, author and actor must agree. Edits, comments, forks,
reruns and other users cannot trigger dispatch. Closing the issue before
the final check can stop a request. Closing after dispatch does not cancel
publication. Do not place secrets in issues. The workflow never posts comments.

1. Follow **OTA request N** for issue N under Actions (event `issues` on
   the default branch commit). A skipped check is not approval.
2. The dispatch job prints the exact Actions URL returned by GitHub. Use
   that ID for monitoring. Never pick a run based on timing or head SHA.
3. Require a successful verification job and match its final source ID,
   SHA and publish ID. Report the three platform versions from its file
   names. A failed or skipped job, timeout, or missing evidence means there
   is no verified success. Inspect the individual jobs before any recovery.
   A partial matrix failure may leave some channels updated. Do not retry
   automatically, modify a feed or re-sign files.

### Permissions and safety

| Job | GitHub token permissions | Responsibility |
| --- | --- | --- |
| offline | Contents read | Push-only regression tests |
| check | Contents, Actions and Issues read | Owner, source, release, artifacts and current feeds |
| dispatch | Contents and Issues read, Actions write | Revalidate identity and state, then send one request |
| verify | Contents and Actions read | Observe the exact run and download public files |

Only the existing `preview.yml` publication matrix writes release assets.
The existing Monday schedule (03:27 UTC), Zurich weekday guard, current
main check, full pipeline, promotion gate, per-chip locks, emergency stop
and release checks remain in place. Manual requests never start a build.
An active scheduled or manual Preview run blocks a request. Recheck after
it finishes. The issue workflow serializes requests through verification.
GitHub concurrency may replace a pending request with a newer pending
request. Always inspect the particular issue run.

The check accepts only successful first attempts. It uses the existing
promotion helpers for exact trusted runs, successful preflight, upstream,
three signing and staging jobs, both QEMU builds and boot tests, release,
and unique retained artifacts. It validates the tag target and reassembles
the four split downloads for SHA256, including GitHub's asset digests.
Flash and QEMU downloads have checksums. The detached GPG signatures
are on OTA manifests. Each OTA ZIP must match its Actions digest. Each
platform key must match the repository pin and each of the four files
must match the signed manifest. Stopped, equal, newer or unavailable
channels block the automated request. Use the reviewed recovery process
for exceptional cases. Retests stay on the separate path described above.

Before dispatch, the workflow checks the issue, current main revision,
source, artifact identities, release digests, promotion history and feed
versions again. History uses the successful promotion job's exact SOURCE
value, including for older runs with no inputs in REST. Incomplete history
or unavailable logs fail closed. Independent direct dispatches remain
subject to the existing publish workflow and its per-platform concurrency
and monotonic version checks. Operators should avoid concurrent requests.

The approved [REST dispatch](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event)
uses API version 2026-03-10. ID 450930854 denotes
`.github/workflows/preview.yml` in LiohMoeller/Tuxphone.

```http
POST /repos/LiohMoeller/Tuxphone/actions/workflows/450930854/dispatches
Content-Type: application/json

{"ref":"main","inputs":{"run_id":"<source-run-id>","mode":"full","validation_run_id":"","retest_run_id":""}}
```

The response must include a matching workflow_run_id, run_url and html_url.
A permission error, empty response or connection loss never causes an
automatic second POST. Inspect Actions before considering another request.
The monitor requires the exact workflow, dispatch revision, source and
three successful publish jobs. It compares the public keys, manifests and
signatures to the approved originals, re-downloads all twelve payloads,
hashes them and checks for feed changes during download.

### Reuse and tests

The transport in `dispatch/github_dispatch.py` accepts only an explicit
repository, branch, workflow path, filename or ID, and an exact input set.
For TuxOS, reuse the transport with a reviewed target, project-specific
source checks and feed verifier. No other project is authorized here.

Run from the repository root on Linux with Python 3.11+, Bash, gpgv and
sha256sum. The online jobs additionally use curl and the current GitHub
CLI on GitHub-hosted Ubuntu runners.

```sh
python3 -m unittest discover -s dispatch -v
python3 -m unittest discover -s ci -v
```

The offline tests exercise the REST request with a simulated transport,
permission and response errors, run and target validation, duplicate
requests, active and completed promotions, Monday guards, issue ownership,
all chip failures, missing or invalid signatures and feed corruption.
The public signature fixture has no private material. No test dispatches
a production release.

### Verification record

On 17 December 2026, [GitHub Actions](https://github.com/LiohMoeller/Tuxphone/actions/runs/50157693038)
passed all 19 dispatch tests and 28 existing CI tests. The dispatch POST
was mocked. No live release was requested as a test.

[Preview 238](https://github.com/LiohMoeller/Tuxphone/actions/runs/50135596057)
was already published by [run 240](https://github.com/LiohMoeller/Tuxphone/actions/runs/50153896631).
The promotion and all three download steps identify source 50135596057
at commit `d703283411ccec50d7e1de9f8fde3552546b0517`. Independent public
downloads matched all three pinned signatures and twelve SHA256 values.
These IDs are historical evidence only. They are never defaults.
