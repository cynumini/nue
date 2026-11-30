import csv
import datetime as dt
import os
import re
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, cast, override

from rich.console import Console
from rich.prompt import Confirm
from rich.table import Table
from rich.theme import Theme

console = Console(theme=Theme(inherit=True))

TODO_CSV = Path(cast(str, os.getenv("NUE")))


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

    @staticmethod
    def from_str(value: str) -> Repeater | None:
        if not value:
            return None
        pattern = r"(?P<kind>\.\+|\+\+|\+)(?P<value>\d+)(?P<unit>[a-zA-Z])"
        match = re.fullmatch(pattern, value)
        if not match:
            raise ValueError(f"Invalid repeater: {value!r}")
        return Repeater(
            kind=Kind(match.group("kind")),
            value=int(match.group("value")),
            unit=Unit(match.group("unit")),
        )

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


@dataclass
class Task:
    id: int
    name: str
    context: str
    due: dt.date | None
    repeater: Repeater | None

    def __init__(self, id: int, row: dict[str | Any, str | Any]):  # pyright: ignore[reportExplicitAny]
        self.id = id
        self.name = row["name"]
        self.context = row["context"]
        self.due = dt.date.fromisoformat(row["due"])
        self.repeater = Repeater.from_str(row["repeater"])

    def do(self):
        if self.repeater:
            if not self.due:
                self.due = dt.date.today()  # noqa: DTZ011
            match self.repeater.kind:
                case Kind.RESTART:
                    self.due += self.repeater.timedelta()
                case Kind.CATCH_UP:
                    while self.due <= dt.date.today():  # noqa: DTZ011
                        self.due += self.repeater.timedelta()
                case Kind.FROM_COMPLETION:
                    self.due = dt.date.today() + self.repeater.timedelta()  # noqa: DTZ011

    @property
    def line(self) -> str:
        return f"{self.id},{self.name},{self.context},{self.due},{self.repeater}"

    @property
    def fields(self) -> list[str]:
        return [
            str(self.id),
            self.name,
            self.context,
            str(self.due),
            str(self.repeater),
        ]

    @property
    def row(self) -> dict[str, str]:
        return {
            "name": self.name,
            "context": self.context,
            "due": str(self.due),
            "repeater": "" if not self.repeater else str(self.repeater),
        }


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


def main() -> None:
    argv = sys.argv[1:]

    tasks: list[Task] = []
    with TODO_CSV.open("r") as file:
        reader = csv.DictReader(file)
        for i, row in enumerate(reader):
            tasks.append(Task(i, row))

    if not argv:
        help()
        return

    command = argv[0]

    update = False
    match command:
        case "do":
            if len(argv) == 2:
                id = int(argv[1])
                task = tasks[id]
                if Confirm.ask(f'Do you want do task "[red]{task.line}[/red]"?'):
                    task.do()
                    update = True
            else:
                help()
        case "today" | "all":
            tasks.sort(key=lambda x: x.due or dt.date.max)
            today = command == "today"
            if today:
                tasks = [
                    task
                    for task in tasks
                    if task.due and task.due <= dt.date.today()  # noqa: DTZ011
                ]
            query = argv[1:]
            if query:
                tasks = [
                    task for task in tasks if all(term in task.line for term in query)
                ]

            table = Table(show_header=True)
            table.add_column("id")
            table.add_column("name")
            table.add_column("context")
            table.add_column("due")
            table.add_column("repeater")
            for task in tasks:
                table.add_row(*task.fields)
            console.print(table)
        case _:
            help()

    if update:
        with TODO_CSV.open("w") as file:
            writer = csv.DictWriter(file, ["name", "context", "due", "repeater"])
            writer.writeheader()
            writer.writerows([task.row for task in tasks])


if __name__ == "__main__":
    main()
