"""SICARD: status, commit, sync, VM deploy and verified external browser launch."""
from __future__ import annotations
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
URL = "https://56.125.163.194/sicard"
HOST_KEY = "SHA256:eaE7ZPAGxV4DfSDRZyi09s5LkeRgJcrA8qvMSCCxnf0"
LOG = None
CURRENT_STAGE = ""
CURRENT_STAGE_FINISHED = True
AUTHORIZED_DELETIONS = (
    'data/geoespacial/biblioteca_canonica/fase1/restricao_juridico_ambiental_v1.gpkg',
    'data/geoespacial/biblioteca_canonica/fase1/restricao_juridico_ambiental_v1.gpkg.relatorio.json',
    'data/geoespacial/biblioteca_canonica/fase1/risco_juridico_ambiental_v1.gpkg',
    'data/geoespacial/biblioteca_canonica/fase1/risco_juridico_ambiental_v1.gpkg.relatorio.json',
)


def remote_worktree_guard(deleted, revision=None):
    """Accept only matching local deletions; never discard remote edits."""
    import shlex
    code = (
        "import subprocess,sys; "
        "rows=subprocess.check_output(['git','status','--porcelain','--untracked-files=no'],text=True).splitlines(); "
        f"allowed={set(deleted)!r}; "
        "bad=[r for r in rows if r[:3]!=' D ' or r[3:] not in allowed]; "
        "print('Alteracoes inesperadas na VM: '+repr(bad)) if bad else None; "
        "sys.exit(1) if bad else None; "
    )
    if revision:
        code += (
            f"present=[p for p in allowed if subprocess.run(['git','cat-file','-e',{revision!r}+':'+p],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0]; "
            "print('Exclusoes ausentes do commit publicado: '+repr(present)) if present else None; "
            "sys.exit(bool(present))"
        )
    return 'python3 -c ' + shlex.quote(code)
_ANSI_RESET = "\x1b[0m"
_ANSI_COLORS = {"cyan": "\x1b[36m", "blue": "\x1b[34m", "magenta": "\x1b[35m", "green": "\x1b[32m", "yellow": "\x1b[33m", "red": "\x1b[31m"}


def color_enabled():
    return not os.getenv("NO_COLOR") and (
        sys.stdout.isatty()
        or os.getenv("TERM_PROGRAM") == "vscode"
        or bool(os.getenv("WT_SESSION"))
    )


def write_line(message, color=None, *, blank_before=False):
    if blank_before:
        print(flush=True)
        if LOG:
            LOG.write("\n")
    stamp = dt.datetime.now().strftime("%H:%M:%S")
    line = f"[{stamp}] {message}"
    if color and color_enabled():
        print(f"{_ANSI_COLORS[color]}{line}{_ANSI_RESET}", flush=True)
    else:
        print(line, flush=True)
    if LOG:
        LOG.write(line + "\n")
        LOG.flush()

def say(message):
    write_line(message)


def begin_stage(name, color):
    global CURRENT_STAGE, CURRENT_STAGE_FINISHED
    CURRENT_STAGE = name
    CURRENT_STAGE_FINISHED = False
    write_line(f"===== {name} =====", color, blank_before=True)


def finish_stage(message):
    global CURRENT_STAGE_FINISHED
    write_line(f"SUCESSO: {message}", "green")
    CURRENT_STAGE_FINISHED = True


def warn(message):
    write_line(f"AVISO: {message}", "yellow")


def fail(message):
    write_line(f"FALHA: {message}", "red")

def run(args, capture=False, timeout=None):
    # List arguments, never interpolate local shell commands. Stream deploy output.
    if capture:
        result = subprocess.run(args, cwd=ROOT, text=True, encoding="utf-8",
                                errors="replace", capture_output=True, timeout=timeout)
        if result.returncode:
            raise RuntimeError(f"{Path(args[0]).name} falhou ({result.returncode}): {(result.stderr.strip() or result.stdout.strip() or 'sem mensagem; consulte os pre-requisitos')}")
        return result.stdout.strip()
    proc = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    try:
        for line in proc.stdout:
            say(line.rstrip())
        if proc.wait():
            raise RuntimeError(f"{Path(args[0]).name} falhou (codigo {proc.returncode}).")
    except BaseException:
        proc.terminate()
        proc.wait()
        raise
    return ""

def ready_ok(data):
    checks = data.get("checks", {})
    required = ("api", "sigma_instituicoes", "sigma_pessoas", "slt_database")
    return (data.get("ok") is True
            and all(checks.get(name, {}).get("ok") is True for name in required)
            and checks["slt_database"].get("configured") is True
            and checks["slt_database"].get("schema_ready") is True)

def check_web():
    for attempt in range(1, 13):
        try:
            with urllib.request.urlopen(URL + "/api/health/ready", timeout=90) as response:
                data = json.load(response)
            for name, check in data.get("checks", {}).items():
                say(f"Saude {name}: {'OK' if check.get('ok') else 'FALHOU'}")
            if not ready_ok(data):
                raise RuntimeError("API, integracoes ou schema do banco ainda indisponiveis")
            with urllib.request.urlopen(URL + "/public/", timeout=30) as response:
                if response.status != 200 or "text/html" not in response.headers.get("Content-Type", ""):
                    raise RuntimeError("Pagina inicial nao retornou HTML HTTP 200")
            say("HTTPS, pagina inicial, API, SIGMA e banco SLT: OK")
            return
        except Exception as exc:
            warn(f"Saúde: tentativa {attempt}/12 falhou ({type(exc).__name__}).")
            if attempt == 12:
                raise RuntimeError("Saude final nao confirmada; navegador nao sera aberto.") from exc
            time.sleep(5)

def main():
    global LOG
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--message", default="")
    parser.add_argument("--check", action="store_true", help="Somente pre-requisitos locais e SSH; sem commit/push/deploy")
    args = parser.parse_args()
    git = shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe"
    def g(*parts, capture=False):
        return run([git, *parts], capture=capture)
    git_dir = Path(g("rev-parse", "--absolute-git-dir", capture=True))
    logs = git_dir / "deploy-logs"
    logs.mkdir(exist_ok=True)
    log_path = logs / (dt.datetime.now().strftime("%Y%m%d-%H%M%S") + ".log")
    LOG = log_path.open("a", encoding="utf-8")
    say(f"Log detalhado: {log_path}")
    begin_stage("PRÉ-REQUISITOS", "cyan")
    say("1/7 - Pre-requisitos e status do Git")
    branch = g("branch", "--show-current", capture=True)
    if branch != "main":
        raise RuntimeError("Deploy permitido apenas na branch main.")
    origin = g("remote", "get-url", "origin", capture=True)
    if origin not in ("https://github.com/vpcapanema/sicard.git", "git@github.com:vpcapanema/sicard.git"):
        raise RuntimeError("origin nao corresponde a vpcapanema/sicard.")
    for state in ("MERGE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD"):
        if (git_dir / state).exists():
            raise RuntimeError("Conclua a operacao Git pendente antes de publicar.")
    g("status", "--short", "--branch")
    key = ROOT / ".deploy/SRV-SISTEMA-30001480.ppk"
    plink = next((str(p) for p in (git_dir / "tools/plink.exe", Path(r"C:\Program Files\PuTTY\plink.exe")) if p.is_file()), None)
    if not plink or not key.is_file():
        raise RuntimeError("Plink ou chave .deploy/SRV-SISTEMA-30001480.ppk ausente.")
    ssh = [plink, "-ssh", "-batch", "-T", "-no-antispoof", "-hostkey", HOST_KEY, "-i", str(key), "ubuntu@56.125.163.194"]
    say("Verificando acesso SSH e ferramentas da VM (sem deploy)...")
    deleted = tuple(p for p in AUTHORIZED_DELETIONS if not (ROOT / p).exists())
    run([*ssh, "cd /opt/sicard && test -f .env && " + remote_worktree_guard(deleted) + " && git --version && git lfs version && docker compose version && command -v flock && sudo -n nginx -t"], capture=True, timeout=40)
    if args.check:
        finish_stage("pré-requisitos e acesso SSH validados; nenhum commit, push ou deploy executado")
        return
    finish_stage("pré-requisitos locais e acesso SSH validados")
    # Use the repository Git identity without interactive questions.
    g("var", "GIT_AUTHOR_IDENT", capture=True)
    g("var", "GIT_COMMITTER_IDENT", capture=True)
    begin_stage("COMMIT", "cyan")
    say("2/7 - Commit das alteracoes visiveis (ignorados e exclusoes locais preservados)")
    commit_summary = "Commit local criado."
    if g("status", "--porcelain", capture=True):
        g("add", "-A")
        g("diff", "--cached", "--stat")
        g("commit", "-m", args.message.strip() or f"chore: atualizacao SICARD {dt.datetime.now():%Y-%m-%d %H:%M}")
    else:
        warn("Nenhuma alteração local para commitar; mantendo o commit atual.")
        commit_summary = "nenhum commit novo necessário"
    finish_stage(commit_summary)
    begin_stage("SINCRONIZAÇÃO", "blue")
    say("3/7 - Sincronizacao com origin/main")
    g("fetch", "origin", "main")
    protected_file = git_dir / "info/local-only-reports.json"
    if protected_file.exists():
        protected = json.loads(protected_file.read_text(encoding="utf-8"))
        incoming = set(g("diff", "--name-only", "HEAD...origin/main", capture=True).splitlines())
        if incoming.intersection(protected.get("assume_unchanged_paths", [])):
            raise RuntimeError("Atualizacao remota afeta relatorios locais protegidos. Integracao manual necessaria; nada enviado.")
    # Merge preserves existing commits; conflicts stop before push and VM mutation.
    g("merge", "--no-edit", "origin/main")
    if g("status", "--porcelain", capture=True):
        raise RuntimeError("Surgiram alteracoes durante a sincronizacao. Revise antes de publicar.")
    sha = g("rev-parse", "HEAD", capture=True)
    g("push", "origin", "HEAD:refs/heads/main")
    remote = g("ls-remote", "origin", "refs/heads/main", capture=True).split()[0]
    if remote != sha:
        raise RuntimeError("GitHub mudou durante a publicacao; execute novamente.")
    finish_stage(f"GitHub atualizado em {sha[:12]}")
    begin_stage("DEPLOY", "magenta")
    say(f"4/7 - Deploy da revisao {sha}; build e reinicio com saida ao vivo")
    # Fetch the committed deploy script, not an outdated copy in the VM checkout.
    command = ("set -eu; cd /opt/sicard; exec 9>/opt/sicard/.git/sicard-deploy.lock; "
               "flock -n 9 || { echo 'Outro deploy esta em andamento'; exit 1; }; "
               "git fetch origin main; "
               f"test \"$(git rev-parse origin/main)\" = {sha}; "
               + remote_worktree_guard(deleted, sha) + "; "
               "f=$(mktemp); trap 'rm -f \"$f\"' EXIT; "
               f"git show {sha}:.deploy/update_vm.sh >\"$f\"; "
               f"BUILDKIT_PROGRESS=plain bash \"$f\" main {sha}; "
               f"test \"$(git rev-parse HEAD)\" = {sha}; "
               "docker compose -f docker-compose.vm.yml ps; "
               "if ! docker logs --tail 60 sicard_app; then "
               "echo 'AVISO: logs do container indisponiveis pelo Docker; "
               "a validacao de saude continua obrigatoria.' >&2; fi; "
               "for i in $(seq 1 30); do "
               "s=$(docker inspect --format '{{.State.Health.Status}}' sicard_app); "
               "echo \"Container: $s (tentativa $i/30)\"; "
               "[ \"$s\" != healthy ] || exit 0; sleep 5; done; exit 1")
    run([*ssh, "bash -c " + __import__("shlex").quote(command)])
    say("5/7 - Checagem publica da saude e das conexoes reais")
    check_web()
    say(f"6/7 - Concluido: local, GitHub e VM na revisao {sha}")
    say("7/7 - Abrindo pagina inicial no navegador externo padrao")
    os.startfile(URL + "/public/")
    finish_stage(f"VM saudável e revisão {sha[:12]} publicada")
    say("Fluxo finalizado com sucesso.")

if __name__ == "__main__":
    # Logs remotos incluem símbolos Unicode; consoles Windows podem usar cp1252.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        if CURRENT_STAGE and not CURRENT_STAGE_FINISHED:
            fail(f"{CURRENT_STAGE}: {exc or 'cancelado pelo usuario'}")
        say(f"INTERROMPIDO: {exc or 'cancelado pelo usuario'}. Etapas seguintes nao executadas.")
        sys.exit(1)
    finally:
        if LOG:
            LOG.close()
