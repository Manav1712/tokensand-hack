#!/bin/sh
payload=$(cat "$1")
printf '%s
' "$payload"
