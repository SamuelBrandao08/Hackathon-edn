"""
Lambda: atlas-classify
Pipeline IDP: extrai texto via Textract e classifica/estrutura via Amazon Bedrock Nova Lite.

Parte do Step Functions atlas-idp-pipeline.
Recebe: { sinistro_id, bucket, document_keys }
Retorna: { sinistro_id, bucket, document_keys, results: [ { key, classification, extractedFields } ] }
"""

import json
import logging
import os
import boto3
from datetime import datetime, timezone

logger = logging.getLogger()
logger.setLevel(logging.INFO)

textract = boto3.client('textract', region_name='us-east-2')
bedrock = boto3.client('bedrock-runtime', region_name='us-east-2')
dynamodb = boto3.resource('dynamodb', region_name='us-east-2')
table = dynamodb.Table(os.environ.get('TABLE_NAME', 'grupo4-atlas-operacoes'))

# Modelo validado e liberado na conta do hackathon
MODEL_ID = 'amazon.nova-lite-v1:0'

DOCUMENT_TYPES = [
    'FORMULARIO_ABERTURA_SINISTRO',
    'BOLETIM_OCORRENCIA',
    'LAUDO_TECNICO_MEDICO',
    'NOTA_FISCAL_ORCAMENTO',
    'DOCUMENTO_IDENTIDADE',
    'COMPROVANTE_RECIBO',
    'OUTRO',
]

SYSTEM_PROMPT = f"""Você é um classificador e extrator de documentos para uma seguradora chamada Atlas Seguros.
Você recebe texto bruto extraído via OCR de um documento de sinistro.

Sua tarefa:
1. Classificar o documento em UMA das categorias: {", ".join(DOCUMENT_TYPES)}
2. Extrair os campos relevantes para aquele tipo
3. Indicar confiança: "high", "medium" ou "low"

Campos por tipo (use null se não encontrar):
- FORMULARIO_ABERTURA_SINISTRO: nome_segurado, numero_apolice, data_sinistro, tipo_sinistro, descricao
- BOLETIM_OCORRENCIA: numero_boletim, data_ocorrencia, local, autoridade, descricao
- LAUDO_TECNICO_MEDICO: nome_profissional, registro_profissional, data_laudo, diagnostico_ou_avaliacao, valor_estimado
- NOTA_FISCAL_ORCAMENTO: emissor, cnpj_cpf, data_emissao, valor_total, itens
- DOCUMENTO_IDENTIDADE: nome_completo, numero_documento, tipo_documento, data_nascimento
- COMPROVANTE_RECIBO: emissor, valor, data, descricao
- OUTRO: resumo_conteudo

Responda APENAS com JSON válido, sem markdown:
{{"documentType": "...", "confidence": "...", "extractedFields": {{...}}}}
"""


def extract_text_with_textract(bucket, key):
    """Extrai texto bruto via Textract DetectDocumentText."""
    response = textract.detect_document_text(
        Document={'S3Object': {'Bucket': bucket, 'Name': key}}
    )
    lines = [
        block['Text']
        for block in response.get('Blocks', [])
        if block['BlockType'] == 'LINE'
    ]
    return '\n'.join(lines)


def classify_with_bedrock(text):
    """Classifica e extrai campos via Amazon Bedrock Nova Lite."""
    # Trunca texto muito longo (Nova Lite suporta ~300K tokens, mas 15K chars é suficiente)
    if len(text) > 15000:
        text = text[:15000]

    body = {
        'schemaVersion': 'messages-v1',
        'system': [{'text': SYSTEM_PROMPT}],
        'messages': [
            {'role': 'user', 'content': [{'text': f'Texto do documento:\n\n{text}'}]}
        ],
        'inferenceConfig': {'maxTokens': 1024, 'temperature': 0},
    }

    response = bedrock.invoke_model(
        modelId=MODEL_ID,
        body=json.dumps(body),
        contentType='application/json',
        accept='application/json',
    )
    result = json.loads(response['body'].read())
    raw_text = result['output']['message']['content'][0]['text'].strip()

    # Sanitiza cercas de markdown se o modelo as incluir
    if raw_text.startswith('```'):
        raw_text = raw_text.strip('`')
        if raw_text.lower().startswith('json'):
            raw_text = raw_text[4:].strip()

    classification = json.loads(raw_text)

    if classification.get('documentType') not in DOCUMENT_TYPES:
        classification['documentType'] = 'OUTRO'
        classification['confidence'] = 'low'

    return classification


def log_operation(sinistro_id, document_key, operation, details):
    """Registra operação no DynamoDB para auditoria."""
    try:
        table.put_item(Item={
            'sinistro_id': sinistro_id,
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'operation': operation,
            'document_key': document_key,
            'details': json.dumps(details, ensure_ascii=False),
        })
    except Exception as e:
        logger.error('Erro ao registrar operação no DynamoDB: %s', str(e))


def lambda_handler(event, context):
    logger.info('Evento recebido: %s', json.dumps(event)[:500])

    sinistro_id = event.get('sinistro_id', 'UNKNOWN')
    bucket = event.get('bucket', '')
    document_keys = event.get('document_keys', [])

    results = []

    for key in document_keys:
        logger.info('Processando: %s', key)
        log_operation(sinistro_id, key, 'textract_iniciado', {'bucket': bucket})

        try:
            extracted_text = extract_text_with_textract(bucket, key)
            log_operation(sinistro_id, key, 'textract_concluido',
                          {'chars': len(extracted_text)})

            if not extracted_text.strip():
                logger.warning('Texto vazio para %s', key)
                results.append({
                    'key': key,
                    'classification': {'documentType': 'OUTRO', 'confidence': 'low', 'extractedFields': {}},
                    'status': 'empty_document'
                })
                continue

            classification = classify_with_bedrock(extracted_text)
            log_operation(sinistro_id, key, 'classificado', {
                'documentType': classification.get('documentType'),
                'confidence': classification.get('confidence'),
            })

            results.append({
                'key': key,
                'classification': classification,
                'status': 'processed'
            })

        except Exception as e:
            logger.error('Erro ao processar %s: %s', key, str(e))
            log_operation(sinistro_id, key, 'erro_processamento', {'error': str(e)})
            results.append({'key': key, 'status': 'error', 'error': str(e)})

    return {**event, 'results': results}
