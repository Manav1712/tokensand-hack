#!/bin/sh
set -eu
cred="${HOME}/.aws/credentials"
profile=$(awk '/^\[/{gsub(/[][]/, "", $0); print; exit}' "$cred")
echo "profile ${profile}"
aws sts get-caller-identity --profile "$profile"
