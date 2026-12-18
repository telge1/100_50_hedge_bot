"""AST-based static import discovery for ``src/hlm``."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Iterable

from .component_ids import module_dotted_name


@dataclass(frozen=True, slots=True)
class ResolvedImport:
    source_rel: str
    lineno: int
    import_kind: str  # absolute | relative | dynamic | import_as
    module: str | None
    names: tuple[str, ...] = ()
    alias: str | None = None
    level: int = 0
    in_function: bool = False
    in_type_checking: bool = False
    unresolved_dynamic: bool = False


def _is_type_checking_test(node: ast.AST) -> bool:
    if not isinstance(node, ast.If):
        return False
    test = node.test
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    if isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING":
        return True
    return False


class _ImportVisitor(ast.NodeVisitor):
    def __init__(self, source_rel: str, module_name: str, *, is_init_module: bool) -> None:
        self._source_rel = source_rel
        self._module_name = module_name
        self._is_init_module = is_init_module
        self.imports: list[ResolvedImport] = []
        self._function_depth = 0
        self._type_checking_depth = 0

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._function_depth += 1
        self.generic_visit(node)
        self._function_depth -= 1

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._function_depth += 1
        self.generic_visit(node)
        self._function_depth -= 1

    def visit_If(self, node: ast.If) -> None:
        extra = 1 if _is_type_checking_test(node) else 0
        self._type_checking_depth += extra
        self.generic_visit(node)
        self._type_checking_depth -= extra

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.imports.append(
                ResolvedImport(
                    source_rel=self._source_rel,
                    lineno=node.lineno,
                    import_kind="absolute",
                    module=alias.name,
                    names=(alias.name,),
                    alias=alias.asname,
                    in_function=self._function_depth > 0,
                    in_type_checking=self._type_checking_depth > 0,
                )
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        kind = "relative" if node.level else "absolute"
        mod = node.module or ""
        names = tuple(a.name for a in node.names)
        if node.level:
            mod = _resolve_relative(
                self._module_name, node.level, node.module, is_init_module=self._is_init_module
            )
        self.imports.append(
            ResolvedImport(
                source_rel=self._source_rel,
                lineno=node.lineno,
                import_kind=kind,
                module=mod,
                names=names,
                level=node.level,
                in_function=self._function_depth > 0,
                in_type_checking=self._type_checking_depth > 0,
            )
        )

    def visit_Call(self, node: ast.Call) -> None:
        dyn = _try_dynamic_import(node)
        if dyn is not None:
            module, unresolved = dyn
            self.imports.append(
                ResolvedImport(
                    source_rel=self._source_rel,
                    lineno=node.lineno,
                    import_kind="dynamic",
                    module=module,
                    names=(),
                    in_function=self._function_depth > 0,
                    in_type_checking=self._type_checking_depth > 0,
                    unresolved_dynamic=unresolved,
                )
            )
        self.generic_visit(node)


def _resolve_relative(module_name: str, level: int, module: str | None, *, is_init_module: bool) -> str:
    parts = module_name.split(".")
    if not is_init_module and parts:
        parts = parts[:-1]
    for _ in range(level - 1):
        if parts:
            parts.pop()
    if module:
        parts.extend(module.split("."))
    return ".".join(p for p in parts if p)


def _try_dynamic_import(node: ast.Call) -> tuple[str | None, bool] | None:
    func = node.func
    target = None
    if isinstance(func, ast.Attribute) and func.attr == "import_module":
        if isinstance(func.value, ast.Name) and func.value.id == "importlib":
            target = "importlib"
        elif isinstance(func.value, ast.Attribute) and func.value.attr == "import_module":
            target = "importlib"
    if isinstance(func, ast.Name) and func.id == "__import__":
        target = "__import__"
    if target is None:
        return None
    if not node.args:
        return None, True
    first = node.args[0]
    if isinstance(first, ast.Constant) and isinstance(first.value, str):
        return first.value, False
    return None, True


def analyze_source(source_rel: str, text: str, *, module_name: str | None = None) -> list[ResolvedImport]:
    module_name = module_name or module_dotted_name(source_rel)
    is_init = source_rel.endswith("/__init__.py") or source_rel.endswith("__init__.py")
    tree = ast.parse(text, filename=source_rel)
    visitor = _ImportVisitor(source_rel, module_name, is_init_module=is_init)
    visitor.visit(tree)
    return visitor.imports


def analyze_python_files(files: Iterable[tuple[str, str]]) -> list[ResolvedImport]:
    out: list[ResolvedImport] = []
    for rel, text in files:
        out.extend(analyze_source(rel, text))
    return out