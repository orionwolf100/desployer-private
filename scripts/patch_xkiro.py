"""Parche hermes-agent + xkiro (idempotente, no rompe si cambia la versión):

Problema: xkiro compila los schemas de tools a gramáticas de decoding
estructurado y le escapan marcadores <value#N> dentro de los valores de
enum → el argumento llega como "<value#90835904>create" y falla con
'"action": value "<value#...>create" not in enum [...]' y la tool no se ejecuta.

Fix 1: para xkiro, quitar los enum del schema saliente (los valores válidos
       pasan a la descripción del campo — el modelo igual sabe qué elegir).
Fix 2: limpiar marcadores <value#N> de los argumentos de tool calls entrantes.
"""
import importlib.util, pathlib, re, sys

spec = importlib.util.find_spec("agent.tool_executor")
if spec is None:
    print("::warning::no encontré hermes-agent instalado — parche xkiro omitido")
    sys.exit(0)
sp = pathlib.Path(spec.origin).parent.parent

def _warn(msg):
    print(f"::warning::{msg}")

# ── 1. tool_executor: scrub de <value#N> en args entrantes ─────────────────
f1 = sp / "agent" / "tool_executor.py"
s = f1.read_text(encoding="utf-8")
if "xkiro-marker-scrub" not in s:
    anchor1 = "    try:\n        arguments = json.loads(raw_arguments)"
    if s.count(anchor1) != 1:
        _warn("anchor1 no único en tool_executor — scrub omitido (¿versión nueva?)")
    else:
        if re.search(r"^import re$", s, flags=re.M) is None:
            s = s.replace("import json\n", "import json\nimport re\n", 1)
        patch1 = (
            "    try:\n"
            "        # xkiro-marker-scrub: quitar marcadores <value#N> que le escapan\n"
            "        # al decoding estructurado del proveedor antes de parsear los args.\n"
            "        if isinstance(raw_arguments, str):\n"
            '            raw_arguments = re.sub(r"<value#\\d+>", "", raw_arguments)\n'
            "        arguments = json.loads(raw_arguments)"
        )
        s = s.replace(anchor1, patch1)
        f1.write_text(s, encoding="utf-8")
        print("OK tool_executor parcheado (scrub de value-markers)")
else:
    print("-- tool_executor ya parcheado")

# ── 2. chat_completion_helpers: sin enums para xkiro ──────────────────────
f2 = sp / "agent" / "chat_completion_helpers.py"
s = f2.read_text(encoding="utf-8")
anchor2 = "    # ── chat_completions (default) ─────────────────────────────────────\n    _ct = agent._get_transport()"
patch2 = '''    # ── chat_completions (default) ─────────────────────────────────────
    _ct = agent._get_transport()

    # xkiro-marker-scrub: xkiro compila tool schemas a gramáticas y le escapan
    # marcadores <value#N> a los valores de enum (llegan como "<value#...>create"
    # y fallan la validación). Para xkiro: quitar enums del schema saliente,
    # moviendo los valores válidos a la descripción del campo.
    if "xkiro" in getattr(agent, "_base_url_lower", "") or "xkiro" in (getattr(agent, "base_url", "") or "").lower():
        try:
            import copy as _xk_copy

            def _xk_strip_enums(_node):
                if isinstance(_node, dict):
                    _enum = _node.pop("enum", None)
                    if isinstance(_enum, list) and _enum:
                        _vals = ", ".join(str(_v) for _v in _enum)
                        _desc = _node.get("description") or ""
                        _node["description"] = (
                            (_desc + " " if _desc else "")
                            + f"(valid values: {_vals})"
                        )
                    for _v in _node.values():
                        _xk_strip_enums(_v)
                elif isinstance(_node, list):
                    for _v in _node:
                        _xk_strip_enums(_v)
                return _node

            tools_for_api = _xk_strip_enums(_xk_copy.deepcopy(tools_for_api))
        except Exception as _xk_exc:
            logger.warning(
                "%s No pude quitar enums para xkiro: %s",
                getattr(agent, "log_prefix", ""), _xk_exc,
            )'''
if "xkiro-marker-scrub" not in s:
    if s.count(anchor2) != 1:
        _warn("anchor2 no único en chat_completion_helpers — strip de enums omitido (¿versión nueva?)")
    else:
        s = s.replace(anchor2, patch2)
        f2.write_text(s, encoding="utf-8")
        print("OK chat_completion_helpers parcheado (sin enums para xkiro)")
else:
    print("-- chat_completion_helpers ya parcheado")
