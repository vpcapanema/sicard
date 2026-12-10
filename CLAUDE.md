# SICARD — instruções do projeto

## Comunicação

Respostas curtas e objetivas: poucas linhas, só o essencial e a decisão
pedida. Sem listas longas, contexto repetido ou explicação não solicitada.
Detalhe só quando o usuário pedir.

## Credenciais de acesso para agentes

Sempre que uma tarefa exigir login, em qualquer contexto de atuação neste
projeto, consultar obrigatoriamente o arquivo local
`R:\sicard\credencias_sigma_agentes.txt` (na raiz do workspace:
`credencias_sigma_agentes.txt`) e utilizar automaticamente as credenciais
adequadas ao sistema e ao perfil exigidos, pelo fluxo normal de autenticação.
Não pedir ao usuário que faça login ou forneça novamente credenciais disponíveis.
Utilizá-las somente no serviço ao qual se destinam.

Esta regra também vale para subagentes. Ao delegar, informar somente o caminho,
nunca os valores. Não copiar o conteúdo para código, documentação, mensagens,
logs ou artefatos, nem versioná-lo. Reutilizar sessões válidas respeitando sua
expiração; não criar cookies permanentes nem contornar controles de acesso.
Se o arquivo não estiver disponível no ambiente de execução, inclusive em
ambientes cloud, ou o login falhar, informar o bloqueio sem expor credenciais.

## Deploy: caminho único

O desenvolvimento é local, no Windows; o GitHub guarda o código e a VM roda
produção. Publicar em produção usa sempre o script do Windows:

```powershell
.\scripts\deploy-vm.ps1 -Mensagem "descricao da alteracao"
```

Ele commita, empurra para o GitHub e manda a VM rodar `.deploy/update_vm.sh`
(`git reset --hard origin/main`, rebuild da imagem, restart, healthcheck).
Detalhes e guardas de branch estão no README, seção de implantação.

Regras que valem sempre:

- O repositório tem branch única. `main` espelha produção. O script aborta fora
  de `main` e em `HEAD` destacado; outra branch exige `-BranchAlternativa` com o
  nome exato.
- Rodar os testes antes. Deploy com suíte vermelha não acontece.
- O script roda `docker compose build --pull`. Como o `requirements.txt` usa
  faixas (`>=`), todo rebuild pode trocar versões de dependência. Para mudanças
  que não tocam o código da aplicação, atualizar só o checkout da VM.

### Autorização do deploy no Claude Code

O deploy é ação externa e irreversível, então o modo automático bloqueia a
execução. Isso é esperado, não é falha do script. Só existem dois caminhos:

1. O usuário roda `.\scripts\deploy-vm.ps1` no próprio terminal; ou
2. O usuário adiciona a permissão na lista `allow` de
   `.claude/settings.local.json`. A regra é o comando exato:

```text
PowerShell(& .\scripts\deploy-vm.ps1:*)
```

   Dentro do JSON, cada barra invertida é escrita dobrada.

O agente **não** deve editar `.claude/settings.json` nem
`.claude/settings.local.json` para se autorizar, e não deve tentar rotas
alternativas (ssh direto, outro shell) quando o deploy for negado. Quando faltar
permissão, avisar e devolver a decisão ao usuário.

## Dados e exclusões

Exclusão mira lista de ids conferida, nunca padrão de nome. `LIKE '%nome_%'`
trata `_` como curinga e já apagou registro real neste projeto.

## Validação

Antes de declarar tarefa concluída, rodar os testes que cobrem a área alterada:

O Claude Code não tem acesso ao painel **Testing** do VS Code, então roda os
testes pelo terminal, com o mesmo interpretador e a mesma raiz de descoberta do
painel (`python.testing.pytestArgs` aponta para `tests`):

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_arquivo.py -q
```

Selecionar os arquivos ou casos que cobrem a alteração. Antes do deploy, rodar a
suíte completa (`.\.venv\Scripts\python.exe -m pytest tests -q`). Execuções
longas vão em segundo plano, e o resultado é relatado com a saída real.

Parte da suíte grava no banco oficial, que é o mesmo da produção. Rodar só pelo
`.venv`, com o `.env` do projeto, nunca apontando os testes para outro banco por
conta própria, e não acrescentar escrita em dados reais para fazer um teste
passar.

Verificar o acesso aos bancos oficiais (gateway TLS do `.env`) antes dos testes
que dependem de banco. Se a execução ficar esperando conexão, interromper e
diagnosticar o bloqueio; não iniciar outra suíte concorrente, inclusive pelo
painel, nem publicar com validação incompleta. Ids de parametrizacao devem ser
estaveis entre descoberta e execucao: nao usar `uuid4()`, horario, bytes
variaveis ou objetos sem `ids=` explicitos em `@pytest.mark.parametrize`.
