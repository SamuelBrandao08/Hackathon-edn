# 🛡️ Atlas Seguros — IDP com AWS AI Services

[![AWS](https://img.shields.io/badge/AWS-Serverless-FF9900?logo=amazonaws&logoColor=white)](https://aws.amazon.com)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://python.org)
[![CDK](https://img.shields.io/badge/AWS_CDK-2.156-FF9900?logo=amazonaws)](https://docs.aws.amazon.com/cdk)
[![Bedrock](https://img.shields.io/badge/Amazon_Bedrock-Nova_Lite_%2B_Claude-purple)](https://aws.amazon.com/bedrock)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

![Diagrama de Arquitetura](docs/Diagrama_Arquitetura_Atlas.png)

O **Atlas IDP** é uma solução serverless de Processamento Inteligente de Documentos desenvolvida durante o **Hackathon AWS AI Services (Grupo 4)** para automatizar o ciclo completo de abertura e análise de sinistros de uma seguradora. O sistema recebe pacotes de documentos enviados pelos clientes via interface web, armazena-os no Amazon S3 e dispara automaticamente um pipeline orquestrado pelo AWS Step Functions, que utiliza o Amazon Textract para extração de texto via OCR e o Amazon Bedrock (Nova Lite) para classificar cada documento — boletim de ocorrência, laudo técnico, nota fiscal, entre outros — e estruturar seus dados em JSON auditável no DynamoDB. Além do pipeline de processamento, a solução conta com o **Assistente Atlas**, um agente conversacional inteligente que combina busca semântica via S3 Vectors, embeddings gerados pelo Titan Embeddings v2 e respostas contextualizadas pelo Claude Haiku 4.5, permitindo que atendentes e clientes consultem informações de sinistros em linguagem natural, com histórico de conversa preservado entre as interações.

---

## 📐 Arquitetura

![Diagrama de Arquitetura](docs/Diagrama_Arquitetura_Atlas.png)

O pipeline é composto por dois fluxos principais:

### 1. Pipeline IDP (processamento de documentos)
```
Cliente → Frontend Upload (S3)
       → API Gateway → Lambda atlas-api-handler → S3 atlas-sinistros
       → S3 Notification → Lambda atlas-trigger
       → Step Functions atlas-idp-pipeline
       → Lambda atlas-classify
           ├── Amazon Textract  (extração OCR)
           ├── Amazon Bedrock Nova Lite  (classificação + extração de campos)
           └── DynamoDB atlas-operacoes  (auditoria)
```

### 2. Agente Conversacional (RAG)
```
Funcionário → Frontend Chat (S3)
           → API Gateway → Lambda atlas-agent
               ├── Titan Embeddings v2  (vetorização da query)
               ├── S3 Vectors  (busca semântica nos documentos)
               ├── DynamoDB  (histórico de operações)
               └── Claude Haiku 4.5  (resposta contextualizada)
```

---

## 🧩 Componentes

| Recurso | Serviço AWS | Função |
|---|---|---|
| `atlas-sinistros` | S3 | Armazenamento de documentos dos sinistros |
| `atlas-vectors` | S3 Vectors | Índice vetorial para busca semântica (RAG) |
| `atlas-site-upload` | S3 Static Website | Frontend de envio de documentos |
| `atlas-chat` | S3 Static Website | Frontend do assistente virtual |
| `grupo4-atlas-operacoes` | DynamoDB | Registro de operações e histórico de chat |
| `atlas-trigger` | Lambda | S3 Event → inicia Step Functions |
| `atlas-api-handler` | Lambda | CRUD REST de sinistros |
| `atlas-classify` | Lambda | Textract + Bedrock Nova Lite |
| `atlas-agent` | Lambda | Agente RAG conversacional |
| `atlas-idp-pipeline` | Step Functions | Orquestração do pipeline IDP |
| `atlas-trigger-api` | API Gateway | Endpoints REST CRUD |
| `atlas-agent-api` | API Gateway | Endpoint do chatbot |

---

## 🤖 Modelos de IA Utilizados

| Modelo | Uso |
|---|---|
| `amazon.nova-lite-v1:0` | Classificação de documentos e extração de campos estruturados |
| `us.anthropic.claude-haiku-4-5-20251001-v1:0` | Agente conversacional RAG |
| `amazon.titan-embed-text-v2:0` | Geração de embeddings para busca semântica |

---

## 📁 Estrutura do Projeto

```
atlas-idp/
├── app.py                          # Entry point do CDK
├── cdk.json                        # Configuração do CDK CLI
├── requirements.txt                # Dependências Python
├── .env.example                    # Variáveis de ambiente necessárias
│
├── infrastructure/
│   └── atlas_stack.py              # Stack CDK completa (todos os recursos)
│
├── lambda/
│   ├── atlas_trigger/              # S3 → Step Functions
│   │   └── lambda_function.py
│   ├── atlas_api_handler/          # CRUD REST de sinistros
│   │   └── lambda_function.py
│   ├── atlas_classify/             # Textract + Bedrock (pipeline IDP)
│   │   └── lambda_function.py
│   └── atlas_agent/                # Agente RAG conversacional
│       └── lambda_function.py
│
├── frontend/
│   ├── upload/                     # Frontend de envio de documentos
│   │   └── index.html
│   └── chat/                       # Frontend do assistente Atlas
│       └── index.html
│
├── docs/
│   └── Diagrama_Arquitetura_Atlas.png
└── samples/
    └── documents/                  # Documentos de teste (adicione aqui)
```

---

## 🚀 Como Executar

### Pré-requisitos

- Node.js 18+ (`node --version`)
- Python 3.9+
- AWS CLI configurado (`aws configure`)
- Conta AWS com acesso ao Amazon Bedrock na região `us-east-2`

### 1. Instalar o CDK CLI

```bash
npm install -g aws-cdk
cdk --version
```

### 2. Clonar e instalar dependências

```bash
git clone https://github.com/seu-usuario/atlas-idp.git
cd atlas-idp

python3 -m venv .venv
source .venv/bin/activate       # Linux/Mac
# .venv\Scripts\activate.bat    # Windows

pip install -r requirements.txt
```

### 3. Configurar variáveis de ambiente

```bash
cp .env.example .env
# Edite .env com suas configurações
```

### 4. Bootstrap e Deploy

```bash
# Bootstrap (apenas 1x por conta/região)
cdk bootstrap aws://$(aws sts get-caller-identity --query Account --output text)/us-east-2

# Conferir o que será criado
cdk diff

# Deploy
cdk deploy
```

Ao final, o CDK exibe os **Outputs** com as URLs da API e dos frontends.

### 5. Configurar os Frontends

Após o deploy, substitua `YOUR_API_GATEWAY_URL_HERE` nos frontends com as URLs dos outputs:

- `frontend/upload/index.html` → URL do `CrudApiUrl` + `/sinistros`
- `frontend/chat/index.html` → URL do `AgentApiUrl` + `/agent/query`

Faça upload dos HTMLs para os respectivos buckets S3 estáticos.

### 6. Testar

```bash
# Upload de um documento de teste
aws s3 cp samples/documents/exemplo.pdf \
  s3://<SINISTROS_BUCKET>/uploads/SIN-TESTE/exemplo.pdf

# Consultar operações do sinistro
curl https://<CRUD_API>/prod/sinistros/SIN-TESTE

# Testar o agente
curl -X POST https://<AGENT_API>/agent/query \
  -H "Content-Type: application/json" \
  -d '{"query": "Quais documentos foram processados hoje?"}'
```

---

## 🗄️ Schema do DynamoDB

**Tabela:** `grupo4-atlas-operacoes`

| Atributo | Tipo | Descrição |
|---|---|---|
| `sinistro_id` | PK (String) | ID do sinistro ou `CHAT#<session_id>` para histórico |
| `timestamp` | SK (String) | ISO 8601 timestamp da operação |
| `operation` | String | Tipo: `sinistro_aberto`, `textract_concluido`, `classificado`, `chat_message`, ... |
| `document_key` | String | Chave S3 do documento processado |
| `details` | String (JSON) | Detalhes da operação em JSON |
| `cpf` | String | CPF do segurado (indexado via GSI) |

**GSI:** `grupo4-atlas-cpf-index` — busca todos os sinistros de um CPF.

---

## 📡 API Reference

### CRUD de Sinistros (`atlas-trigger-api`)

| Método | Endpoint | Descrição |
|---|---|---|
| `POST` | `/prod/sinistros` | Abre um novo sinistro com upload de documentos |
| `GET` | `/prod/sinistros/{id}` | Consulta operações de um sinistro |
| `GET` | `/prod/sinistros/{cpf}` | Lista sinistros de um CPF (11 dígitos) |
| `PUT` | `/prod/sinistros/{id}` | Atualiza dados de um sinistro |
| `DELETE` | `/prod/sinistros/{id}` | Remove um sinistro |

**POST /sinistros — Body:**
```json
{
  "cpf": "12345678901",
  "nome": "João Silva",
  "email": "joao@email.com",
  "telefone": "(11) 99999-9999",
  "documents": [
    {
      "filename": "boletim.pdf",
      "content_type": "application/pdf",
      "content_base64": "<base64>"
    }
  ]
}
```

### Agente Conversacional (`atlas-agent-api`)

| Método | Endpoint | Descrição |
|---|---|---|
| `POST` | `/agent/query` | Envia uma pergunta ao assistente Atlas |

**POST /agent/query — Body:**
```json
{
  "query": "Qual o status do sinistro SIN-ABC123?",
  "session_id": "SESSION-XPTO1234",
  "sinistro_id": "SIN-ABC123"
}
```

**Resposta:**
```json
{
  "query": "Qual o status do sinistro SIN-ABC123?",
  "answer": "O sinistro SIN-ABC123 foi classificado como Boletim de Ocorrência em 15/03/2024 às 09:16...",
  "session_id": "SESSION-XPTO1234",
  "sources": 3,
  "sinistros_consultados": ["SIN-ABC123"]
}
```

---

## 🧹 Destruir a infraestrutura

```bash
cdk destroy
```

> **Atenção:** Os buckets e a tabela DynamoDB têm `RemovalPolicy.DESTROY` configurado para facilitar testes. Em produção, use `RETAIN`.

---

## 👥 Time

**Grupo 4 — Hackathon AWS AI Services**

Mentores: Samuel Sá, Jusimar Silva, Wilian Uhlmann

---

## 📄 Licença

MIT — veja [LICENSE](LICENSE) para detalhes.
