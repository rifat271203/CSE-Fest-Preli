"""Fixtures for Sinan's Night Watch test suite.  Read tests/Sinan/TEST_PLAN.md first.

Targets (``--target`` or ``NW_TARGET``):
  app        the FastAPI app in ./app, in-process (default)
  reference  the reference model in tests/Sinan/support (validates the tests themselves)
  live       a deployed URL (``--live-url`` or ``NW_BASE_URL``); fake-compiler tests are skipped

The command-line options exist only when pytest starts from this folder:
    uv run pytest tests/Sinan --target reference
(or set NW_TARGET / NW_BASE_URL and run plain ``uv run pytest``).
"""

from __future__ import annotations

import importlib
import inspect
import os
import sys
from pathlib import Path

import httpx
import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:  # this folder is a package (Sinan.*); its helpers import as `support.*`
    sys.path.insert(0, str(HERE))

from support.client import Api  # noqa: E402
from support.fakes import FakeCompiler  # noqa: E402

HOOKS = {
    "app": os.environ.get("NW_COMPILER_HOOK", "app.compiler.llm:compile_rule"),  # the LLM fallback
    "reference": "support.reference_app:compile_rule_text",
}
APPS = {"app": "app.main:app", "reference": "support.reference_app:app"}


def pytest_addoption(parser):
    g = parser.getgroup("night-watch")
    g.addoption("--target", choices=("app", "reference", "live"), default=os.environ.get("NW_TARGET", "app"))
    g.addoption("--live-url", default=os.environ.get("NW_BASE_URL"))
    g.addoption("--fuzz-seeds", type=int, default=int(os.environ.get("NW_FUZZ_SEEDS", "6")))
    g.addoption("--fuzz-events", type=int, default=int(os.environ.get("NW_FUZZ_EVENTS", "80")))
    g.addoption("--llm", action="store_true", help="run tests that call the real LLM compiler (costs money)")


def pytest_generate_tests(metafunc):
    if "fuzz_seed" in metafunc.fixturenames:
        metafunc.parametrize("fuzz_seed", range(metafunc.config.getoption("--fuzz-seeds")))


MARKERS = {
    "fake_rules": "needs the fake rule compiler (skipped with --target live)",
    "llm": "calls the real LLM compiler; run with --llm",
    "live_only": "only meaningful against a deployed URL (--target live)",
    "slow": "takes more than a few seconds",
    "perf": "latency and throughput budgets",
    "fuzz": "randomized differential tests against the reference model",
    "ambiguous": "the spec is silent here; asserts the interpretation in TEST_PLAN.md",
}


def _load_dotenv(path: Path) -> None:
    """Put KEY=VALUE lines of the git-ignored .env into os.environ (real environment variables win)."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def pytest_configure(config):
    for name, doc in MARKERS.items():
        config.addinivalue_line("markers", f"{name}: {doc}")
    if config.getoption("--llm", False):
        _load_dotenv(HERE.parents[1] / ".env")
    if config.getoption("--target", "app") == "live" and not config.getoption("--live-url", None):
        raise pytest.UsageError("--target live needs --live-url URL (or NW_BASE_URL)")


@pytest.hookimpl(tryfirst=True)
def pytest_pycollect_makeitem(collector, name, obj):
    """Run this folder's `async def` tests on anyio without touching the project's pytest config."""
    if collector.istestfunction(obj, name) and inspect.iscoroutinefunction(obj):
        if not any(m.name == "anyio" for m in getattr(obj, "pytestmark", ())):
            pytest.mark.anyio(obj)


def _mine(item) -> bool:
    return HERE in Path(str(item.path)).resolve().parents


def pytest_collection_modifyitems(config, items):
    target, llm = config.getoption("--target"), config.getoption("--llm")
    timeout = config.pluginmanager.hasplugin("timeout")
    for item in items:
        if not _mine(item):
            continue
        if timeout and item.get_closest_marker("timeout") is None:
            item.add_marker(pytest.mark.timeout(180))
        if "llm" in item.keywords and not llm:
            item.add_marker(pytest.mark.skip(reason="calls the real LLM compiler; run with --llm"))
        if target == "live" and "fake_rules" in item.keywords:
            item.add_marker(pytest.mark.skip(reason="needs the fake compiler; impossible against a live URL"))
        if target != "live" and "live_only" in item.keywords:
            item.add_marker(pytest.mark.skip(reason="only meaningful with --target live"))


def pytest_terminal_summary(terminalreporter):
    from support.latency import summary_lines

    lines = summary_lines()
    if lines:
        terminalreporter.section("Night Watch end-to-end latency (grader limit 8 s)")
        for line in lines:
            terminalreporter.write_line(line)


@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="session")
def target(request) -> str:
    return request.config.getoption("--target")


@pytest.fixture
def fuzz_events(request) -> int:
    return request.config.getoption("--fuzz-events")


# --------------------------------------------------------------------------- fake compiler
@pytest.fixture(autouse=True)
def compiler(request, monkeypatch, target):
    fc = FakeCompiler()
    if target == "live" or ("llm" in request.keywords and target == "app"):  # the reference has no LLM
        if target == "app":
            # The app caches one OpenRouter client (bound to the event loop it first ran on); every pytest
            # test has its own loop, so start each test with a fresh client.  A deployed server has one loop.
            try:
                llm_mod = importlib.import_module(HOOKS["app"].split(":")[0])
                if hasattr(llm_mod, "_client"):
                    monkeypatch.setattr(llm_mod, "_client", None)
            except ImportError:
                pass
        yield fc
        return
    modname, attr = HOOKS[target].split(":")
    try:
        mod = importlib.import_module(modname)
        original = getattr(mod, attr)
    except (ImportError, AttributeError) as e:
        fc.state = f"missing: {HOOKS[target]} ({e})"
        yield fc
        return
    monkeypatch.setattr(mod, attr, fc.compile_async if inspect.iscoroutinefunction(original) else fc.compile)
    fc.state = "patched"
    yield fc


# --------------------------------------------------------------------------- client
@pytest.fixture
async def api(request, compiler, target):
    if target == "live":
        client = httpx.AsyncClient(base_url=request.config.getoption("--live-url").rstrip("/"), timeout=30)
    else:
        modname, attr = APPS[target].split(":")
        asgi = getattr(importlib.import_module(modname), attr)
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=asgi), base_url="http://nightwatch.test",
                                   timeout=30)
    async with client:
        yield Api(client, live=target == "live", compiler=compiler)
