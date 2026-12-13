import os
import pytest
from playwright.sync_api import sync_playwright
from src.ai_agents.self_healing_locator_agent import Fingerprint, SelfHealingLocatorAgent


@pytest.fixture(scope="module")
def local_page():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        yield browser.new_page()
        browser.close()


def test_discovery_verifies_once(local_page):
    local_page.set_content('<button id="old">Cancel</button><button data-testid="ok">Save</button>')
    calls = []
    with pytest.raises(AssertionError, match="outcome"):
        SelfHealingLocatorAgent().perform(
            local_page, "#old", [], expected=Fingerprint("button", "Save", "ok"),
            action=lambda el: calls.append(el.inner_text()), verify=lambda: False)
    assert calls == ["Save"]


@pytest.mark.parametrize("markup", [
    "<button>Save</button><button>Save</button>",
    "<button disabled>Save</button>",
    "<button hidden>Save</button>",
    "<button data-testid='wrong'>Save</button>",
])
def test_unsafe_candidates(local_page, markup):
    local_page.set_content(markup)
    with pytest.raises(AssertionError):
        SelfHealingLocatorAgent().run(local_page, "#missing", ["button"],
                                     expected=Fingerprint("button", "Save", "ok"))


def test_legacy_fallback(local_page):
    local_page.set_content("<button>Save</button>")
    assert SelfHealingLocatorAgent().run(local_page, "#missing", ["button"]).inner_text() == "Save"
