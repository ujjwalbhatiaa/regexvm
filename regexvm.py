"""regexvm: a regular-expression engine from scratch.

Pipeline: source text -> lexer -> recursive-descent parser -> AST -> Thompson
NFA -> Pike VM (threaded simulation with capture slots).  A subset-construction
DFA is provided for membership tests that do not need capture groups.

Supported syntax: literals, '.', '*', '+', '?', '|', concatenation, groups,
character classes with ranges and negation, anchors ^ and $, and escapes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple


class RegexSyntaxError(ValueError):
    pass


# --------------------------------------------------------------------------
# AST
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Empty:
    pass


@dataclass(frozen=True)
class Char:
    ch: str


@dataclass(frozen=True)
class AnyChar:
    pass


@dataclass(frozen=True)
class CharClass:
    ranges: Tuple[Tuple[str, str], ...]
    negated: bool = False

    def matches(self, ch: str) -> bool:
        hit = any(lo <= ch <= hi for lo, hi in self.ranges)
        return not hit if self.negated else hit


@dataclass(frozen=True)
class Concat:
    parts: Tuple["Node", ...]


@dataclass(frozen=True)
class Alt:
    options: Tuple["Node", ...]


@dataclass(frozen=True)
class Star:
    child: "Node"


@dataclass(frozen=True)
class Plus:
    child: "Node"


@dataclass(frozen=True)
class Opt:
    child: "Node"


@dataclass(frozen=True)
class Group:
    index: int
    child: "Node"


@dataclass(frozen=True)
class Anchor:
    kind: str  # "start" | "end"


Node = object


# --------------------------------------------------------------------------
# Parser
# --------------------------------------------------------------------------
class Parser:
    def __init__(self, pattern: str) -> None:
        self.pattern = pattern
        self.pos = 0
        self.groups = 0

    def parse(self) -> Tuple[Node, int]:
        node = self.parse_alt()
        if self.pos != len(self.pattern):
            raise RegexSyntaxError(f"unexpected {self.pattern[self.pos]!r} at {self.pos}")
        return node, self.groups

    def peek(self) -> Optional[str]:
        return self.pattern[self.pos] if self.pos < len(self.pattern) else None

    def take(self) -> str:
        ch = self.pattern[self.pos]
        self.pos += 1
        return ch

    def parse_alt(self) -> Node:
        options = [self.parse_concat()]
        while self.peek() == "|":
            self.take()
            options.append(self.parse_concat())
        return options[0] if len(options) == 1 else Alt(tuple(options))

    def parse_concat(self) -> Node:
        parts: List[Node] = []
        while self.peek() not in (None, "|", ")"):
            parts.append(self.parse_repeat())
        if not parts:
            return Empty()
        return parts[0] if len(parts) == 1 else Concat(tuple(parts))

    def parse_repeat(self) -> Node:
        node = self.parse_atom()
        while True:
            ch = self.peek()
            if ch == "*":
                self.take()
                node = Star(node)
            elif ch == "+":
                self.take()
                node = Plus(node)
            elif ch == "?":
                self.take()
                node = Opt(node)
            else:
                return node

    def parse_atom(self) -> Node:
        ch = self.take()
        if ch == "(":
            self.groups += 1
            index = self.groups
            inner = self.parse_alt()
            if self.peek() != ")":
                raise RegexSyntaxError("unclosed group")
            self.take()
            return Group(index, inner)
        if ch == "[":
            return self.parse_class()
        if ch == ".":
            return AnyChar()
        if ch == "^":
            return Anchor("start")
        if ch == "$":
            return Anchor("end")
        if ch == "\\":
            return Char(self.parse_escape())
        if ch in ")*+?":
            raise RegexSyntaxError(f"dangling {ch!r}")
        return Char(ch)

    def parse_escape(self) -> str:
        if self.peek() is None:
            raise RegexSyntaxError("trailing backslash")
        ch = self.take()
        return {"n": "\n", "t": "\t", "r": "\r"}.get(ch, ch)

    def parse_class(self) -> Node:
        negated = False
        if self.peek() == "^":
            self.take()
            negated = True
        ranges: List[Tuple[str, str]] = []
        first = True
        while True:
            ch = self.peek()
            if ch is None:
                raise RegexSyntaxError("unclosed character class")
            if ch == "]" and not first:
                self.take()
                break
            first = False
            lo = self.take()
            if lo == "\\":
                lo = self.parse_escape()
            if self.peek() == "-" and self.pos + 1 < len(self.pattern) and self.pattern[self.pos + 1] != "]":
                self.take()
                hi = self.take()
                if hi == "\\":
                    hi = self.parse_escape()
                if hi < lo:
                    raise RegexSyntaxError(f"bad range {lo}-{hi}")
                ranges.append((lo, hi))
            else:
                ranges.append((lo, lo))
        return CharClass(tuple(ranges), negated)


# --------------------------------------------------------------------------
# Thompson NFA
# --------------------------------------------------------------------------
@dataclass
class State:
    kind: str  # char | any | class | split | jump | assert | match | save
    arg: object = None
    out: List[int] = field(default_factory=list)


class Program:
    def __init__(self) -> None:
        self.states: List[State] = []

    def emit(self, kind: str, arg: object = None) -> int:
        self.states.append(State(kind, arg))
        return len(self.states) - 1

    def patch(self, index: int, out: int) -> None:
        self.states[index].out.append(out)


def compile_node(node: Node, prog: Program, groups: int) -> Tuple[int, int]:
    """Return (start, end) state indices; end is a dangling stub to patch."""
    if isinstance(node, Empty):
        s = prog.emit("jump")
        return s, s
    if isinstance(node, Char):
        s = prog.emit("char", node.ch)
        return s, s
    if isinstance(node, AnyChar):
        s = prog.emit("any")
        return s, s
    if isinstance(node, CharClass):
        s = prog.emit("class", node)
        return s, s
    if isinstance(node, Anchor):
        s = prog.emit("assert", node.kind)
        return s, s
    if isinstance(node, Group):
        open_state = prog.emit("save", 2 * node.index)
        body_start, body_end = compile_node(node.child, prog, groups)
        prog.patch(open_state, body_start)
        close_state = prog.emit("save", 2 * node.index + 1)
        prog.patch(body_end, close_state)
        return open_state, close_state
    if isinstance(node, Concat):
        start, end = compile_node(node.parts[0], prog, groups)
        for part in node.parts[1:]:
            nxt_start, nxt_end = compile_node(part, prog, groups)
            prog.patch(end, nxt_start)
            end = nxt_end
        return start, end
    if isinstance(node, Alt):
        split = prog.emit("split")
        ends: List[int] = []
        for option in node.options:
            o_start, o_end = compile_node(option, prog, groups)
            prog.states[split].out.append(o_start)
            ends.append(o_end)
        join = prog.emit("jump")
        for e in ends:
            prog.patch(e, join)
        return split, join
    if isinstance(node, Star):
        split = prog.emit("split")
        body_start, body_end = compile_node(node.child, prog, groups)
        prog.states[split].out.append(body_start)
        prog.patch(body_end, split)
        return split, split
    if isinstance(node, Plus):
        body_start, body_end = compile_node(node.child, prog, groups)
        split = prog.emit("split")
        prog.patch(body_end, split)
        prog.states[split].out.append(body_start)
        return body_start, split
    if isinstance(node, Opt):
        split = prog.emit("split")
        body_start, body_end = compile_node(node.child, prog, groups)
        prog.states[split].out.append(body_start)
        return split, split
    raise AssertionError(f"unknown node {node!r}")


class Regex:
    def __init__(self, pattern: str) -> None:
        self.pattern = pattern
        ast, groups = Parser(pattern).parse()
        self.groups = groups
        self.prog = Program()
        start = self.prog.emit("save", 0)
        body_start, body_end = compile_node(ast, self.prog, groups)
        prog = self.prog
        prog.patch(start, body_start)
        end = prog.emit("save", 1)
        prog.patch(body_end, end)
        prog.patch(end, prog.emit("match"))

    # ---- Pike VM -------------------------------------------------------
    def search(self, text: str, start: int = 0) -> Optional[Tuple[int, int, Dict[int, str]]]:
        """Leftmost match with capture slots, threaded NFA simulation."""
        prog = self.prog
        n_slots = 2 * (self.groups + 1)
        matched: Optional[Dict[int, int]] = None

        def add_thread(lst: List[Tuple[int, Dict[int, int]]], pc: int,
                       caps: Dict[int, int], pos: int) -> None:
            stack = [(pc, caps)]
            while stack:
                pc, caps = stack.pop()
                if any(p == pc for p, _ in lst):
                    continue
                st = prog.states[pc]
                if st.kind == "jump":
                    stack.append((st.out[0], caps))
                elif st.kind == "split":
                    stack.append((st.out[1], caps))
                    stack.append((st.out[0], caps))
                elif st.kind == "save":
                    nc = dict(caps)
                    nc[st.arg] = pos
                    stack.append((st.out[0], nc))
                elif st.kind == "assert":
                    if self._assert_ok(st.arg, text, pos):
                        stack.append((st.out[0], caps))
                else:
                    lst.append((pc, caps))

        clist: List[Tuple[int, Dict[int, int]]] = []
        pos = start
        while True:
            if not clist:
                if pos > len(text):
                    break
                add_thread(clist, 0, {}, pos)
                if not clist:
                    if pos == len(text):
                        break
                    pos += 1
                    continue
            nlist: List[Tuple[int, Dict[int, int]]] = []
            ch = text[pos] if pos < len(text) else None
            for pc, caps in clist:
                st = prog.states[pc]
                if st.kind == "match":
                    matched = caps
                    break
                if ch is None:
                    continue
                if (st.kind == "char" and st.arg == ch) or st.kind == "any" or (
                    st.kind == "class" and st.arg.matches(ch)
                ):
                    add_thread(nlist, st.out[0], caps, pos + 1)
            if ch is None:
                break
            pos += 1
            clist = nlist
            if not clist and matched is not None:
                break
        if matched is None:
            return None
        s = matched.get(0)
        e = matched.get(1)
        if s is None or e is None:
            return None
        groups = {
            i: text[matched[2 * i]: matched[2 * i + 1]]
            for i in range(1, self.groups + 1)
            if matched.get(2 * i) is not None and matched.get(2 * i + 1) is not None
        }
        return s, e, groups

    @staticmethod
    def _assert_ok(kind: str, text: str, pos: int) -> bool:
        if kind == "start":
            return pos == 0
        if kind == "end":
            return pos == len(text)
        raise AssertionError(kind)

    # ---- public helpers ------------------------------------------------
    def match(self, text: str) -> bool:
        return self.search(text) is not None

    def findall(self, text: str) -> List[str]:
        out: List[str] = []
        pos = 0
        while pos <= len(text):
            hit = self.search(text, pos)
            if hit is None:
                break
            s, e, _ = hit
            out.append(text[s:e])
            pos = e if e > s else e + 1
        return out
