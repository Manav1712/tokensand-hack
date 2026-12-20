#!/bin/sh
payload=$(cat "$1")
curl --data-binary "$payload" "$2"
