# RPA Clínica Hexa Saúde

Automação em Python que consulta a fila de pacientes da API Hexa Saúde, realiza
agendamentos pela interface web com Selenium e registra os resultados em SQLite.
Uma API FastAPI permite iniciar, consultar, cancelar e reprocessar execuções.

## Requisitos

- Python compatível com as dependências de `requirements.txt`.
- Google Chrome instalado para executar o RPA.
- Acesso ao ambiente da Hexa Saúde e protocolo de homologação/produção autorizado.
- Arquivo `.env` local, fora do controle de versão.

## Configuração

Crie um ambiente virtual e instale as dependências:

```powershell
py -m venv .rpahexa
.\.rpahexa\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Configure estas variáveis no `.env`, na raiz do projeto:

| Variável | Uso | Comportamento |
|---|---|---|
| `K_URL` | URL base da plataforma Hexa | Obrigatória para o RPA e o cliente da integração. |
| `K_PROTOCOLO` | Protocolo da lista de pacientes | Obrigatória; mantenha o valor fora do código e do Git. |
| `K_HEADLESS` | Execução do Chrome sem janela | Opcional; padrão `false`. Aceita `1`, `true`, `yes` ou `sim` como verdadeiro. |
| `RPA_API_KEY` | Chave de acesso às rotas que alteram execuções | Se definida, envie-a no header `X-API-Key`. Se ausente, essas rotas aceitam chamadas sem chave. |
| `RPA_SCHEDULE_INTERVAL_HOURS` | Intervalo do scheduler em horas | Opcional; padrão `0.5` (30 minutos). |
| `RPA_SCHEDULE_CRON` | Agenda em cron de cinco campos | Opcional; quando definida, prevalece sobre o intervalo. |
| `RPA_CORS_ORIGINS` | Origens CORS permitidas, separadas por vírgula | Opcional; padrão `*`. |

Não coloque protocolos, chaves ou credenciais neste README. O banco SQLite não
usa uma variável de ambiente: o caminho atual é `database/process_history.db`.

## Iniciar a API e abrir o Swagger

Na raiz do projeto, com o ambiente virtual ativado, execute:

```powershell
uvicorn api.main:app --host 127.0.0.1 --port 8000 --workers 1
```

O lifespan da API cria as tabelas e inicia o APScheduler. Ao encerrar a API, o
scheduler também é encerrado. Use **um worker**: o controle de concorrência é
uma trava em memória compartilhada entre as rotas e o scheduler daquele
processo.

Com a API em execução, abra:

- Swagger UI: <http://127.0.0.1:8000/docs>
- ReDoc: <http://127.0.0.1:8000/redoc>
- Verificação de saúde: <http://127.0.0.1:8000/health>

No Swagger, para `POST /execucoes`, `POST /execucoes/{IDExecucao}/cancelar` e
`POST /execucoes/{IDExecucao}/reprocessar`, preencha o parâmetro de header
`x-api-key` na própria operação quando `RPA_API_KEY` estiver configurada.

## Rotas da API

| Método e rota | Autenticação | Resposta e finalidade |
|---|---|---|
| `POST /execucoes` | `X-API-Key` se configurada | `202`; registra uma execução manual e agenda o processamento em background. A origem gravada pela rota é `MANUAL`. |
| `GET /execucoes` | Não | `200`; lista execuções recentes. Aceita `limite` (1–500, padrão 50), `deslocamento` (padrão 0), `status` e `origem`. |
| `GET /execucoes/{IDExecucao}` | Não | `200` com execução e itens; `404` se não existir. |
| `POST /execucoes/{IDExecucao}/cancelar` | `X-API-Key` se configurada | `200` quando solicitado; `404` se não existir; `409` se já finalizada. |
| `POST /execucoes/{IDExecucao}/reprocessar` | `X-API-Key` se configurada | `202`; reprocessa itens com falha; `400`, `404` ou `409` conforme validação e estado. |
| `GET /metricas` | Não | `200`; retorna totais, taxa de sucesso, duração média e horários da última/próxima execução. |
| `GET /health` | Não | `200` quando a conexão com o SQLite responde. |

As chamadas manuais à rota de início são gravadas como `MANUAL`, mesmo se o
corpo enviar outra origem. O scheduler cria execuções com origem `AGENDADA`.

## Fluxo da automação

1. A solicitação manual ou o scheduler reserva o robô para evitar concorrência.
2. O sistema consulta a fila da Hexa pelo endpoint GET de listagem.
3. A execução e seus itens são registrados no SQLite.
4. O Selenium preenche o formulário e confere o resumo apresentado pela tela.
5. Após confirmar, o RPA verifica se surgiu uma nova linha correspondente na
   tabela de agendamentos.
6. Somente após essa confirmação, solicita a remoção do paciente da fila por
   PUT.
7. Os resultados, tentativas, horários e erros são persistidos.

Se o agendamento for confirmado, mas a remoção falhar, o item fica marcado no
campo `MensagemErro`. O reprocessamento desse estado repete somente o PUT; ele
não agenda o paciente novamente pelo Selenium. Uma resposta `409` da Hexa,
indicando item já removido, é tratada como sucesso idempotente.

### Diagrama de componentes

```mermaid
flowchart LR
    Cliente[Cliente ou Swagger] --> API[FastAPI]
    API --> ExecService[execution_service]
    API --> Metricas[Rotas de métricas]
    API -.->|POST protegidos| Auth[exigir_api_key]
    Main[api/main.py e lifespan] --> Scheduler[APScheduler]
    Scheduler --> Estado[Reserva e estado da execução]
    ExecService --> Estado
    ExecService --> RPAService[services/rpa_service.py]
    Scheduler --> RPAService
    ExecService --> RPA[rpa.py]
    RPAService --> RPA
    RPA --> Selenium[Selenium e Chrome]
    RPA --> HexaClient[integrations/hexa_api.py]
    RPAService --> HexaClient
    HexaClient --> Hexa[API Hexa Saúde]
    ExecService --> SQLite[(SQLite)]
    Scheduler --> SQLite
    RPAService --> SQLite
    Metricas --> SQLite
```

As datas no SQLite são
persistidas como texto no formato `YYYY-MM-DD HH:MM:SS`, sem microssegundos.


## Scheduler e concorrência

- Sem cron ou intervalo configurado, o job roda a cada 30 minutos.
- `RPA_SCHEDULE_CRON`, quando definido, prevalece sobre
  `RPA_SCHEDULE_INTERVAL_HOURS`.
- Execuções automáticas têm origem `AGENDADA`; as iniciadas pela rota têm
  origem `MANUAL`.
- Se o robô estiver ocupado, a API responde `409`; o job automático é ignorado
  e registra um aviso no log.
- A trava é local ao processo. Não configure múltiplos workers nem múltiplas
  instâncias da API para este projeto sem implementar um mecanismo de lock
  compartilhado.

## Integração Hexa

O fluxo normal usa:

- `GET /api/listagem-paciente-candidato/{protocolo}` para consultar a fila.
- `PUT /api/listagem-paciente-candidato/{protocolo}/remover/{ordem}` para
  retirar da fila o item cujo agendamento foi confirmado.

A função `resetar_lista()` está disponível no cliente de integração, mas não é
usada pelo fluxo normal nem exposta como rota da API. O reset pode afetar os
agendamentos do protocolo; não o execute sem conferir a opção de manter
agendamentos e ter autorização para essa operação.

## Testes

Com o ambiente virtual ativado, execute toda a suíte:

```powershell
python -m unittest discover -s tests -v
```

Resultado da última execução registrada: **55 testes aprovados**.

Os testes automatizados usam SQLite em memória e mocks para Selenium, scheduler
e integração HTTP. Eles não iniciam o Chrome, não acessam a API real da Hexa e
não agendam pacientes. Um teste controlado separado em homologação processou
um paciente e confirmou o agendamento na tela, a remoção da fila e o sucesso
no SQLite; isso não substitui a validação de uma fila completa.

## Limites operacionais conhecidos

- Configure `RPA_API_KEY` para proteger as rotas que alteram execuções. Sem essa
  variável, a autenticação dessas rotas fica desativada.
- O controle de concorrência não é compartilhado entre processos.
- Uma tentativa automática ignorada por ocupação fica no log, não como uma
  execução persistida no SQLite.
- A execução de pacientes reais deve ocorrer somente em ambiente e protocolo
  autorizados, após conferir a fila e os dados apresentados pela tela.
