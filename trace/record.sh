#!/usr/bin/env bash
# Records one Perfetto trace of the app's 39 mounts on the connected device.
# The release build must already be installed (see README.md).
#
# Usage: trace/record.sh <out.pftrace>
set -euo pipefail

out="${1:?usage: trace/record.sh <out.pftrace>}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
package="com.preallocationrepro"
on_device="/data/misc/perfetto-traces/preallocation-repro.pftrace"

adb shell am force-stop "${package}"

# Tracing starts first, so the app's launch is inside the trace.
adb shell perfetto --txt -c - -o "${on_device}" < "${here}/config.pbtx" > /dev/null 2>&1 &
perfetto_pid=$!
sleep 1.5

adb shell am start -n "${package}/.MainActivity" > /dev/null
wait "${perfetto_pid}"

adb pull "${on_device}" "${out}" > /dev/null 2>&1
echo "wrote ${out}"
