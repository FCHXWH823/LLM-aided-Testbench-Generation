"""OpenAI text generation with bounded requests and credential-free records."""
import os
import re
from typing import Optional


def redact(text, key=""):
    if key:
        text = text.replace(key, "[REDACTED]")
    return re.sub(r"sk-[A-Za-z0-9_-]{8,}", "[REDACTED]", text)


class LLMClient:
    def __init__(self, api_key: Optional[str] = None,
                 model: str = "gpt-4.1-mini", provider: str = "openai"):
        if provider != "openai":
            raise ValueError("This repository currently supports the OpenAI provider")
        self.provider, self.model = provider, model
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.history = []
        self.client = None

    def is_available(self):
        return bool(self.api_key and self.api_key.strip())

    def generate(self, prompt, system_prompt=None, temperature=0.3, max_tokens=4000, response_schema=None):
        if not self.is_available():
            raise ValueError("Set OPENAI_API_KEY or provide --api-key-file; no mock generation is performed")
        if self.client is None:
            from openai import OpenAI
            self.client = OpenAI(api_key=self.api_key, max_retries=0, timeout=90)
        record = dict(model=self.model, prompt=redact(prompt, self.api_key),
                      system=redact(system_prompt or "", self.api_key), max_output_tokens=max_tokens)
        if response_schema is not None:
            record['response_schema'] = response_schema
        self.history.append(record)
        try:
            options = {}
            if response_schema is not None:
                options['text'] = {'format': {'type': 'json_schema', 'name': 'input_patterns',
                                             'strict': True, 'schema': response_schema}}
            response = self.client.responses.create(
                model=self.model, input=prompt, instructions=system_prompt or "",
                temperature=temperature, max_output_tokens=max_tokens, store=False, **options)
            record["usage"] = response.usage.model_dump() if response.usage else {}
            record["status"] = response.status
            record["response"] = redact(response.output_text, self.api_key)
            if response.status != "completed" or not response.output_text.strip():
                raise ValueError("Empty or incomplete model response")
            return record["response"]
        except Exception as error:
            record["status"] = "error"
            record["error"] = type(error).__name__
            raise RuntimeError("Model request failed (%s); no automatic retry was made" % type(error).__name__) from None
