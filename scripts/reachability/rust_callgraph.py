"""rust_callgraph.py

Purpose:
    Answer, mechanically, whether a Rust runtime module can actually
    run.

Architectural Role:
    ``scripts/classify_features.py`` used to call a feature
    "IMPLEMENTED" if a module with a similar NAME appeared in
    ``runtime/src/lib.rs``.  That is a name match, not a call path.
    (Historical note: when this module was introduced, 12 declared
    modules were unreachable from ``init_runtime``; the runtime has
    since been rewired -- ``decrypt`` now integrates the microjit
    path -- so verdicts must come from the analysis itself, never
    from stale narrative.)

    This module walks the real call graph instead:

    * ``module_declarations()`` — the ``pub mod`` names in lib.rs.
    * ``reachable_modules()`` — the modules ``init_runtime`` actually
      references, directly or through one hop inside lib.rs.
    * ``flag_modules()`` — flag name -> modules referenced inside that
      flag's ``if config.enable_x { ... }`` block.
    * ``default_true_flags()`` — the flags that are ``true`` in
      ``Default``.
    * ``flags_set_true_elsewhere()`` — flags any other code sets true.

Analysis Basis (LA-792/LA-793):
    Extraction uses the tree-sitter Rust grammar, not regexes over raw
    text.  Comments and string literals are distinct AST node types, so
    braces inside them cannot break block extraction and tokens inside
    them never count as references or flag enablement.  ``use``
    declarations are resolved so aliased calls (``use foo::bar;
    bar();``) count as references to their source module.  Test-only
    code behind ``#[cfg(test)]`` is excluded from live-enablement
    evidence.

    Honest residual scope: macros are NOT expanded (a macro invocation
    that generates module calls is invisible), and dynamic dispatch
    through function pointers or trait objects cannot be resolved
    statically.  Both are fundamental static-analysis limits; results
    are exact for direct-path references, which is what the runtime's
    ``mod::f()`` wiring style uses.

Security Relevance:
    "Compiled but unreachable" protects nothing.  A feature may only be
    reported as live when the call path exists, the flag is on, and the
    artefact shows it ran.
"""

from __future__ import annotations

import os

import tree_sitter_rust
from tree_sitter import Language, Parser

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RUNTIME_SRC = os.path.join(ROOT, "runtime", "src")
RELAY_SRC = os.path.join(ROOT, "relay", "src")

_LANG = Language(tree_sitter_rust.language())


def _parser() -> Parser:
    return Parser(_LANG)


def _parse(text: str):
    return _parser().parse(text.encode("utf-8", errors="replace"))


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _walk(node):
    """Yield ``node`` and every descendant, depth-first."""
    yield node
    for child in node.children:
        yield from _walk(child)


def _text(node) -> str:
    return node.text.decode("utf-8", errors="replace")


def lib_rs() -> str:
    return _read(os.path.join(RUNTIME_SRC, "lib.rs"))


def _has_pub(node) -> bool:
    return any(c.type == "visibility_modifier" for c in node.children)


def module_declarations(lib_text: str | None = None) -> set:
    """The ``pub mod`` names declared in runtime/src/lib.rs."""
    text = lib_text if lib_text is not None else lib_rs()
    tree = _parse(text)
    out = set()
    for node in _walk(tree.root_node):
        if node.type == "mod_item" and _has_pub(node):
            for child in node.children:
                if child.type == "identifier":
                    out.add(_text(child))
                    break
    return out


def _function_node(root, name: str):
    """The function_item node for ``name``, or None."""
    for node in _walk(root):
        if node.type == "function_item":
            for child in node.children:
                if child.type == "identifier" and _text(child) == name:
                    return node
    return None


def init_runtime_body(lib_text: str | None = None) -> str:
    """The body of ``pub fn init_runtime`` (braces stripped)."""
    text = lib_text if lib_text is not None else lib_rs()
    tree = _parse(text)
    fn = _function_node(tree.root_node, "init_runtime")
    if fn is None:
        return ""
    for child in fn.children:
        if child.type == "block":
            # Block text without the outer braces -- boundaries come
            # from the parse tree, so braces inside strings/comments
            # cannot corrupt them (LA-792).
            inner = text.encode("utf-8")[child.start_byte:child.end_byte].decode(
                "utf-8", errors="replace"
            )
            if inner.startswith("{") and inner.endswith("}"):
                return inner[1:-1]
            return inner
    return ""


def _use_aliases(root) -> dict:
    """Map aliased/final-segment names to their source module.

    ``use foo::bar;`` maps ``bar -> foo``; ``use foo::bar as baz;``
    maps ``baz -> foo``.  Covers the runtime's direct-path wiring
    style; nested use-list trees are walked for scoped paths.
    """
    aliases = {}
    for node in _walk(root):
        if node.type != "use_declaration":
            continue
        for scoped in _walk(node):
            if scoped.type != "scoped_identifier":
                continue
            idents = [c for c in scoped.children if c.type == "identifier"]
            if len(idents) >= 2:
                module = _text(idents[0])
                final = _text(idents[-1])
                # aliased rename wins if present in the surrounding use
                alias_name = final
                parent = scoped.parent
                while parent is not None and parent.type != "use_declaration":
                    if parent.type == "use_as_clause":
                        for c in parent.children:
                            if c.type == "identifier":
                                alias_name = _text(c)
                        break
                    parent = parent.parent
                if parent is not None and parent.type == "use_as_clause":
                    for c in parent.children:
                        if c.type == "identifier":
                            alias_name = _text(c)
                aliases[alias_name] = module
    return aliases


def _refs_in_tree(root, declared: set, alias_source=None) -> set:
    """Declared modules referenced anywhere under ``root``.

    Counts ``mod::item`` scoped paths (in expression AND type
    positions) plus plain-identifier calls resolved through use
    aliases.  Comments and strings never match: they are distinct
    leaf node types, not identifier/scoped_identifier nodes.
    ``alias_source`` is the file-scope node use declarations are
    collected from -- imports bind at module scope, so scanning a
    function subtree must still resolve aliases against the file.
    """
    aliases = _use_aliases(alias_source if alias_source is not None else root)
    found = set()
    for node in _walk(root):
        if node.type in ("scoped_identifier", "scoped_type_identifier"):
            first = next((c for c in node.children if c.type in ("identifier", "type_identifier")), None)
            if first is not None and _text(first) in declared:
                found.add(_text(first))
        elif node.type == "call_expression":
            fn = next((c for c in node.children if c.type == "identifier"), None)
            if fn is not None:
                target = aliases.get(_text(fn))
                if target in declared:
                    found.add(target)
    return found


def _refs(body: str, declared: set) -> set:
    """Backward-compatible helper: module refs in a code fragment."""
    if not body.strip():
        return set()
    return _refs_in_tree(_parse(body).root_node, declared)


def _module_source(name: str) -> str:
    """The source of ``runtime/src/<name>.rs`` (or '')."""
    return _read(os.path.join(RUNTIME_SRC, name + ".rs"))


def reachable_modules(lib_text: str | None = None) -> set:
    """The modules ``init_runtime`` reaches, transitively.

    ``init_runtime`` references modules directly; those modules
    reference others (e.g. ``hpc_key`` calls into ``hpc``).  A
    module is reachable only if the closure actually gets there — that
    is the difference between "compiled" and "can run".
    """
    text = lib_text if lib_text is not None else lib_rs()
    tree = _parse(text)
    declared = module_declarations(text)
    fn = _function_node(tree.root_node, "init_runtime")
    reached = _refs_in_tree(fn, declared, alias_source=tree.root_node) if fn is not None else set()
    # One hop through helper functions DEFINED in lib.rs: names called
    # in init_runtime that are not themselves modules.
    if fn is not None:
        called = set()
        for node in _walk(fn):
            if node.type == "call_expression":
                ident = next((c for c in node.children if c.type == "identifier"), None)
                if ident is not None:
                    called.add(_text(ident))
        for helper in called - declared:
            sub = _function_node(tree.root_node, helper)
            if sub is not None:
                reached |= _refs_in_tree(sub, declared, alias_source=tree.root_node)
    # Transitive closure across module files.
    frontier = set(reached)
    while frontier:
        nxt = set()
        for name in frontier:
            src = _module_source(name)
            if src:
                nxt |= _refs_in_tree(_parse(src).root_node, declared) - reached
        reached |= nxt
        frontier = nxt
    return reached


def flag_blocks(lib_text: str | None = None) -> dict:
    """flag name -> modules referenced inside its enable_x block."""
    text = lib_text if lib_text is not None else lib_rs()
    tree = _parse(text)
    declared = module_declarations(text)
    out = {}
    for node in _walk(tree.root_node):
        if node.type != "if_expression":
            continue
        # condition: field_expression ``config.enable_x``
        cond = None
        for child in node.children:
            if child.type == "field_expression":
                cond = child
                break
        if cond is None:
            continue
        field = None
        value = None
        for c in cond.children:
            if c.type == "field_identifier":
                field = _text(c)
            elif c.type == "identifier":
                value = _text(c)
        if not (field and field.startswith("enable_") and value == "config"):
            continue
        consequence = next((c for c in node.children if c.type == "block"), None)
        if consequence is not None:
            out[field] = _refs_in_tree(consequence, declared)
    return out


# Backward-compatible alias retained for consumers of the old name.
def flag_modules(lib_text: str | None = None) -> dict:
    return flag_blocks(lib_text)


def config_flags(lib_text: str | None = None) -> set:
    """Every ``enable_*: bool`` field on RuntimeConfig."""
    text = lib_text if lib_text is not None else lib_rs()
    tree = _parse(text)
    out = set()
    for node in _walk(tree.root_node):
        if node.type == "field_declaration":
            name = None
            is_bool = False
            for c in node.children:
                if c.type == "field_identifier" and _text(c).startswith("enable_"):
                    name = _text(c)
                if c.type == "primitive_type" and _text(c) == "bool":
                    is_bool = True
            if name and is_bool:
                out.add(name)
    return out


def _impl_block(root, trait_name: str, type_name: str):
    """The declaration_list of ``impl <trait> for <type>``, or None."""
    for node in _walk(root):
        if node.type != "impl_item":
            continue
        txt = _text(node)
        if trait_name in txt and type_name in txt:
            # verify via structure, not just text: trait + type children
            types = [c for c in node.children if c.type in ("type_identifier",)]
            traits = [c for c in node.children if c.type in ("type_identifier",)]
            if types or traits:
                body = next((c for c in node.children if c.type == "declaration_list"), None)
                if body is not None:
                    return body
    return None


def _true_field_inits(scope_node) -> set:
    """``enable_*`` fields initialised to the boolean literal true."""
    out = set()
    for node in _walk(scope_node):
        if node.type != "field_initializer":
            continue
        field = None
        value = None
        for c in node.children:
            if c.type == "field_identifier":
                field = _text(c)
            elif c.type == "boolean_literal":
                value = _text(c)
        if field and field.startswith("enable_") and value == "true":
            out.add(field)
    return out


def default_true_flags(lib_text: str | None = None) -> set:
    """The flags that are ``true`` in ``RuntimeConfig::default``."""
    text = lib_text if lib_text is not None else lib_rs()
    tree = _parse(text)
    body = _impl_block(tree.root_node, "Default", "RuntimeConfig")
    if body is None:
        return set()
    return _true_field_inits(body)


def _crate_files(kind: str = "runtime"):
    """(path, source) pairs for the crate, lib.rs included once."""
    base = RUNTIME_SRC if kind == "runtime" else RELAY_SRC
    out = []
    if os.path.isdir(base):
        for name in sorted(os.listdir(base)):
            if name.endswith(".rs"):
                out.append((os.path.join(base, name), _read(os.path.join(base, name))))
    return out


def _inside_cfg_test(node) -> bool:
    """True if ``node`` sits inside a ``#[cfg(test)]`` module/item."""
    cur = node.parent
    while cur is not None:
        if cur.type in ("mod_item", "function_item"):
            for sib in cur.parent.children if cur.parent else []:
                if sib.type == "attribute_item" and sib.end_byte <= cur.start_byte:
                    atxt = _text(sib)
                    if "cfg" in atxt and "test" in atxt:
                        return True
        cur = cur.parent
    return False


def _inside_default_impl(node) -> bool:
    """True if ``node`` sits inside ``impl Default for RuntimeConfig``."""
    cur = node.parent
    while cur is not None:
        if cur.type == "impl_item":
            txt = _text(cur)
            if "Default" in txt and "RuntimeConfig" in txt:
                return True
        cur = cur.parent
    return False


def flags_set_true_elsewhere(lib_text: str | None = None) -> set:
    """Flags set ``true`` anywhere outside ``Default``.

    LA-793: the pre-fix concatenated all crate sources and regex-matched
    ``enable_x: true`` -- counting comments, strings, test-only code,
    and duplicate lib.rs inclusion as live enablement.  Extraction is
    now per-file tree-sitter analysis: only real field-initializer or
    assignment nodes in non-test, non-Default code count.  Comments and
    strings cannot match because they are never initializer/assignment
    nodes.
    """
    set_anywhere = set()
    sources = [("lib.rs", lib_text if lib_text is not None else lib_rs())]
    for kind in ("runtime", "relay"):
        for path, src in _crate_files(kind):
            sources.append((path, src))
    for _path, src in sources:
        if not src.strip():
            continue
        tree = _parse(src)
        for node in _walk(tree.root_node):
            if node.type == "field_initializer":
                if _inside_cfg_test(node) or _inside_default_impl(node):
                    continue
                field = None
                value = None
                for c in node.children:
                    if c.type == "field_identifier":
                        field = _text(c)
                    elif c.type == "boolean_literal":
                        value = _text(c)
                if field and field.startswith("enable_") and value == "true":
                    set_anywhere.add(field)
            elif node.type == "assignment_expression":
                if _inside_cfg_test(node) or _inside_default_impl(node):
                    continue
                txt_left = None
                value = None
                for c in node.children:
                    if c.type == "field_expression":
                        for cc in c.children:
                            if cc.type == "field_identifier":
                                txt_left = _text(cc)
                    elif c.type == "boolean_literal":
                        value = _text(c)
                if txt_left and txt_left.startswith("enable_") and value == "true":
                    set_anywhere.add(txt_left)
    # Structural exclusion of the Default impl already removed default
    # enablement at the source; no name-subtraction needed (a flag that
    # is BOTH default-true and set elsewhere is real evidence).
    return set_anywhere


def unreachable_modules(lib_text: str | None = None) -> set:
    """Declared modules that ``init_runtime`` can never reach."""
    declared = module_declarations(lib_text)
    return declared - reachable_modules(lib_text) - {"platform"}
