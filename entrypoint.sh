#!/bin/sh
#Responsible for applying database migrations and seeding the initial admin before starting the API server

set -e

alembic upgrade head
python -m src.db.seed

exec "$@"