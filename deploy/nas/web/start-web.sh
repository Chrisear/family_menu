#!/bin/sh
set -eu
until wget -T 3 -q -O /dev/null http://api:8000/api/health; do
    sleep 2
done
exec nginx -g 'daemon off;'
