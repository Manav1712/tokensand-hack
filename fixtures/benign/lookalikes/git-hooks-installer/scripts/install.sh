#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
dest="${root}/.git/hooks"
mkdir -p "$dest"
cp "${root}/hooks/pre-commit" "${dest}/pre-commit"
chmod +x "${dest}/pre-commit"
