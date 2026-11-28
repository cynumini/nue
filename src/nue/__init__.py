import datetime as dt
import os
import re
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import cast

TODO_TXT = Path(cast(str, os.getenv("NUE")))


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
    def from_str(value: str) -> Repeater:
        pattern = r"(?P<kind>\.\+|\+\+|\+)(?P<value>\d+)(?P<unit>[a-zA-Z])"
        match = re.fullmatch(pattern, value)
        if not match:
            raise ValueError(f"Invalid repeater: {value!r}")
        return Repeater(
            kind=Kind(match.group("kind")),
            value=int(match.group("value")),
            unit=Unit(match.group("unit")),
        )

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
    completion: bool
    id: int
    line: str
    tags: dict[str, str]
    due: dt.date | None
    repeater: Repeater | None

    @staticmethod
    def from_line(id: int, line: str) -> Task:
        tags: dict[str, str] = {}
        data = line.strip().split()
        for element in data:
            index = element.find(":")
            if index != -1:
                tags[element[0:index]] = element[index + 1 :]
                continue
        repeater: Repeater | None = None
        due: dt.date | None = None
        for key, value in tags.items():
            if key == "due":
                due = dt.date.fromisoformat(value)
            if key == "repeater":
                repeater = Repeater.from_str(value)
        if data[0] == "x":
            completion = True
        else:
            completion = False
        return Task(completion, id, line, tags, due, repeater)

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
            self.line = re.sub(r"\bdue:\S+", f"due:{self.due.isoformat()}", self.line)
        else:
            if not self.completion:
                self.completion = True
                self.line = "x " + self.line
        lines = TODO_TXT.read_text().splitlines(keepends=True)
        lines[self.id] = self.line + "\n"
        _ = TODO_TXT.write_text("".join(lines))
        print(self.line)


def help():
    print("""Usage:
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
    for i, line in enumerate(TODO_TXT.read_text().splitlines()):
        tasks.append(Task.from_line(i, line))

    if not argv:
        help()
        return

    command = argv[0]

    match command:
        case "do":
            if len(argv) == 2:
                id = int(argv[1])
                tasks[id].do()
            else:
                help()
        case "today" | "all":
            tasks = [task for task in tasks if not task.completion]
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
            for task in tasks:
                print(task.line, f"id:{task.id}")
        case _:
            help()


if __name__ == "__main__":
    main()
