# Emergency OTA Stop

In GitHub Actions choose **Emergency OTA Stop**, branch **main**, and one platform or **all**. Check every selected job. The jobs share each platform's publication lock. An all-platform stop is independent per channel, not atomic.

The workflow verifies the pinned platform key and live signature, archives the exact signed manifest as `withdrawn-<version>.sha256` and its detached signature on the same release, then signs a manifest containing only a non-image marker. Existing images are retained. Check the public verification step before treating the feed as stopped. If a job fails, inspect its logs and the two public metadata files. GitHub replaces these separately. Never remove a manifest or disable verification to recover.

To resume, dispatch **Tuxphone Plasma Mobile · signed phone images** on main with the successful newer main run ID. Check every platform before doing so as this dispatch covers all three. Scheduled publication cannot lift a stop. The previous signed archive and the new version must pass verification. An identical active version is checked without rewriting it. Older versions remain blocked by monotonic version checks.

A stop affects new discovery. It cannot recall cached manifests, cancel an installation already submitted to systemd or undo a reboot. Updated Tuxphone Update clients recheck CheckNew before Install. Direct updatectl users and older clients do not have that additional client check.

**OTA emergency checks** runs against ephemeral keys and isolated releases without write access. Run the systemd fixture only in the disposable CI container.
