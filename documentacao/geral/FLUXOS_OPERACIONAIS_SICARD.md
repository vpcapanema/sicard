# Fluxos operacionais do SICARD

Referência para documentação, apresentações e vídeos do Sistema de Apoio Técnico ao Planejamento Estratégico. Levantamento feito em **10 de dezembro de 2026**, na [área restrita do SICARD](https://56.125.163.194/sicard/restrict/), e conferido com o código da revisão `14649bb7`.

A navegação autenticada abrangeu os **16 atalhos do painel, com os perfis Analista e Gestor**. A consulta abriu o detalhe de um projeto, selecionou julgamentos e configurações de lembrete e carregou rodadas nas três fases do MAD. Na página de homologação a consulta respondeu, mas o quadro estava vazio. O percurso de homologação e publicação foi conferido no código. As transições de estados, permissões e ações de gravação descritas abaixo vêm da política, do código e dos controles da interface. A sessão de observação realizou apenas consultas a dados de negócio.

## Como uma demanda percorre o sistema

1. **Registrar.** Um Operador cadastra uma demanda própria ou vinculada a ele. Um Analista também pode cadastrar uma demanda e preparar cadastros a partir de PDFs do SEI.
2. **Analisar.** O Analista examina o cadastro e a geometria, emite parecer, solicita informações quando necessário e registra a decisão. O Operador vinculado atende os pedidos de complementação. A aprovação disponibiliza a demanda ao universo do MAD conforme a categoria e a situação.
3. **Definir o que será comparado.** O Gestor seleciona demandas do mesmo tipo para um agrupamento. Na gestão da rodada de análise, cria uma rodada a partir do grupo e da matriz de critérios e premissas. Esse cadastro fornece a referência para as fases e a síntese.
4. **Produzir evidências e calcular.** O Gestor executa as análises territoriais e a avaliação por atributos previstas na rodada. Quando usa pesos de um julgamento AHP, organiza a participação dos especialistas e valida a consolidação das comparações. A síntese salva reúne os índices de cada demanda avaliada na rodada.
5. **Homologar e divulgar.** O Gestor homologa os resultados conferidos. Uma ação própria de publicação habilita sua divulgação no painel público. A execução administrativa dos planos, programas e projetos segue os fluxos das instituições responsáveis.

O sistema apresenta três módulos, **MOCAD — Cadastro e análise de demandas**, **MAD — Apoio à decisão** e **RESULTADOS — Resultados e encaminhamento**. Dentro da etapa de análise multicritério, há três fases de cálculo, **Elegibilidade territorial**, **Favorabilidade territorial** e **Análise multicritério por atributos**. A configuração da rodada determina as fases aplicáveis e as dependências entre seus resultados. O exemplo de rodada com as três fases é um percurso de demonstração. [Terminologia](TERMINOLOGIA.md) · [Visão geral da metodologia](https://56.125.163.194/sicard/public/documentacao/processo-hierarquizacao/) · [Estados do ciclo de vida](https://56.125.163.194/sicard/restrict/revisao-status/).

## Perfis e responsabilidades

| Perfil | O que a pessoa faz no fluxo | Quem pode assumir o papel |
| --- | --- | --- |
| **Operador** | Cadastra demandas no próprio escopo. Acessa as ações do Operador e cumpre solicitações associadas à sua conta ou pessoa no SIGMA. | Agente público ou representante da instituição interessada que apresenta a demanda. Em demanda privada, a pessoa física solicitante ou o representante da pessoa jurídica pode ocupar esse papel conforme o vínculo e o acesso concedido. |
| **Analista** | Opera cadastro regular e em lote, análise técnica, parecer e complementações do MOCAD. Pode consultar o MAD. | Integrante da equipe que recebe, confere e instrui tecnicamente as demandas. |
| **Gestor** | Opera o MAD, define a rodada, conduz a avaliação e formaliza os resultados. Consulta o MOCAD e pode executar a reversão de status na tabela quando a regra e a justificativa a permitem. | Responsável pela condução da rodada de análise ou pela formalização dos resultados com a permissão correspondente. |
| **Visualizador** | Consulta as páginas restritas com o acesso previsto no perfil. | Pessoa encarregada de acompanhar o processo e consultar os registros. |
| **Administrador** | Configura e mantém a plataforma e exerce as permissões técnicas atribuídas à conta. As decisões de negócio exigem as permissões próprias do MOCAD ou do MAD. | Equipe responsável pela administração técnica do sistema. |
| **Especialista convidado ou inscrito** | Responde às comparações pareadas no formulário associado ao julgamento. A Central registra o progresso e a conclusão. | Especialista no tema ou representante técnico que possa avaliar os critérios. É um papel de participação no julgamento. |

O SIGMA autentica a pessoa. O SICARD aplica as permissões e os escopos conforme o vínculo ativo. A definição de Operador acima segue o domínio de perfis. Os exemplos de quem pode ocupar cada papel descrevem a atuação esperada, sujeita ao vínculo e à concessão de acesso. [Política de permissões](../../docs/politica-perfis-sicard.md) · [Definições e concessões da tabela de perfis](../../database/166_politica_usuarios_sicard.sql) · [Regras de autorização](../../api/deps/access_policy.py).

## MOCAD — Cadastro e análise de demandas

### 1. Cadastro de demandas — acesso e orientações

**Entrada.** A página pública apresenta as opções de cadastrar ou consultar e orienta sobre tipo de demanda, responsáveis e localização. No formulário, a demanda institucional pode ser Plano, Programa ou Projeto. A demanda privada é cadastrada como Projeto. Na estrutura apresentada, Plano define a diretriz, Programa se vincula a Plano e Projeto a Programa. Os dados exigidos variam com o tipo de objeto.

**Operação e saída.** Operador ou Analista autenticado preenche as seções aplicáveis, confere a abrangência e registra a demanda. Guarde o código para consultar o registro na tabela, enquadrar sua geometria no mapa e abrir a análise. O formulário tem rota em área pública e o envio é autorizado pela sessão e pelo perfil. [Orientações](https://56.125.163.194/sicard/public/cadastro/) · [Formulário](https://56.125.163.194/sicard/public/cadastro/nova-demanda/).

### 2. Cadastro de demandas a partir de PDFs do SEI

**Entrada.** O Analista envia os documentos recebidos pelo SEI, escolhe Plano, Programa ou Projeto antes da análise e aciona o processamento. A tela permite voltar à lista, abrir o PDF e solicitar nova análise.

**Operação e saída.** O processamento usa o texto nativo e OCR nas páginas que precisam dele. A revisão confronta cada campo sugerido com a evidência do PDF, resolve referências cadastrais, trata conflitos e completa os obrigatórios. **Abrir no formulário** leva à revisão e à criação do registro regular. Uma mudança de tipo requer reanálise com o contrato daquele tipo. O documento recebido e o registro criado podem ser rastreados separadamente. [Tela de PDFs do SEI](https://56.125.163.194/sicard/restrict/sei-documentos/) · [Integração SEI e MOCAD](integracao_sei_mocad.md).

### 3. Mapa de demandas

**Entrada.** O painel interno consulta a localização, a categoria e a situação das demandas, dentro do escopo autorizado. Use a legenda para interpretar o status e selecione uma demanda para ler seu resumo.

**Operação e saída.** Analista e Gestor podem usar o mapa para localizar registros e comparar onde incidem. Conferir a demanda no mapa ajuda a instruir a análise. A avaliação, a versão registrada da geometria e a decisão ficam no detalhe da demanda. [Mapa interno](https://56.125.163.194/sicard/restrict/painel/).

### 4. Demandas cadastradas — tabela

**Entrada.** Selecione Plano, Programa ou Projeto. Use identificação, status, vínculo institucional, origem e outros grupos de colunas para encontrar o registro. A tabela concentra também informações de vigência, recursos, geometria e decisão.

**Operação e saída.** Abra o registro com o tipo e código para chegar à Análise de demanda. O Analista conduz a decisão no detalhe. A reversão inline pelo Gestor é uma ação específica da tabela e requer justificativa e registro de auditoria. A tabela fornece o caminho para voltar ao mesmo registro após uma complementação. [Tabela interna](https://56.125.163.194/sicard/restrict/demandas/) · [Política de reversão](../../docs/politica-perfis-sicard.md).

### 5. Central de pendências

**Entrada.** A Central distingue **Pendências Cadastrais e de Geometria** de **Pendências da Fase 3 — Atributos da demanda**. Uma linha pode indicar uma pendência detectada ou uma solicitação já registrada. Confira o contexto e a categoria antes de encaminhar.

**Operação e saída.** O Analista trata as solicitações cadastrais e de geometria do MOCAD. O Gestor trata atributos vinculados à rodada e, nas situações permitidas, a alteração extraordinária de geometria durante a análise multicritério. Na solicitação regular, revise o parecer e o destinatário, prepare e envie a notificação quando habilitada e acompanhe separadamente a aceitação do e-mail, a entrega, a leitura e o cumprimento. O Operador vinculado utiliza a página de Complementação para atender o pedido. O responsável volta à análise ou à rodada para conferir o que chegou. A conclusão de uma solicitação pode deixar outras pendências da rodada abertas. [Central de pendências](https://56.125.163.194/sicard/restrict/central-pendencias/) · [Complementação do Operador](https://56.125.163.194/sicard/restrict/complementacao/) · [Regras de complementação](../../api/routers/complementacao.py).

### 6. Análise de demanda

**Entrada.** Abra o detalhe pela tabela para que a rota receba o tipo e o código. O Analista confere os dados, a geometria e o histórico de versões, preenche os critérios de análise e acompanha o parecer técnico.

**Operação e saída.** Confirme a adequação da geometria e registre a avaliação do conjunto. Conforme o estado, o Analista pode tramitar, suspender ou solicitar complementação. No fluxo de decisão, aprova, aprova com ressalvas ou reprova. Ressalvas e reprovação exigem texto na complementação do parecer. O PDF documenta o parecer e a decisão atualiza a situação. Uma demanda aprovada passa a integrar o universo de seleção do MAD quando atende às condições do agrupamento. [Análise de demanda](https://56.125.163.194/sicard/restrict/demanda/) · [Controles e decisões do detalhe](../../admin/demanda.js).

## MAD — Apoio à decisão

### 7. Gestão de julgamentos AHP

**Entrada.** A matriz de critérios e premissas define o que os especialistas vão comparar. O Gestor cria o julgamento, escolhe escopo e modo de comparação, configura a participação e define o prazo. O modo é fixado na criação. Uma mudança de modo requer outro julgamento.

**Operação e saída.** O Gestor organiza o acesso por convites individuais ou, quando a configuração oferece essa opção, pelo link de inscrição. O especialista participa no formulário de comparações pareadas. O julgamento fornece o contexto e as respostas que serão analisadas para calcular pesos. Para a rodada, associe pesos à finalidade, à matriz e ao escopo correspondentes. [Gestão de julgamentos](https://56.125.163.194/sicard/restrict/analise-multicriterio/central-julgamentos) · [Exercício de comparação pareada](https://56.125.163.194/sicard/public/analise-multicriterio/formulario-comparacao-pareada/) · [Regras dos julgamentos](../../api/services/comparacao_colaborativa_service.py).

### 8. Gestão de Respostas

**Entrada.** Selecione um julgamento para acompanhar convidados ou inscritos, respostas em preenchimento, respostas finalizadas, consistência e prazo. Abra as respostas colaborativas para examinar as comparações recebidas.

**Operação e saída.** O Gestor define as respostas a considerar, examina a consistência individual e coletiva, calcula e confere a consolidação. A matriz consolidada e os pesos resultantes ficam disponíveis para a finalidade do julgamento após as ações aplicáveis de salvamento e homologação da análise. A razão de consistência (RC) é um indicador da coerência das comparações. A Mesa de consolidação permite examinar a participação de cada resposta, pares destoantes e o efeito das regras. A homologação de pesos pertence ao julgamento. A homologação do resultados da análise multicritério pertence ao grupo Resultados. [Central de respostas](https://56.125.163.194/sicard/restrict/analise-multicriterio/central-respostas) · [Layout v2](https://56.125.163.194/sicard/restrict/analise-multicriterio/central-respostas-v2) · [Mesa de consolidação](https://56.125.163.194/sicard/restrict/analise-multicriterio/mesa-consolidacao).

### 9. Central de lembretes

**Entrada.** Selecione um julgamento para consultar a forma de participação, as notificações, a frequência e a vigência entre a criação e o encerramento da coleta.

**Operação e saída.** Quando aplicável, o Gestor ativa e configura intervalos, duração e quantidade de lembretes para colaboradores com resposta pendente. A previsão por intervalo indica os horários planejados. Consulte o histórico do participante para confirmar os envios realizados. A Central de Respostas continua sendo a referência para verificar respostas recebidas. [Central de lembretes](https://56.125.163.194/sicard/restrict/analise-multicriterio/central-lembretes).

### 10. Agrupamento de demandas

**Entrada.** O Gestor dá nome ao grupo, escolhe um único tipo de objeto e seleciona demandas do universo autorizado para aquele tipo. A validação checa os estados elegíveis e a duplicidade dos membros.

**Operação e saída.** Confira a composição, exclua da seleção o que está fora do recorte pretendido e salve o agrupamento reutilizável. A composição documenta quais demandas serão comparadas. Quando o grupo muda, uma rodada associada pode exigir sincronização da composição e recálculo antes de homologar. [Agrupamento de demandas](https://56.125.163.194/sicard/restrict/agrupamento-demandas/) · [Regras de composição](../../api/services/agrupamento_demanda_service.py).

### 11. Criar rodada de análise — Rodadas de análise

**Entrada.** Em **Criar rodada de análise**, o Gestor informa o nome e, se necessário, a descrição. Escolhe o agrupamento e associa ou cadastra a matriz de critérios e premissas. Confere as demandas que compõem a rodada. O formulário atual envia ao sistema esses dados de cadastro, com a configuração padrão de fases da aplicação.

**Operação e saída.** Salve a rodada e anote seu código para selecioná-la nas fases. O cadastro oferece encaminhar a complementação de atributos naquele momento ou fazê-lo depois, na Fase 3. A tabela permite abrir a matriz, conferir as demandas, os pesos, a classificação e acessar os relatórios disponíveis. A mesma composição pode servir a rodadas distintas, cada uma com seu contexto e conjunto de resultados. [Rodadas de análise](https://56.125.163.194/sicard/restrict/hierarquizacao/processos/) · [Cadastro e consulta da rodada](../../hierarquizacao/js/processos.js).

### 12. Fase 1 — Elegibilidade territorial

**Entrada.** Selecione uma rodada ou uma camada de entrada para análise avulsa. Selecione as camadas de **restrição** e **risco** em seus papéis, confira a prévia e envie a composição à bancada. Para uma rodada, mantenha todas as demandas na prévia e marcadas. A bancada usa as geometrias derivadas preparadas para o cálculo segundo as regras da análise.

**Operação e saída.** Execute a elegibilidade e consulte as sobreposições por demanda, as camadas, o mapa, a tabela e o relatório. As saídas distinguem demanda com restrição, com risco, com ambos ou livre de sobreposição com as bases consultadas. No resumo, o índice de risco é **1 menos a fração da área da demanda sobreposta pela união das áreas de risco**. Os trechos cobertos por mais de uma camada entram uma vez na área usada no índice. O relatório descreve a ocorrência diante do acervo analisado. No fluxo da rodada, a Fase 3 trata as restrições e pode incorporar o índice de risco conforme a configuração. Registre a fase quando a análise estiver vinculada à rodada e o registro estiver disponível. [Elegibilidade territorial](https://56.125.163.194/sicard/restrict/hierarquizacao/fase-1/) · [Definição dos resultados e do índice](../../api/services/elegibilidade_sintese.py).

### 13. Fase 2 — Favorabilidade territorial e de rede

**Entrada.** Selecione uma rodada ou uma camada de entrada. Escolha as superfícies de **grade territorial** e/ou de **rede rodoviária**. Confira a prévia e envie à bancada a composição que será executada.

**Operação e saída.** Execute o cruzamento e confira separadamente os índices e as classes de cada dimensão, com as interseções e a cobertura válida. Para superfícies vetoriais, selecione e salve a medida de agregação por demanda. No raster, o processamento usa a média ponderada pela área válida de célula dentro da demanda. Zero válido e ausência de índice têm tratamentos distintos. **Registrar resultados da fase** grava os índices na rodada. A exportação fornece evidências e resultados por feição ou recorte. A escolha e o registro conservam a distinção entre favorabilidade de grade e de rede. [Favorabilidade territorial](https://56.125.163.194/sicard/restrict/hierarquizacao/fase-2/) · [Regras e controles da tela](../../templates/paginas/hierarquizacao/fase2-favorabilidade-v2.html).

### 14. Fase 3 — Análise multicritério por atributos

**Entrada.** Selecione a rodada de análise. Confira a tabela de atributos cadastrais e dinâmicos, os critérios e pesos, os resultados territoriais aplicáveis e as pendências por objeto. Quando necessário, o Gestor solicita ao Operador os atributos faltantes da rodada e confere o retorno pela Central de pendências.

**Operação e saída.** Revise o tratamento dos riscos, a polaridade e os pesos dos critérios, a completude mínima e a regra de valores ausentes. O cálculo normaliza os atributos e produz o índice de avaliação multiatributo. **Calcular índice de avaliação multiatributo** apresenta o cálculo para conferência e **Salvar resultado** registra a fase. No bloco de síntese, escolha média simples ou ponderada para as dimensões aplicáveis, calcule o Índice consolidado da análise multicritério, confira os resultados por demanda e salve a síntese para a homologação. A rodada admite recálculo até a homologação. [Análise multicritério por atributos](https://56.125.163.194/sicard/restrict/hierarquizacao/fase-3/) · [Cálculo da fase e síntese](../../templates/paginas/hierarquizacao/fase3-ajuste-fino.html).

## Resultados — Transparência e acompanhamento

### 15. Homologação e publicação dos resultados

**Entrada.** A tela lista rodadas com resultados calculados ou homologado. Selecione a rodada e confira a classificação, os componentes do índice, os detalhes da composição e o mapa. A posição está associada à composição daquela rodada.

**Operação e saída.** O Gestor usa **Homologar resultados da análise** para concluir as demandas da rodada e bloquear recálculos. O serviço exige síntese salva e atual, composição coerente e ausência de pendência que invalide a síntese. **Publicar resultados da análise** divulga os índices por dimensão da rodada homologada. **Despublicar** retira a divulgação e preserva a homologação. **Reverter homologação** reabre o cálculo, retorna as demandas à análise multicritério e revoga a publicação. A reversão exige permissão para operar o MAD e uma pessoa diferente de quem homologou, conforme a regra do servidor. [Tela de homologação e publicação](https://56.125.163.194/sicard/restrict/hierarquizacao/homologacao-ranking-publicacao/) · [Regras do serviço](../../api/services/hierarquizacao_service.py).

### 16. Transparência e acompanhamento

**Entrada.** A página pública orienta a consulta por localização, filtros e situação da demanda e leva ao Painel público. O cidadão consulta os registros disponibilizados e a legenda de situações.

**Operação e saída.** Consulte os resultados públicos por nome da demanda, filtre por tema ou território e abra os índices por dimensão. Para encaminhar uma demanda, o Gestor deve selecionar uma rodada homologada com resultados vigentes, escolher a demanda e o responsável e informar a referência do aval individual. O registro aparece na caixa do responsável com a data de envio e a situação **Encaminhada para implementação**. [Transparência e acompanhamento](https://56.125.163.194/sicard/public/transparencia/) · [Painel público](https://56.125.163.194/sicard/public/painel/) · [Revisão dos estados](https://56.125.163.194/sicard/restrict/revisao-status/).

## Evidências para apresentações e vídeos

| Passagem | O que a gravação precisa demonstrar |
| --- | --- |
| **Cadastro → análise** | A origem da demanda, o papel do cadastrante, o código gerado, a localização e a abertura do mesmo registro pela tabela. |
| **Análise → complementação → decisão** | O evento que gera a pendência, o pedido do Analista, a resposta na área do Operador vinculado, a conferência do parecer e a decisão registrada. SEI é um caminho alternativo de entrada que merece demonstração própria. |
| **Aprovação → grupo → rodada** | A passagem do registro aprovado ao universo do MAD, o recorte feito pelo Gestor, a matriz associada e o código da rodada usado nas fases. |
| **Julgamento → pesos** | A criação do julgamento pelo Gestor, a comparação pelo especialista, o acompanhamento de respostas, a leitura da consistência e o aproveitamento dos pesos na finalidade correspondente. |
| **Fases e síntese por demanda** | O que cada fase recebe, sua saída visível, a diferença entre prévia, execução e registro e o uso dos índices registrados na síntese. Mostre ao menos uma situação que requer conferência humana. |
| **Síntese, homologação e publicação** | Use uma rodada demonstrativa com a síntese salva. Mostre os estados antes e depois da homologação e da publicação e consulte o resultado no painel público. |

Para continuidade visual, use o mesmo código de demanda e a mesma rodada de demonstração ao atravessar módulos. Identifique em tela o perfil que pode executar a etapa, a decisão que a pessoa toma e qual evidência segue adiante. Capture o retorno de cada operação em ambiente demonstrativo, com dados adequados à divulgação.

## Resultados e encaminhamento para implementação

A tela **Homologação e publicação dos resultados** permite conferir os índices por demanda e formalizar a rodada. O público consulta os indicadores por dimensão em **Resultados da análise multicritério**, com listagem alfabética e filtros por tema e território.

Na tela **Encaminhamentos para implementação**, o Gestor escolhe a rodada homologada, a demanda com índice consolidado, o responsável cadastrado no SICARD e a referência do aval. A confirmação registra o encaminhamento na caixa do responsável, com o remetente e a data. O registro fica com a situação **Encaminhada para implementação**.
