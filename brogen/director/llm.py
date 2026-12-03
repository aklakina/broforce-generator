"""Client for a local language model behind an OpenAI-compatible HTTP API.

Works with llama.cpp's ``llama-server``, LM Studio and Ollama. Nothing leaves the machine unless
the URL points somewhere else. Standard library only.

  BROGEN_LLM_URL    base URL of the server (default http://127.0.0.1:9931)
  BROGEN_LLM_MODEL  model name to ask for (default: the first one the server lists, preferring
                    one with "gpt-oss" in its name)
"""
import json
import os
import urllib.error
import urllib.request

DEFAULT_URL = 'http://127.0.0.1:9931'
PREFERRED = 'gpt-oss'


class LLMError(RuntimeError):
    pass


class Client:
    def __init__(self, url=None, model=None, timeout=900):
        url = (url or os.environ.get('BROGEN_LLM_URL') or DEFAULT_URL).rstrip('/')
        self.url = url[:-3] if url.endswith('/v1') else url
        self.model = model or os.environ.get('BROGEN_LLM_MODEL')
        self.timeout = timeout
        self.calls = 0
        self.tokens = 0

    def _request(self, path, body=None, timeout=None):
        data = json.dumps(body).encode('utf-8') if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                return json.loads(r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            detail = e.read().decode('utf-8', 'replace')[:400]
            raise LLMError('the model server answered %d for %s: %s' % (e.code, path, detail))
        except (urllib.error.URLError, OSError) as e:
            raise LLMError('cannot reach a model server at %s (%s). Start one, or point --url / BROGEN_LLM_URL at it.'
                           % (self.url, getattr(e, 'reason', e)))
        except ValueError as e:
            raise LLMError('the model server sent something that is not JSON: %s' % e)

    def models(self):
        return [m.get('id') for m in self._request('/v1/models', timeout=15).get('data', []) if m.get('id')]

    def pick_model(self):
        """The model to ask for. Raises LLMError with what to do if the server has none."""
        if self.model:
            return self.model
        names = self.models()
        if not names:
            raise LLMError(
                'the server at %s is running but has no model loaded (its model list is empty). Start it with the '
                'model file, e.g.  llama-server -m gpt-oss-20b-MXFP4.gguf --alias gpt-oss-20b -c 16384  '
                '(add --port if you use another one).' % self.url)
        self.model = next((n for n in names if PREFERRED in n.lower()), names[0])
        return self.model

    def chat(self, messages, schema=None, temperature=0.8, max_tokens=6000, effort=None):
        """One chat completion. Returns (text, reasoning text, finish reason)."""
        body = {'model': self.pick_model(), 'messages': messages, 'temperature': temperature, 'max_tokens': max_tokens}
        if schema is not None:
            body['response_format'] = {'type': 'json_schema',
                                       'json_schema': {'name': 'reply', 'strict': True, 'schema': schema}}
        if effort:
            body['reasoning_effort'] = effort
        reply = self._request('/v1/chat/completions', body)
        self.calls += 1
        self.tokens += (reply.get('usage') or {}).get('completion_tokens', 0)
        try:
            choice = reply['choices'][0]
            message = choice['message']
        except (KeyError, IndexError, TypeError):
            raise LLMError('unexpected reply from the model server: %s' % json.dumps(reply)[:300])
        return message.get('content') or '', message.get('reasoning_content') or '', choice.get('finish_reason')

    def ask_json(self, messages, schema, **kw):
        """A completion parsed as JSON. Returns (object, raw text). Raises LLMError if it is not JSON.

        The schema is enforced by the server where it can be. If that yields nothing usable (some
        servers cannot combine a schema with a model that thinks first), the question is asked once
        more without it; whatever comes back is checked by the caller anyway."""
        problem = None
        for constraint in (schema, None):
            text, _, finish = self.chat(messages, constraint, **kw)
            start, end = text.find('{'), text.rfind('}')
            if start < 0 or end < start:
                problem = ('the model gave no answer (finish reason: %s); it may have used all its tokens thinking'
                           % finish) if not text.strip() else 'the model did not answer in JSON: %s' % text[:200]
                continue
            try:
                return json.loads(text[start:end + 1]), text
            except ValueError:
                problem = 'the model did not answer in JSON (finish reason: %s): %s' % (finish, text[:200])
        raise LLMError(problem)
