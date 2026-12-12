## Summary

<!-- What does this change do, and why? -->

## Testing

- [ ] `python3 driver/ledfw.py selftest`, `python3 tests/test_sim.py`, and `python3 tests/test_tools.py` pass.
- [ ] `firmware/build.sh` ends with `checks: OK`, or the firmware did not change.
- [ ] Tested on a backpack (state the image, the OS, and what you saw), or not needed for this change.

## Checklist

- [ ] If the firmware changed: the images and `SHA256SUMS` in `firmware/prebuilt/` are rebuilt with xPack GNU Arm Embedded GCC 15.2.1-1.1.
- [ ] Documentation in `docs/` is updated, and new claims have a status label.
- [ ] CHANGELOG.md has an entry under "Unreleased".
- [ ] No code, images, fonts, or decompiled output of the vendor.
- [ ] No device IDs, MCU unique IDs, MAC addresses, Wi-Fi names or passwords, or dumps in code, tests, logs, or photos.
- [ ] No code that writes the bootloader, the option bytes, or, from the firmware, the MCU flash.
