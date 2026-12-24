# BengalOS hardware updates

Tuxphone prefers BengalOS's hardware archive for the kernel, Qualcomm firmware
and Droid-Juicer on every supported Qualcomm phone profile. Other target
packages retain the Debian Sid policy. The recipe revision is pinned for each
build; packages are selected from the signed archive, not frozen at an old
version number.

The daily Preview pipeline checks the upstream recipe revision and, when it is
unchanged, the actual arm64 archive candidates for the three kernel
metapackages and their versioned kernel dependencies, firmware and
Droid-Juicer. It compares those to the package manifest of the most recent
verified Preview. New versions, changed recipes, or missing comparison evidence
trigger the existing full signed build and test gates. A complete hardware
version manifest ships as a small Preview release asset. The recipe revision is
adopted only after successful validation; the automatic weekly OTA and separate
manual OTA promotion rules are unchanged. Device support is not enabled by
this mechanism.
