"""
Lambda: atlas-agent
Agente conversacional com RAG usando S3 Vectors + Titan Embeddings + Claude Haiku 4.5.

Fluxo:
1. Recebe query do usuário (via API Gateway)
2. Contextualiza com histórico da conversa (DynamoDB)
3. Gera embedding com Titan Embeddings v2
4. Busca documentos semanticamente relevantes no S3 Vectors
5. Consulta operações no DynamoDB
6. Monta contexto e chama Claude Haiku 4.5 para resposta
7. Salva histórico da conversa
"""

import json
import boto3
import os
import uuid
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key

bedrock = boto3.client('bedrock-runtime', region_name='us-east-2')
s3vectors = boto3.client('s3vectors', region_name='us-east-2')
dynamodb = boto3.resource('dynamodb', region_name='us-east-2')
table = dynamodb.Table(os.environ.get('TABLE_NAME', 'grupo4-atlas-operacoes'))

VECTORS_BUCKET = os.environ.get('VECTORS_BUCKET', 'grupo4-atlas-vectors')
VECTORS_INDEX = os.environ.get('VECTORS_INDEX', 'atlas-sinistros-index')
MODEL_ID = 'us.anthropic.claude-haiku-4-5-20251001-v1:0'
MAX_HISTORY = 10


def invoke_llm(system_prompt, messages, max_tokens=1000):
    response = bedrock.invoke_model(
        modelId=MODEL_ID,
        body=json.dumps({
            'anthropic_version': 'bedrock-2023-05-31',
            'max_tokens': max_tokens,
            'temperature': 0.3,
            'system': system_prompt,
            'messages': messages
        }),
        contentType='application/json',
        accept='application/json'
    )
    body = json.loads(response['body'].read())
    return body['content'][0]['text']


def lambda_handler(event, context):
    print('===== EVENT RECEBIDO =====')
    print(json.dumps(event, default=str))
    print('=========================')

    if 'body' in event:
        body = json.loads(event.get('body', '{}'))
    else:
        body = event

    query = body.get('query', '')
    session_id = body.get('session_id', '')
    sinistro_id_filter = body.get('sinistro_id', None)

    if not query:
        return format_response(400, {'error': 'Campo "query" obrigatorio'})

    if not session_id:
        session_id = f"SESSION-{uuid.uuid4().hex[:8].upper()}"

    print(f'Pergunta: {query} | Sessao: {session_id}')

    conversation_history = get_conversation_history(session_id)
    contextualized_query = contextualize_query(query, conversation_history)

    # Gerar embedding com Titan Embeddings v2
    embed_response = bedrock.invoke_model(
        modelId='amazon.titan-embed-text-v2:0',
        body=json.dumps({'inputText': contextualized_query[:8000], 'dimensions': 1024}),
        contentType='application/json',
        accept='application/json'
    )
    query_embedding = json.loads(embed_response['body'].read())['embedding']

    # Buscar vetores semanticamente relevantes no S3 Vectors
    try:
        search_results = s3vectors.query_vectors(
            vectorBucketName=VECTORS_BUCKET,
            indexName=VECTORS_INDEX,
            queryVector={'float32': query_embedding},
            topK=5,
            returnMetadata=True
        )
        vectors = search_results.get('vectors', [])
    except Exception as e:
        print(f'S3 Vectors indisponivel: {e}')
        vectors = []

    # Montar contexto de documentos
    context_parts = []
    sinistro_ids = set()
    for v in vectors:
        metadata = v.get('metadata', {})
        sid = metadata.get('sinistro_id', '')
        sinistro_ids.add(sid)
        context_parts.append(
            f"Sinistro: {sid}\nTipo: {metadata.get('tipo_documento', 'N/A')}\nDados: {metadata.get('text_preview', 'N/A')}\n"
        )

    # Consultar histórico de operações no DynamoDB
    dynamo_context = []
    target_sinistros = [sinistro_id_filter] if sinistro_id_filter else list(sinistro_ids)[:3]
    for sid in target_sinistros:
        if sid:
            result = table.query(KeyConditionExpression=Key('sinistro_id').eq(sid))
            for item in result.get('Items', [])[:5]:
                dynamo_context.append(
                    f"- {item.get('timestamp', '')[:19]} | {item.get('operation', '')} | {item.get('document_key', '')}"
                )

    docs_text = '\n---\n'.join(context_parts) if context_parts else 'Nenhum documento encontrado.'
    ops_text = '\n'.join(dynamo_context) if dynamo_context else 'Sem historico.'

    system_prompt = f"""Voce e o assistente virtual da Atlas Seguros. Seu nome e Atlas.
Ajude atendentes e clientes a consultar informacoes sobre sinistros.
REGRAS:
- Use APENAS as informacoes fornecidas
- Se nao encontrar, diga claramente
- Seja direto e objetivo
- Responda em portugues

DOCUMENTOS:
{docs_text}

HISTORICO DE OPERACOES:
{ops_text}"""

    messages = build_messages_with_history(conversation_history, query)
    answer = invoke_llm(system_prompt, messages)
    print(f'Resposta ({len(answer)} chars)')

    save_to_history(session_id, query, answer)

    return format_response(200, {
        'query': query,
        'answer': answer,
        'session_id': session_id,
        'sources': len(vectors),
        'sinistros_consultados': list(sinistro_ids)
    })


def get_conversation_history(session_id):
    try:
        result = table.query(
            KeyConditionExpression=Key('sinistro_id').eq(f"CHAT#{session_id}"),
            ScanIndexForward=True,
            Limit=MAX_HISTORY
        )
        history = []
        for item in result.get('Items', []):
            details = json.loads(item.get('details', '{}'))
            if details.get('role') and details.get('content'):
                history.append({'role': details['role'], 'content': details['content']})
        return history
    except Exception:
        return []


def save_to_history(session_id, user_query, assistant_answer):
    timestamp = datetime.now(timezone.utc).isoformat()
    try:
        table.put_item(Item={
            'sinistro_id': f"CHAT#{session_id}",
            'timestamp': f"{timestamp}#user",
            'operation': 'chat_message',
            'document_key': 'agent',
            'details': json.dumps({'role': 'user', 'content': user_query}, ensure_ascii=False)
        })
        table.put_item(Item={
            'sinistro_id': f"CHAT#{session_id}",
            'timestamp': f"{timestamp}#assistant",
            'operation': 'chat_message',
            'document_key': 'agent',
            'details': json.dumps({'role': 'assistant', 'content': assistant_answer}, ensure_ascii=False)
        })
    except Exception as e:
        print(f'Erro ao salvar historico: {e}')


def contextualize_query(query, history):
    if not history:
        return query
    followup_indicators = ['dele', 'dela', 'desse', 'dessa', 'disso', 'ele', 'ela',
                           'mesmo', 'mesma', 'anterior', 'esse', 'essa', 'isso']
    is_followup = (len(query.split()) <= 6 or
                   any(ind in query.lower() for ind in followup_indicators))
    if not is_followup:
        return query
    recent = '\n'.join([f"{m['role']}: {m['content']}" for m in history[-4:]])
    return f"{recent}\nFollow-up: {query}"


def build_messages_with_history(history, current_query):
    messages = []
    for msg in history[-6:]:
        messages.append({'role': msg['role'], 'content': msg['content']})
    messages.append({'role': 'user', 'content': current_query})
    return messages


def format_response(status_code, body):
    return {
        'statusCode': status_code,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Methods': 'POST,OPTIONS',
            'Access-Control-Allow-Headers': 'Content-Type'
        },
        'body': json.dumps(body, ensure_ascii=False)
    }
