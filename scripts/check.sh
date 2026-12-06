#!/usr/bin/env bash
# Repository checks. This file belongs to this repository; the standard only
# calls it. Put every test, lint and build check here.
set -euo pipefail

git diff --check
