"""Shared stateless Gemini client for qgen authoring and independent critics."""
import json
import os
import urllib.error
import urllib.request
from uuid import uuid4

OPENROUTER_API = 'https://openrouter.ai/api/v1/chat/completions'
GEMINI_MODEL = 'google/gemini-3.8-flash'


class GeminiTruncated(RuntimeError):
    pass


def save_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def call_gemini(run, messages, schema_name, schema, max_tokens=50000, temperature=0.1, reasoning_effort=None):
    key = os.environ.get('OPENROUTER_API_KEY')
    if not key:
        raise ValueError('OPENROUTER_API_KEY is not in the environment')
    req = urllib.request.Request(OPENROUTER_API, data=json.dumps({
        'model': GEMINI_MODEL, 'messages': messages, 'max_tokens': max_tokens, 'temperature': temperature,
        **({'reasoning': {'effort': reasoning_effort}} if reasoning_effort else {}),
        'response_format': {'type': 'json_schema', 'json_schema': {
            'name': schema_name, 'strict': True, 'schema': schema,
        }},
    }).encode(), headers={
        'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json',
        'HTTP-Referer': 'https://app.devin.ai/', 'X-Title': 'Vibhaga QGen',
    }, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            payload = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'OpenRouter HTTP {e.code}; response body withheld') from None
    save_json(run / f'{schema_name}-openrouter-response.json', payload)
    usage = payload.get('usage') or {}
    usage = {**{k: usage.get(k) for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')},
             'cost': payload.get('cost', usage.get('cost'))}
    try:
        choices = payload.get('choices') or []
        if choices and choices[0].get('finish_reason') == 'length':
            raise GeminiTruncated('Gemini did not finish a complete response (length)')
        if not choices or choices[0].get('finish_reason') != 'stop':
            raise RuntimeError('Gemini did not finish a complete response')
        body = json.loads(choices[0]['message']['content'])
    except (RuntimeError, ValueError, KeyError, TypeError):
        save_json(run / f'{schema_name}.failed-{uuid4().hex}.usage.json', usage)
        raise
    return body, usage
