import os

from google import genai
from google.genai import types

client = genai.Client(
    vertexai=True,
    project=os.environ.get("GOOGLE_CLOUD_PROJECT"),
    location="global",
    http_options=types.HttpOptions(api_version="v1"),
)

response = client.models.generate_content(
    model="gemini-4-hydrogen",
    contents="Explain what an AI agent is.",
)

print(response.text)
print(response.usage_metadata)