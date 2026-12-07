SELECT
    -- ID original (essencial para eu vincular o metadado ao arquivo PDF binário depois)
    p.id AS "id_origem",

    -- Metadados básicos de identificação
    p.name AS "dc.title",
    p.titulo_abstract AS "dc.title.alternative",
    p.resumo AS "dc.description.abstract[pt]",
    p.abstract AS "dc.description.abstract[en]",
    p.ano_pub AS "dc.date.issued",
    p.data_defesa AS "local.date.defense",
    p.numero_paginas AS "dc.format.extent",

    -- Observações públicas do legado
    p.observacoes AS "dc.description.note",

    -- Controle Crítico de Acesso (Crucial para eu configurar o bloqueio automatizado do PDF)
    p.data_limite_embargo AS "data_limite_embargo",
    p.autorizar_publicacao AS "autorizar_publicacao",
    -- Há anexos, mas nenhum marcado para exibição no site legado
    EXISTS (
        SELECT 1 FROM ud_biblioteca_anexo a WHERE a.publicacao_id = p.id
    ) AND NOT EXISTS (
        SELECT 1 FROM ud_biblioteca_anexo a WHERE a.publicacao_id = p.id AND a.exibir_pdf
    ) AS "somente_anexos_ocultos",

    -- Metadados de estrutura acadêmica (1:N)
    t.name AS "dc.type",
    c.name AS "local.course.name",
    camp.name AS "local.campus.name",
    -- Nome cru do curso para roteamento (NÃO incluído no dublin_core.xml)
    c.name AS "curso_nome",

    -- Identidade bibliográfica: preserva tabela, ID, nomes e papel.
    jsonb_build_object(
        'dc.contributor.author', COALESCE((
            SELECT jsonb_agg(jsonb_build_object(
                'source', 'ud_biblioteca_publicacao_autor', 'id', aut.id,
                'given_name', aut.name, 'family_name', aut.ultimo_nome,
                'email', aut.contato
            ) ORDER BY aut.ultimo_nome, aut.name, aut.id)
            FROM ud_biblioteca_publicacao_autores pa
            JOIN ud_biblioteca_publicacao_autor aut ON aut.id = pa.autor_id
            WHERE pa.pub_id = p.id
        ), '[]'::jsonb),
        'dc.contributor.advisor', COALESCE((
            SELECT jsonb_agg(jsonb_build_object(
                'source', 'ud_biblioteca_publicacao_orientador', 'id', ori.id,
                'given_name', ori.name, 'family_name', ori.ultimo_nome,
                'email', ori.contato, 'lattes', ori.lattes,
                'degree', (SELECT tit.name FROM ud_biblioteca_orientador_titulacao tit WHERE tit.id = ori.titulacao_id)
            ) ORDER BY ori.ultimo_nome, ori.name, ori.id)
            FROM publicacao_orientador_rel por
            JOIN ud_biblioteca_publicacao_orientador ori ON ori.id = por.ud_biblioteca_publicacao_orientador_id
            WHERE por.ud_biblioteca_publicacao_id = p.id
        ), '[]'::jsonb),
        'dc.contributor.coadvisor', COALESCE((
            SELECT jsonb_agg(jsonb_build_object(
                'source', 'ud_biblioteca_publicacao_orientador', 'id', coori.id,
                'given_name', coori.name, 'family_name', coori.ultimo_nome,
                'email', coori.contato, 'lattes', coori.lattes,
                'degree', (SELECT tit.name FROM ud_biblioteca_orientador_titulacao tit WHERE tit.id = coori.titulacao_id)
            ) ORDER BY coori.ultimo_nome, coori.name, coori.id)
            FROM publicacao_coorientador_rel pco
            JOIN ud_biblioteca_publicacao_orientador coori ON coori.id = pco.ud_biblioteca_publicacao_orientador_id
            WHERE pco.ud_biblioteca_publicacao_id = p.id
        ), '[]'::jsonb),
        'dc.contributor.referee', COALESCE((
            SELECT jsonb_agg(jsonb_build_object(
                'source', 'ud_biblioteca_publicacao_orientador', 'id', banca.id,
                'given_name', banca.name, 'family_name', banca.ultimo_nome,
                'email', banca.contato, 'lattes', banca.lattes,
                'degree', (SELECT tit.name FROM ud_biblioteca_orientador_titulacao tit WHERE tit.id = banca.titulacao_id)
            ) ORDER BY banca.ultimo_nome, banca.name, banca.id)
            FROM publicacao_membro_banca_rel pmb
            JOIN ud_biblioteca_publicacao_orientador banca ON banca.id = pmb.ud_biblioteca_publicacao_orientador_id
            WHERE pmb.ud_biblioteca_publicacao_id = p.id
        ), '[]'::jsonb)
    ) AS "pessoas",

    -- Relacionamentos Muitos-para-Muitos (N:N) agrupados com separador '||'
    (
        SELECT string_agg(CONCAT(aut.ultimo_nome, ', ', aut.name), '||')
        FROM ud_biblioteca_publicacao_autores pa
        JOIN ud_biblioteca_publicacao_autor aut ON aut.id = pa.autor_id
        WHERE pa.pub_id = p.id
    ) AS "dc.contributor.author",
    (
        SELECT string_agg(CONCAT(ori.ultimo_nome, ', ', ori.name), '||')
        FROM publicacao_orientador_rel por
        JOIN ud_biblioteca_publicacao_orientador ori ON ori.id = por.ud_biblioteca_publicacao_orientador_id
        WHERE por.ud_biblioteca_publicacao_id = p.id
    ) AS "dc.contributor.advisor",
    (
        SELECT string_agg(CONCAT(coori.ultimo_nome, ', ', coori.name), '||')
        FROM publicacao_coorientador_rel pco
        JOIN ud_biblioteca_publicacao_orientador coori ON coori.id = pco.ud_biblioteca_publicacao_orientador_id
        WHERE pco.ud_biblioteca_publicacao_id = p.id
    ) AS "dc.contributor.coadvisor",
    (
        SELECT string_agg(
            CONCAT(banca.ultimo_nome, ', ', banca.name),
            '||' ORDER BY banca.ultimo_nome, banca.name, banca.id
        )
        FROM publicacao_membro_banca_rel pmb
        JOIN ud_biblioteca_publicacao_orientador banca
          ON banca.id = pmb.ud_biblioteca_publicacao_orientador_id
        WHERE pmb.ud_biblioteca_publicacao_id = p.id
    ) AS "dc.contributor.referee",
    (
        SELECT string_agg(pc.name, '||')
        FROM publicacao_p_chave_rel pcr
        JOIN ud_biblioteca_p_chave pc ON pc.id = pcr.ud_biblioteca_p_chave_id
        WHERE pcr.ud_biblioteca_publicacao_id = p.id
    ) AS "dc.subject",
    -- Cada vínculo CNPq é uma grande área própria, separada das palavras-chave.
    (
        SELECT string_agg(cat.name, '||' ORDER BY cat.name, cat.id)
        FROM categoria_cnpq_ids cci
        JOIN ud_biblioteca_publicacao_categoria_cnpq cat
          ON cat.id = cci.ud_biblioteca_publicacao_categoria_cnpq_id
        WHERE cci.ud_biblioteca_publicacao_id = p.id
    ) AS "local.cnpq.area"

FROM ud_biblioteca_publicacao p
LEFT JOIN ud_biblioteca_publicacao_tipo t ON t.id = p.tipo_id
LEFT JOIN ud_curso c ON c.id = p.curso_id
LEFT JOIN ud_campus camp ON camp.id = p.campus_id

-- Removi o filtro restrito do WHERE para garantir que capturemos TODOS os registros.
-- Eu farei a triagem programática com base nas colunas "autorizar_publicacao" e "data_limite_embargo".
WHERE p.name IS NOT NULL
ORDER BY p.id;
