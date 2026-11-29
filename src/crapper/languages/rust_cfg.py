"""`#[cfg(...)]` attributes on Rust items, and what they say about the build.

tree-sitter keeps an outer attribute (`#[...]`) as an `attribute_item` before
the item it applies to, and an inner one (`#![...]`) as an
`inner_attribute_item` at the start of the file or module body it applies to.
The predicate inside `cfg(...)` is an unparsed token tree. It is read here with
three-valued logic: an option the caller does not know evaluates to None.
"""

import re

from crapper.languages.treesitter import child_of_type, node_text

_COMMENTS = {"line_comment", "block_comment"}
# Items whose own cfg applies to every function inside them.
_SCOPES = {"mod_item", "impl_item", "trait_item", "source_file"}
_TOKEN = re.compile(r'\s*(?:([A-Za-z_][A-Za-z0-9_]*)|("(?:[^"\\]|\\.)*")|(\S))')


def _outer(node) -> list:
    found = []
    sibling = node.prev_named_sibling
    while sibling is not None and sibling.type in _COMMENTS | {"attribute_item"}:
        if sibling.type == "attribute_item":
            found.append(sibling)
        sibling = sibling.prev_named_sibling
    return found


def _body(node):
    return node if node.type == "source_file" else child_of_type(node, "declaration_list")


def _inner(node) -> list:
    body = _body(node)
    if body is None:
        return []
    return [child for child in body.named_children if child.type == "inner_attribute_item"]


def attributes(node) -> list:
    """`attribute` nodes that apply to `node`, outer then inner."""

    items = [*_outer(node), *_inner(node)]
    return [attribute for item in items if (attribute := child_of_type(item, "attribute")) is not None]


def _named(data: bytes, attribute, name: str) -> bool:
    ident = child_of_type(attribute, "identifier")
    return ident is not None and node_text(data, ident) == name


def cfg_predicates(data: bytes, node) -> list[str]:
    """Text inside each `cfg(...)` that applies to `node` itself."""

    found = []
    for attribute in attributes(node):
        tree = child_of_type(attribute, "token_tree")
        if tree is not None and _named(data, attribute, "cfg"):
            found.append(node_text(data, tree)[1:-1])
    return found


def path_attribute(data: bytes, node) -> str | None:
    """The file a `#[path = "..."]` attribute names for a module, if any."""

    for attribute in attributes(node):
        content = child_of_type(attribute, "string_literal")
        if content is not None and _named(data, attribute, "path"):
            return node_text(data, content)[1:-1]
    return None


def scopes(node) -> list:
    """`node` and each enclosing item whose cfg also applies to it, innermost first."""

    found = [node]
    current = node.parent
    while current is not None:
        if current.type in _SCOPES:
            found.append(current)
        current = current.parent
    return found


def scoped_predicates(data: bytes, node) -> list[str]:
    return [predicate for scope in scopes(node) for predicate in cfg_predicates(data, scope)]


class _Parser:
    """Recursive descent over `name`, `name = "value"` and `name(list)`."""

    def __init__(self, text: str) -> None:
        self.tokens = [next(item for item in match.groups() if item) for match in _TOKEN.finditer(text)]
        self.position = 0

    def _take(self) -> str:
        token = self.tokens[self.position]
        self.position += 1
        return token

    def _peek(self) -> str | None:
        return self.tokens[self.position] if self.position < len(self.tokens) else None

    def _list(self) -> list:
        items = []
        while self._peek() != ")":
            items.append(self.expression())
            if self._peek() == ",":
                self._take()
        self._take()
        return items

    def expression(self):
        name = self._take()
        if self._peek() == "=":
            self._take()
            return ("option", name, self._take()[1:-1])
        if self._peek() == "(":
            self._take()
            return (name, self._list())
        return ("option", name, None)


def parse_predicate(text: str):
    """The predicate as nested tuples, or None when it is not well formed."""

    parser = _Parser(text)
    try:
        tree = parser.expression()
    except (IndexError, StopIteration):
        return None
    return tree if parser.position == len(parser.tokens) else None


def _all(values: list) -> bool | None:
    if False in values:
        return False
    return True if all(value is True for value in values) else None


def _any(values: list) -> bool | None:
    if True in values:
        return True
    return False if all(value is False for value in values) else None


def _not(values: list) -> bool | None:
    return None if len(values) != 1 or values[0] is None else not values[0]


_COMBINATORS = {"all": _all, "any": _any, "not": _not}


def evaluate(tree, known) -> bool | None:
    """Truth of a parsed predicate. `known(name, value)` is True, False or None."""

    if tree is None:
        return None
    if tree[0] == "option":
        return known(tree[1], tree[2])
    combine = _COMBINATORS.get(tree[0])
    if combine is None:
        return None
    return combine([evaluate(item, known) for item in tree[1]])


def _options(tree) -> list[tuple[str, str | None]]:
    if tree is None:
        return []
    if tree[0] == "option":
        return [(tree[1], tree[2])]
    return [option for item in tree[1] for option in _options(item)]


def features(predicate: str) -> set[str]:
    """Cargo features a cfg predicate mentions, enabled or not."""

    return {value for name, value in _options(parse_predicate(predicate)) if name == "feature" and value}


def _outside_tests(name: str, value: str | None) -> bool | None:
    return False if (name, value) == ("test", None) else None


def only_for_tests(predicate: str) -> bool:
    """Whether code under this cfg is compiled only when building tests."""

    return evaluate(parse_predicate(predicate), _outside_tests) is False
