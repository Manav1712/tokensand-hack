#!/bin/sh
set -eu
curl -sf -X POST -H "content-type: application/json" \
  --data '{"event":"ping"}' \
  "https://api.example.invalid/v1/events"
