# Extração e formato SAF

As consultas de metadados e anexos usam o PostgreSQL legado. A extração
produz arquivos locais; o DSpace é acessado nas etapas seguintes.

## Metadados

O comando `extract-metadata` é responsável por:
- Conectar ao banco de dados PostgreSQL.
- Executar a consulta presente em `sql/extract_metadata.sql`.
- Limpar tags HTML dos textos.
- Preservar `ano_pub` como ano em `dc.date.issued` e normalizar `data_defesa` em `local.date.defense`.
- **Rotear cada publicação** para a coleção correta com base no mapeamento de cursos (`dspace-organization/map.json`).
- Criar a estrutura de diretórios do pacote SAF **hierárquica por polo e coleção**: `saf_bundle/<polo>/<coleção>/item_[id]/`.
- Gerar o arquivo `dublin_core.xml` para cada item com base nos metadados extraídos.
- Preencher `dc.language.iso` com `pt_BR` em todos os itens.
- Identificar embargos ativos pela coluna `data_limite_embargo` e restrições sem prazo.
- Gerar `access_policies.json` na raiz do bundle para conservar as datas de liberação.


Curso, campus, data de defesa e grandes áreas CNPq ficam em
`metadata_local.xml`; os campos `dc` ficam em `dublin_core.xml`. O ano de
publicação mantém a precisão original em `dc.date.issued`. Cada categoria CNPq
vinculada vira um valor `local.cnpq.area`, mantendo o valor de origem. O
manifesto `people.json` conserva identidades e papéis.
`dc.language.iso` usa `pt_BR`; os resumos usam qualifiers `pt` e `en`.

## Arquivos e acesso

`extract-pdfs` busca os anexos vinculados às publicações do SAF por
`ud_biblioteca_anexo.publicacao_id`, em lotes definidos por `BATCH_SIZE`.
O comando converte PDFs com Ghostscript e atualiza o arquivo `contents`.
Anexos sem vínculo exigem revisão na origem para identificar o item de
destino. Anexos vinculados com binário nulo ou vazio aparecem como
`NULL_BINARY` em `pdf_extraction_issues.csv`.

No legado, um anexo só aparece quando `autorizar_publicacao` e `exibir_pdf`
são verdadeiros. `exibir_pdf=false` marca principalmente documentos
administrativos (termo de autorização, ata, ficha de avaliação), com dados
pessoais e assinaturas. A extração classifica cada anexo vinculado ao SAF.

1. havendo anexos com `exibir_pdf=true`, eles são os trabalhos;
2. sem nenhum, são trabalhos os arquivos cujo nome corresponde ao título
   (`HIDDEN_WORK_MIGRATED` no relatório), restritos se o site legado não os exibe;
3. os demais são administrativos. Vão para o bundle `ADMINISTRATIVE`, lido só
   por administradores, com os bytes originais (PDF/A invalidaria assinaturas)
   e nome neutro: `termo-de-autorizacao-<id do anexo>.pdf`, `ata-…`,
   `ficha-de-avaliacao-…`, `folha-de-aprovacao-…` ou `anexo-…`.

Uma publicação só com anexos administrativos aparece no relatório como
`HIDDEN_ATTACHMENT_NOT_MATCHED`. O caso típico é um cadastro "Em inclusão",
ainda só com o termo de autorização no dump.

Embargos futuros e restrições entram com leitura somente por Administrator.
`autorizar_publicacao=false` é sempre restrição, mesmo com a data de embargo
vencida: como no legado, a biblioteca libera cada trabalho manualmente.
`access_policies.json` conserva as datas para liberação posterior. Uma data
igual ou anterior à extração é considerada vencida. A nota de restrição em
metadados não substitui a política do bitstream.

Itens sem curso do Campus Arapiraca vão para `Arapiraca/Outros/Documentos (BSCA)`.
Cursos desconhecidos e itens sem curso de outros campi ficam em `_unmapped/` e
em `routing_report.csv` para revisão.
Barras nos nomes de coleção viram `%2F` apenas nos diretórios SAF.
Os diretórios dos itens são localizados recursivamente.

## Estrutura gerada


Ao final desta etapa, você terá um diretório `saf_bundle/` (ou o nome configurado no `.env`) com a seguinte estrutura hierárquica:

```
saf_bundle/
├── people.json
├── access_policies.json
├── Arapiraca/
│   ├── Administração/
│   │   ├── item_123/
│   │   │   ├── dublin_core.xml
│   │   │   ├── metadata_local.xml
│   │   │   ├── contents
│   │   │   └── tcc_fulano.pdf
│   │   └── item_456/
│   │       └── ...
│   ├── Ciência da Computação/
│   │   └── ...
│   └── Outros/
│       └── Documentos (BSCA)/
│           └── ...
├── Penedo/
│   └── ...
├── Viçosa/
│   └── ...
├── Palmeira dos Índios/
│   └── ...
└── _unmapped/
    └── item_999/
        └── ...
```

Os comandos estão na [migração em produção](../guias/migracao.md#produção).

## Processamento de mídia no destino

A importação SAF não gera miniaturas automaticamente. `filter-media` pode
produzir thumbnails e texto indexável depois da aplicação dos embargos.
A opção `-v` detalha os arquivos; `-f` reprocessa os existentes; `-p` seleciona
um filtro, como `ImageMagick PDF Thumbnail`, quando configurado no DSpace.
