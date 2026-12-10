from __future__ import annotations

import re
import unittest
from pathlib import Path


# O nome do servidor UNC exige dois caracteres ou mais e precisa comecar e
# terminar em caractere de nome: os escapes que o JSON obriga (\\r, \\n, \\t)
# imitavam um caminho de rede e acusavam arquivos de dados onde nao ha caminho
# nenhum, inclusive quando o escape vinha colado a pontuacao ("\\t.\\r").
WINDOWS_HOST_PATH = re.compile(
    r"(?<![\w\\])"
    r"(?:[A-Za-z]:[\\/]|(?:\\\\\\\\|\\\\)[A-Za-z0-9_-][A-Za-z0-9._-]*[A-Za-z0-9_-][\\/])"
)
UNIX_HOST_PATH = re.compile(
    r"(?<![A-Za-z0-9:])/(?:home|Users|opt|tmp|srv|mnt|workspace)/[A-Za-z0-9._~/-]+"
)
TEXT_SUFFIXES = {
    ".css", ".html", ".ini", ".js", ".json", ".md", ".ps1", ".py",
    ".sql", ".toml", ".txt", ".yaml", ".yml",
}
# tmp/ guarda rascunhos e artefatos gerados (fora do versionamento) e .vscode/
# guarda configuracao de editor, legitimamente presa a maquina de quem edita.
# entregas/ e material local de trabalho no QGIS: o .gitignore o exclui e o
# deploy nao o publica. Sem ele aqui, o teste acusava artefatos da maquina de
# quem edita, que nao estao no repositorio e nunca chegam a VM.
# O teste vigia o codigo da aplicacao, onde caminho absoluto e defeito de fato.
IGNORED_PARTS = {".git", ".tmp", ".venv", "node_modules", "__pycache__", "tmp", ".vscode", "entregas"}
IGNORED_ROOTS = {
    Path("auditoria"),  # Evidências e ambientes descartáveis fora do Git.
    Path("outputs/inventario-saidas-20261008"),
    Path("outputs/migracao-demandas"),
    # Artefatos locais da apresentação D14 (ignorados pelo Git), com Node e
    # exportações que gravam caminhos da máquina que os gerou.
    Path("outputs/d14-indicadores"),
}
# Arquivos em que o caminho absoluto e o proprio conteudo, e nao um vazamento:
# o script que fala com a VM, a doc que a descreve e registros/artefatos que
# gravaram o diretorio da maquina que os gerou. Nenhum e codigo de aplicacao.
INTENTIONAL_FIXTURES = {
    Path("AGENTS.md"),  # Orientação local de acesso; não é caminho de runtime.
    Path("CLAUDE.md"),  # Mesma orientação de acesso local do AGENTS.md.
    # Cita o arquivo de referência visual de outro projeto, na máquina de quem edita.
    Path("docs/prompt-inicial-implantacao-tabelas.md"),
    # Captura versionada de assets para reproducao visual da auditoria.
    Path("outputs/fluxo-integrado-assets.json"),
    Path("tests/test_path_policy.py"),
    Path("scripts/deploy-vm.ps1"),
    Path("README.md"),
    Path("documentacao/hierarquizacao/DIAGNOSTICO_DADOS_FAVORABILIDADE_REDE.md"),
    Path("data/geoespacial/relatorios/inventario_fontes_brutas_fase1.json"),
    # Estes dois passam um caminho absoluto de proposito, para provar que a
    # politica de caminhos o recusa. E o caso de teste, nao um vazamento.
    Path("tests/test_catalogo_arquivos.py"),
    Path("tests/test_visualizacao_arquivo.py"),
    Path("tests/test_explorador_camadas.py"),  # Caminhos adversariais rejeitados pelo explorador.
    Path("tests/test_paginas_publicas.py"),  # Confere que caminhos internos não são publicados.
    Path("tests/test_elegibilidade_relatorio.py"),  # Prova que aliases rejeitam caminhos.
    Path("tests/test_no_absolute_paths.py"),  # Casos positivos e negativos do detector.
    # Metadados baixados do IPEA; o link em UNC esta no conteudo de origem.
    Path("plugins/censo2022_sp/socioeconomico_desenvolvimento/fontes/ipeadata_metadados.json"),
    # Permissoes locais do Claude Code: ignorado pelo Git, nunca chega a VM e e
    # preso a maquina de quem edita, como .vscode/. As barras invertidas
    # dobradas que o JSON exige imitam um caminho UNC para a expressao regular.
    Path(".claude/settings.local.json"),
    # Documentos que descrevem a VM e o contêiner: o caminho absoluto é o
    # assunto do texto, como no README.md.
    Path("documentacao/geoespacial/AUDITORIA_EXTRACAO_ATRIBUTOS.md"),
    # Ferramenta que roda só no Windows de quem edita: registra a VM no
    # Explorador Remoto com o caminho da chave privada daquela máquina como
    # valor padrão. Faz o mesmo papel do deploy-vm.ps1, listado acima.
    Path("scripts/configure-vm-remote-explorer.ps1"),
    # O fallback aponta para a instalação padrão do Node em Windows quando a
    # variável ProgramFiles não está definida; esse caminho de sistema é intencional.
    Path("scripts/sync-sqltools.ps1"),
    # Contraparte do deploy-vm.ps1 para a tarefa do editor: localiza git e
    # plink na maquina de quem edita e conduz o deploy no diretorio da VM.
    Path("scripts/deploy-task.py"),
    # Roteiros de validacao que registram o comando exatamente como foi rodado
    # no Codespace ou no contêiner. O caminho e o assunto, como no README.md.
    Path("documentacao/VALIDACAO_BANCADA.md"),
    Path("plugins/municipal-layer/VALIDACAO.md"),
    Path("skills/auditar-bancada/references/contratos.md"),
}
# Bundles minificados de terceiros ou gerados por build. Escapes como Ö
# imitam um caminho UNC para a expressao regular, e nenhum deles e codigo desta
# aplicacao — e o mesmo motivo pelo qual assets/vendor ja estava de fora.
VENDORED_ROOTS = (
    Path("assets/vendor"),
    Path("geoespacial/extracao-atributos/municipal-plugin"),
    Path("plugins/municipal-layer/demo-dist"),
)


class TestNoAbsolutePaths(unittest.TestCase):
    def test_detector_distingue_caminhos_de_rotulos_e_expressoes(self) -> None:
        for caminho in (r"C:\arquivo", r"R:/dados/base", r"\\servidor\pasta", r"\\\\servidor\\pasta"):
            with self.subTest(caminho=caminho):
                self.assertIsNotNone(WINDOWS_HOST_PATH.search(caminho))
        for texto in (r'Hierarquização:\n', r'[<>/\\\x00-\x1f]', r'linha\\ntexto'):
            with self.subTest(texto=texto):
                self.assertIsNone(WINDOWS_HOST_PATH.search(texto))

    def test_repositorio_nao_contem_caminhos_absolutos_de_host(self) -> None:
        violations: list[str] = []
        for file_path in Path(".").rglob("*"):
            if (
                file_path.name == "desktop.ini"
                or any(part in IGNORED_PARTS for part in file_path.parts)
            ):
                continue
            try:
                if not file_path.is_file():
                    continue
            except OSError:
                # Link simbólico Linux em pasta ignorada pelo Git (ex.: Node
                # baixado em outputs/): o Windows não consegue nem consultá-lo.
                continue
            relative = Path(*file_path.parts[1:]) if file_path.parts[:1] == (".",) else file_path
            if relative in INTENTIONAL_FIXTURES:
                continue
            if any(relative.is_relative_to(root) for root in IGNORED_ROOTS):
                continue
            if any(relative.is_relative_to(root) for root in VENDORED_ROOTS):
                continue
            if file_path.suffix.lower() not in TEXT_SUFFIXES and file_path.name != ".env.example":
                continue
            try:
                content = file_path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for line_number, line in enumerate(content.splitlines(), 1):
                if WINDOWS_HOST_PATH.search(line) or UNIX_HOST_PATH.search(line):
                    violations.append(f"{relative.as_posix()}:{line_number}")

        self.assertEqual(violations, [], "Caminhos absolutos encontrados: " + ", ".join(violations))


if __name__ == "__main__":
    unittest.main()
