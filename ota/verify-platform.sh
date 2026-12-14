#!/bin/bash
# Match the public key to the platform before accepting a signed feed.
set -euo pipefail
case "${1:?Platform required}" in
  sdm845) hash=57a4bd516a88b6c055822408e98156730398979010c49f5dfc2c9dbe2814f8ee ;;
  sdm670) hash=7ae7fb6e9e2cd653810ce475d3c771aeae76dc8d849d1a711c176509418fd195 ;;
  sc7280) hash=2ea6b3f00f0f6f868ee7f6f416fe3b0daede7332a79f59436ef4e11db07353dd ;;
  *) exit 2 ;;
esac
printf '%s  public.gpg\n' "$hash" | sha256sum -c -
