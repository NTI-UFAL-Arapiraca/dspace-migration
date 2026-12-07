# Mapeamento Efetivo dos Dados Migrados

Este documento descreve o que o pipeline realmente migra hoje. As fontes de verdade técnicas são `sql/extract_metadata.sql` e os módulos em `src/dspace_migration/`.

O fluxo parte do banco PostgreSQL legado `biblioteca`, gera um pacote SAF e importa os itens no DSpace. Alguns dados não viram metadados Dublin Core: eles são usados para roteamento, controle de acesso, arquivos ou estatísticas.

O cadastro dos campos customizados e suas definições está documentado em
[Metadados customizados](metadados-customizados.md), com XML versionado e
execução pelo CLI oficial do DSpace. Orientador usa um campo padrão;
`dc.publisher.place` e `dc.type.degree`, sem uso no fluxo atual, foram retirados
do cadastro.

## 1. Metadados Descritivos do Item

| Dado migrado | Origem | Destino no DSpace | Tratamento aplicado |
| --- | --- | --- | --- |
| Título principal | `ud_biblioteca_publicacao.name` | `dc.title` | Remove HTML, entidades HTML e espaços/quebras de linha excedentes. |
| Título alternativo | `ud_biblioteca_publicacao.titulo_abstract` | `dc.title.alternative` | O valor isolado `Abstract` é descartado por não representar um título. |
| Resumo em português | `ud_biblioteca_publicacao.resumo` | `dc.description.abstract`, idioma `pt` | Remove HTML e normaliza espaços e quebras de linha. O qualifier usa o idioma-base porque o filtro de metadados do DSpace 10 reduz a locale `pt_BR` para `pt`. |
| Abstract em inglês | `ud_biblioteca_publicacao.abstract` | `dc.description.abstract`, idioma `en` | Recebe a mesma limpeza. Se for idêntico ao resumo em português, a duplicata em inglês é removida. |
| Ano de publicação | `ud_biblioteca_publicacao.ano_pub` | `dc.date.issued` | Mantido com precisão de ano, sem completar mês ou dia. |
| Data de defesa | `ud_biblioteca_publicacao.data_defesa` | `local.date.defense` | Normalizada para ISO e separada do ano de publicação. |
| Número de páginas | `ud_biblioteca_publicacao.numero_paginas` | `dc.format.extent` | Migrado como texto. |
| Tipo de documento | `ud_biblioteca_publicacao.tipo_id` → `ud_biblioteca_publicacao_tipo.name` | `dc.type` | Mantém a denominação existente na base. |
| Curso | `ud_biblioteca_publicacao.curso_id` → `ud_curso.name` | `local.course.name` | Também é usado para escolher a coleção de destino; veja a seção 4. |
| Campus/departamento | `ud_biblioteca_publicacao.campus_id` → `ud_campus.name` | `local.campus.name` | Mantém a denominação existente na base. |
| Palavras-chave | relação `publicacao_p_chave_rel` → `ud_biblioteca_p_chave.name` | `dc.subject` | Cada palavra-chave vira um valor separado no XML. |
| Grande área CNPq | relação `categoria_cnpq_ids` → `ud_biblioteca_publicacao_categoria_cnpq.name` | `local.cnpq.area` | Cada associação vira um valor separado em `metadata_local.xml`, usando o nome armazenado na origem. Valores ordenados por nome e ID da categoria. |
| Idioma do documento | Valor definido pela migração | `dc.language.iso` | Todos os itens recebem `pt_BR`, indicando português do Brasil. Não existe uma coluna de idioma consultada na origem. |

## 2. Pessoas Relacionadas à Publicação

| Dado migrado | Origem e relacionamento | Destino no DSpace | Formato |
| --- | --- | --- | --- |
| Autores | `ud_biblioteca_publicacao_autores` → `ud_biblioteca_publicacao_autor` (`ultimo_nome`, `name`) | `dc.contributor.author` | `Sobrenome, Nome`; um valor por autor. |
| Orientadores | `publicacao_orientador_rel` → `ud_biblioteca_publicacao_orientador` (`ultimo_nome`, `name`) | `dc.contributor.advisor` | `Sobrenome, Nome`; um valor por orientador. |
| Coorientadores | `publicacao_coorientador_rel` → `ud_biblioteca_publicacao_orientador` (`ultimo_nome`, `name`) | `dc.contributor.coadvisor` | `Sobrenome, Nome`; um valor por coorientador. |
| Membros avaliadores da banca | `publicacao_membro_banca_rel` → `ud_biblioteca_publicacao_orientador` (`ultimo_nome`, `name`) | `dc.contributor.referee` | `Sobrenome, Nome`; um valor por avaliador. |

O SQL também exporta a coluna estruturada `pessoas`, com tabela e ID de
origem para cada participação. Ela gera o manifesto `people.json` e os
textos SAF. Após a importação, `apply-people` cria/reutiliza entidades Person
por identificador de origem e grava seus UUIDs como autoridades nos campos.
Não cria EPersons. Veja [Pessoas e vínculos](pessoas-e-vinculos.md).

## 3. Observações

O conteúdo público de `ud_biblioteca_publicacao.observacoes` vai para
`dc.description.note`. A conversão para texto conserva o conteúdo, as quebras
de parágrafo e os endereços de links. Valores vazios depois da conversão são
omitidos, inclusive quando contêm apenas marcação do editor legado. Cada
observação é importada como um valor editável pela biblioteca.

As políticas dos arquivos são determinadas pelos campos de acesso da origem
descritos na seção 6. Notas administrativas do próprio DSpace usam
`dc.description.provenance`, um campo de acesso administrativo.

## 4. Identificação e Roteamento do Item

| Dado de controle | Origem | Destino/uso |
| --- | --- | --- |
| ID da publicação | `ud_biblioteca_publicacao.id` | Nome da pasta SAF, no formato `item_<id>`; depois é relacionado ao handle do DSpace nos arquivos `mapfile.txt`. Não vira metadado Dublin Core. |
| Curso para roteamento | `ud_curso.name` | Consultado em `dspace-organization/map.json` para escolher `saf_bundle/<polo>/<coleção>/item_<id>`. |
| Curso sem mapeamento | `ud_curso.name` sem correspondência no `map.json` | Item colocado em `saf_bundle/_unmapped/` e registrado em `routing_report.csv`. |

O programa de pós-graduação e o código CAPES são cadastrados nas coleções
com correspondência confirmada, conforme a configuração em
`dspace-organization/communities.json`. Esses campos ficam fora do SAF de itens.

A hierarquia de comunidades e coleções é definida em `dspace-organization/communities.json`. Portanto, o nome do curso na origem não é usado diretamente como nome de coleção sem antes passar pelo mapeamento.

## 5. Arquivos e Bitstreams

| Dado migrado | Origem | Destino no DSpace | Tratamento aplicado |
| --- | --- | --- | --- |
| Vínculo do anexo com o item | `ud_biblioteca_anexo.publicacao_id` | Bitstream do item correspondente no bundle `ORIGINAL` | O ID localiza a pasta `item_<id>` gerada anteriormente. |
| Nome do arquivo | `ud_biblioteca_anexo.name` | Nome do bitstream e entrada no arquivo SAF `contents` | Caracteres inválidos são substituídos; nomes repetidos recebem o ID do anexo. Documentos administrativos recebem nome neutro. |
| Conteúdo binário | `ud_biblioteca_anexo.arquivo` | Arquivo físico/bitstream | Decodifica `bytea`, hexadecimal ou Base64. PDFs de trabalhos são convertidos para PDF/A-2 com Ghostscript; se a conversão falhar, o original é preservado e a falha é registrada. Documentos administrativos não são convertidos. |
| Indicador de exibição | `ud_biblioteca_anexo.exibir_pdf` | Seleção do anexo | Separa trabalhos (bundle `ORIGINAL`) de documentos administrativos (bundle restrito `ADMINISTRATIVE`). Veja [Arquivos e acesso](extracao-saf.md#arquivos-e-acesso). |
| ID do anexo | `ud_biblioteca_anexo.id` | Controle interno da migração | Usado para diferenciar nomes e registrar ocorrências em `pdf_extraction_issues.csv`; não vira metadado. |

Arquivos não PDF também são preservados quando são selecionados para a migração. Publicações com mais de um anexo geram várias linhas em `contents`.

## 6. Embargos e Restrições de Acesso

O item e seus metadados continuam no DSpace; a restrição é aplicada aos bitstreams para impedir o download do documento.

| Controle na origem | Interpretação | Destino/efeito no DSpace |
| --- | --- | --- |
| Publicação autorizada, com `data_limite_embargo` futura | Embargo ativo até a data informada | O `contents` do SAF restringe inicialmente o arquivo ao grupo `Administrator`. Após a importação, é criada uma Resource Policy `READ` para `Anonymous`, com `startDate` igual à data de liberação. |
| Publicação autorizada, com `data_limite_embargo` igual ou anterior à data da extração | Embargo encerrado | O bitstream é importado com o acesso normal da coleção. |
| `data_limite_embargo` preenchida, mas inválida | Erro de dado que não pode liberar o arquivo com segurança | O bitstream permanece restrito, sem liberação automática. |
| `autorizar_publicacao = false`, com qualquer data ou sem data | Restrição até a biblioteca liberar; a data é só a previsão registrada no legado | O bitstream fica acessível apenas para administradores, sem liberação automática. |
| Há anexos, mas nenhum com `exibir_pdf = true` | O site legado não exibe o trabalho | O bitstream fica acessível apenas para administradores, até a biblioteca revisar. |

A data de liberação vem da coluna `ud_biblioteca_publicacao.data_limite_embargo`.
As observações são tratadas como metadados. `sync-legacy-access` consulta o
site para atualizar as restrições sem data e conserva os embargos com data
agendada no manifesto.

As decisões de acesso dependem exclusivamente dessas colunas e da conferência no site, e são registradas no manifesto técnico `saf_bundle/access_policies.json`. O comando `apply-embargoes` usa esse manifesto e os `mapfile.txt` para configurar as datas diretamente no DSpace e retirar o acesso público de itens restritos importados antes. Não é gerado um CSV separado de itens embargados. Se essa etapa falhar, o arquivo permanece privado.

## 7. Estatísticas de Visualização

| Dado migrado | Origem | Destino no DSpace | Tratamento aplicado |
| --- | --- | --- | --- |
| Total histórico de visualizações | `ud_biblioteca_publicacao.visualizacoes` | Core `statistics` do Solr | Para valores maiores que zero, o pipeline gera a mesma quantidade de eventos de visualização associados ao UUID do item. |
| Ano de referência | `ud_biblioteca_publicacao.ano_pub` | Data dos eventos sintéticos no Solr | Os eventos são distribuídos uniformemente entre janeiro do ano de publicação e a data da migração. Sem ano, usa-se uma janela de cinco anos. O mesmo ano também é gravado em `dc.date.issued`. |

Esses eventos preservam a contagem total, mas não representam as datas, IPs ou sessões reais das visualizações ocorridas no sistema antigo.

## 8. Campos que Não São Migrados pelo Fluxo Atual

Os campos abaixo apareciam em versões anteriores deste documento como desejáveis, mas não possuem extração ou mapeamento implementado no pipeline atual:

- data de submissão (`dc.date.submitted`), reservada ao preenchimento interno pelo DSpace;
- grau acadêmico (`dc.type.degree`);
- instituição e local de defesa (`dc.publisher` e `dc.publisher.place`);
- DOI estruturado (`dc.identifier.doi`);
- nome do periódico (`dc.relation.ispartof`);
- URL estruturada da publicação original (`dc.identifier.uri`).

DOIs, URLs e nomes de periódicos presentes nas observações permanecem no texto de `dc.description.note`.

## 9. Arquivos de Saída e Auditoria

| Arquivo | Finalidade |
| --- | --- |
| `saf_bundle/**/item_<id>/dublin_core.xml` e `saf_bundle/**/item_<id>/metadata_local.xml` | Metadados Dublin Core e do esquema `local` importados no item. |
| `saf_bundle/**/item_<id>/contents` | Lista dos bitstreams e, quando necessário, sua restrição inicial. |
| `saf_bundle/access_policies.json` | Manifesto de embargos e restrições por ID de origem. |
| `routing_report.csv` | Curso, coleção de destino e itens sem mapeamento. |
| `pdf_extraction_issues.csv` | Anomalias de binário, nome, gravação ou conversão PDF/A, e anexos sem `exibir_pdf=true` migrados ou a revisar. |
| `saf_bundle/people.json` | Pessoas e participações por ID de origem e papel. |
| `saf_bundle/people-map.json` | UUIDs de pessoas e destino da aplicação. |
| `saf_bundle/**/metadata_local.xml` | Curso e campus no esquema local. |
| `mapfile.txt` em cada coleção | Relação entre `item_<id>` e handle gerada pelo importador do DSpace. |
