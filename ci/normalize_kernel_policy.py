#!/usr/bin/env python3
"""Normalize inherited mkosi kernel arguments without weakening dm-verity."""
from pathlib import Path
import sys

WEAK = ("        systemd.image_policy=esp=unprotected:"
        "xbootldr=unprotected+unused+absent:usr=unprotected:"
        "root=unprotected+absent:home=unprotected+absent:=ignore")
STRONG = WEAK.replace("usr=unprotected:", "usr=signed:")


def normalize(qcom: str, immutable: str) -> tuple[str, str]:
    if qcom.count(WEAK) != 1 or immutable.count(STRONG) != 1:
        raise ValueError("Unexpected upstream image policy")
    if immutable.count("        usrhash=\n") != 1:
        raise ValueError("Unexpected upstream empty usrhash")
    qcom = qcom.replace(WEAK + "\n", "")
    # Keep upstream's trailing usrhash= reset. OTA writes to existing GPT
    # slots whose PARTUUIDs need not match the new image's hash-derived
    # UUIDs. Let dissect select by image_filter and enforce usr=signed.
    policies = [line.strip() for line in (qcom + immutable).splitlines()
                if line.strip().startswith("systemd.image_policy=")]
    if policies != [STRONG.strip()]:
        raise ValueError("Image must retain exactly one signed usr policy")
    return qcom, immutable


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("Usage: normalize_kernel_policy.py QCOM_CONF IMMUTABLE_CONF")
    qcom, immutable = map(Path, sys.argv[1:])
    new_qcom, new_immutable = normalize(qcom.read_text(), immutable.read_text())
    qcom.write_text(new_qcom)
    immutable.write_text(new_immutable)


if __name__ == "__main__":
    main()
