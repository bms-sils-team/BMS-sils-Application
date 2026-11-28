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


# ------------------------------------------------------------------------------------------------ CAN frames
# The frames a firmware sends and receives, for the frame table of page 2 (2026-11-28). What the scan finds is a
# suggestion for a person: the identifiers the firmware compares or sets, the bytes it assembles or fills and the
# variables they come from or go to. Nothing of it becomes a line of the board logic by itself.

#: the members of a header of the vendor library that hold the identifier, the kind of identifier and the length
_ID_MEMBERS = ("Identifier", "StdId", "ExtId", "Id", "id")
_KIND_MEMBERS = ("IdType", "IDE")
_LENGTH_MEMBERS = ("DataLength", "DLC", "dlc", "Length")
#: words of a variable name that tell which value of the pack it holds (checked in this order)
_VALUE_WORDS = (("Temperature_C", r"temp|ntc|degc"),
                ("MaxCell_V", r"max\w*(cell|volt|_v)|(cell|volt|_v)\w*max|vmax"),
                ("MinCell_V", r"min\w*(cell|volt|_v)|(cell|volt|_v)\w*min|vmin"),
                ("Voltage_V", r"stack|vpack|vbat|volt"),
                ("Current_A", r"curr|amp|ibat|ipack"))
#: words of a variable name that tell what a bit of a frame of the firmware does on the board
_SIGNAL_WORDS = (("DSG_SWITCH", r"dsg|discharg"), ("CHG_SWITCH", r"chg|charg"),
                 ("MCU_Power_off", r"power|sleep|shut|cut"))
#: a unit in a variable name: the number of its units in one unit of the platform (A, V, degC)
_UNIT_WORDS = ((r"(^|_)(ma|mv)$|(^|_)(ma|mv)_", 1000.0), (r"(^|_)(ca|cv)$", 100.0), (r"(^|_)(da|dv|dc)$", 10.0))
_COUNTER_WORDS = r"count|cnt|alive|roll|seq"
#: the width of a signed type of C (the Windows data model: long is 32 bits)
_SIGNED_BITS = {"int8_t": 8, "signed char": 8, "int16_t": 16, "short": 16, "signed short": 16, "int32_t": 32, "int": 32,
                "long": 32, "signed int": 32}


def frame_scan(clang, root: Path, sources: Sequence[str], include_dirs: Sequence, defines: Sequence[str],
               sends: dict, receives: dict, timeout_s: float = 180.0) -> dict:
    """The CAN frames the firmware in ``root`` sends and receives, from the syntax trees of its .c files
    (``sources``, relative) with the stand-in headers on the include path. ``sends`` and ``receives`` map a function
    of the vendor library that sends or takes one frame to the positions of its header and data arguments. Only the
    files that call one of them are read, and those that define a function the frame bytes are handed to (one call
    deep). Returns {"frames": [...], "read": [files], "failed": [{"path", "why"}], "seconds"}; a frame is
    {"direction": "receives" | "sends", "id", "extended", "dlc", "where", "fields", "checksum", "counter"}."""
    import time
    started = time.monotonic()
    root = Path(root)
    data = {rel: (root / rel).read_bytes() for rel in sources}
    trees: dict = {}
    failed: list = []

    def parse(rel: str):
        if rel in trees or any(f["path"] == rel for f in failed):
            return trees.get(rel)
        try:
            tree = syntax_tree(clang, root / rel, include_dirs, defines, timeout_s)
        except SplitError as e:
            failed.append({"path": rel, "why": str(e)})
            return None
        _annotate(tree)
        trees[rel] = tree
        return tree

    resolved: dict = {}
    functions: dict = {}

    def same(file: Optional[str], target: Path) -> bool:
        if not file:
            return False
        if file not in resolved:                               # once for each spelling: resolve() asks the disk
            try:
                resolved[file] = Path(file).resolve()
            except OSError:
                resolved[file] = None
        return resolved[file] == target

    def defined(rel: str) -> dict:
        """{name: definition} of the functions the file itself defines (kept once the file is read)."""
        if rel in functions or rel not in trees:
            return functions.get(rel, {})
        target = (root / rel).resolve()
        functions[rel] = {d["name"]: d for d in _children(trees[rel])
                          if d.get("kind") == "FunctionDecl" and any(c.get("kind") == "CompoundStmt" for c in _children(d))
                          and same((_at(d.get("loc")) or {}).get("_file"), target)}
        return functions[rel]

    def lookup(name: str, near: str) -> Optional[tuple]:
        """(file, definition) of a function of the firmware, the file of the caller first."""
        for rel in [near] + sorted(data):
            if rel != near and not re.search(rb"\b" + re.escape(name.encode()) + rb"\s*\([^;{)]*\)\s*\{", data[rel]):
                continue
            if parse(rel) is not None and name in defined(rel):
                return rel, defined(rel)[name]
        return None

    lookup.data = data.__getitem__                           # the bytes of a file, for its places and texts
    names = set(sends) | set(receives)
    for rel in sorted(data):
        if any(re.search(rb"\b" + re.escape(n.encode()) + rb"\s*\(", data[rel]) for n in names):
            parse(rel)
    frames = []
    for rel in sorted(trees):
        for fname, fn in sorted(defined(rel).items()):
            body = next(c for c in _children(fn) if c.get("kind") == "CompoundStmt")
            for call in _walk(body):
                callee = _called(call)
                if callee in sends:
                    frames.extend(_sent_or_relayed(_sent(call, fn, body, rel, data[rel], sends[callee], lookup), fname,
                                                   data, parse, defined, lookup))
                elif callee in receives:
                    frames.extend(_received(call, body, rel, data[rel], receives[callee], lookup))
    for f in frames:
        _suggest(f)
    return {"frames": frames, "read": sorted(trees), "failed": failed, "seconds": round(time.monotonic() - started, 2)}


def _sent_or_relayed(frame: dict, fname: str, data: dict, parse, defined, lookup) -> list:
    """The frame of a send, or, when its identifier and its bytes are parameters of the function that sends (a send
    helper), one frame per call of that function: the identifier, the length and the bytes its caller gives (one call
    up)."""
    relay = frame.pop("relay", None)
    if relay is None or frame["id"] is not None:
        return [frame]
    out = []
    for rel in sorted(data):
        if not re.search(rb"\b" + re.escape(fname.encode()) + rb"\s*\(", data[rel]) or parse(rel) is None:
            continue
        for caller in defined(rel).values():
            body = next(c for c in _children(caller) if c.get("kind") == "CompoundStmt")
            for call in _walk(body):
                if _called(call) != fname:
                    continue
                args = _children(call)[1:]
                ident = _int_value(args[relay["id_at"]]) if relay["id_at"] < len(args) else None
                buf = _var(args[relay["data_at"]]) if relay.get("data_at") is not None and relay["data_at"] < len(args) else None
                dlc = (_int_value(args[relay["dlc_at"]]) if relay.get("dlc_at") is not None and relay["dlc_at"] < len(args)
                       else frame["dlc"])
                writes = _writes_in(body, buf, rel, data[rel]) if buf is not None else []
                writes += [w for n in _walk(body) for w in _handed(n, buf, rel, lookup, _writes_in)]
                out.append(dict(frame, id=ident, dlc=dlc if dlc is not None and 0 <= dlc <= 8 else None,
                                where=_where(call, rel, data[rel]), via=f"{fname}()", fields=_sent_fields(writes)))
    return out or [frame]


def _called(node: dict) -> Optional[str]:
    if node.get("kind") != "CallExpr" or not _children(node):
        return None
    ref = _bare(_children(node)[0])
    return (ref.get("referencedDecl") or {}).get("name") if ref and ref.get("kind") == "DeclRefExpr" else None


def _bare(node: Optional[dict]) -> Optional[dict]:
    while node is not None and node.get("kind") in ("ImplicitCastExpr", "ParenExpr", "ConstantExpr"):
        kids = _children(node)
        node = kids[0] if kids else None
    return node


def _int_value(node: Optional[dict]) -> Optional[int]:
    """The value of a constant integer expression (literals, casts, + - * | & << >> ^ ~), else None."""
    node = _bare(node)
    if node is None:
        return None
    kind, kids = node.get("kind"), _children(node)
    if kind == "IntegerLiteral":
        try:
            return int(str(node.get("value")), 0)
        except ValueError:
            return None
    if kind == "CStyleCastExpr":
        return _int_value(kids[0]) if kids else None
    if kind == "UnaryOperator" and node.get("opcode") in ("-", "+", "~") and kids:
        v = _int_value(kids[0])
        return None if v is None else {"-": -v, "+": v, "~": ~v}[node["opcode"]]
    if kind == "BinaryOperator" and len(kids) >= 2:
        a, b = _int_value(kids[0]), _int_value(kids[1])
        if a is None or b is None:
            return None
        ops = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "|": lambda: a | b, "&": lambda: a & b,
               "^": lambda: a ^ b, "<<": lambda: a << b if 0 <= b < 64 else None, ">>": lambda: a >> b if 0 <= b < 64 else None}
        return ops[node["opcode"]]() if node.get("opcode") in ops else None
    return None


def _var(node: Optional[dict]) -> Optional[str]:
    """The id of the variable an expression names: x, &x, (T *)x."""
    node = _bare(node)
    if node is None:
        return None
    if (node.get("kind") == "UnaryOperator" and node.get("opcode") == "&") or node.get("kind") == "CStyleCastExpr":
        kids = _children(node)
        return _var(kids[0]) if kids else None
    if node.get("kind") == "DeclRefExpr":
        ref = node.get("referencedDecl") or {}
        return ref.get("id") if ref.get("kind") in ("VarDecl", "ParmVarDecl") else None
    return None


def _member(node: Optional[dict], var: Optional[str]) -> Optional[str]:
    """m of var.m or var->m."""
    node = _bare(node)
    if var is None or node is None or node.get("kind") != "MemberExpr":
        return None
    kids = _children(node)
    return node.get("name") if kids and _var(kids[0]) == var else None


def _index(node: Optional[dict], var: Optional[str]) -> Optional[int]:
    """i of var[i] with a constant i."""
    node = _bare(node)
    if var is None or node is None or node.get("kind") != "ArraySubscriptExpr":
        return None
    kids = _children(node)
    return _int_value(kids[1]) if len(kids) >= 2 and _var(kids[0]) == var else None


def _span(node: dict) -> tuple:
    rng = node.get("range") or {}
    begin, end = _at(rng.get("begin")) or {}, _at(rng.get("end")) or {}
    if "offset" not in begin or "offset" not in end:
        return None, None
    return int(begin["offset"]), _end_of(end)


def _text(node: dict, data: bytes) -> str:
    a, b = _span(node)
    if a is None or b is None or b < a or b - a > 400:
        return ""
    return " ".join(data[a:b].decode("ascii", "replace").split())


def _where(node: dict, rel: str, data: bytes) -> str:
    a, _ = _span(node)
    return f"{rel}:{_line_of(data, a)}" if a is not None else rel


def _names(node: dict, skip: Optional[str] = None, data: Optional[bytes] = None) -> list:
    """The variables an expression reads (in their order, once each), without ``skip``; with the bytes of its file, a
    member as it is written (bms->rsoc_pct) instead of the variable it belongs to."""
    out = []

    def walk(n: dict) -> None:
        if n.get("kind") == "MemberExpr" and data is not None and _text(n, data):
            if _text(n, data) not in out:
                out.append(_text(n, data))
            return
        if n.get("kind") == "DeclRefExpr":
            ref = n.get("referencedDecl") or {}
            if ref.get("kind") in ("VarDecl", "ParmVarDecl") and ref.get("id") != skip and ref.get("name") not in out:
                out.append(ref["name"])
            return
        for c in _children(n):
            walk(c)

    walk(node)
    return out


def _param_at(node: Optional[dict], params: list) -> Optional[int]:
    """The position of the first parameter of the function that an expression reads, else None."""
    ids = [p.get("id") for p in params]
    for n in _walk(node or {}):
        ref = n.get("referencedDecl") or {} if n.get("kind") == "DeclRefExpr" else {}
        if ref.get("kind") == "ParmVarDecl" and ref.get("id") in ids:
            return ids.index(ref["id"])
    return None


def _sent(call: dict, fn: dict, body: dict, rel: str, data: bytes, args_at: tuple, lookup) -> dict:
    """The frame a call of a send function puts out: its identifier, kind and length from the assignments to its
    header in the same function, and its bytes from the assignments to its data (and in a function the data is
    handed to). When the identifier is a parameter of the function, "relay" says which (_sent_or_relayed)."""
    args = _children(call)[1:]
    header = _var(args[args_at[0]]) if args_at[0] < len(args) else None
    buf = _var(args[args_at[1]]) if args_at[1] < len(args) else None
    params = [c for c in _children(fn) if c.get("kind") == "ParmVarDecl"]
    frame = {"direction": "sends", "id": None, "extended": None, "dlc": None, "where": _where(call, rel, data),
             "fields": [], "checksum": None, "counter": None}
    writes, relay = [], None
    for n in _walk(body):
        if n.get("kind") != "BinaryOperator" or n.get("opcode") != "=":
            continue
        lhs, rhs = (_children(n) + [None, None])[:2]
        m = _member(lhs, header)
        if m in _ID_MEMBERS and _int_value(rhs) is not None:
            frame["id"] = _int_value(rhs)
            frame["extended"] = True if m == "ExtId" else frame["extended"]
            frame["where"] = _where(n, rel, data)
        elif m in _ID_MEMBERS and _param_at(rhs, params) is not None:
            ids = [p.get("id") for p in params]
            relay = {"id_at": _param_at(rhs, params), "data_at": ids.index(buf) if buf in ids else None,
                     "dlc_at": (relay or {}).get("dlc_at")}
        elif m in _KIND_MEMBERS:
            frame["extended"] = "EXT" in _text(rhs, data).upper()
        elif m in _LENGTH_MEMBERS and _int_value(rhs) is not None and 0 <= _int_value(rhs) <= 8:
            frame["dlc"] = _int_value(rhs)
        elif m in _LENGTH_MEMBERS and _param_at(rhs, params) is not None:
            relay = dict(relay or {"id_at": None, "data_at": None}, dlc_at=_param_at(rhs, params))
        elif _index(lhs, buf) is not None:
            writes.append((_index(lhs, buf), rhs, _where(n, rel, data), _text(n, data), buf, data))
    for n in _walk(body):                                     # the data handed to a function of the firmware
        writes += _handed(n, buf, rel, lookup, _writes_in)
    frame["fields"] = _sent_fields(writes)
    if relay is not None and relay.get("id_at") is not None:
        frame["relay"] = relay
    return frame


def _writes_in(body: dict, buf: str, rel: str, data: bytes) -> list:
    out = []
    for n in _walk(body):
        if n.get("kind") == "BinaryOperator" and n.get("opcode") == "=":
            lhs, rhs = (_children(n) + [None, None])[:2]
            if _index(lhs, buf) is not None:
                out.append((_index(lhs, buf), rhs, _where(n, rel, data), _text(n, data), buf, data))
    return out


def _callee(node: dict, buf: Optional[str], rel: str, lookup) -> Optional[tuple]:
    """(file, body, the variable of the bytes there) of the function of the firmware that a call hands the bytes
    ``buf`` to, else None."""
    name = _called(node)
    if buf is None or name is None:
        return None
    args = _children(node)[1:]
    at = next((k for k, a in enumerate(args) if _var(a) == buf), None)
    found = lookup(name, rel) if at is not None else None
    if found is None:
        return None
    frel, fn = found
    params = [c for c in _children(fn) if c.get("kind") == "ParmVarDecl"]
    body = next((c for c in _children(fn) if c.get("kind") == "CompoundStmt"), None)
    if at >= len(params) or body is None:
        return None
    return frel, body, params[at]["id"]


def _handed(node: dict, buf: Optional[str], rel: str, lookup, read) -> list:
    """What ``read`` finds in the function of the firmware a call hands the bytes ``buf`` to (one call deep)."""
    found = _callee(node, buf, rel, lookup)
    if found is None:
        return []
    frel, body, var = found
    return read(body, var, frel, lookup.data(frel))


def _sent_fields(writes: list) -> list:
    """The fields of the bytes a firmware writes: bits set by a condition, bytes of one variable (little or big),
    constants."""
    bits, parts, fields = [], [], []
    for byte, rhs, where, text, buf, fdata in writes:
        for kind, a, b, names in _byte_parts(rhs, buf, byte, fdata):
            if kind == "bit":
                bits.append({"bytes": [byte], "first": 8 * byte + a, "length": 1, "order": "little", "signed": False,
                             "kind": "bit", "variable": ", ".join(names) or None, "names": names, "expr": text,
                             "where": where})
            elif kind == "const":
                fields.append({"bytes": [byte], "first": 8 * byte, "length": 8, "order": "little", "signed": False,
                               "kind": "constant", "value": a, "variable": None, "names": [], "expr": text, "where": where})
            else:
                parts.append((byte, a, names, text, where))
    groups: dict = {}
    for byte, shift, names, text, where in parts:
        groups.setdefault(tuple(names), []).append((byte, shift, text, where))
    for names, items in groups.items():
        items.sort()
        shifts = [s for _, s, _, _ in items]
        n = len(items)
        order = "little" if shifts == [8 * k for k in range(n)] else ("big" if shifts == [8 * (n - 1 - k) for k in range(n)] else None)
        if n == 1 or order is None:
            for byte, shift, text, where in items:
                fields.append({"bytes": [byte], "first": 8 * byte, "length": 8, "order": "little", "signed": False,
                               "kind": "value", "variable": names[0] if names else None, "names": list(names),
                               "expr": text, "where": where, "shift": shift})
            continue
        bytes_ = [b for b, _, _, _ in items]
        fields.append({"bytes": bytes_, "first": 8 * bytes_[0], "length": 8 * n, "order": order, "signed": False,
                       "kind": "value", "variable": names[0] if names else None, "names": list(names),
                       "expr": "; ".join(t for _, _, t, _ in items), "where": items[0][3]})
    return sorted(bits + fields, key=lambda f: (f["first"], f["length"]))


def _byte_parts(rhs: Optional[dict], buf: Optional[str], byte: int, data: Optional[bytes] = None) -> list:
    """What one assignment puts into a byte: [("bit", bit, 1, names) | ("const", value, 0, []) | ("value", shift,
    0, names)]; a read of the same byte (data[i] = data[i] | ...) adds nothing."""
    node = _bare(rhs)
    if node is None:
        return []
    while node is not None and node.get("kind") == "CStyleCastExpr":
        node = _bare(_children(node)[0]) if _children(node) else None
    if node is None:
        return []
    kind, kids = node.get("kind"), _children(node)
    if _index(node, buf) == byte:
        return []
    if _int_value(node) is not None:
        return [("const", _int_value(node) & 0xFF, 0, [])]
    if kind == "BinaryOperator" and node.get("opcode") == "|" and len(kids) >= 2:
        return _byte_parts(kids[0], buf, byte, data) + _byte_parts(kids[1], buf, byte, data)
    if kind == "BinaryOperator" and node.get("opcode") == "&" and len(kids) >= 2 and _int_value(kids[1]) == 0xFF:
        return _byte_parts(kids[0], buf, byte, data)
    if kind == "ConditionalOperator" and len(kids) >= 3:
        a, b = _int_value(kids[1]), _int_value(kids[2])
        names = _names(kids[0], buf, data)
        if a is not None and b == 0 and a > 0 and a & (a - 1) == 0:
            return [("bit", a.bit_length() - 1, 1, names)]
        if b is not None and a == 0 and b > 0 and b & (b - 1) == 0:
            return [("bit", b.bit_length() - 1, 1, ["not " + x for x in names])]
        return [("value", 0, 0, names)]
    if kind == "BinaryOperator" and node.get("opcode") == ">>" and len(kids) >= 2 and _int_value(kids[1]) is not None:
        return [("value", _int_value(kids[1]), 0, _names(kids[0], buf, data))]
    if kind == "BinaryOperator" and node.get("opcode") == "<<" and len(kids) >= 2 and _int_value(kids[1]) is not None:
        shift = _int_value(kids[1])
        return [("bit", shift, 1, _names(kids[0], buf, data))] if 0 <= shift < 8 else []
    return [("value", 0, 0, _names(node, buf, data))]


def _received(call: dict, body: dict, rel: str, data: bytes, args_at: tuple, lookup) -> list:
    """The frames a call of a receive function brings in: one per identifier the same function compares the header
    with (an if, or a switch with its cases), with the fields it reads from the data there; the whole function
    without such a comparison."""
    args = _children(call)[1:]
    header = _var(args[args_at[0]]) if args_at[0] < len(args) else None
    buf = _var(args[args_at[1]]) if args_at[1] < len(args) else None
    regions = [(ident, stmts, where, rel, data, buf) for ident, stmts, where in _regions(body, header, rel, data)]
    for n in _walk(body):        # a function the header and the bytes are handed to together: its comparisons too
        pair = _callee_pair(n, header, buf, rel, lookup)
        if pair is not None:
            frel, fbody, fheader, fbuf = pair
            fdata = lookup.data(frel)
            regions += [(ident, stmts, where, frel, fdata, fbuf) for ident, stmts, where in _regions(fbody, fheader, frel, fdata)]
    if not regions:
        regions = [(None, [body], _where(call, rel, data), rel, data, buf)]
    out = []
    for ident, stmts, where, srel, sdata, sbuf in regions:
        fields, checksum = [], None
        for st in stmts:
            f, c = _reads(st, sbuf, srel, sdata, lookup, 1)
            fields += f
            checksum = checksum or c
        counter = next((f for f in fields if f.get("variable") and re.search(_COUNTER_WORDS, f["variable"], re.I)), None)
        out.append({"direction": "receives", "id": ident, "extended": None, "dlc": None, "where": where,
                    "fields": [f for f in fields if f is not counter], "checksum": checksum, "counter": counter})
    return out


def _regions(body: dict, header: Optional[str], rel: str, data: bytes) -> list:
    """[(identifier, statements, where)] of the comparisons of a header's identifier with a constant in a body: an if
    (its then branch), a switch (its cases)."""
    out = []
    for n in _walk(body):
        kids = _children(n)
        if n.get("kind") == "IfStmt" and len(kids) >= 2:
            ident = _compared_id(kids[0], header)
            if ident is not None:
                out.append((ident, [kids[1]], _where(n, rel, data)))
        elif n.get("kind") == "SwitchStmt" and len(kids) >= 2 and _member(kids[0], header) in _ID_MEMBERS:
            out += [(v, stmts, _where(st, rel, data)) for v, stmts, st in _cases(kids[-1])]
    return out


def _callee_pair(node: dict, header: Optional[str], buf: Optional[str], rel: str, lookup) -> Optional[tuple]:
    """(file, body, header there, bytes there) of the function of the firmware that a call hands both the header and
    the bytes to, else None."""
    name = _called(node)
    if header is None or buf is None or name is None:
        return None
    args = _children(node)[1:]
    at_h = next((k for k, a in enumerate(args) if _var(a) == header), None)
    at_d = next((k for k, a in enumerate(args) if _var(a) == buf), None)
    found = lookup(name, rel) if at_h is not None and at_d is not None else None
    if found is None:
        return None
    frel, fn = found
    params = [c for c in _children(fn) if c.get("kind") == "ParmVarDecl"]
    body = next((c for c in _children(fn) if c.get("kind") == "CompoundStmt"), None)
    if body is None or max(at_h, at_d) >= len(params):
        return None
    return frel, body, params[at_h]["id"], params[at_d]["id"]


def _compared_id(cond: dict, header: Optional[str]) -> Optional[int]:
    for n in _walk(cond):
        kids = _children(n)
        if n.get("kind") == "BinaryOperator" and n.get("opcode") == "==" and len(kids) >= 2:
            for a, b in ((kids[0], kids[1]), (kids[1], kids[0])):
                if _member(a, header) in _ID_MEMBERS and _int_value(b) is not None:
                    return _int_value(b)
    return None


def _cases(compound: dict) -> list:
    """[(value, statements, the case statement)] of the cases of a switch body (a label before another keeps both)."""
    out, current = [], None
    for st in _children(compound):
        if st.get("kind") in ("CaseStmt", "DefaultStmt"):
            values, inner = [], st
            while inner is not None and inner.get("kind") in ("CaseStmt", "DefaultStmt"):
                kids = _children(inner)
                if inner.get("kind") == "CaseStmt":
                    values.append(_int_value(kids[0]) if kids else None)
                    inner = kids[-1] if len(kids) >= 2 else None
                else:
                    inner = kids[0] if kids else None
            current = {"values": [v for v in values if v is not None], "stmts": [inner] if inner else [], "at": st}
            out.append(current)
        elif st.get("kind") == "BreakStmt":
            current = None
        elif current is not None:
            current["stmts"].append(st)
    return [(v, c["stmts"], c["at"]) for c in out for v in c["values"]]


def _reads(node: dict, buf: Optional[str], rel: str, data: bytes, lookup, depth: int) -> tuple:
    """([fields], checksum) a statement reads from the bytes ``buf``: an assignment of an expression of bytes to a
    variable, and a comparison of a byte with a function of the bytes (a checksum); a function the bytes are handed
    to is read too (``depth`` calls deep)."""
    fields, checksum = [], None
    for n in _walk(node):
        kids = _children(n)
        target, rhs = None, None
        if n.get("kind") == "BinaryOperator" and n.get("opcode") == "=" and len(kids) >= 2:
            target, rhs = kids[0], kids[1]
        elif n.get("kind") == "VarDecl" and kids:
            target, rhs = n, kids[-1]
        if rhs is not None and any(_index(x, buf) is not None for x in _walk(rhs)):
            field = _assembled(rhs, buf)
            if field is not None:
                name = n.get("name") if n.get("kind") == "VarDecl" else (_text(target, data) or None)
                fields.append(dict(field, variable=name, names=[name] if name else [], expr=_text(n, data),
                                   where=_where(n, rel, data)))
        if n.get("kind") == "BinaryOperator" and n.get("opcode") in ("!=", "==") and len(kids) >= 2 and checksum is None:
            for a, b in ((kids[0], kids[1]), (kids[1], kids[0])):
                fn = _called(_bare(a) or {})
                if fn and _index(b, buf) is not None and any(_var(x) == buf for x in _children(_bare(a))[1:]):
                    checksum = {"byte": _index(b, buf), "function": fn, "expr": _text(n, data), "where": _where(n, rel, data)}
        if depth > 0:
            for f, c in _handed_reads(n, buf, rel, lookup, depth):
                fields += f
                checksum = checksum or c
    return fields, checksum


def _handed_reads(node: dict, buf: Optional[str], rel: str, lookup, depth: int) -> list:
    found = _callee(node, buf, rel, lookup)
    if found is None:
        return []
    frel, body, var = found
    return [_reads(body, var, frel, lookup.data(frel), lookup, depth - 1)]


def _assembled(rhs: dict, buf: str) -> Optional[dict]:
    """The field an expression of bytes reads, with what the variable gets: {"bytes", "first", "length", "order",
    "signed", "kind": "value" | "bits" | "flag", "scale": {"a", "b"}} (variable = a * raw + b)."""
    a, b, widths, node = 1.0, 0.0, set(), _bare(rhs)
    while node is not None:                                   # the factor, the offset and the casts around the bytes
        kind, kids = node.get("kind"), _children(node)
        if kind == "CStyleCastExpr":
            # a cast to a signed type as wide as the field reads it as two's complement; a wider one only widens it
            widths.add(_SIGNED_BITS.get(str((node.get("type") or {}).get("qualType")), 0))
            node = _bare(kids[0]) if kids else None
        elif kind == "BinaryOperator" and node.get("opcode") in ("*", "+", "-") and len(kids) >= 2:
            k0, k1 = _int_value(kids[0]), _int_value(kids[1])
            if node["opcode"] == "*" and (k0 is not None or k1 is not None):
                a *= float(k0 if k0 is not None else k1)
                node = _bare(kids[1] if k0 is not None else kids[0])
            elif node["opcode"] in ("+", "-") and k1 is not None:
                b += float(k1) * (1.0 if node["opcode"] == "+" else -1.0) * a
                node = _bare(kids[0])
            else:
                break
        else:
            break
    if node is not None and node.get("kind") == "ConditionalOperator" and _children(node):
        node = _bare(_children(node)[0])                       # flag = (data[i] == v) ? 1 : 0
    if node is None:
        return None
    reads = _byte_reads(node, buf)
    if not reads:
        return None
    if len(reads) == 1:
        byte, shift, mask = reads[0]
        if node.get("kind") == "BinaryOperator" and node.get("opcode") in ("==", "!="):
            return {"bytes": [byte], "first": 8 * byte, "length": 8, "order": "little", "signed": False, "kind": "flag",
                    "scale": None}
        if mask is not None and mask != 0xFF and mask > 0 and (mask & (mask + 1)) == 0:
            return {"bytes": [byte], "first": 8 * byte + shift, "length": mask.bit_length(), "order": "little",
                    "signed": False, "kind": "bits", "scale": {"a": a, "b": b}}
        return {"bytes": [byte], "first": 8 * byte, "length": 8, "order": "little", "signed": 8 in widths, "kind": "value",
                "scale": {"a": a, "b": b}}
    reads.sort(key=lambda r: r[1])
    bytes_ = [r[0] for r in reads]
    n = len(reads)
    if [r[1] for r in reads] != [8 * k for k in range(n)]:
        return None
    if bytes_ == list(range(bytes_[0], bytes_[0] + n)):
        order, low = "little", bytes_[0]
    elif bytes_ == list(range(bytes_[0], bytes_[0] - n, -1)):
        order, low = "big", bytes_[-1]
    else:
        return None
    return {"bytes": list(range(low, low + n)), "first": 8 * low, "length": 8 * n, "order": order,
            "signed": 8 * n in widths, "kind": "value", "scale": {"a": a, "b": b}}


def _byte_reads(node: dict, buf: str) -> list:
    """[(byte, shift to the left, mask)] of the bytes an expression assembles: data[i], data[i] << k,
    (data[i] >> k) & m, data[i] & m, joined with | or +."""
    node = _bare(node)
    while node is not None and node.get("kind") == "CStyleCastExpr":
        node = _bare(_children(node)[0]) if _children(node) else None
    if node is None:
        return []
    kind, kids = node.get("kind"), _children(node)
    if _index(node, buf) is not None:
        return [(_index(node, buf), 0, None)]
    if kind == "BinaryOperator" and len(kids) >= 2:
        op, k = node.get("opcode"), _int_value(kids[1])
        if op in ("|", "+"):
            return _byte_reads(kids[0], buf) + _byte_reads(kids[1], buf)
        if op == "<<" and k is not None:
            return [(i, s + k, m) for i, s, m in _byte_reads(kids[0], buf)]
        if op == "&" and k is not None:
            inner = _bare(kids[0])
            while inner is not None and inner.get("kind") == "CStyleCastExpr":
                inner = _bare(_children(inner)[0]) if _children(inner) else None
            if inner is not None and inner.get("kind") == "BinaryOperator" and inner.get("opcode") == ">>":
                shift = _int_value(_children(inner)[1])
                if shift is not None and _index(_children(inner)[0], buf) is not None:
                    return [(_index(_children(inner)[0], buf), shift, k)]
            return [(i, s, k) for i, s, _ in _byte_reads(kids[0], buf)]
        if op in ("==", "!=") and k is not None:
            return _byte_reads(kids[0], buf)
    return []


def _suggest(frame: dict) -> None:
    """A row of the frame table for each field whose variable says what it is (unsure: a person checks it)."""
    for f in frame["fields"]:
        f["suggest"] = None
        name = (f.get("variable") or "").lower()
        if frame["direction"] == "receives" and f["kind"] == "value":
            row = next((r for r, words in _VALUE_WORDS if re.search(words, name)), None)
            scale = f.get("scale") or {}
            if row and scale.get("a"):
                unit = next((u for words, u in _UNIT_WORDS if re.search(words, name)), 1.0)
                # the variable holds unit * value = a * raw + b, so raw = (unit / a) * value - b / a
                f["suggest"] = {"row": row, "factor": unit / scale["a"], "offset": 0.0 - scale["b"] / scale["a"] + 0.0}
        elif frame["direction"] == "sends" and f["kind"] == "bit":
            row = next((r for r, words in _SIGNAL_WORDS if any(re.search(words, x.lower()) for x in f.get("names") or [])),
                       None)
            if row:
                f["suggest"] = {"row": row}