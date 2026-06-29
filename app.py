#!/usr/bin/env python3
"""Entry point do AWS CDK App — Atlas Seguros IDP."""
import os
import aws_cdk as cdk
from infrastructure.atlas_stack import AtlasIdpStack

app = cdk.App()

AtlasIdpStack(
    app,
    "AtlasIdpStack",
    env=cdk.Environment(
        account=os.getenv("CDK_DEFAULT_ACCOUNT"),
        region=os.getenv("CDK_DEFAULT_REGION", "us-east-2"),
    ),
)

app.synth()
