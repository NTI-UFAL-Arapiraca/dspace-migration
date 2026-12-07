# Operação

Tarefas recorrentes sobre os dados migrados, depois da [migração](migracao.md).
Operação do servidor (atualizar, verificar, backup dos volumes, proxy, URLs
públicas, tema e imagem Angular) é do `dspace-bca`: veja a
[operação do servidor](../../../dspace-bca/docs/guias/operacao.md) e a
[referência de implantação](../../../dspace-bca/docs/referencia/implantacao.md).

## Reindexar

Após alterar vínculos, embargos ou metadados, repita o passo
[Índices](migracao.md#6-índices) da migração (Discovery, OAI e sitemaps).
Ao alterar o prefixo público do backend, atualize `DSPACE_API_URL` no `.env`
desta migração e siga a
[operação do servidor](../../../dspace-bca/docs/guias/operacao.md#trocar-o-prefixo-público-do-backend).

## Verificação dos dados migrados

Use a [revisão do lote](migracao.md#revisão) e a
[verificação do DSpace](../../../dspace-bca/docs/guias/operacao.md#verificação).
Para verificar a coleta de registros, escolha o comando do ambiente:

```bash
# Local
curl --fail 'http://localhost:8080/server/oai/request?verb=ListRecords&metadataPrefix=oai_dc'
# Produção, com o domínio do destino
curl --fail 'https://repo.interno.example.org/repositorio-server/oai/request?verb=ListRecords&metadataPrefix=oai_dc'
```

## Backup

O backup dos volumes do servidor (banco e assetstore como conjunto
consistente, `solr_data`, `sitemaps`) está na
[operação do `dspace-bca`](../../../dspace-bca/docs/guias/operacao.md#backup).
Arquive por lote e por destino os pacotes SAF, os mapfiles, os manifestos
(`people.json`, `people-map.json`, `access_policies.json`), o mapeamento de
coleções (`collection_uuids.json`), os relatórios (`routing_report.csv`,
`pdf_extraction_issues.csv`) e o log da importação. Preserve esse conjunto
antes de gerar outro lote ou trocar de destino.

## Testes

```bash
uv run python -m unittest discover -s tests -v
git diff --check
```

Mudanças no tema ou nos patches são do `dspace-bca` e exigem a compilação da
interface pelo workflow dele.
