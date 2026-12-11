#!/usr/bin/env python3
import os

import aws_cdk as cdk

from infra.stack import PaisaPakkaStack

app = cdk.App()
PaisaPakkaStack(
    app,
    "PaisaPakka",
    env=cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region="ap-southeast-2"),
    description="Paisa Pakka - payment screenshot verification (AWSome hackathon)",
)
cdk.Tags.of(app).add("project", "paisa-pakka")
app.synth()
