import datetime as dt
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import cast, override

from rich.console import Console
from rich.markup import escape
from rich.prompt import Confirm
from rich.theme import Theme

console = Console(theme=Theme(inherit=False))
ROOT = Path(cast(str, os.getenv("NUE_ROOT")))


class Kind(StrEnum):
    RESTART = "+"  # Shift the deadline by one interval.
    CATCH_UP = "++"  # Advance the deadline until it is in the future.
    FROM_COMPLETION = ".+"  # Calculate the next deadline from the completion date.


class Unit(StrEnum):
    DAY = "d"
    WEEK = "w"
    MONTH = "m"
    YEAR = "y"


@dataclass
class Repeater:
    kind: Kind
    value: int
    unit: Unit

    def __init__(self, value: str):
        pattern = r"(?P<kind>\.\+|\+\+|\+)(?P<value>\d+)(?P<unit>[a-zA-Z])"
        match = re.fullmatch(pattern, value)
        if not match:
            raise ValueError(f"Invalid repeater: {value!r}")
        self.kind = Kind(match.group("kind"))
        self.value = int(match.group("value"))
        self.unit = Unit(match.group("unit"))

    @override
    def __str__(self) -> str:
        return f"{self.kind}{self.value}{self.unit}"

    def timedelta(self) -> dt.timedelta:
        match self.unit:
            case Unit.DAY:
                return dt.timedelta(days=self.value)
            case Unit.WEEK:
                return dt.timedelta(days=self.value * 7)
            case Unit.MONTH:
                return dt.timedelta(days=self.value * 28)
            case Unit.YEAR:
                return dt.timedelta(days=self.value * 365)


def help():
    console.print("""Usage:
nue all [filter ...]       Show all active tasks
nue today [filter ...]     Show tasks due today or earlier
nue do <id>                Mark a task as completed

Examples:
nue all
nue today
nue all @offline
nue today @offline
nue all work project

Filters:
Multiple words are supported. All words must match a task.""")


@dataclass
class Task:
    id: int
    path: Path
    line: int
    text: str
    children: list[Task]
    level: int
    due: dt.date | None
    repeater: Repeater | None
    parent: File | Header | Task | None = None

    def __init__(self, id: int, path: Path, line: int, text: str):
        indent = len(text) - len(text.lstrip())
        assert indent % 2 == 0
        level = indent // 2
        self.id = id
        self.path = path
        self.line = line
        self.text = text
        self.children = []
        self.level = level

        due = re.search(r"due:(\d{4}-\d{2}-\d{2})", text)
        rep = re.search(r"rep:(.+)", text)
        self.due = dt.date.fromisoformat(due.group(1)) if due else None
        self.repeater = Repeater(rep.group(1)) if rep else None

    def do(self):
        if self.repeater:
            need_to_add_due = False
            if not self.due:
                self.due = dt.date.today()
                need_to_add_due = True
            match self.repeater.kind:
                case Kind.RESTART:
                    self.due += self.repeater.timedelta()
                case Kind.CATCH_UP:
                    while self.due <= dt.date.today():
                        self.due += self.repeater.timedelta()
                case Kind.FROM_COMPLETION:
                    self.due = dt.date.today() + self.repeater.timedelta()
            if need_to_add_due:
                self.text = self.text.rstrip() + f" due:{self.due.isoformat()}"
            else:
                self.text = re.sub(
                    r"due:\d{4}-\d{2}-\d{2}",
                    f"due:{self.due.isoformat()}",
                    self.text,
                )
        else:
            self.text = re.sub(r"- \[ \]", "- [x]", self.text, count=1)
        lines = self.path.read_text().splitlines(keepends=True)
        lines[self.line] = self.text + "\n"
        _ = self.path.write_text("".join(lines))

    def print(self, level: int = 0):
        offset = "  " * level
        console.print(f"{offset}{escape(self.text)} id:[red]{self.id}[/red]")
        for child in self.children:
            child.print(level + 1)


@dataclass
class Header:
    text: str
    name: str
    children: list[Task | Header]
    level: int
    parent: File | Header | None = None

    def print(self, level: int = 0):
        offset = "  " * level
        print(f"{offset}{self.name}")
        for child in self.children:
            child.print(level + 1)


@dataclass
class File:
    path: Path
    name: str
    children: list[Header | Task]

    def print(self):
        print(self.name)
        for child in self.children:
            child.print(1)


def contains_no_tasks(root: Header | File):
    for child in root.children:
        if isinstance(child, Task) or contains_no_tasks(child):
            return True
    return False


def prune_branches(root: Header | File, predicate: Callable[[Task], bool]):
    root.children = [
        child
        for child in root.children
        if (isinstance(child, Task) and predicate(child))
        or (isinstance(child, Header) and prune_branches(child, predicate))
    ]
    root.children.sort(
        key=lambda x: x.due if isinstance(x, Task) and x.due else dt.date.max
    )
    return bool(root.children)


def main() -> None:
    argv = sys.argv[1:]

    tree: list[File] = []
    tasks: list[Task] = []
    id: int = 0
    for path in ROOT.glob("**/*.md"):
        root: File | Task | Header = File(path, path.stem, [])
        node = root
        text = path.read_text().removeprefix("\ufeff")
        for i, line in enumerate(text.splitlines()):
            new_node = None
            if line.startswith("#"):
                level = len(line) - len(line.lstrip("#")) - 1
                name_start = line.find(" ")
                assert name_start != -1
                name_start += 1
                new_node = Header(line, line[name_start:], [], level)
            elif line.strip().startswith("- [ ]"):
                new_node = Task(id, path, i, line)
                tasks.append(new_node)
                id += 1
            if not new_node:
                continue
            while True:
                assert node is not None
                if isinstance(new_node, Task) and not isinstance(node, Task):
                    assert new_node.level == 0
                    parent = node
                    break
                elif isinstance(new_node, Header) and isinstance(node, Task):
                    node = node.parent
                elif isinstance(node, File) or node.level < new_node.level:
                    parent = node
                    break
                else:
                    node = node.parent
            if isinstance(parent, Task):
                assert isinstance(new_node, Task)
                parent.children.append(new_node)
                new_node.parent = parent
            else:
                assert isinstance(new_node, Header | Task)
                parent.children.append(new_node)
                new_node.parent = parent
            node = new_node
        tree.append(root)
    # If the header matches the file name, remove it from the tree.
    for file in tree:
        if len(file.children) == 1:
            header = file.children[0]
            if (
                isinstance(header, Header)
                and header.level == 0
                and header.name.replace(" ", "-").lower() == file.name
            ):
                file.children = header.children
                file.name = header.name
    # prune_taskless_branches
    tree = [file for file in tree if prune_branches(file, lambda task: True)]

    if not argv:
        help()
        return

    command = argv[0]

    match command:
        case "do":
            pass
            if len(argv) == 2:
                id = int(argv[1])
                task = tasks[id]
                if Confirm.ask(
                    f'Do you want do task "[red]{task.text.strip()}[/red]"?'
                ):
                    task.do()
            else:
                help()
        case "today" | "all":
            today = command == "today"
            if today:
                tree = [
                    file
                    for file in tree
                    if prune_branches(
                        file,
                        lambda task: (
                            task.due is not None and task.due <= dt.date.today()
                        ),
                    )
                ]
            query = argv[1:]
            if query:
                tree = [
                    file
                    for file in tree
                    if prune_branches(
                        file,
                        lambda task: all(term in task.text for term in query),
                    )
                ]
            for file in tree:
                file.print()
        case _:
            help()


if __name__ == "__main__":
    main()
