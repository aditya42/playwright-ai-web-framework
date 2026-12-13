"""Resolve trusted alternatives or rediscover a control from a reviewed fingerprint."""
import logging
from dataclasses import dataclass
from hashlib import sha256
from typing import Callable, Protocol

from playwright.sync_api import Locator, Page
from src.ai_agents.base_agent import BaseAgent

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Fingerprint:
    role: str
    name: str
    test_id: str = ""
    control_id: str = ""

    def __post_init__(self):
        if not self.role.strip() or not self.name.strip():
            raise ValueError("A role and accessible name are required")


class MatchPolicy(Protocol):
    def accepts(self, candidate: Locator, expected: Fingerprint) -> bool: ...


class IdentityPolicy:
    """Exact role/name are required upstream. Reject conflicting stable attributes."""

    def accepts(self, candidate: Locator, expected: Fingerprint) -> bool:
        anchors = {"data-testid": expected.test_id, "id": expected.control_id}
        return all(not value or candidate.get_attribute(key) == value
                   for key, value in anchors.items())


class SelfHealingLocatorAgent(BaseAgent):
    name = "self-healing-locator-agent"

    def __init__(self, policy: MatchPolicy | None = None):
        self.policy = policy or IdentityPolicy()

    def run(self, page: Page, primary_selector: str, fallback_selectors: list[str],
            *, expected: Fingerprint | None = None) -> Locator:
        semantic = (page.get_by_role(expected.role, name=expected.name, exact=True)
                    if expected else None)
        candidates = [("primary", page.locator(primary_selector))]
        candidates.extend(("fallback", page.locator(s)) for s in dict.fromkeys(fallback_selectors))
        if semantic is not None:
            candidates.append(("discovery", semantic))

        key = sha256(primary_selector.encode()).hexdigest()[:16]
        for index, (source, candidate) in enumerate(candidates):
            if semantic is not None and source != "discovery":
                candidate = candidate.and_(semantic)
            count = candidate.count()
            if count > 1:
                log.warning("Ambiguous locator key=%s source=%s", key, source)
                raise AssertionError("Ambiguous locator, refusing to select the first match")
            if not count or not candidate.is_visible() or not candidate.is_enabled():
                continue
            if expected and not self.policy.accepts(candidate, expected):
                continue
            log.info("Locator resolved key=%s source=%s index=%d", key, source, index)
            return candidate
        raise AssertionError(f"No unique actionable locator for {key}")

    def perform(self, page: Page, primary_selector: str, fallback_selectors: list[str],
                *, expected: Fingerprint, action: Callable[[Locator], None],
                verify: Callable[[], bool]) -> None:
        """Never repeat a side effect after an unsuccessful verification."""
        target = self.run(page, primary_selector, fallback_selectors, expected=expected)
        action(target)
        if verify() is not True:
            raise AssertionError("Business outcome was not confirmed")
        log.info("Locator action verified")
