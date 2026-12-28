#!/usr/bin/env bash
# Builds Tolk.dll (Speech Dispatcher version) with MinGW-w64. Fedora: dnf install mingw64-gcc. Ubuntu: mingw-w64.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
x86_64-w64-mingw32-gcc -std=c11 -O2 -Wall -Wextra -Werror -shared -static-libgcc -s \
    -o Tolk.dll tolk-speechd/tolk_speechd.c -lws2_32
echo "Built $PWD/Tolk.dll"
