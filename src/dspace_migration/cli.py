import sys
import argparse
import subprocess
from pathlib import Path
from dspace_migration.metadata import process_data
from dspace_migration.people import apply_people
from dspace_migration.pdfs import extract_pdfs
from dspace_migration.embargoes import apply_embargoes
from dspace_migration.legacy_access import sync_legacy_access
from dspace_migration.administrative_files import apply_administrative_files
from dspace_migration.organization import apply_graduate_programs, setup_dspace, generate_import_script
from dspace_migration.statistics import inject_statistics


def check_and_report_issues():
    """Verifica e exibe alertas caso existam relatórios de anomalias/erros gerados."""
    issues_csv = Path("pdf_extraction_issues.csv")
    routing_csv = Path("routing_report.csv")

    has_alerts = False

    print()
    print("======================================================================")
    print("                RELATÓRIO AUDITORIA FINAL DA MIGRAÇÃO                 ")
    print("======================================================================")

    if routing_csv.exists():
        lines = routing_csv.read_text(encoding="utf-8").splitlines()
        unmapped = sum(1 for line in lines if ",UNMAPPED" in line)
        if unmapped > 0:
            has_alerts = True
            print(f"\n  ⚠️  Publicações sem mapeamento de curso: {unmapped}")
            print(f"     ➔ Consulte o relatório: {routing_csv.resolve()}")

    if issues_csv.exists():
        lines = issues_csv.read_text(encoding="utf-8").splitlines()
        count = max(0, len(lines) - 1)
        if count > 0:
            has_alerts = True
            print(f"\n  ⚠️  ALERTAS/ANOMALIAS DE PDFS DETECTADOS: {count} registro(s)")
            print(f"     ➔ Consulte o relatório detalhado em: {issues_csv.resolve()}")

    if not has_alerts:
        print("  ✔ Nenhum erro crítico detectado.")

    print("======================================================================")


def run_extract_metadata():
    """CLI command to extract metadata and build SAF structure."""
    parser = argparse.ArgumentParser(description="Extrai metadados e gera pacotes SAF.")
    parser.add_argument("--limit", type=int, default=None, help="Limita o número de itens processados (para testes)")
    
    # We use parse_known_args in case this is called from migrate_all or other contexts with extra args
    args, _ = parser.parse_known_args()

    print("=== [1/2] Extraindo Metadados e Gerando SAF ===")
    try:
        process_data(limit=args.limit)
    except Exception as e:
        print(f"✘ Erro fatal na extração de metadados: {e}", file=sys.stderr)
        sys.exit(1)


def run_extract_pdfs():
    """CLI command to extract binary PDF files into SAF directories."""
    parser = argparse.ArgumentParser(description="Extrai arquivos PDF binários.")
    parser.add_argument("--limit", type=int, default=None, help="Limita o número de itens processados (para testes)")
    
    # We use parse_known_args in case this is called from migrate_all or other contexts with extra args
    args, _ = parser.parse_known_args()

    print("=== [2/2] Extraindo Arquivos PDF Binários ===")
    try:
        extract_pdfs(limit=args.limit)
    except Exception as e:
        print(f"✘ Erro fatal na extração de PDFs: {e}", file=sys.stderr)
        sys.exit(1)


def run_setup_dspace():
    """CLI command to create community/collection hierarchy in DSpace via REST API."""
    print("=== Configurando Hierarquia de Comunidades/Coleções no DSpace ===")
    try:
        result = setup_dspace()
        if result:
            print(f"✔ {len(result)} coleções processadas. UUIDs salvos em collection_uuids.json")
        else:
            print("✘ Nenhuma coleção processada. Verifique os logs.", file=sys.stderr)
            sys.exit(1)
    except Exception as e:
        print(f"✘ Erro fatal ao configurar DSpace: {e}", file=sys.stderr)
        sys.exit(1)


def run_generate_import_script():
    """CLI command to generate per-collection import shell script."""
    print("=== Gerando Script de Importação por Coleção ===")
    try:
        generate_import_script()
        print("✔ Script import_all.sh gerado com sucesso.")
    except Exception as e:
        print(f"✘ Erro fatal ao gerar script: {e}", file=sys.stderr)
        sys.exit(1)


def run_apply_embargoes():
    """CLI command to apply embargo release dates after the SAF import."""
    parser = argparse.ArgumentParser(
        description="Aplica no DSpace os embargos e retira o acesso público dos arquivos restritos."
    )
    parser.add_argument(
        "--saf-bundle-dir",
        default=None,
        help="Caminho para o SAF bundle (default: SAF_BUNDLE_DIR do .env)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Não altera o DSpace")
    args, _ = parser.parse_known_args()

    print("=== Aplicando Embargos no DSpace ===")
    try:
        result = apply_embargoes(
            saf_bundle_dir=args.saf_bundle_dir,
            dry_run=args.dry_run,
        )
        print(
            f"✔ {result.items} item(ns) protegido(s), "
            f"{result.bitstreams} bitstream(s) embargado(s) verificado(s), "
            f"{result.closed} acesso(s) público(s) {'a retirar' if args.dry_run else 'retirado(s)'}."
        )
    except Exception as e:
        print(f"✘ Erro fatal ao aplicar embargos: {e}", file=sys.stderr)
        sys.exit(1)


def run_sync_legacy_access():
    """Sincroniza as restrições sem data com o site legado."""
    parser = argparse.ArgumentParser(
        description="Confere as restrições sem data antes de extract-pdfs e preserva os embargos."
    )
    parser.add_argument("--saf-bundle-dir", default=None, help="Padrão: SAF_BUNDLE_DIR do .env")
    parser.add_argument("--legacy-url", default=None, help="Padrão: LEGACY_SITE_URL ou o site da UFAL Arapiraca")
    parser.add_argument("--dry-run", action="store_true", help="Consulta o site sem alterar o manifesto")
    args = parser.parse_args()
    try:
        result = sync_legacy_access(args.saf_bundle_dir, args.legacy_url, dry_run=args.dry_run)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Falha ao conferir o site legado; manifesto inalterado: {exc}\n")
    print(f"{result.checked} publicação(ões) conferida(s): "
          f"{result.released} liberada(s) e {result.closed} restrita(s).")
    print(f"{result.embargoes_preserved} embargo(s) com data preservada.")


def run_apply_administrative_files():
    """Envia e confere os documentos administrativos dos itens importados."""
    parser = argparse.ArgumentParser(
        description="Completa o bundle administrativo dos itens e confere que só administradores o leem."
    )
    parser.add_argument("--saf-bundle-dir", default=None, help="Padrão: SAF_BUNDLE_DIR do .env")
    parser.add_argument("--api-url", default=None, help="Padrão: DSPACE_API_URL do .env")
    parser.add_argument("--item", action="append", type=int, default=[], metavar="ID",
                        help="Processa só esta publicação; pode repetir")
    parser.add_argument("--dry-run", action="store_true", help="Não altera o DSpace")
    args = parser.parse_args()
    try:
        result = apply_administrative_files(
            args.saf_bundle_dir, args.api_url, item_ids=args.item, dry_run=args.dry_run
        )
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"Falha nos documentos administrativos: {exc}\n")
    action = "a enviar" if args.dry_run else "enviados"
    print(f"{result.items} item(ns): {result.uploaded} arquivo(s) {action}, "
          f"{result.unchanged} já presentes, {result.without_handle} item(ns) sem handle.")


def run_apply_graduate_programs():
    """Preenche os programas confirmados nas coleções existentes."""
    parser = argparse.ArgumentParser(description="Preenche programa de pós-graduação e código CAPES nas coleções.")
    parser.add_argument("--api-url", help="API do destino (padrão: DSPACE_API_URL)")
    parser.add_argument("--apply", action="store_true", help="Grava os valores; por padrão só simula")
    args = parser.parse_args()
    try:
        result = apply_graduate_programs(api_url=args.api_url, dry_run=not args.apply)
    except (RuntimeError, ValueError) as exc:
        parser.exit(1, f"Falha ao preencher programas: {exc}\n")
    action = "preenchidas" if args.apply else "a preencher"
    print(f"{result['filled']} coleção(ões) {action}, {result['unchanged']} já completas, "
          f"{result['conflicts']} em revisão e {result['skipped']} ausentes.")


def run_apply_people():
    """Cria Person e associa participações após a importação SAF."""
    parser = argparse.ArgumentParser(description="Migra pessoas e vínculos bibliográficos, sem criar contas.")
    parser.add_argument("--saf-bundle-dir", default=None)
    parser.add_argument("--collection-uuid", default=None, help="Coleção Person; padrão: DSPACE_PERSON_COLLECTION_UUID")
    parser.add_argument("--refresh-profiles", action="store_true", help="Atualiza o manifesto de perfis a partir da origem, preservando SAF e participações")
    parser.add_argument("--exclude-item", action="append", type=int, default=[], metavar="ID", help="Ignora uma publicação do manifesto nesta execução; pode repetir")
    parser.add_argument("--dry-run", action="store_true", help="Inspeciona sem alterar o DSpace nem mapas locais")
    args, _ = parser.parse_known_args()
    try:
        result = apply_people(args.saf_bundle_dir, args.collection_uuid, dry_run=args.dry_run,
                              refresh_profiles=args.refresh_profiles, exclude_items=args.exclude_item)
        print(f"Pessoas: {result.created} novas, {result.reused} reutilizadas; "
              f"perfis existentes enriquecidos: {result.people_updated}; "
              f"trabalhos: {result.items_updated} atualizados, {result.items_unchanged} sem alterações; "
              f"campos de perfil inválidos ignorados: {result.profile_issues}.")
    except Exception as exc:
        print(f"Erro ao aplicar pessoas: {exc}", file=sys.stderr)
        sys.exit(1)


def run_inject_stats():
    """CLI command to inject historical view counts into DSpace Solr statistics core."""
    parser = argparse.ArgumentParser(
        description="Injeta contagens de visualizações do banco de origem no Solr do DSpace."
    )
    parser.add_argument(
        "--saf-bundle-dir",
        default=None,
        help="Caminho para o SAF bundle (default: SAF_BUNDLE_DIR do .env)",
    )
    parser.add_argument(
        "--solr-url",
        default=None,
        help="URL base do Solr (default: SOLR_URL do .env, ex: http://localhost:8983/solr)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simula o processo sem enviar dados ao Solr",
    )
    args, _ = parser.parse_known_args()

    print("=== Injetando Estatísticas de Visualizações no DSpace ===")
    try:
        inject_statistics(
            saf_bundle_dir=args.saf_bundle_dir,
            solr_url=args.solr_url,
            dry_run=args.dry_run,
        )
    except FileNotFoundError as e:
        print(f"✘ Erro: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"✘ Erro fatal ao injetar estatísticas: {e}", file=sys.stderr)
        sys.exit(1)


def rebuild_oai_index(docker_container: str = "dspace") -> None:
    """Clear and rebuild the OAI Solr index using the running DSpace backend."""
    command = [
        "docker",
        "exec",
        docker_container,
        "/dspace/bin/dspace",
        "oai",
        "import",
        "-c",
    ]
    print(f"  → {' '.join(command)}")
    subprocess.run(command, check=True)


def run_rebuild_oai():
    """CLI command to rebuild the DSpace OAI-PMH index."""
    parser = argparse.ArgumentParser(
        description="Limpa e reconstrói o índice OAI-PMH do DSpace."
    )
    parser.add_argument(
        "--docker-container",
        default="dspace",
        help="Nome do container Docker do DSpace (default: dspace)",
    )
    args, _ = parser.parse_known_args()

    print("=== Reconstruindo Índice OAI-PMH do DSpace ===")
    try:
        rebuild_oai_index(args.docker_container)
        print("✔ Índice OAI-PMH reconstruído.")
    except subprocess.CalledProcessError as e:
        print(
            f"✘ Erro ao reconstruir o índice OAI (exit code {e.returncode}).",
            file=sys.stderr,
        )
        sys.exit(1)
    except FileNotFoundError:
        print(
            "✘ Comando 'docker' não encontrado. Verifique se o Docker está instalado.",
            file=sys.stderr,
        )
        sys.exit(1)


def generate_sitemaps(docker_container: str = "dspace") -> None:
    """Generate XML and HTML sitemaps using the running DSpace backend."""
    command = [
        "docker",
        "exec",
        docker_container,
        "/dspace/bin/dspace",
        "generate-sitemaps",
    ]
    print(f"  → {' '.join(command)}")
    subprocess.run(command, check=True)


def run_generate_sitemaps():
    """CLI command to regenerate the public DSpace sitemaps."""
    parser = argparse.ArgumentParser(
        description="Gera os sitemaps XML e HTML do DSpace."
    )
    parser.add_argument(
        "--docker-container",
        default="dspace",
        help="Nome do container Docker do DSpace (default: dspace)",
    )
    args, _ = parser.parse_known_args()

    print("=== Gerando Sitemaps do DSpace ===")
    try:
        generate_sitemaps(args.docker_container)
        print("✔ Sitemaps XML e HTML gerados.")
    except subprocess.CalledProcessError as e:
        print(
            f"✘ Erro ao gerar sitemaps (exit code {e.returncode}).",
            file=sys.stderr,
        )
        sys.exit(1)
    except FileNotFoundError:
        print(
            "✘ Comando 'docker' não encontrado. Verifique se o Docker está instalado.",
            file=sys.stderr,
        )
        sys.exit(1)


def migrate_all():
    """CLI command to run the full end-to-end migration pipeline."""
    parser = argparse.ArgumentParser(description="Pipeline completo de migração para o DSpace.")
    parser.add_argument(
        "--skip-docker",
        action="store_true",
        help="Pula a etapa de importação SAF no Docker (útil se já foi importado)",
    )
    parser.add_argument(
        "--skip-stats",
        action="store_true",
        help="Pula a injeção de estatísticas no Solr",
    )
    parser.add_argument(
        "--skip-oai",
        action="store_true",
        help="Pula a reconstrução do índice OAI-PMH",
    )
    parser.add_argument(
        "--skip-sitemaps",
        action="store_true",
        help="Pula a geração dos sitemaps XML e HTML",
    )
    parser.add_argument(
        "--docker-container",
        default="dspace",
        help="Nome do container Docker do DSpace (default: dspace)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limita o número de itens processados nas etapas de extração (para testes)",
    )
    parser.add_argument("--skip-people", action="store_true", help="Adia a criação de pessoas e vínculos")
    args, _ = parser.parse_known_args()

    total_steps = (
        5
        + int(not args.skip_people)
        + int(not args.skip_docker)
        + int(not args.skip_stats)
        + int(not args.skip_oai)
        + int(not args.skip_sitemaps)
    )
    step = 1

    print("══════════════════════════════════════════════════")
    print("       Pipeline Completo de Migração DSpace       ")
    print("══════════════════════════════════════════════════")

    # ── Etapa 1: Metadados + SAF ──────────────────────────────────────────────
    print(f"\n[{step}/{total_steps}] Extraindo metadados e gerando SAF...")
    step += 1
    try:
        process_data(limit=args.limit)
    except Exception as e:
        print(f"✘ Erro fatal na extração de metadados: {e}", file=sys.stderr)
        sys.exit(1)

    # ── Etapa 2: PDFs ────────────────────────────────────────────────────────
    print(f"\n[{step}/{total_steps}] Extraindo arquivos PDF...")
    step += 1
    try:
        extract_pdfs(limit=args.limit)
    except Exception as e:
        print(f"✘ Erro fatal na extração de PDFs: {e}", file=sys.stderr)
        sys.exit(1)

    # ── Etapa 3: Hierarquia DSpace ────────────────────────────────────────────
    print(f"\n[{step}/{total_steps}] Configurando hierarquia de comunidades/coleções no DSpace...")
    step += 1
    try:
        result = setup_dspace()
        if not result:
            print("✘ Falha ao configurar hierarquia DSpace.", file=sys.stderr)
            sys.exit(1)
        print(f"  ✔ {len(result)} coleções processadas.")
    except Exception as e:
        print(f"✘ Erro fatal ao configurar DSpace: {e}", file=sys.stderr)
        sys.exit(1)

    # ── Etapa 4: Gerar script de importação ──────────────────────────────────
    print(f"\n[{step}/{total_steps}] Gerando script de importação (import_all.sh)...")
    step += 1
    try:
        generate_import_script()
        print("  ✔ import_all.sh gerado.")
    except Exception as e:
        print(f"✘ Erro fatal ao gerar script de importação: {e}", file=sys.stderr)
        sys.exit(1)

    # ── Etapa 5: Importação SAF no Docker ────────────────────────────────────
    if not args.skip_docker:
        container = args.docker_container
        print(f"\n[{step}/{total_steps}] Executando importação SAF no container '{container}'...")
        step += 1
        try:
            # Copia o script para dentro do container
            cp_cmd = ["docker", "cp", "import_all.sh", f"{container}:/dspace/import_all.sh"]
            print(f"  → docker cp import_all.sh {container}:/dspace/import_all.sh")
            subprocess.run(cp_cmd, check=True)

            # Executa o script dentro do container (streaming de output)
            exec_cmd = ["docker", "exec", container, "bash", "/dspace/import_all.sh"]
            print(f"  → docker exec {container} bash /dspace/import_all.sh\n")
            subprocess.run(exec_cmd, check=True)
            print("  ✔ Importação SAF concluída.")
        except subprocess.CalledProcessError as e:
            print(f"✘ Erro durante a importação no Docker (exit code {e.returncode}).", file=sys.stderr)
            print("  Verifique se o container está rodando e o volume do SAF bundle está montado.", file=sys.stderr)
            sys.exit(1)
        except FileNotFoundError:
            print("✘ Comando 'docker' não encontrado. Verifique se o Docker está instalado.", file=sys.stderr)
            sys.exit(1)
    else:
        print("\nImportação SAF no Docker: PULADA (--skip-docker)")

    # ── Aplicar datas de liberação dos embargos ────────────────────────
    print(f"\n[{step}/{total_steps}] Aplicando políticas de embargo no DSpace...")
    step += 1
    try:
        result = apply_embargoes()
        print(
            f"  ✔ {result.items} item(ns) embargado(s), "
            f"{result.bitstreams} bitstream(s) verificado(s)."
        )
    except Exception as e:
        print(f"✘ Erro fatal ao aplicar embargos: {e}", file=sys.stderr)
        sys.exit(1)

    if not args.skip_people:
        print(f"\n[{step}/{total_steps}] Criando pessoas e vinculando participações...")
        step += 1
        try:
            result = apply_people()
            print(f"  Pessoas: {result.created} novas, {result.reused} reutilizadas; "
                  f"{result.people_updated} perfis existentes enriquecidos; "
                  f"{result.items_updated} trabalhos atualizados; "
                  f"{result.profile_issues} campos de perfil inválidos ignorados.")
        except Exception as exc:
            print(f"Erro ao aplicar pessoas: {exc}", file=sys.stderr)
            sys.exit(1)
    else:
        print("\nPessoas e vínculos: PULADOS (--skip-people)")

    # ── Etapa 6: Injeção de estatísticas ─────────────────────────────────────
    if not args.skip_stats:
        print(f"\n[{step}/{total_steps}] Injetando estatísticas de visualizações no Solr...")
        step += 1
        try:
            inject_statistics()
            print("  ✔ Estatísticas injetadas.")
        except Exception as e:
            print(f"✘ Erro fatal ao injetar estatísticas: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        print("\nInjeção de estatísticas: PULADA (--skip-stats)")

    # ── Reconstrução do índice OAI-PMH ──────────────────────────────────────
    if not args.skip_oai:
        print(f"\n[{step}/{total_steps}] Reconstruindo índice OAI-PMH...")
        step += 1
        try:
            rebuild_oai_index(args.docker_container)
            print("  ✔ Índice OAI-PMH reconstruído.")
        except subprocess.CalledProcessError as e:
            print(
                f"✘ Erro ao reconstruir o índice OAI (exit code {e.returncode}).",
                file=sys.stderr,
            )
            sys.exit(1)
        except FileNotFoundError:
            print(
                "✘ Comando 'docker' não encontrado. Verifique se o Docker está instalado.",
                file=sys.stderr,
            )
            sys.exit(1)
    else:
        print("\nReconstrução do índice OAI: PULADA (--skip-oai)")

    # ── Geração de sitemaps para mecanismos de busca ────────────────────────
    if not args.skip_sitemaps:
        print(f"\n[{step}/{total_steps}] Gerando sitemaps XML e HTML...")
        try:
            generate_sitemaps(args.docker_container)
            print("  ✔ Sitemaps gerados.")
        except subprocess.CalledProcessError as e:
            print(
                f"✘ Erro ao gerar sitemaps (exit code {e.returncode}).",
                file=sys.stderr,
            )
            sys.exit(1)
        except FileNotFoundError:
            print(
                "✘ Comando 'docker' não encontrado. Verifique se o Docker está instalado.",
                file=sys.stderr,
            )
            sys.exit(1)
    else:
        print("\nGeração de sitemaps: PULADA (--skip-sitemaps)")

    # ── Relatório final ───────────────────────────────────────────────────────
    check_and_report_issues()
    print("\n══════════════════════════════════════════════════")
    print("  ✔ Pipeline de migração concluído com sucesso!  ")
    print("══════════════════════════════════════════════════\n")


if __name__ == "__main__":
    migrate_all()
