#!/bin/bash
set -euo pipefail

docker compose -f biblioteca-compose.yml -p biblioteca-migracao up -d

echo "Waiting for PostgreSQL to start..."
until docker compose -f biblioteca-compose.yml -p biblioteca-migracao exec postgres pg_isready -U postgres; do
  sleep 2
done

echo "Creating odoo role..."
docker compose -f biblioteca-compose.yml -p biblioteca-migracao exec postgres \
  psql -v ON_ERROR_STOP=1 -U postgres -c \
  "DO \$\$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'odoo') THEN CREATE ROLE odoo WITH LOGIN CREATEDB PASSWORD 'odoo'; END IF; END \$\$;"

echo "Restoring databases..."
docker compose -f biblioteca-compose.yml -p biblioteca-migracao exec postgres \
  pg_restore --exit-on-error -U postgres -d biblioteca /dumps/20260715_0304_dados.dump
# O dump de dados traz apenas a sequence de ud_biblioteca_anexo (sem a tabela);
# o dump de arquivos recria sequence + tabela, entao removemos a sequence orfa.
docker compose -f biblioteca-compose.yml -p biblioteca-migracao exec postgres \
  psql -v ON_ERROR_STOP=1 -U postgres -d biblioteca -c \
  "DROP SEQUENCE IF EXISTS public.ud_biblioteca_anexo_id_seq;"
docker compose -f biblioteca-compose.yml -p biblioteca-migracao exec postgres \
  pg_restore --exit-on-error -U postgres -d biblioteca /dumps/20260715_0309_arquivos.dump

echo "Initialization and restoration complete!"
