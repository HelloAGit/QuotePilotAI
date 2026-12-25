# app/alibaba_cloud_integration.py
# Cloud integration with Anthropic Claude for LLM inference and Alibaba OSS for storage

import os
from anthropic import Anthropic
import oss2

ACCESS_KEY_ID = os.getenv("ALIBABA_CLOUD_ACCESS_KEY_ID")
ACCESS_KEY_SECRET = os.getenv("ALIBABA_CLOUD_ACCESS_KEY_SECRET")
REGION = os.getenv("ALIBABA_CLOUD_REGION", "cn-beijing")
BUCKET = os.getenv("ALIBABA_OSS_BUCKET")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514")

# Configure Anthropic Claude client
anthropic_client = Anthropic(api_key=ANTHROPIC_API_KEY)

# Configure OSS client
auth = oss2.Auth(ACCESS_KEY_ID, ACCESS_KEY_SECRET)
endpoint = f"https://{REGION}.aliyuncs.com"
bucket_client = oss2.Bucket(auth, endpoint, BUCKET)


def test_anthropic() -> str:
    """Call Anthropic Claude model to verify LLM provider integration."""
    resp = anthropic_client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=256,
        messages=[{"role": "user", "content": "Say: Backend is running with Anthropic Claude."}],
    )
    return resp.content[0].text if resp.content else "No text output"


def test_oss() -> str:
    """Upload a small proof file to OSS to prove backend uses Alibaba storage."""
    content = "Backend running on Alibaba Cloud (OSS proof file)."
    bucket_client.put_object("alibaba_proof.txt", content)
    return "Uploaded alibaba_proof.txt to OSS bucket"


def run_all_tests() -> dict:
    """Run both Anthropic Claude and OSS tests and return a combined result."""
    return {
        "anthropic_output": test_anthropic(),
        "oss_status": test_oss(),
        "region_used": REGION,
        "bucket_used": BUCKET,
    }
