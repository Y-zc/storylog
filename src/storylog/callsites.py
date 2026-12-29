"""Find logger calls in source code without importing it."""

from __future__ import annotations

import ast
import importlib.util
import logging
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

__all__ = ["DEFAULT_LOGGER_PATTERN", "LogCall", "iter_modules", "scan_module", "scan_package"]

DEFAULT_LOGGER_PATTERN = r"(?i)(?:\w*_)?(?:log|logger)|logging"
"""Receivers treated as loggers: ``logger``, ``log``, ``_logger``, ``app_logger``,
``self.logger``, the ``logging`` module. ``parser.error`` or ``warnings.warn`` do not match."""

_METHOD_LEVELS = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "warn": logging.WARNING,
    "error": logging.ERROR,
    "exception": logging.ERROR,
    "critical": logging.CRITICAL,
    "fatal": logging.CRITICAL,
}
_LEVEL_NAMES = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "WARN": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
    "FATAL": logging.CRITICAL,
}
_LOGGER_FACTORIES = frozenset({"getLogger", "get_logger"})


@dataclass(frozen=True, slots=True)
class LogCall:
    """A logger call found in source.

    Attributes:
        path: The file containing the call.
        line: The line of the call.
        source: The message argument as written.
        is_string: True when the message is a string literal, an f-string or a
            formatted string.
        constructor: When the message is a call such as ``OrderPlaced(...)``, the
            dotted path of the callee resolved through the module's imports.
        extra_args: Positional arguments after the message (``%``-style args).
        level: The level of the call when it is known statically: the method's level,
            or a literal or ``logging.X`` level passed to ``log``. None otherwise, for
            example for ``logger.log(OrderPlaced.level, ...)``.
    """

    path: Path
    line: int
    source: str
    is_string: bool
    constructor: str | None
    extra_args: int
    level: int | None


def iter_modules(package: str) -> Iterator[tuple[str, Path, bool]]:
    """Yield ``(module name, file, is_package)`` for every source file of a package."""
    spec = importlib.util.find_spec(package)
    if spec is None:
        msg = f"cannot find {package!r}"
        raise ModuleNotFoundError(msg)
    if spec.submodule_search_locations is None:
        if spec.origin is None:
            msg = f"{package!r} has no source file"
            raise ModuleNotFoundError(msg)
        yield package, Path(spec.origin), False
        return
    for location in spec.submodule_search_locations:
        root = Path(location)
        for path in sorted(root.rglob("*.py")):
            parts = path.relative_to(root).with_suffix("").parts
            is_package = parts[-1] == "__init__"
            if is_package:
                parts = parts[:-1]
            yield ".".join([package, *parts]), path, is_package


def scan_package(package: str, *, logger_pattern: str = DEFAULT_LOGGER_PATTERN) -> list[LogCall]:
    calls: list[LogCall] = []
    for module, path, is_package in iter_modules(package):
        calls.extend(
            scan_module(path, module, is_package=is_package, logger_pattern=logger_pattern)
        )
    return calls


def scan_module(
    path: Path,
    module: str,
    *,
    is_package: bool = False,
    logger_pattern: str = DEFAULT_LOGGER_PATTERN,
) -> list[LogCall]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imports = _import_map(tree, module, is_package=is_package)
    receiver_pattern = re.compile(logger_pattern)
    calls: list[LogCall] = []
    for scope in _scopes(tree):
        built = _built_names(scope)
        for node in _own_nodes(scope):
            call = _log_call(node, receiver_pattern, imports, module, built, path)
            if call is not None:
                calls.append(call)
    return sorted(calls, key=lambda call: call.line)


def _log_call(
    node: ast.AST,
    receiver_pattern: re.Pattern[str],
    imports: dict[str, str],
    module: str,
    built: dict[str, str | None],
    path: Path,
) -> LogCall | None:
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return None
    method = node.func.attr
    if method != "log" and method not in _METHOD_LEVELS:
        return None
    if not _is_logger(node.func.value, receiver_pattern):
        return None
    message = _message(node, method)
    if message is None:
        return None
    dotted: str | None = None
    if isinstance(message, ast.Call):
        dotted = _dotted(message.func)
    elif isinstance(message, ast.Name):
        dotted = built.get(message.id)  # event = OrderPlaced(...); logger.info(event)
    return LogCall(
        path=path,
        line=node.lineno,
        source=ast.unparse(message),
        is_string=_is_string(message),
        constructor=_qualify(dotted, imports, module) if dotted is not None else None,
        extra_args=max(len(node.args) - (2 if method == "log" else 1), 0),
        level=_level(node, method),
    )


_SCOPE_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


def _scopes(tree: ast.Module) -> Iterator[ast.AST]:
    yield tree
    yield from (node for node in ast.walk(tree) if isinstance(node, _SCOPE_TYPES))


def _own_nodes(scope: ast.AST) -> Iterator[ast.AST]:
    """The nodes of a scope, without those of the functions and classes inside it."""
    stack = list(ast.iter_child_nodes(scope))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, _SCOPE_TYPES):
            stack.extend(ast.iter_child_nodes(node))


def _built_names(scope: ast.AST) -> dict[str, str | None]:
    """Local names that always hold an object built by one call, such as ``Event(...)``.

    A name maps to the dotted name of what builds it when every binding of the name in
    the scope is ``name = Something(...)`` with the same ``Something``; else to None.
    """
    built: dict[str, str | None] = {}
    handled: set[int] = set()

    def bind(name: str, dotted: str | None) -> None:
        built[name] = dotted if built.get(name, dotted) == dotted else None

    for node in _own_nodes(scope):
        value: ast.expr | None = None
        targets: Sequence[ast.expr] = []
        if isinstance(node, ast.Assign):
            value, targets = node.value, node.targets
        elif isinstance(node, ast.AnnAssign | ast.NamedExpr):
            value, targets = node.value, [node.target]
        for target in targets:
            if isinstance(target, ast.Name):
                handled.add(id(target))
                dotted = _dotted(value.func) if isinstance(value, ast.Call) else None
                bind(target.id, dotted)
    names = (node for node in _own_nodes(scope) if isinstance(node, ast.Name))
    for name in names:
        if isinstance(name.ctx, ast.Store) and id(name) not in handled:
            bind(name.id, None)  # bound by a loop, a with statement, an unpacking...
    return built


def _is_logger(receiver: ast.expr, pattern: re.Pattern[str]) -> bool:
    if isinstance(receiver, ast.Name):
        return pattern.fullmatch(receiver.id) is not None
    if isinstance(receiver, ast.Attribute):
        return pattern.fullmatch(receiver.attr) is not None
    if isinstance(receiver, ast.Call):
        factory = _dotted(receiver.func)
        return factory is not None and factory.rpartition(".")[2] in _LOGGER_FACTORIES
    return False


def _message(call: ast.Call, method: str) -> ast.expr | None:
    index = 1 if method == "log" else 0
    if len(call.args) > index:
        argument = call.args[index]
        return None if isinstance(argument, ast.Starred) else argument
    return next((kw.value for kw in call.keywords if kw.arg == "msg"), None)


def _level(call: ast.Call, method: str) -> int | None:
    if method != "log":
        return _METHOD_LEVELS[method]
    if call.args:
        node: ast.expr | None = call.args[0]
    else:
        node = next((kw.value for kw in call.keywords if kw.arg == "level"), None)
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, ast.Attribute):
        return _LEVEL_NAMES.get(node.attr)
    if isinstance(node, ast.Name):
        return _LEVEL_NAMES.get(node.id)
    return None


def _is_string(node: ast.expr) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str)
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod | ast.Add):
        return _is_string(node.left) or _is_string(node.right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return node.func.attr == "format" and _is_string(node.func.value)
    return False


def _dotted(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        inner = _dotted(node.value)
        return f"{inner}.{node.attr}" if inner is not None else None
    return None


def _qualify(dotted: str, imports: dict[str, str], module: str) -> str:
    head, _, rest = dotted.partition(".")
    base = imports.get(head, f"{module}.{head}")
    return f"{base}.{rest}" if rest else base


def _import_map(tree: ast.Module, module: str, *, is_package: bool) -> dict[str, str]:
    package = module if is_package else module.rpartition(".")[0]
    names: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname is not None:
                    names[alias.asname] = alias.name
                else:
                    top = alias.name.partition(".")[0]
                    names[top] = top
        elif isinstance(node, ast.ImportFrom):
            base = _absolute(node.module, node.level, package)
            for alias in node.names:
                if alias.name != "*":
                    target = f"{base}.{alias.name}" if base else alias.name
                    names[alias.asname or alias.name] = target
    return names


def _absolute(module: str | None, level: int, package: str) -> str:
    if level == 0:
        return module or ""
    parts = package.split(".")
    base = parts[: len(parts) - (level - 1)]
    return ".".join([*base, module] if module else base)
