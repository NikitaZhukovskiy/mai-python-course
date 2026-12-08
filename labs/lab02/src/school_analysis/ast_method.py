import ast

from .features import Locations


class UnsupportedAST(ValueError):
    """Фрагмент требует правил для дополнительных областей видимости."""


def ast_features(tree: ast.Module, excluded: set[int]) -> Locations:
    def outside(node: ast.stmt | ast.expr) -> bool:
        return all(
            i not in excluded
            for i in range(node.lineno, (node.end_lineno or node.lineno) + 1)
        )

    body = [
        node
        for node in tree.body
        if not all(
            i in excluded
            for i in range(node.lineno, (node.end_lineno or node.lineno) + 1)
        )
    ]
    if not body:
        return {}
    if len(body) != 1 or not isinstance(body[0], ast.FunctionDef):
        raise UnsupportedAST("Ожидается одна обычная функция")
    fn = body[0]
    nodes = list(ast.walk(fn))
    forbidden = (
        ast.ClassDef,
        ast.Lambda,
        ast.ListComp,
        ast.SetComp,
        ast.DictComp,
        ast.GeneratorExp,
        ast.Import,
        ast.ImportFrom,
        ast.Global,
        ast.Nonlocal,
        ast.AsyncFunctionDef,
        ast.ExceptHandler,
        ast.Match,
        ast.TypeAlias,
        ast.AnnAssign,
    )
    if (
        fn.decorator_list
        or fn.returns
        or fn.type_params
        or fn.args.defaults
        or any(fn.args.kw_defaults)
        or any(
            isinstance(v, forbidden)
            or (isinstance(v, ast.FunctionDef) and v is not fn)
            or (isinstance(v, ast.arg) and v.annotation)
            for v in nodes
        )
    ):
        raise UnsupportedAST(
            "Вложенные области, импорты, декораторы, аннотации и особые привязки имён не поддерживаются"
        )
    if any(isinstance(v, ast.Name) and v.id == fn.name for v in nodes):
        raise UnsupportedAST("Ссылка на имя самой функции")
    if not outside(fn):
        raise UnsupportedAST("Шаблон пересекает тело функции")
    locals_ = {
        v.id for v in nodes if isinstance(v, ast.Name) and isinstance(v.ctx, ast.Store)
    }
    locals_.update(v.arg for v in nodes if isinstance(v, ast.arg))
    identifiers = sorted(
        (v for v in nodes if isinstance(v, (ast.Name, ast.arg))),
        key=lambda v: (v.lineno, v.col_offset),
    )
    aliases: dict[str, str] = {}
    for node in identifiers:
        name = node.arg if isinstance(node, ast.arg) else node.id
        if name in locals_:
            alias = aliases.setdefault(name, f"@{len(aliases)}")
            if isinstance(node, ast.arg):
                node.arg = alias
            else:
                node.id = alias
    fn.name = "@function"
    result: Locations = {}
    for subtree in nodes:
        if isinstance(subtree, (ast.stmt, ast.expr)):
            result.setdefault(
                ast.dump(subtree, include_attributes=False),
                (subtree.lineno, subtree.end_lineno or subtree.lineno),
            )
    return result
