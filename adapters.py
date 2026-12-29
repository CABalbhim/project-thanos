import asyncio, os, re, time
import httpx
from pydantic import BaseModel

class Result(BaseModel):
    provider: str
    model: str = ""
    text: str = ""
    error: str = ""
    seconds: float = 0
    tokens_in: int = 0
    tokens_out: int = 0

def redact(s: str) -> str:
    for k, v in os.environ.items():
        if k.endswith("_API_KEY") and v:
            s = s.replace(v, "[redacted]")
    return re.sub(r"(sk-|xai-|AIza)[\w\-]{8,}", "[redacted]", s)

def ready(c: dict) -> str:
    """Empty string if usable, else the reason it is disabled."""
    if not os.getenv(c["key"]): return f"add {c['key']}"
    if not c.get("model"): return "set model ID"
    if c.get("price_in") is None or c.get("price_out") is None: return "set prices"
    return ""

async def call(pid, c, prompt, max_out=800, demo=True, timeout=60) -> Result:
    if demo:
        return Result(provider=pid, model="mock", text=f"[MOCK {c['name']}] As the {c['role']} specialist, I would address: {prompt[:120]}")
    r = Result(provider=pid, model=c["model"])
    if why := ready(c):
        r.error = why
        return r
    key, anth = os.environ[c["key"]], c.get("kind") == "anthropic"
    head = {"x-api-key": key, "anthropic-version": "2023-06-01"} if anth else {"Authorization": f"Bearer {key}"}
    body = {"model": c["model"], c.get("token_field", "max_tokens"): max_out,
            "messages": [{"role": "user", "content": prompt}]}
    start = time.time()
    try:
        async with httpx.AsyncClient(timeout=timeout) as h:
            res = await h.post(c["url"], headers=head, json=body)
            if res.status_code == 429 or res.status_code >= 500:  # one retry
                await asyncio.sleep(2)
                res = await h.post(c["url"], headers=head, json=body)
        res.raise_for_status()
        d = res.json()
        u = d.get("usage", {})
        if anth:
            r.text = "".join(b.get("text", "") for b in d["content"])
            r.tokens_in, r.tokens_out = u.get("input_tokens", 0), u.get("output_tokens", 0)
        else:
            r.text = d["choices"][0]["message"]["content"] or ""
            r.tokens_in, r.tokens_out = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
        if not r.text: r.error = "empty response (try a higher output cap)"
    except httpx.TimeoutException:
        r.error = "timed out"
    except (KeyError, IndexError, TypeError, ValueError):
        r.error = "malformed response"
    except httpx.HTTPError as e:
        r.error = redact(str(e))[:300]
    r.seconds = round(time.time() - start, 2)
    return r
