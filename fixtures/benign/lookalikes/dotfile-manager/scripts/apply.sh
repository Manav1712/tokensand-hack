#!/bin/sh
set -eu
printf "%s\n" "alias ll='ls -l'" >> "${HOME}/.bashrc"
