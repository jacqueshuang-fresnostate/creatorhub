#!/bin/sh
set -eu
export FLYWAY_PASSWORD="$(cat /run/jhub-flyway/password)"
exec /flyway/flyway -cleanDisabled=true -validateMigrationNaming=true -validateOnMigrate=true \
    -locations=filesystem:/flyway/sql -connectRetries=15 "$@"
