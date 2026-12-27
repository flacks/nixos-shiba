# SPDX-License-Identifier: GPL-2.0-only
# This selection is specific to a tested SKU. The chip-level CLM presence
# check precedes the separate download of the regional CLM file.
VARIANTS = {
    "4398-d0-na": {
        "fw_bcmdhd.bin_4398_d0": 2118954,
        "bcmdhd.cal_NA": 22539,
        "bcmdhd_clm.blob_4398_d0": 22984,
        "bcmdhd_clm.blob_NA": 22936,
        "bcmdhd_txcap.blob_4398_d0": 2486,
    },
}
