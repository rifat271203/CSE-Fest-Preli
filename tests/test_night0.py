import json
from pathlib import Path

import pytest
from conftest import KNOWN_TEXTS, NIGHT0_ATO_02, NIGHT0_ATO_03

from scripts.replay_night import replay

NIGHT0 = json.loads(Path("problem_set/Night_Watch_Night_0.json").read_text())


@pytest.mark.anyio
async def test_night0_matches_expected(client, fake_llm) -> None:
    KNOWN_TEXTS.update({
        "If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer": NIGHT0_ATO_02,
        "Decline it as an account takeover and freeze the account when three things": NIGHT0_ATO_02,
        "If the customer has failed to log in 2 or more times": NIGHT0_ATO_03,
    })
    results = await replay(client, NIGHT0)
    assert [r for r in results if not r["ok"]] == []
    assert len(results) == len(NIGHT0["deliveries"])
