"""The main file of a firmware as a split copy: its start-up and one pass of its endless loop (2026-11-27).

Firmware for a microcontroller starts in ``main`` (``hal_entry`` with Renesas FSP): a start-up, then an endless loop
that never returns. A host adapter has to run the start-up once after every reset of the MCU and one pass of the loop
per control period. :func:`split_main` writes a copy of the main file in which ``main`` is two functions,
``SilFw_Start`` (the statements before the loop) and ``SilFw_LoopOnce`` (the body of the loop), from the syntax tree
of the bundled clang (``-ast-dump=json``), with the include paths of the build and the stand-in headers of the
adapter. The firmware's own file is never changed; the copy is a generated file of the adapter (``sil_main.c``).

The rules, in the order they apply:

1. The entry is the definition of ``main`` or ``hal_entry`` at the top of the main file. One that uses a parameter
   is refused.
2. The loop is the first endless loop among the statements directly in the body of the entry (``while`` or
   ``do ... while`` with a condition that is a constant other than 0, ``for (;;)``; a label before it is passed
   over), not the first loop of the text: the start-up of some vendors has an endless loop of its own inside an
   ``if``. A ``for`` with a first or a third part, a loop without braces and a loop written through a macro are
   refused.
3. Exits: ``continue`` of the loop becomes ``return`` (the next pass comes with the next control period); ``break``
   of the loop, and a ``goto`` in the entry, are refused; a ``return`` of the entry becomes a halt of the MCU
   (``SimMcu_Halt``): on the MCU, ``main`` does not come back. A statement after the loop cannot be reached; it is
   left out and listed.
4. Halts: every other endless loop of the file without an exit (no ``break`` or ``return`` of its own, no ``goto``),
   such as the one of an error handler, becomes ``for (;;) { SimMcu_Halt(); }``: the function still does not come
   back, and the platform gets control again. A loop written through a macro is refused.
5. Local variables of the entry declared before the loop become static variables of the file (the loop pass needs
   them between calls); at their place an assignment gives the first value. A ``static`` local, a ``const`` one with
   a value that is not constant, several variables in one declaration, an initial value in braces that is not
   constant and a name the file has already are refused.
6. ``#if`` and ``#endif`` balance in each of the three parts (start-up, loop, after the loop); otherwise the split
   is refused.
7. The copy is ASCII: a comment with another character, an e-mail address or an absolute path becomes spaces (the
   lines stay); another character in code or in a string is refused. ``#line`` keeps the line numbers of the main
   file for the firmware's parts.
8. ``SilFw_ResetStatics`` puts every variable of the main file that is defined with static storage back to its
   first value (an MCU reset sets them again); a ``const`` one is left as it is. A ``static`` variable inside
   another function of the file is not reached and is listed. Variables of the other firmware files are not reset
   either: a known limit, which the adapters a person approved before 2026-11-27 had too.

Nothing is sent anywhere and no model is asked. SplitError says in one sentence why a file is not split.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Sequence

ENTRY_FUNCTIONS = ("main", "hal_entry")
OUTPUT_NAME = "sil_main.c"
_LOOPS = ("WhileStmt", "ForStmt", "DoStmt")
_FORBIDDEN_COMMENT = re.compile(rb"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}|\b[A-Za-z]:\\|/Users/|/home/")


class SplitError(Exception):
    """The main file cannot be split; ``str(e)`` says why in one English sentence."""


@dataclass
class Split:
    """The split copy of a main file and what was done to make it."""
    path: str                                    # the main file, relative to the firmware folder
    function: str                                # main or hal_entry
    text: str                                    # the content of sil_main.c
    loop: dict                                   # {"kind", "line"} of the endless loop of the entry
    start_lines: tuple                           # the first and the last line of the start-up in the main file
    loop_lines: tuple                            # the same for the body of the loop
    dropped: list = field(default_factory=list)  # [{"line", "text"}] after the loop: cannot be reached
    halts: list = field(default_factory=list)    # [{"function", "line"}]: endless loops that became a halt
    hoisted: list = field(default_factory=list)  # names of local variables of the entry that became static
    statics: list = field(default_factory=list)  # [{"name", "reset": "first value" | "zero"}]
    not_reset: list = field(default_factory=list)  # [{"name", "function", "why"}]
    continues: int = 0
    returns: int = 0

    def summary(self) -> dict:
        return {k: getattr(self, k) for k in ("path", "function", "loop", "start_lines", "loop_lines", "dropped",
                                               "halts", "hoisted", "statics", "not_reset", "continues", "returns")}


# ------------------------------------------------------------------------------------------------ the syntax tree
def syntax_tree(clang, source: Path, include_dirs: Sequence, defines: Sequence[str] = (), timeout_s: float = 180.0) -> dict:
    """The JSON syntax tree of one C file (clang ``-ast-dump=json``). SplitError when clang does not parse it."""
    cmd = [str(clang), "-Xclang", "-ast-dump=json", "-fsyntax-only", "-fno-color-diagnostics", "-w"]
    for d in include_dirs:
        cmd += ["-I", str(d)]
    cmd += [f"-D{d}" for d in defines]
    cmd.append(str(source))
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        raise SplitError(f"clang took longer than {timeout_s:.0f} s for the syntax tree of {source.name}") from None
    except OSError as e:
        raise SplitError(f"the clang compiler did not start ({e})") from None
    errors = [ln for ln in p.stderr.decode("utf-8", "replace").splitlines() if " error: " in ln]
    if p.returncode != 0 or errors:
        first = errors[0].split(" error: ", 1)[1] if errors else f"exit code {p.returncode}"
        raise SplitError(f"clang does not parse {source.name} with the stand-ins: {first}")
    return json.loads(p.stdout.decode("utf-8", "replace"))


def _annotate(tree: dict) -> None:
    """Give every location of the tree the file it is in (``_file``): clang writes the file only when it changes,
    in the order of the output, which the order of the parsed JSON keeps."""
    last = [None]

    def walk(node) -> None:
        if isinstance(node, dict):
            if "offset" in node:
                if "file" in node:
                    last[0] = node["file"]
                node["_file"] = last[0]
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(tree)


def _same_file(a: Optional[str], b: Path) -> bool:
    if not a:
        return False
    try:
        return Path(a).resolve() == b.resolve()
    except OSError:
        return False


def _plain(loc: Optional[dict]) -> Optional[dict]:
    """A location that is not inside a macro expansion, else None."""
    if not loc or "spellingLoc" in loc or "expansionLoc" in loc or "offset" not in loc:
        return None
    return loc


def _at(loc: Optional[dict]) -> Optional[dict]:
    """The place in the file of a location: its expansion when it comes from a macro."""
    if not loc:
        return None
    return loc.get("expansionLoc", loc) if "offset" not in loc else loc


def _children(node: dict) -> list:
    return [c for c in node.get("inner") or [] if isinstance(c, dict)]


def _walk(node: dict):
    yield node
    for c in _children(node):
        yield from _walk(c)


def _constant_true(expr: Optional[dict]) -> bool:
    while expr and expr.get("kind") in ("ImplicitCastExpr", "CStyleCastExpr", "ParenExpr"):
        kids = _children(expr)
        expr = kids[0] if kids else None
    if not expr:
        return False
    if expr.get("kind") == "IntegerLiteral":
        try:
            return int(str(expr.get("value", "0")), 0) != 0
        except ValueError:
            return False
    return expr.get("kind") == "CXXBoolLiteralExpr" and bool(expr.get("value"))


def _endless(node: dict) -> Optional[str]:
    """"while", "for" or "do" for an endless loop, else None."""
    kind = node.get("kind")
    inner = node.get("inner") or []
    if kind == "WhileStmt":
        return "while" if inner and _constant_true(inner[0] if isinstance(inner[0], dict) else None) else None
    if kind == "DoStmt":
        return "do" if len(inner) >= 2 and _constant_true(inner[1]) else None
    if kind == "ForStmt":
        cond = inner[2] if len(inner) >= 5 else None
        return "for" if not (isinstance(cond, dict) and cond.get("kind")) else None
    return None


def _loop_body(node: dict) -> Optional[dict]:
    inner = node.get("inner") or []
    body = inner[0] if node.get("kind") == "DoStmt" else (inner[-1] if inner else None)
    return body if isinstance(body, dict) else None


def _targets(node: dict, parents: dict) -> Optional[str]:
    """The id of the loop or switch a break leaves, or of the loop a continue goes on with."""
    kinds = _LOOPS + (("SwitchStmt",) if node.get("kind") == "BreakStmt" else ())
    up = parents.get(node["id"])
    while up is not None:
        if up.get("kind") in kinds:
            return up["id"]
        up = parents.get(up["id"])
    return None


def _parents(root: dict) -> dict:
    out = {}
    for n in _walk(root):
        for c in _children(n):
            if "id" in c:
                out[c["id"]] = n
    return out


# ------------------------------------------------------------------------------------------------ bytes
def _lex(data: bytes) -> list:
    """[(start, end, kind)] of the comments ("comment") and literals ("string") of C source bytes."""
    spans, i, n = [], 0, len(data)
    while i < n:
        c = data[i:i + 1]
        two = data[i:i + 2]
        if two == b"/*":
            j = data.find(b"*/", i + 2)
            j = n if j < 0 else j + 2
            spans.append((i, j, "comment"))
            i = j
        elif two == b"//":
            j = data.find(b"\n", i)
            j = n if j < 0 else j
            spans.append((i, j, "comment"))
            i = j
        elif c in (b'"', b"'"):
            j = i + 1
            while j < n and data[j:j + 1] not in (c, b"\n"):
                j += 2 if data[j:j + 1] == b"\\" else 1
            j = min(j + 1, n)
            spans.append((i, j, "string"))
            i = j
        else:
            i += 1
    return spans


def _cleaned(data: bytes) -> bytes:
    """The bytes with every comment that holds a non-ASCII byte, an e-mail address or an absolute path as spaces
    (its line breaks kept); the length stays, so every offset of the syntax tree stays."""
    out = bytearray(data)
    for start, end, kind in _lex(data):
        chunk = data[start:end]
        if kind == "comment" and (any(b > 127 for b in chunk) or _FORBIDDEN_COMMENT.search(chunk)):
            for k in range(start, end):
                if out[k] not in (0x0A, 0x0D):
                    out[k] = 0x20
    return bytes(out)


def _line_of(data: bytes, offset: int) -> int:
    return data.count(b"\n", 0, offset) + 1


def _end_of(loc: dict) -> int:
    return int(loc["offset"]) + int(loc.get("tokLen", 0))


def _after_semicolon(data: bytes, offset: int) -> int:
    """The offset after the ``;`` that follows ``offset`` (spaces and comments between), or ``offset``."""
    comments = {s: e for s, e, k in _lex(data[offset:]) if k == "comment"}
    i, n = offset, len(data)
    while i < n:
        if i - offset in comments:
            i = offset + comments[i - offset]
            continue
        c = data[i:i + 1]
        if c == b";":
            return i + 1
        if not c.isspace():
            return offset
        i += 1
    return offset


def _balanced(text: bytes) -> bool:
    depth = 0
    for line in text.splitlines():
        m = re.match(rb"\s*#\s*(if|ifdef|ifndef|endif)\b", line)
        if m:
            depth += -1 if m.group(1) == b"endif" else 1
            if depth < 0:
                return False
    return depth == 0


# ------------------------------------------------------------------------------------------------ the split
def _decls_of_file(tree: dict, main_file: Path) -> list:
    return [d for d in _children(tree) if _same_file((_at(d.get("loc")) or {}).get("_file"), main_file)
            and not d.get("isImplicit")]


def split_main(clang, root, rel_path: str, include_dirs: Sequence, defines: Sequence[str] = ()) -> Split:
    """The split copy of the main file ``rel_path`` of the firmware folder ``root`` (module docstring).
    ``include_dirs`` are those of the build with the stand-in headers of the adapter and the folders of the platform
    parts; ``defines`` the -D names of the build."""
    root = Path(root)
    source = root / rel_path
    data = source.read_bytes()
    tree = syntax_tree(clang, source, include_dirs, defines)
    _annotate(tree)
    decls = _decls_of_file(tree, source)
    entry = next((d for d in decls if d.get("kind") == "FunctionDecl" and d.get("name") in ENTRY_FUNCTIONS
                  and any(c.get("kind") == "CompoundStmt" for c in _children(d))), None)
    if entry is None:
        raise SplitError(f"{rel_path} defines neither {' nor '.join(ENTRY_FUNCTIONS)} at its top")
    name = entry["name"]
    body = next(c for c in _children(entry) if c.get("kind") == "CompoundStmt")
    params = {c["id"] for c in _children(entry) if c.get("kind") == "ParmVarDecl"}
    for n in _walk(body):
        if n.get("kind") == "DeclRefExpr" and (n.get("referencedDecl") or {}).get("id") in params:
            raise SplitError(f"{name}() of {rel_path} uses its parameter {n['referencedDecl'].get('name')}")
    parents = _parents(entry)
    for n in _walk(body):
        if n.get("kind") == "CallExpr":
            callee = next((c for c in _walk(n) if c.get("kind") == "DeclRefExpr"), None)
            if callee and (callee.get("referencedDecl") or {}).get("name") == name:
                raise SplitError(f"{name}() of {rel_path} calls itself")
        if n.get("kind") in ("GotoStmt", "IndirectGotoStmt"):
            raise SplitError(f"{name}() of {rel_path} has a goto, which the split does not follow")

    # the endless loop: the first among the statements directly in the body
    loop, loop_kind, loop_head = None, None, None
    statements = _children(body)
    for k, s in enumerate(statements):
        head, inner = s, s
        while inner.get("kind") == "LabelStmt" and _children(inner):
            inner = _children(inner)[0]
        kind = _endless(inner)
        if kind:
            loop, loop_kind, loop_head = inner, kind, (head, k)
            break
    if loop is None:
        raise SplitError(f"{name}() of {rel_path} has no endless loop among its statements")
    head_loc = _plain((loop_head[0].get("range") or {}).get("begin"))
    if head_loc is None:
        raise SplitError(f"the endless loop of {name}() in {rel_path} is written through a macro")
    if loop_kind == "for":
        inner = loop.get("inner") or []
        if any(isinstance(x, dict) and x.get("kind") for x in (inner[0], inner[1], inner[3])):
            raise SplitError(f"the endless for loop of {name}() in {rel_path} has a first or a third part")
    lbody = _loop_body(loop)
    if not lbody or lbody.get("kind") != "CompoundStmt":
        raise SplitError(f"the endless loop of {name}() in {rel_path} has no braces")
    b_open, b_close = _plain(body["range"]["begin"]), _plain(body["range"]["end"])
    l_open, l_close = _plain(lbody["range"]["begin"]), _plain(lbody["range"]["end"])
    if not (b_open and b_close and l_open and l_close):
        raise SplitError(f"the braces of {name}() in {rel_path} or of its loop come from a macro")
    loop_end = _end_of(_at(loop["range"]["end"]))
    if loop_kind == "do":
        loop_end = _after_semicolon(data, loop_end)
    start = (int(b_open["offset"]) + 1, int(head_loc["offset"]))
    inner_span = (int(l_open["offset"]) + 1, int(l_close["offset"]))
    after = (loop_end, int(b_close["offset"]))

    edits = []                                    # (start, end, replacement bytes), applied in the main file
    result = Split(path=rel_path, function=name, text="", loop={"kind": loop_kind, "line": _line_of(data, start[1])},
                   start_lines=(_line_of(data, start[0]), _line_of(data, start[1])),
                   loop_lines=(_line_of(data, inner_span[0]), _line_of(data, inner_span[1])))
    for n in _walk(body):
        kind = n.get("kind")
        if kind in ("ContinueStmt", "BreakStmt", "ReturnStmt"):
            begin = _plain((n.get("range") or {}).get("begin"))
            if begin is None:
                raise SplitError(f"a {kind[:-4].lower()} of {name}() in {rel_path} is written through a macro")
            if kind == "ReturnStmt":
                end = _after_semicolon(data, _end_of(_at(n["range"]["end"])))
                value = _children(n)
                text = b"{ SimMcu_Halt(); return; }"
                if value:
                    v0 = _at(value[0]["range"]["begin"])
                    v1 = _at(value[0]["range"]["end"])
                    text = b"{ (void)(" + data[int(v0["offset"]):_end_of(v1)] + b"); SimMcu_Halt(); return; }"
                edits.append((int(begin["offset"]), end, text))
                result.returns += 1
            elif _targets(n, parents) == loop["id"]:
                if kind == "BreakStmt":
                    raise SplitError(f"the endless loop of {name}() in {rel_path} ends with a break at line "
                                     f"{_line_of(data, int(begin['offset']))}")
                edits.append((int(begin["offset"]), int(begin["offset"]) + len(b"continue"), b"return"))
                result.continues += 1

    # local variables declared before the loop
    file_names = {d.get("name") for d in decls if d.get("name")}
    hoisted_text, assigned = [], []
    for s in statements[:loop_head[1]]:
        if s.get("kind") != "DeclStmt":
            continue
        vars_ = [c for c in _children(s) if c.get("kind") == "VarDecl"]
        if len(vars_) != 1:
            raise SplitError(f"a declaration before the loop of {name}() in {rel_path} has several variables")
        v = vars_[0]
        vname = v["name"]
        if v.get("storageClass") in ("static", "extern"):
            raise SplitError(f"the {v['storageClass']} variable {vname} of {name}() in {rel_path} is not split")
        if vname in file_names:
            raise SplitError(f"the variable {vname} of {name}() in {rel_path} has the name of something of the file")
        s_begin, s_end = _plain(s["range"]["begin"]), _plain(s["range"]["end"])
        name_loc = _plain(v.get("loc"))
        if not (s_begin and s_end and name_loc):
            raise SplitError(f"the declaration of {vname} in {name}() of {rel_path} comes from a macro")
        d0, stmt_end = int(s_begin["offset"]), _after_semicolon(data, _end_of(s_end))
        init = _children(v)
        if v.get("init") and init:
            i0 = _at(init[0]["range"]["begin"])
            head = data[d0:int(i0["offset"])].rstrip()
            if not head.endswith(b"="):
                raise SplitError(f"the declaration of {vname} in {name}() of {rel_path} is not of the form T x = v")
            head = head[:-1].rstrip()
            value = data[int(i0["offset"]):_end_of(_at(init[0]["range"]["end"]))]
            if _top_const(data[d0:int(name_loc["offset"])]):
                raise SplitError(f"the const variable {vname} of {name}() in {rel_path} is not split")
            hoisted_text.append(b"static " + head + b";")
            if init[0].get("kind") == "InitListExpr":
                if not _constant(init[0], {d.get("id") for d in decls}):
                    raise SplitError(f"the first value of {vname} in {name}() of {rel_path} is in braces and not "
                                     "constant")
                at_name = int(name_loc["offset"]) - d0
                first = head[:at_name] + b"const sil_first_" + vname.encode() + head[at_name + len(vname):]
                hoisted_text.append(b"static " + first + b" = " + value + b";")
                edits.append((d0, stmt_end, b"memcpy((void *)&" + vname.encode() + b", (const void *)&sil_first_" +
                              vname.encode() + b", sizeof(" + vname.encode() + b"));"))
            else:
                edits.append((d0, stmt_end, vname.encode() + b" = " + value + b";"))
            result.statics.append({"name": vname, "reset": "zero, then its first value in the start-up"})
        else:
            hoisted_text.append(b"static " + data[d0:stmt_end].strip())
            edits.append((d0, stmt_end, b"/* " + vname.encode() + b": static, see above */"))
            result.statics.append({"name": vname, "reset": "zero"})
        assigned.append(vname)
        result.hoisted.append(vname)

    # halts: endless loops without an exit anywhere else in the file
    for d in decls:
        if d.get("kind") != "FunctionDecl":
            continue
        for n in _walk(d):
            if n is loop or not _endless(n):
                continue
            if not _no_exit(n):
                continue
            begin, end = _plain(n["range"]["begin"]), _at(n["range"]["end"])
            if begin is None:
                raise SplitError(f"an endless loop of {d['name']}() in {rel_path} is written through a macro")
            stop = _end_of(end)
            if _endless(n) == "do":
                stop = _after_semicolon(data, stop)
            if any(e[0] <= int(begin["offset"]) < e[1] for e in edits):
                continue
            edits.append((int(begin["offset"]), stop, b"for (;;) { SimMcu_Halt(); }"))
            result.halts.append({"function": d["name"], "line": _line_of(data, int(begin["offset"]))})
            # a loop inside this one is gone with it
    edits = _outermost(edits)

    # static variables of the file: the copies of their first values, then the statements that set them
    copies, resets = [], []
    for d in decls:
        if d.get("kind") != "VarDecl" or d.get("storageClass") == "extern":
            continue
        begin, end, at = _plain(d["range"]["begin"]), _at(d["range"]["end"]), _plain(d.get("loc"))
        if not (begin and at):
            result.not_reset.append({"name": d["name"], "function": None, "why": "declared through a macro"})
            continue
        head = data[int(begin["offset"]):int(at["offset"])]
        if _top_const(head):
            continue
        if any(o.get("kind") == "VarDecl" and o is not d and o.get("range", {}).get("begin", {}).get("offset")
               == begin["offset"] for o in decls):
            result.not_reset.append({"name": d["name"], "function": None, "why": "declared with other variables"})
            continue
        if d.get("init") and _children(d):
            tail = data[int(at["offset"]) + len(d["name"]):_end_of(end)]
            spec = re.sub(rb"\bstatic\b\s*", b"", head)
            copy = b"static " + spec + b"const sil_first_" + d["name"].encode() + tail + b";"
            copies.append(b"    " + copy)
            resets.append(b"    memcpy((void *)&" + d["name"].encode() + b", (const void *)&sil_first_" +
                          d["name"].encode() + b", sizeof(" + d["name"].encode() + b"));")
            result.statics.append({"name": d["name"], "reset": "first value"})
        else:
            resets.append(b"    memset((void *)&" + d["name"].encode() + b", 0, sizeof(" + d["name"].encode() + b"));")
            result.statics.append({"name": d["name"], "reset": "zero"})
    for vname in assigned:
        resets.append(b"    memset((void *)&" + vname.encode() + b", 0, sizeof(" + vname.encode() + b"));")
    for d in decls:
        if d.get("kind") == "FunctionDecl" and d is not entry:
            for n in _walk(d):
                if n.get("kind") == "VarDecl" and n.get("storageClass") == "static":
                    result.not_reset.append({"name": n["name"], "function": d["name"],
                                             "why": "a static variable inside a function"})

    # the parts, with the edits, cleaned
    def part(span: tuple) -> bytes:
        a, b = span
        out, at_ = [], a
        for e0, e1, text in sorted(edits):
            if e0 >= a and e1 <= b:
                out.append(data[at_:e0])
                out.append(text)
                at_ = e1
            elif e0 < b and e1 > a and not (e0 >= a and e1 <= b):
                raise SplitError(f"a change of {rel_path} crosses the edge of a part of {name}()")
        out.append(data[at_:b])
        return _cleaned(b"".join(out))

    entry_begin = int(_plain(entry["range"]["begin"])["offset"]) if _plain(entry["range"]["begin"]) else None
    if entry_begin is None:
        raise SplitError(f"the definition of {name}() in {rel_path} comes from a macro")
    entry_end = int(b_close["offset"]) + 1
    prefix, start_text, loop_text = part((0, entry_begin)), part(start), part(inner_span)
    after_text, suffix = part(after), part((entry_end, len(data)))
    for what, text in (("start-up", start_text), ("loop", loop_text), ("part after the loop", after_text)):
        if not _balanced(text):
            raise SplitError(f"#if and #endif of the {what} of {name}() in {rel_path} do not balance")
    for line_no, line in enumerate(after_text.splitlines(), start=_line_of(data, after[0])):
        if line.strip():
            result.dropped.append({"line": line_no, "text": line.strip().decode("ascii", "replace")[:160]})
    path = rel_path.replace("\\", "/")
    pieces = [b"/*\n * Split copy of " + path.encode() + b" for the PC build, written by the platform "
              b"(bms_core/adapter_split.py):\n * " + name.encode() + b"() is SilFw_Start (its start-up) and "
              b"SilFw_LoopOnce (one pass of its endless loop);\n * SilFw_ResetStatics, at the end, gives the "
              b"variables of this file their first values again.\n */\n",
              b"#include <string.h>\n#include \"sim_mcu.h\"\n#include \"sil_glue.h\"\n",
              b"#line 1 \"" + path.encode() + b"\"\n", prefix]
    generated = []
    if hoisted_text:
        generated.append(b"\n/* local variables of " + name.encode() + b"() before its loop, kept between passes */\n"
                         + b"\n".join(hoisted_text) + b"\n")
    pieces += generated
    pieces += [b"\nvoid SilFw_Start(void)\n{\n#line " + str(_line_of(data, start[0])).encode() + b" \"" +
               path.encode() + b"\"\n", start_text, b"\n}\n\nvoid SilFw_LoopOnce(void)\n{\n#line " +
               str(_line_of(data, inner_span[0])).encode() + b" \"" + path.encode() + b"\"\n", loop_text,
               b"\n}\n#line " + str(_line_of(data, entry_end)).encode() + b" \"" + path.encode() + b"\"\n", suffix,
               b"\n\nvoid SilFw_ResetStatics(void)\n{\n" + b"".join(line + b"\n" for line in copies + resets) + b"}\n"]
    text = b"".join(pieces).replace(b"\r\n", b"\n")
    try:
        result.text = text.decode("ascii")
    except UnicodeDecodeError as e:
        line = text[:e.start].count(b"\n") + 1
        raise SplitError(f"the split copy of {rel_path} keeps a character that is not ASCII outside a comment "
                         f"(near line {line} of the copy)") from None
    return result


def _constant(node: dict, file_ids: set) -> bool:
    """True for an initializer that C takes at the top of a file: no call, and a variable only by its address and
    only one of the file (enumerators and functions may be named)."""
    parents = _parents(node)
    for n in _walk(node):
        kind = n.get("kind")
        if kind in ("CallExpr", "StmtExpr"):
            return False
        if kind == "DeclRefExpr":
            ref = n.get("referencedDecl") or {}
            if ref.get("kind") not in ("VarDecl", "ParmVarDecl"):
                continue
            up = parents.get(n.get("id"))
            by_address = up is not None and ((up.get("kind") == "UnaryOperator" and up.get("opcode") == "&") or
                                             up.get("castKind") in ("ArrayToPointerDecay", "FunctionToPointerDecay"))
            if ref.get("id") not in file_ids or not by_address:
                return False
    return True


def _no_exit(loop: dict) -> bool:
    """True for a loop that nothing leaves: no break of its own, no return, no goto, no longjmp."""
    for n in _walk(loop):
        kind = n.get("kind")
        if kind in ("ReturnStmt", "GotoStmt", "IndirectGotoStmt"):
            return False
        if kind == "CallExpr":
            callee = next((c for c in _walk(n) if c.get("kind") == "DeclRefExpr"), None)
            if callee and (callee.get("referencedDecl") or {}).get("name") in ("longjmp", "_longjmp", "siglongjmp", "exit",
                                                                              "abort"):
                return False
        if kind == "BreakStmt":
            parents = _parents(loop)
            up = parents.get(n["id"])
            while up is not None and up.get("kind") not in _LOOPS + ("SwitchStmt",):
                up = parents.get(up["id"])
            if up is loop:
                return False
    return True


def _top_const(head: bytes) -> bool:
    """True when the declaration before the name makes the variable itself const."""
    if b"*" in head:
        return bool(re.search(rb"\*\s*const\s*$", head))
    return bool(re.search(rb"\bconst\b", head))


def _outermost(edits: list) -> list:
    """The edits without those that lie inside another one (a halt loop inside a halt loop)."""
    out = []
    for e in sorted(edits, key=lambda x: (x[0], -x[1])):
        if out and e[0] >= out[-1][0] and e[1] <= out[-1][1]:
            continue
        out.append(e)
    return out
