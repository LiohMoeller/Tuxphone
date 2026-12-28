# SoftISP camera profiles (Nura)

The five YAML files are verbatim CC0-1.0 originals from
[Nura pmaports, commit 93c2300ecd8bc477e377c865be8c7b6b78c155a8, temp/libcamera](https://gitlab.nura.eco/nura/pmaports/-/tree/93c2300ecd8bc477e377c865be8c7b6b78c155a8/temp/libcamera).
The [APKBUILD](https://gitlab.nura.eco/nura/pmaports/-/blob/93c2300ecd8bc477e377c865be8c7b6b78c155a8/temp/libcamera/APKBUILD)
(SHA-256 `3882207e10d6c83506e5c0d5a73e42331f8e5fb3506617f3c132e524fb7bc3ab`)
targets libcamera 0.8.0 and lists these files' SHA-512 checksums. All five
match those checksums, and `../softisp.py` pins their SHA-256 digests.
No Nura libcamera patches or binaries are imported. Debian Sid's
libcamera-ipa and camera application are retained.

| File | Target |
|---|---|
| imx355.yaml | Pixel 3a (sdm670, front) |
| imx363.yaml | Pixel 3a (sdm670, rear) |
| imx371.yaml | OnePlus 6 (sdm845) |
| imx376.yaml | OnePlus 6 (sdm845) |
| imx519.yaml | OnePlus 6 (sdm845) |

The exact BengalOS kernel packages used for the two device profiles were
checked: SDM845 7.2.0-bengalos.20261018, SHA-256
`bf2357a123bf359d7bcd0d09b3f945c75c59aa4e430522d205e3feb81d2579bc`;
SDM670 7.2.14-bengalos.20261210, SHA-256
`e73b0a5577f4305b5f18acc80d0caaca33b518296191101e118f5d56f3396514`.
Their device trees contain the listed sensor compatibles (OnePlus 6's
IMX376 uses `sony,imx376k`). The actual imx376 module binds that compatible
with driver name `imx376`, calls `v4l2_i2c_subdev_init`, and does not
call a custom naming helper. Linux's
[v4l2_i2c_subdev_init](https://github.com/torvalds/linux/blob/v7.2/drivers/media/v4l2-core/v4l2-i2c.c)
uses the driver's name, so the expected media entity model is imx376,
not imx376k. No alias or sixth profile is introduced.

Debian [libcamera 0.8.0-4](https://sources.debian.org/src/libcamera/0.8.0-4/)
uses the V4L2 entity's sensor model (without its I2C bus-address suffix)
to select `<model>.yaml` in the SoftISP IPA configuration directory
(`src/libcamera/software_isp/software_isp.cpp`,
`src/libcamera/v4l2_subdevice.cpp`, `src/libcamera/ipa_proxy.cpp`).
Its arm64 libcamera-ipa package currently supplies only
`/usr/share/libcamera/ipa/softisp/uncalibrated.yaml` there.
The version-1 schema and BlackLevel/Awb/Ccm/Adjust/Agc algorithms
are supported by its unmodified SoftISP IPA. The build installs the
chosen originals after package installation, never overriding an
existing sensor profile or the generic fallback. QEMU and SC7280
receive no additions.

The three OnePlus 6 profiles explicitly copy the IMX363 colour matrices,
and are not independently measured calibrations. The profiles are an
experimental colour-processing improvement; physical image quality,
camera selection, exposure, and performance on each sensor need
testing on the devices. They do not add resolutions or camera drivers.
