#!/bin/sh
# usage: ./run.sh NAME "GOAL" [extra args]   (re-run until it prints FINAL REPORT; replies are cached)
n=$1; g=$2; shift 2
python3 -u main.py "$g" --cache runs/$n.cache --out runs/$n "$@"
