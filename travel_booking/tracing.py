"""Опциональные трассы без содержимого диалога и исключений."""
import logging
import os
from contextlib import ExitStack, contextmanager
from functools import wraps

_client = None
log = logging.getLogger(__name__)


def enable_langfuse():
    global _client
    from dotenv import load_dotenv
    load_dotenv()
    if not all(os.getenv(key) for key in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")):
        raise SystemExit("Для --langfuse задайте LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY и LANGFUSE_BASE_URL в .env.")
    try:
        from langfuse import Langfuse
    except ImportError:
        raise SystemExit('Установите Langfuse командой python -m pip install -e ".[tracing]"') from None
    _client = Langfuse()


@contextmanager
def observe(name, kind="span", session=None, **kwargs):
    if _client is None:
        yield {}
        return
    stack = ExitStack()
    fields = {}
    try:
        from langfuse import propagate_attributes
        if session:
            stack.enter_context(propagate_attributes(session_id=session))
        span = stack.enter_context(_client.start_as_current_observation(name=name, as_type=kind, **kwargs))
    except Exception:
        stack.close()
        log.warning("Не удалось начать трассировку Langfuse.")
        yield {}
        return
    try:
        yield fields
    except Exception as exc:
        fields.update(level="ERROR", status_message=type(exc).__name__)
        raise
    finally:
        # Закрываем контекст без передачи SDK текста исключения и стека.
        try:
            with stack:
                if fields:
                    span.update(**fields)
        except Exception:
            log.warning("Не удалось завершить трассировку Langfuse.")


def agent(name):
    def decorate(fn):
        @wraps(fn)
        def traced(*args, **kwargs):
            with observe(name, "agent") as fields:
                result = fn(*args, **kwargs)
                if name in ("flights", "hotels"):
                    status = result[name[:-1] + "_status"]
                    fields["output"] = {"status": status, "count": len(result[name])}
                    if status != "ok":
                        fields.update(level="ERROR", status_message=status)
                elif name == "orchestrator":
                    fields["output"] = {"status": result["status"], "agents": list(result["jobs"])}
                else:
                    fields["output"] = {"attempt": result["attempts"], "count": len(result["proposed"])}
                    if result["review"]:
                        fields.update(level="WARNING", status_message="ranking_failed")
                return result
        return traced
    return decorate


def generate(call, **kwargs):
    if _client is None:
        return call(**kwargs)
    name = "web_search" if "input" in kwargs else "chat"
    with observe("llm." + name, "generation", model=kwargs["model"]) as fields:
        response = call(**kwargs)
        usage = getattr(response, "usage", None)
        if usage:
            fields["usage_details"] = {
                "input": getattr(usage, "prompt_tokens", None) or getattr(usage, "input_tokens", 0),
                "output": getattr(usage, "completion_tokens", None) or getattr(usage, "output_tokens", 0),
            }
        return response
