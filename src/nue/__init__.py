import argparse
import datetime as dt
import os
import re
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
    def from_line(id: int, line: str, path: Path) -> Task:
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
                    while self.due < dt.date.today():  # noqa: DTZ011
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


def main() -> None:
    tasks: list[Task] = []
    for i, line in enumerate(TODO_TXT.read_text().splitlines()):
        tasks.append(Task.from_line(i, line, TODO_TXT))
    parser = argparse.ArgumentParser(description="todo.txt based cli program")
    subparsers = parser.add_subparsers(dest="command")
    do_parser = subparsers.add_parser("do")
    _ = subparsers.add_parser("today")
    _ = do_parser.add_argument("id", type=int)
    args = parser.parse_args()
    tasks = [task for task in tasks if not task.completion]
    if cast(str, args.command) == "do":
        tasks[cast(int, args.id)].do()
    elif cast(str, args.command) == "today":
        tasks.sort(key=lambda x: x.due or dt.date.max)
        for task in [
            task
            for task in tasks
            if task.due and task.due <= dt.date.today()  # noqa: DTZ011
        ]:
            print(task.line, f"id:{task.id}")
    else:
        tasks.sort(key=lambda x: x.due or dt.date.max)
        today = [task for task in tasks if task.due and task.due <= dt.date.today()]  # noqa: DTZ011
        later = [task for task in tasks if not task.due or task.due > dt.date.today()]  # noqa: DTZ011
        if today:
            print("# today")
            for task in today:
                print(task.line, f"id:{task.id}")
        if later:
            if today:
                print()
            print("# later")
            for task in later:
                print(task.line, f"id:{task.id}")


if __name__ == "__main__":
    main()
