"""
Lambda: atlas-trigger
Event bridge entre S3 e Step Functions.

Acionada automaticamente quando um arquivo é enviado para uploads/ no S3.
Extrai o sinistro_id do path e inicia o pipeline de processamento IDP.
"""

import json
import boto3
import os
from datetime import datetime, timezone
from urllib.parse import unquote_plus

sfn = boto3.client('stepfunctions', region_name='us-east-2')

STATE_MACHINE_ARN = os.environ.get('STATE_MACHINE_ARN', '')


def lambda_handler(event, context):
    """S3 Event → Start Step Functions."""
    for record in event.get('Records', []):
        bucket = record['s3']['bucket']['name']
        key = unquote_plus(record['s3']['object']['key'])

        print(f"📁 Novo arquivo: s3://{bucket}/{key}")

        # Ignorar pastas e arquivos fora de uploads/
        if not key.startswith('uploads/') or key.endswith('/'):
            print(f"⏭️ Ignorando: {key}")
            continue

        # Path esperado: uploads/{sinistro_id}/{arquivo}
        parts = key.split('/')
        if len(parts) < 3:
            print(f"⚠️ Path inesperado (falta pasta do sinistro): {key}")
            continue

        sinistro_id = parts[1]
        execution_name = f"{sinistro_id}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}"

        sfn.start_execution(
            stateMachineArn=STATE_MACHINE_ARN,
            name=execution_name[:80],
            input=json.dumps({
                'sinistro_id': sinistro_id,
                'bucket': bucket,
                'document_keys': [key]
            })
        )
        print(f"🚀 Pipeline iniciado: {execution_name}")

    return {'statusCode': 200}
