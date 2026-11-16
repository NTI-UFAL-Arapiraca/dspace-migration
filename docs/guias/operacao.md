# Operação

Tarefas recorrentes depois da [migração](migracao.md). Exemplos de produção
(container `dspace`, projeto `d10`); no desenvolvimento use `d10dev-dspace` e
as URLs locais.

## Reindexar

Após alterar vínculos, embargos ou metadados, repita o passo
[Índices](migracao.md#6-índices) da migração (Discovery, OAI e sitemaps).

Ao alterar `DSPACE_SERVER_URL` ou `DSPACE_UI_URL`, siga também a
[operação do servidor](../../../dspace-bca/docs/guias/operacao.md); o proxy
precisa preservar `Host` e `X-Forwarded-Proto`. SSR e `robots.txt` estão na
[referência de implantação](../../../dspace-bca/docs/referencia/implantacao.md).

## Verificação

Troque o domínio ilustrativo pelo real:

```bash
curl --fail https://repo.interno.example.org/dspace/robots.txt
curl --fail https://repo.interno.example.org/dspace/sitemap_index.xml
curl --fail https://repo.interno.example.org/dspace/sitemap_index.html
curl --fail 'https://repo.interno.example.org/dspace-server/oai/request?verb=Identify'
curl --fail 'https://repo.interno.example.org/dspace-server/oai/request?verb=ListRecords&metadataPrefix=oai_dc'
```

- [ ] URLs, contato administrativo e OAI sem erros.
- [ ] Título e metadados no HTML de uma página de item (SSR).
- [ ] Download público funciona; PDF embargado está protegido.
- [ ] GeoIP e logs do servidor sem erros.
- [ ] [Revisão da migração](migracao.md#revisão) ok.

## Backup

Banco e assetstore como conjunto consistente, mais `solr_data`, `sitemaps` e
os artefatos de cada lote (SAF, mapfiles, manifestos JSON, relatórios).
Nunca rode `docker compose down -v` em produção: apaga volumes.

## Testes

```bash
uv run python -m unittest discover -s tests -v
git diff --check
```

Mudanças no tema ou nos patches também exigem a compilação da interface pelo
workflow de `dspace-bca` (publicação via GitHub/GHCR).
