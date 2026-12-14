"""Who can be given a task.

A task stores a plain name, so a helper does not need a login. Suggesting the names already in
use keeps everybody spelling them the same way.
"""
from dataclasses import dataclass


@dataclass
class Person:
    name: str
    is_you: bool


def list_people(you: str, user_names: list[str], assignees: list[str]) -> list[Person]:
    """Whoever is logged in, then everyone else with a login, then other names used on tasks."""
    people = []
    seen = set()
    for name in [you, *sorted(user_names, key=str.casefold), *sorted(assignees, key=str.casefold)]:
        # casefold() is lower() for comparing text: "sam" and "Sam" are one person.
        if name.strip() and name.casefold() not in seen:
            seen.add(name.casefold())
            people.append(Person(name=name, is_you=name == you))
    return people
