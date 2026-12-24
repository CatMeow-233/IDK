from __future__ import annotations

from typing import NamedTuple

__all__ = ["GapKind"]


class GapKind(NamedTuple):
    problem: str
    rule_id: str

    def about(self, name: str) -> GapKind:
        return self._replace(problem=self.problem.format(name))
