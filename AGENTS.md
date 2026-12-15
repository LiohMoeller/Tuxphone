# Tuxphone development rules

- Before changing behavior, UI, build inputs, device support or OTA workflows, inspect the affected tests in `tests/`, `qemu/test.py`, `tools/` and `.github/workflows/`.
- Update implementation and affected tests together in the same commit or pull request. Add regression coverage for new behavior and bug fixes.
- For first-run UI changes, review the entire QEMU setup and login sequence, including locale selection, touch coordinates, virtual keyboard, account creation, PIN confirmation and post-OTA login.
- Run relevant syntax checks and focused tests before committing whenever the environment permits. Explicitly document any checks that could not run.
- Do not bypass, weaken or remove security, signature, SSH, boot, or OTA checks to obtain a passing build.
- Verify CI results before declaring a change successful. A failed or unverified build must not be promoted to OTA.
- Preserve the existing Monday automatic OTA and explicit run-ID promotion policies.
