#!/bin/bash
set -eu
cd "$(dirname "$0")"
exec bash Start_Maker.command --tradelocker-demo "$@"
