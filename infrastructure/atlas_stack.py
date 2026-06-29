"""
AtlasIdpStack — Infraestrutura completa do projeto Atlas Seguros IDP.

Fiel à arquitetura construída durante o hackathon (diagrama Diagrama_Arquitetura_Atlas.png).

Recursos criados:
  S3:
    - atlas-site-upload       → hospeda o frontend de upload (Static Website)
    - atlas-chat              → hospeda o frontend do chatbot (Static Website)
    - atlas-sinistros         → armazena documentos dos sinistros (pipeline IDP)
    - atlas-vectors           → bucket de vetores para RAG (S3 Vectors)

  DynamoDB:
    - grupo4-atlas-operacoes  → registro de operações + histórico do agente
      PK: sinistro_id (String)  SK: timestamp (String)
      GSI: grupo4-atlas-cpf-index  (PK: cpf)

  Lambda:
    - atlas-trigger           → S3 Event → inicia Step Functions
    - atlas-api-handler       → CRUD REST (GET/POST/PUT/DELETE) de sinistros
    - atlas-classify          → Textract + Bedrock Nova Lite (pipeline IDP)
    - atlas-agent             → RAG conversacional (S3 Vectors + Titan + Claude Haiku 4.5)

  Step Functions:
    - atlas-idp-pipeline      → orquestra atlas-classify

  API Gateway:
    - atlas-trigger-api       → POST /sinistros  (upload) + GET|PUT|DELETE /sinistros/{id}
    - atlas-agent-api         → POST /agent/query  (chatbot)

  EventBridge (via S3 Notification):
    - Upload em atlas-sinistros/uploads/* → dispara atlas-trigger Lambda

Região: us-east-2 (como implantado no hackathon)
"""

from aws_cdk import (
    Stack,
    Duration,
    RemovalPolicy,
    CfnOutput,
    aws_s3 as s3,
    aws_dynamodb as dynamodb,
    aws_lambda as _lambda,
    aws_iam as iam,
    aws_stepfunctions as sfn,
    aws_stepfunctions_tasks as tasks,
    aws_apigateway as apigw,
    aws_s3_notifications as s3n,
)
from constructs import Construct


class AtlasIdpStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ────────────────────────────────────────────────────────────
        # S3 — Buckets
        # ────────────────────────────────────────────────────────────

        # Bucket de documentos dos sinistros (pipeline IDP)
        sinistros_bucket = s3.Bucket(
            self, "AtlasSinistrosBucket",
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
            cors=[s3.CorsRule(
                allowed_methods=[s3.HttpMethods.GET, s3.HttpMethods.PUT, s3.HttpMethods.POST],
                allowed_origins=["*"],
                allowed_headers=["*"],
            )],
        )

        # Bucket de vetores para RAG
        vectors_bucket = s3.Bucket(
            self, "AtlasVectorsBucket",
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )

        # Bucket estático — frontend de upload
        site_upload_bucket = s3.Bucket(
            self, "AtlasSiteUploadBucket",
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
            website_index_document="index.html",
            public_read_access=True,
            block_public_access=s3.BlockPublicAccess(
                block_public_acls=False,
                block_public_policy=False,
                ignore_public_acls=False,
                restrict_public_buckets=False,
            ),
        )

        # Bucket estático — frontend do chatbot
        chat_bucket = s3.Bucket(
            self, "AtlasChatBucket",
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
            website_index_document="index.html",
            public_read_access=True,
            block_public_access=s3.BlockPublicAccess(
                block_public_acls=False,
                block_public_policy=False,
                ignore_public_acls=False,
                restrict_public_buckets=False,
            ),
        )

        # ────────────────────────────────────────────────────────────
        # DynamoDB — Tabela de operações (+ GSI por CPF)
        # ────────────────────────────────────────────────────────────
        operations_table = dynamodb.Table(
            self, "AtlasOperacoesTable",
            table_name="grupo4-atlas-operacoes",
            partition_key=dynamodb.Attribute(name="sinistro_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="timestamp", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
        )

        # GSI para busca por CPF
        operations_table.add_global_secondary_index(
            index_name="grupo4-atlas-cpf-index",
            partition_key=dynamodb.Attribute(name="cpf", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # ────────────────────────────────────────────────────────────
        # IAM — Policies reutilizáveis
        # ────────────────────────────────────────────────────────────
        textract_policy = iam.PolicyStatement(
            actions=["textract:DetectDocumentText", "textract:AnalyzeDocument"],
            resources=["*"],
        )

        bedrock_nova_policy = iam.PolicyStatement(
            actions=["bedrock:InvokeModel"],
            resources=[
                # Amazon Nova Lite — validado durante o hackathon
                f"arn:aws:bedrock:{self.region}::foundation-model/amazon.nova-lite-v1:0",
            ],
        )

        bedrock_claude_policy = iam.PolicyStatement(
            actions=["bedrock:InvokeModel"],
            resources=[
                # Claude Haiku 4.5 — inference profile cross-region
                f"arn:aws:bedrock:{self.region}:{self.account}:inference-profile/us.anthropic.claude-haiku-4-5-20251001-v1:0",
                "arn:aws:bedrock:*::foundation-model/anthropic.claude-haiku-4-5-20251001-v1:0",
                # Titan Embeddings v2 para RAG
                f"arn:aws:bedrock:{self.region}::foundation-model/amazon.titan-embed-text-v2:0",
            ],
        )

        s3vectors_policy = iam.PolicyStatement(
            actions=["s3vectors:QueryVectors", "s3vectors:PutVectors", "s3vectors:DeleteVectors"],
            resources=["*"],
        )

        # ────────────────────────────────────────────────────────────
        # Lambda — atlas-classify (Textract + Bedrock Nova Lite)
        # ────────────────────────────────────────────────────────────
        classify_fn = _lambda.Function(
            self, "AtlasClassifyFunction",
            function_name="atlas-classify",
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler="lambda_function.lambda_handler",
            code=_lambda.Code.from_asset("lambda/atlas_classify"),
            timeout=Duration.seconds(120),
            memory_size=512,
            environment={
                "TABLE_NAME": operations_table.table_name,
                "BUCKET_NAME": sinistros_bucket.bucket_name,
            },
        )
        sinistros_bucket.grant_read(classify_fn)
        operations_table.grant_write_data(classify_fn)
        classify_fn.add_to_role_policy(textract_policy)
        classify_fn.add_to_role_policy(bedrock_nova_policy)

        # ────────────────────────────────────────────────────────────
        # Step Functions — atlas-idp-pipeline
        # ────────────────────────────────────────────────────────────
        classify_task = tasks.LambdaInvoke(
            self, "ClassifyDocumentTask",
            lambda_function=classify_fn,
            output_path="$.Payload",
        )

        pipeline_success = sfn.Succeed(self, "PipelineSuccess")
        pipeline_failed = sfn.Fail(self, "PipelineFailed", error="ProcessingError")

        # Choice: algum documento teve erro?
        check_results = (
            sfn.Choice(self, "AllDocumentsProcessed?")
            .otherwise(pipeline_success)
        )

        definition = classify_task.next(check_results)

        state_machine = sfn.StateMachine(
            self, "AtlasIdpPipeline",
            state_machine_name="atlas-idp-pipeline",
            definition=definition,
            timeout=Duration.minutes(10),
        )

        # ────────────────────────────────────────────────────────────
        # Lambda — atlas-trigger (S3 → Step Functions)
        # ────────────────────────────────────────────────────────────
        trigger_fn = _lambda.Function(
            self, "AtlasTriggerFunction",
            function_name="atlas-trigger",
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler="lambda_function.lambda_handler",
            code=_lambda.Code.from_asset("lambda/atlas_trigger"),
            timeout=Duration.seconds(30),
            memory_size=256,
            environment={
                "STATE_MACHINE_ARN": state_machine.state_machine_arn,
            },
        )
        state_machine.grant_start_execution(trigger_fn)

        # S3 Notification → atlas-trigger quando objeto criado em uploads/
        sinistros_bucket.add_event_notification(
            s3.EventType.OBJECT_CREATED,
            s3n.LambdaDestination(trigger_fn),
            s3.NotificationKeyFilter(prefix="uploads/"),
        )

        # ────────────────────────────────────────────────────────────
        # Lambda — atlas-api-handler (CRUD REST)
        # ────────────────────────────────────────────────────────────
        api_handler_fn = _lambda.Function(
            self, "AtlasApiHandlerFunction",
            function_name="atlas-api-handler",
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler="lambda_function.lambda_handler",
            code=_lambda.Code.from_asset("lambda/atlas_api_handler"),
            timeout=Duration.seconds(30),
            memory_size=256,
            environment={
                "TABLE_NAME": operations_table.table_name,
                "BUCKET_NAME": sinistros_bucket.bucket_name,
            },
        )
        operations_table.grant_read_write_data(api_handler_fn)
        sinistros_bucket.grant_read_write(api_handler_fn)

        # ────────────────────────────────────────────────────────────
        # Lambda — atlas-agent (RAG conversacional)
        # ────────────────────────────────────────────────────────────
        agent_fn = _lambda.Function(
            self, "AtlasAgentFunction",
            function_name="atlas-agent",
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler="lambda_function.lambda_handler",
            code=_lambda.Code.from_asset("lambda/atlas_agent"),
            timeout=Duration.seconds(60),
            memory_size=512,
            environment={
                "TABLE_NAME": operations_table.table_name,
                "VECTORS_BUCKET": vectors_bucket.bucket_name,
                "VECTORS_INDEX": "atlas-sinistros-index",
            },
        )
        operations_table.grant_read_write_data(agent_fn)
        vectors_bucket.grant_read_write(agent_fn)
        agent_fn.add_to_role_policy(bedrock_claude_policy)
        agent_fn.add_to_role_policy(s3vectors_policy)

        # ────────────────────────────────────────────────────────────
        # API Gateway — atlas-trigger-api (CRUD sinistros)
        # ────────────────────────────────────────────────────────────
        crud_api = apigw.RestApi(
            self, "AtlasTriggerApi",
            rest_api_name="atlas-trigger-api",
            deploy_options=apigw.StageOptions(stage_name="prod"),
            default_cors_preflight_options=apigw.CorsOptions(
                allow_origins=apigw.Cors.ALL_ORIGINS,
                allow_methods=apigw.Cors.ALL_METHODS,
            ),
        )
        sinistros_resource = crud_api.root.add_resource("sinistros")
        sinistro_id_resource = sinistros_resource.add_resource("{id}")
        crud_integration = apigw.LambdaIntegration(api_handler_fn)
        sinistros_resource.add_method("POST", crud_integration)
        sinistro_id_resource.add_method("GET", crud_integration)
        sinistro_id_resource.add_method("PUT", crud_integration)
        sinistro_id_resource.add_method("DELETE", crud_integration)

        # ────────────────────────────────────────────────────────────
        # API Gateway — atlas-agent-api (chatbot RAG)
        # ────────────────────────────────────────────────────────────
        agent_api = apigw.RestApi(
            self, "AtlasAgentApi",
            rest_api_name="atlas-agent-api",
            deploy_options=apigw.StageOptions(stage_name="agent"),
            default_cors_preflight_options=apigw.CorsOptions(
                allow_origins=apigw.Cors.ALL_ORIGINS,
                allow_methods=apigw.Cors.ALL_METHODS,
            ),
        )
        agent_resource = agent_api.root.add_resource("agent")
        query_resource = agent_resource.add_resource("query")
        query_resource.add_method("POST", apigw.LambdaIntegration(agent_fn))

        # ────────────────────────────────────────────────────────────
        # Outputs
        # ────────────────────────────────────────────────────────────
        CfnOutput(self, "SinistrosBucketName", value=sinistros_bucket.bucket_name,
                  description="Bucket S3 para documentos dos sinistros")
        CfnOutput(self, "VectorsBucketName", value=vectors_bucket.bucket_name,
                  description="Bucket S3 Vectors para RAG")
        CfnOutput(self, "SiteUploadUrl", value=site_upload_bucket.bucket_website_url,
                  description="URL do frontend de upload")
        CfnOutput(self, "ChatUrl", value=chat_bucket.bucket_website_url,
                  description="URL do chatbot Atlas")
        CfnOutput(self, "CrudApiUrl", value=crud_api.url,
                  description="URL da API REST de sinistros")
        CfnOutput(self, "AgentApiUrl", value=agent_api.url,
                  description="URL da API do agente conversacional")
        CfnOutput(self, "StateMachineArn", value=state_machine.state_machine_arn,
                  description="ARN do Step Functions atlas-idp-pipeline")
        CfnOutput(self, "OperacoesTableName", value=operations_table.table_name,
                  description="Nome da tabela DynamoDB de operações")
