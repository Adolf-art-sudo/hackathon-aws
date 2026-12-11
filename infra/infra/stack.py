from pathlib import Path

from aws_cdk import (
    CfnOutput,
    Duration,
    RemovalPolicy,
    Stack,
    aws_amplify as amplify,
    aws_apigatewayv2 as apigw,
    aws_apigatewayv2_integrations as integrations,
    aws_dynamodb as ddb,
    aws_iam as iam,
    aws_lambda as lambda_,
    aws_logs as logs,
)
from constructs import Construct

BACKEND = Path(__file__).resolve().parents[2] / "backend"
INGEST_TOKEN_PARAM = "/paisa-pakka/ingest-token"  # SecureString, created by scripts/deploy.sh
DEFAULT_MODEL_ID = "apac.amazon.nova-lite-v1:0"


class PaisaPakkaStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)
        model_id = self.node.try_get_context("model_id") or DEFAULT_MODEL_ID

        # ---- data -------------------------------------------------------
        payments = ddb.TableV2(
            self, "Payments",
            partition_key=ddb.Attribute(name="txn_id", type=ddb.AttributeType.STRING),
            billing=ddb.Billing.on_demand(),
            removal_policy=RemovalPolicy.RETAIN,
        )
        audit = ddb.TableV2(
            self, "AuditLog",
            partition_key=ddb.Attribute(name="day", type=ddb.AttributeType.STRING),
            sort_key=ddb.Attribute(name="sk", type=ddb.AttributeType.STRING),
            billing=ddb.Billing.on_demand(),
            global_secondary_indexes=[ddb.GlobalSecondaryIndexPropsV2(
                index_name="by_event",
                partition_key=ddb.Attribute(name="event", type=ddb.AttributeType.STRING),
                sort_key=ddb.Attribute(name="ts", type=ddb.AttributeType.STRING),
            )],
            removal_policy=RemovalPolicy.RETAIN,
        )

        # ---- frontend hosting (manual zip deploys, no repo connection) ----
        web = amplify.CfnApp(self, "Web", name="paisa-pakka", platform="WEB")
        amplify.CfnBranch(self, "WebMain", app_id=web.attr_app_id, branch_name="main", stage="PRODUCTION")
        web_origin = f"https://main.{web.attr_default_domain}"

        # ---- API lambda ----------------------------------------------------
        fn = lambda_.Function(
            self, "Api",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="paisa.handler.main",
            code=lambda_.Code.from_asset(
                str(BACKEND),
                exclude=["tests", "**/__pycache__", ".pytest_cache", "*.pyc", "requirements*.txt"],
            ),
            memory_size=512,
            timeout=Duration.seconds(29),
            environment={
                "PAYMENTS_TABLE": payments.table_name,
                "AUDIT_TABLE": audit.table_name,
                "MODEL_ID": model_id,
                "INGEST_TOKEN_PARAM": INGEST_TOKEN_PARAM,
            },
            log_group=logs.LogGroup(
                self, "ApiLogs", retention=logs.RetentionDays.ONE_WEEK, removal_policy=RemovalPolicy.DESTROY),
        )

        # payments: read + insert only (claiming/updating comes in Step 3)
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["dynamodb:PutItem", "dynamodb:GetItem", "dynamodb:Scan", "dynamodb:Query"],
            resources=[payments.table_arn],
        ))
        # audit_log: append + read only. No UpdateItem/DeleteItem anywhere -> append-only by IAM.
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["dynamodb:PutItem", "dynamodb:Query"],
            resources=[audit.table_arn, f"{audit.table_arn}/index/*"],
        ))
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["ssm:GetParameter"],
            resources=[self.format_arn(service="ssm", resource="parameter", resource_name=INGEST_TOKEN_PARAM.lstrip("/"))],
        ))
        # Cross-region inference profiles (apac./au./global.) route to models in other Regions.
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["bedrock:InvokeModel"],
            resources=[
                f"arn:aws:bedrock:{self.region}:{self.account}:inference-profile/*",
                "arn:aws:bedrock:*::foundation-model/*",
            ],
        ))

        api = apigw.HttpApi(
            self, "HttpApi",
            api_name="paisa-pakka",
            cors_preflight=apigw.CorsPreflightOptions(
                allow_origins=[web_origin, "http://localhost:5173"],
                allow_methods=[apigw.CorsHttpMethod.GET, apigw.CorsHttpMethod.POST],
                allow_headers=["content-type"],
                max_age=Duration.hours(1),
            ),
        )
        integration = integrations.HttpLambdaIntegration("ApiIntegration", fn)
        for method, path in [
            (apigw.HttpMethod.POST, "/sms/ingest"),
            (apigw.HttpMethod.POST, "/sms/paste"),
            (apigw.HttpMethod.POST, "/payments/import-history"),
            (apigw.HttpMethod.GET, "/payments"),
            (apigw.HttpMethod.GET, "/feed/health"),
        ]:
            api.add_routes(path=path, methods=[method], integration=integration)

        # Basic abuse guard on the default stage.
        stage = api.default_stage.node.default_child
        stage.default_route_settings = apigw.CfnStage.RouteSettingsProperty(
            throttling_burst_limit=20, throttling_rate_limit=10)

        CfnOutput(self, "ApiUrl", value=api.api_endpoint)
        CfnOutput(self, "AmplifyAppId", value=web.attr_app_id)
        CfnOutput(self, "WebUrl", value=web_origin)
        CfnOutput(self, "PaymentsTable", value=payments.table_name)
        CfnOutput(self, "AuditTable", value=audit.table_name)
