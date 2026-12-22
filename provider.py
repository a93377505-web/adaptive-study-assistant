"""Local Ollama provider with bounded streaming generation."""
import json
import os
import time
import urllib.error
import urllib.request


def token_budget(schema):
    fields = set(schema.get("properties", {}))
    if fields == {"score"}:
        return 32
    if fields & {"choice1", "alternative1"}:
        return 180
    if "paragraph" in fields:
        return 512
    return 256


def decode_result(content, capped=False):
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        if not capped:
            raise
        # A token limit can truncate the final JSON member. Keep only complete
        # key/value pairs so an already generated summary can still be used.
        decoder = json.JSONDecoder()
        text = content.lstrip()
        if not text.startswith("{"):
            raise
        pairs = {}
        cursor = 1
        while cursor < len(text):
            try:
                key, end = decoder.raw_decode(text, cursor + len(text[cursor:]) - len(text[cursor:].lstrip()))
                if not isinstance(key, str):
                    break
                rest = text[end:].lstrip()
                if not rest.startswith(":"):
                    break
                value_start = len(text) - len(rest) + 1
                value_start += len(text[value_start:]) - len(text[value_start:].lstrip())
                value, end = decoder.raw_decode(text, value_start)
                pairs[key] = value
                rest = text[end:].lstrip()
                if not rest.startswith(","):
                    break
                cursor = len(text) - len(rest) + 1
            except json.JSONDecodeError:
                break
        if pairs:
            return pairs
        raise


class OllamaProvider:
    def __init__(self):
        self.base_url = os.getenv("STUDY_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
        self.progress = None

    def _request(self, path, data=None, timeout=5):
        req = urllib.request.Request(
            self.base_url + path, None if data is None else json.dumps(data).encode(),
            {"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return json.load(response)
        except OSError as exc:
            raise ValueError("تعذر الاتصال بـ Ollama أو تشغيل النموذج المطلوب.") from exc

    def models(self):
        return [m["name"] for m in self._request("/api/tags").get("models", [])
                if not m.get("remote_host") and not m["name"].endswith(("-cloud", ":cloud"))]

    def complete(self, messages, schema, model):
        if model.endswith(("-cloud", ":cloud")):
            raise ValueError("يرجى اختيار نموذج محلي مثبت.")
        budget = token_budget(schema)
        payload = {"model": model, "stream": True, "format": schema, "messages": messages,
                   "options": {"temperature": 0.10, "num_ctx": 4096, "num_predict": budget}}
        req = urllib.request.Request(
            self.base_url + "/api/chat", json.dumps(payload).encode(),
            {"Content-Type": "application/json"},
        )
        pieces = []
        length = 0
        start = time.monotonic()
        done = False
        capped = False
        try:
            # The shorter socket timeout prevents an unavailable or queued model
            # from occupying every subsequent section for five minutes.
            with urllib.request.urlopen(req, timeout=35) as response:
                for raw in response:
                    if time.monotonic() - start > 75:
                        raise TimeoutError("generation exceeded 75 seconds")
                    if not raw.strip():
                        continue
                    event = json.loads(raw)
                    if event.get("error"):
                        raise ValueError("تعذر توليد النص بواسطة Ollama: " + str(event["error"]))
                    content = event.get("message", {}).get("content") or ""
                    if content:
                        pieces.append(content)
                        length += len(content)
                        if self.progress:
                            self.progress(length)
                    if event.get("done"):
                        done = True
                        capped = event.get("done_reason") == "length"
                        break
        except TimeoutError as exc:
            raise ValueError("تعذر الاتصال بـ Ollama لاستلام النتيجة ضمن مهلة التوليد. توقفت المحاولة للحفاظ على وقتك.") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise ValueError("تعذر الاتصال بـ Ollama لاستلام النتيجة ضمن مهلة التوليد. توقفت المحاولة للحفاظ على وقتك.") from exc
            raise ValueError("تعذر الاتصال بـ Ollama أو تشغيل النموذج المطلوب.") from exc
        except OSError as exc:
            raise ValueError("تعذر الاتصال بـ Ollama أو تشغيل النموذج المطلوب.") from exc
        if not done:
            raise ValueError("انقطع اتصال Ollama قبل انتهاء التوليد.")
        return decode_result("".join(pieces), capped)


def get_provider():
    return OllamaProvider()

