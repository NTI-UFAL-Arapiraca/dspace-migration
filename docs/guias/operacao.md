# Operação

Tarefas recorrentes sobre os dados migrados, depois da [migração](migracao.md).
Operação do servidor (atualizar, verificar, backup dos volumes, proxy, URLs
públicas, tema e imagem Angular) é do `dspace-bca`: veja a
[operação do servidor](../../../dspace-bca/docs/guias/operacao.md) e a
[referência de implantação](../../../dspace-bca/docs/referencia/implantacao.md).

## Reindexar

Após alterar vínculos, embargos ou metadados, repita o passo
[Índices](migracao.md#6-índices) da migração (Discovery, OAI e sitemaps).
Ao alterar `DSPACE_SERVER_URL` ou `DSPACE_UI_URL`, atualize também o `.env`
desta migração e siga a operação do servidor.

## Verificação dos dados migrados

A verificação pública do servidor (robots, sitemaps, OAI `Identify`, SSR,
GeoIP) está na
[operação do `dspace-bca`](../../../dspace-bca/docs/guias/operacao.md#verificação).
Para o lote migrado, confira também:

```bash
curl --fail 'https://repo.interno.example.org/dspace-server/oai/request?verb=ListRecords&metadataPrefix=oai_dc'
```

- [ ] OAI lista os itens importados sem erros.
- [ ] Download público funciona; PDF embargado está protegido.
- [ ] [Revisão da migração](migracao.md#revisão) ok.

## Backup

O backup dos volumes do servidor (banco e assetstore como conjunto
consistente, `solr_data`, `sitemaps`) está na
[operação do `dspace-bca`](../../../dspace-bca/docs/guias/operacao.md#backup).
Aqui ficam os artefatos de cada lote, que permitem retomar a migração: SAF,
mapfiles, `people.json`, `people-map.json`, `access_policies.json`,
manifestos e relatórios (`routing_report.csv`, `pdf_extraction_issues.csv`).
Faça backup do SAF antes de uma nova importação.

## Testes

```bash
uv run python -m unittest discover -s tests -v
git diff --check
```

Mudanças no tema ou nos patches são do `dspace-bca` e exigem a compilação da
interface pelo workflow dele.
