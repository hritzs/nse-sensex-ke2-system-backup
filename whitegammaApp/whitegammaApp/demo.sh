#!/usr/bin/env bash
# Offline demo: synthetic decoder -> the real feed adapter -> WhiteGamma, using the
# sample files exported from WhiteGammaTemp.xlsm. Usage: bash demo.sh /path/to/the/feed/adapter.py
set -e
cd "$(dirname "$0")"
ADAPTER=${1:?pass the path to the feed adapter script}
cp "$ADAPTER" mock/root/feed_adapter.py
python3 mock/mock_decoder.py --root mock/root --bhav samples/fo23OCT2026bhav.csv samples/BSEfo23OCT2026bhav.csv --port 19001 & P1=$!
sleep 4
(cd mock/root && python3 -u feed_adapter.py --root . --source ws://127.0.0.1:19001/source --port 19002) & P2=$!
trap 'kill $P1 $P2 2>/dev/null' EXIT
sleep 2
python3 server.py --config config.demo.json
