# Private Wi-Fi files for Shiba

The [host tool](../tools/shiba-wlan-firmware.py) prepares five files for
the BCM4398 D0. The only reviewed selection is `4398-d0-na` on Shiba
release `2026121001`. Confirm the chip revision and the regional selection
from a working stock boot before using this profile. Leave other variants
unsupported until their selection has been verified.

| Stock filename | Role |
| --- | --- |
| `fw_bcmdhd.bin_4398_d0` | Wi-Fi firmware |
| `bcmdhd.cal_NA` | Board calibration |
| `bcmdhd_clm.blob_4398_d0` | Chip-level CLM presence check |
| `bcmdhd_clm.blob_NA` | Regional regulatory data actually loaded |
| `bcmdhd_txcap.blob_4398_d0` | Transmit limits |

The stock driver first checks for the chip-level CLM file. Later it
selects the regional CLM file and downloads it, then downloads the
chip-specific TXCAP file. Keep the two CLM files distinct. Never
substitute a generic calibration or guess a regional suffix.

## Host preparation

Use Python 3.11 or newer and the tools for the
[stock boot audit](stock-boot-audit.md), including `ssh-keygen`,
`avbtool`, `simg2img` and `lpunpack`. The ext4 reader is `debugfs`
from e2fsprogs. Set `factory` to the signed factory ZIP with its
adjacent `.sig` and `audit` to the trusted JSON for that release.
The original audit must use the expected vbmeta digest for the
working build.

Set `private` to an absolute, owner-only directory (mode 0700)
outside any repository and outside Nix. Allow 12 GiB of scratch space
there. The output directory must be new.

```sh
umask 077
python3 -I -B tests/handheld-wlan-firmware.py
python3 -I -B tools/shiba-wlan-firmware.py \
  --factory "$factory" --audit "$audit" --variant 4398-d0-na \
  --output "$private/firmware"
```

The tool checks the archive digest, reruns the factory signature and
partition verification, then compares the results with the trusted
audit. It reads the five selected regular files from the verified
vendor image and checks their sizes. The output directory has mode
0700 and each file has mode 0400. The tool checks each file after
writing. Keep the ZIP, the audit, the extracted files and any private
manifests outside Git and the Nix store. Remove the private scratch
directory if the host loses power during extraction.

This step runs entirely on the host. The installed system loads these
files only after unlocking the encrypted root. Boot recovery is
independent of Wi-Fi.

The [RAM radio](ram-sleep.md#radio-firmware) and
[isolated station](ram-sleep.md#isolated-station) tests embed the
files in a temporary kernel to test shutdown without mounting storage.
The station image also contains a disposable test credential. Keep
these images and intermediate files private and remove them after use.
Do not install them or place inputs, build trees or output in a flake.
