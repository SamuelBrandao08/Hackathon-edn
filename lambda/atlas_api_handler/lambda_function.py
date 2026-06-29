"""Lambda atlas-api-handler: Router REST para operações CRUD de sinistros."""

import json
import os
import uuid
import base64
import boto3
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Key

s3 = boto3.client('s3', region_name='us-east-2')
dynamodb = boto3.resource('dynamodb', region_name='us-east-2')
table = dynamodb.Table(os.environ.get('TABLE_NAME', 'grupo4-atlas-operacoes'))

BUCKET = os.environ.get('BUCKET_NAME', 'grupo4-atlas-sinistros-hackathon')
CPF_INDEX = 'grupo4-atlas-cpf-index'


def lambda_handler(event, context):
    http_method = event.get('httpMethod', '')
    path_params = event.get('pathParameters') or {}
    query_params = event.get('queryStringParameters') or {}

    try:
        if http_method == 'POST':
            return post_sinistro(event)
        elif http_method == 'GET' and 'id' in path_params:
            sinistro_or_cpf = path_params['id']
            if sinistro_or_cpf.isdigit() and len(sinistro_or_cpf) == 11:
                return get_by_cpf(sinistro_or_cpf)
            return get_sinistro(sinistro_or_cpf)
        elif http_method == 'PUT' and 'id' in path_params:
            return put_sinistro(path_params['id'], event)
        elif http_method == 'DELETE' and 'id' in path_params:
            return delete_sinistro(path_params['id'])
        else:
            return response(400, {'error': 'Rota nao encontrada'})
    except Exception as e:
        print(f"Erro: {str(e)}")
        return response(500, {'error': str(e)})


def post_sinistro(event):
    body = json.loads(event.get('body', '{}'))
    sinistro_id = body.get('sinistro_id', f"SIN-{uuid.uuid4().hex[:8].upper()}")
    documents = body.get('documents', [])
    cpf = body.get('cpf', '')
    nome = body.get('nome', '')
    email = body.get('email', '')
    telefone = body.get('telefone', '')

    if not documents:
        return response(400, {'error': 'Nenhum documento enviado'})

    uploaded_keys = []
    for doc in documents:
        key = f"uploads/{sinistro_id}/{doc['filename']}"
        s3.put_object(
            Bucket=BUCKET, Key=key,
            Body=base64.b64decode(doc['content_base64']),
            ContentType=doc.get('content_type', 'application/octet-stream')
        )
        uploaded_keys.append(key)

    timestamp = datetime.now(timezone.utc).isoformat()
    item = {
        'sinistro_id': sinistro_id,
        'timestamp': timestamp,
        'operation': 'sinistro_aberto',
        'document_key': 'formulario_cliente',
        'details': json.dumps({
            'nome': nome, 'email': email, 'telefone': telefone,
            'documents_uploaded': len(uploaded_keys)
        }, ensure_ascii=False)
    }
    if cpf:
        item['cpf'] = cpf

    table.put_item(Item=item)

    return response(202, {
        'sinistro_id': sinistro_id,
        'documents_uploaded': len(uploaded_keys),
        'status': 'processing'
    })


def get_sinistro(sinistro_id):
    result = table.query(KeyConditionExpression=Key('sinistro_id').eq(sinistro_id))
    items = result.get('Items', [])
    if not items:
        return response(404, {'error': f'Sinistro {sinistro_id} nao encontrado'})

    operations = [
        {
            'timestamp': i['timestamp'],
            'operation': i.get('operation', ''),
            'document_key': i.get('document_key', ''),
            'details': i.get('details', '{}')
        }
        for i in items
    ]
    return response(200, {
        'sinistro_id': sinistro_id,
        'total_operations': len(operations),
        'operations': operations
    })


def get_by_cpf(cpf):
    """Busca todos os sinistros de um CPF usando o GSI."""
    result = table.query(
        IndexName=CPF_INDEX,
        KeyConditionExpression=Key('cpf').eq(cpf)
    )
    items = result.get('Items', [])
    if not items:
        return response(404, {'error': f'Nenhum sinistro encontrado para CPF {cpf}'})

    sinistros = [
        {
            'sinistro_id': i['sinistro_id'],
            'timestamp': i['timestamp'],
            'operation': i.get('operation', '')
        }
        for i in items
    ]
    return response(200, {'cpf': cpf, 'total_sinistros': len(sinistros), 'sinistros': sinistros})


def put_sinistro(sinistro_id, event):
    body = json.loads(event.get('body', '{}'))
    timestamp = datetime.now(timezone.utc).isoformat()
    table.put_item(Item={
        'sinistro_id': sinistro_id,
        'timestamp': timestamp,
        'operation': 'manual_update',
        'document_key': body.get('document_key', 'manual'),
        'details': json.dumps(body.get('updates', {}), ensure_ascii=False)
    })
    return response(200, {
        'sinistro_id': sinistro_id,
        'status': 'updated',
        'updated_at': timestamp
    })


def delete_sinistro(sinistro_id):
    result = table.query(KeyConditionExpression=Key('sinistro_id').eq(sinistro_id))
    items = result.get('Items', [])
    if not items:
        return response(404, {'error': f'Sinistro {sinistro_id} nao encontrado'})
    for item in items:
        table.delete_item(Key={
            'sinistro_id': item['sinistro_id'],
            'timestamp': item['timestamp']
        })
    return response(200, {
        'sinistro_id': sinistro_id,
        'status': 'deleted',
        'records_removed': len(items)
    })


def response(status_code, body):
    return {
        'statusCode': status_code,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Methods': 'GET,POST,PUT,DELETE,OPTIONS',
            'Access-Control-Allow-Headers': 'Content-Type'
        },
        'body': json.dumps(body, ensure_ascii=False)
    }
