# Metadados escritos pela migração

Este documento descreve os campos adicionais que a **migração escreve** e o
significado de cada um. O cadastro desses campos no DSpace é responsabilidade
do `dspace-bca`, que os registra com o `registry-loader` oficial a partir de
`backend/config/registries/academic-metadata.xml`, antes da importação (veja
[Metadados e administrador](../../../dspace-bca/docs/guias/instalacao.md#metadados-e-administrador)).
Este projeto não mantém um registro próprio.

## Campos necessários

Estes dez campos são extensões dos esquemas `dc`, `local` e `person`, usadas
na extração SAF e na criação de perfis Person:

| Campo | Significado local | Origem e regra |
| --- | --- | --- |
| `local.program.name` | Programa de pós-graduação | Gravado na coleção. Nome oficial confirmado na Sucupira. |
| `local.program.capes` | Código CAPES do programa | Gravado na coleção. Código do programa, distinto do código do curso. |
| `local.course.name` | Curso ou programa | `ud_curso.name`. Guarda o curso, não o grau acadêmico. Também há roteamento por curso, mas a coleção não substitui esse valor descritivo do item. |
| `local.campus.name` | Campus de origem | `ud_campus.name`. Guarda o campus, não necessariamente departamento ou editora. |
| `local.date.defense` | Data de defesa | `ud_biblioteca_publicacao.data_defesa`, normalizada para ISO e preservada separadamente do ano de publicação. |
| `local.cnpq.area` | Grande área CNPq | Relação `categoria_cnpq_ids` → `ud_biblioteca_publicacao_categoria_cnpq.name`. Um valor por categoria, conforme o nome armazenado na origem. |
| `dc.contributor.coadvisor` | Coorientador | Relação de coorientadores. Um valor por pessoa, no formato `Sobrenome, Nome`. |
| `dc.contributor.referee` | Avaliador da banca | Relação de membros da banca. Um valor por pessoa, no formato `Sobrenome, Nome`. |
| `local.identifier.legacy` | Identidade da pessoa na origem | `odoo:TABELA:ID`; usado por `apply-people` para retomada sem duplicar pessoas. |
| `person.identifier.lattes` | Currículo Lattes | URL HTTPS canônica do currículo; extraída do cadastro de orientadores. |
| `local.person.degree` | Titulação da pessoa | Rótulo original de `ud_biblioteca_orientador_titulacao.name`; não representa cargo. |
| `dc.description.note` | Observações públicas do trabalho | O conteúdo público de `observacoes` é preservado em um único valor editável, com HTML convertido em texto. |

Novos SAFs escrevem curso, campus, data de defesa e grandes áreas CNPq em
`metadata_local.xml`; `dublin_core.xml` permanece no esquema `dc`. Lotes
importados com os campos `dc.description.degree` (curso) e
`dc.publisher.department` (campus) são convertidos por `apply-people`, sem
excluir definições do registro. Veja [Pessoas e vínculos](pessoas-e-vinculos.md).

`dc.contributor.advisor` já existe no registro padrão do DSpace 10.1 e não
precisa ser recriado. Títulos, autores, resumos, assuntos, datas e outros
campos padrão continuam sendo usados. O mapeamento completo está em
[Campos migrados](campos-migrados.md).

## Limites

Cadastrar um campo permite armazenar seus valores; não cria automaticamente
um controle no formulário de submissão, uma seção na página do item, uma
faceta de busca ou um mapeamento OAI-PMH. Essas configurações pertencem ao
`dspace-bca` ([modelo acadêmico](../../../dspace-bca/docs/referencia/modelo-academico.md))
e são verificadas lá. A presença de texto sobre embargo em um campo também
não impõe restrições de acesso: estas são aplicadas por políticas nos
bitstreams.
