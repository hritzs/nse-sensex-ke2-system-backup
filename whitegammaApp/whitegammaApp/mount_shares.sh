#!/usr/bin/env bash
# Mount the Windows shares the workbook read, inside WSL, at the paths config.json uses.
# Run once per WSL boot:  sudo bash mount_shares.sh
set -e
m() { mkdir -p "$2"; mountpoint -q "$2" || mount -t drvfs "$1" "$2"; echo "$1 -> $2"; }
m '\\172.16.1.85\bhavcopy'                    /mnt/wg/bhavcopy   # fo<DDMMMYYYY>bhav.csv, BSEfobhavcopy/
m '\\172.16.1.85\Gdata'                       /mnt/wg/gdata      # C120G_PnLDetail_<ddmmyyyy>.TXT
m '\\172.16.1.85\Shared'                      /mnt/wg/shared     # bhavdat.csv
m '\\172.16.9.170\d'                 /mnt/wg/hardik     # AutoOnlineBackup/NSE/FO/<MMDD>AUTOTRD.txt
m '\\172.16.1.81\AutoOnlineBackup'     /mnt/wg/harshil    # NSE/FO/<MMDD>AUTOTRD.txt
m '\\172.16.1.49\e'                   /mnt/wg/tejas      # AutoOnlineBackup/NSE/FO/<MMDD>AUTOTRD.txt
