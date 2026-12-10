"""Per-night ordering of messy deliveries (Problem Statement §6, §8.4).

Each night processes its events strictly one at a time in seq order, so bursts on one
account can never overspend. Nights are independent of each other.
"""

import asyncio
import json
import logging
import os
from pathlib import Path

from app.compiler import CompilationFailed, compile_ruleset
from app.engine import Ruleset
from app.errors import ApiError
from app.keywords import MONEY_IN, MONEY_OUT
from app.night import Night, ack

log = logging.getLogger(__name__)
Response = tuple[int, dict]


def fingerprint(event: dict) -> str:
    # received_at is the network's, not the event's: a duplicate may carry a different one.
    payload = {k: v for k, v in event.items() if k != "received_at"}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class Session:
    def __init__(self, start: dict) -> None:
        self.night = Night(start["config"])
        self.next_seq: int = start["seq"]
        self.done: dict[int, tuple[Response, str]] = {}
        self.pending: dict[int, tuple[str, dict, asyncio.Future]] = {}
        self.arrived: dict[int, float] = {}  # loop time each pending event arrived
        self.given_up: set[int] = set()
        self.compiles: dict[int, asyncio.Task] = {}
        self.lock = asyncio.Lock()
        self.timer: asyncio.Task | None = None
        self.timer_for: int | None = None
        self._tasks: set[asyncio.Task] = set()

    async def handle(self, event: dict) -> Response:
        seq, fp = event["seq"], fingerprint(event)
        if seq in self.done:
            response, stored_fp = self.done[seq]
            if stored_fp != fp:
                raise ApiError(409, "PAYLOAD_MISMATCH")
            return response
        if seq in self.pending:
            pending_fp, _, future = self.pending[seq]
            if pending_fp != fp:
                raise ApiError(409, "PAYLOAD_MISMATCH")
            return await asyncio.shield(future)
        if seq < self.next_seq or seq in self.given_up:
            raise ApiError(409, "STALE_SEQ")

        _check_accounts(event, self.night)
        future = asyncio.get_running_loop().create_future()
        self.pending[seq] = (fp, event, future)
        self.arrived[seq] = asyncio.get_running_loop().time()
        if event["type"] in ("SESSION_START", "RULES_UPDATE"):
            rules = event["config"]["rules"] if event["type"] == "SESSION_START" else event["rules"]
            self.compiles[seq] = self._spawn(compile_ruleset(rules))  # start now; LLM latency overlaps waiting
        self._spawn(self._drain())
        return await asyncio.shield(future)

    def _spawn(self, coro) -> asyncio.Task:
        # Background tasks: a client disconnect cancels its request, never the night's progress.
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _drain(self) -> None:
        async with self.lock:
            while True:
                while self.next_seq in self.given_up:
                    self.next_seq += 1
                item = self.pending.get(self.next_seq)
                if item is None:
                    break
                fp, event, future = item
                try:
                    response = await self._process(event)
                except Exception:
                    log.exception("processing failed for seq %s", event["seq"])
                    response = (500, {"error": "INTERNAL_ERROR"})
                self.done[event["seq"]] = (response, fp)
                _journal(event, self.night.ruleset if event["type"] in ("SESSION_START", "RULES_UPDATE") else None,
                         response[0])
                del self.pending[event["seq"]]
                self.arrived.pop(event["seq"], None)
                self.next_seq += 1
                if not future.done():
                    future.set_result(response)
            self._arm_gap_timer()

    async def _process(self, event: dict) -> Response:
        if event["type"] not in ("SESSION_START", "RULES_UPDATE"):
            return 200, self.night.process(event)
        task = self.compiles.pop(event["seq"])
        self.night.record(event)
        try:
            self.night.ruleset = await task
        except CompilationFailed:
            return 422, {"error": "COMPILATION_FAILED"}  # previous ruleset (or the default) stays
        return 200, ack()

    def replay(self, event: dict, ruleset: dict | None, status: int) -> None:
        """Re-apply one journaled event exactly as it was processed (same seq order, same compiled rules)."""
        if event["type"] in ("SESSION_START", "RULES_UPDATE"):
            self.night.record(event)
            if status == 200:
                self.night.ruleset = Ruleset(ruleset["default"], ruleset["rules"])
                response: Response = (200, ack())
            else:
                response = (422, {"error": "COMPILATION_FAILED"})
        else:
            try:
                response = (200, self.night.process(event))
            except Exception:
                response = (500, {"error": "INTERNAL_ERROR"})
        self.done[event["seq"]] = (response, fingerprint(event))
        self.next_seq = event["seq"] + 1  # seqs skipped in the journal were given up: they answer STALE_SEQ

    def _arm_gap_timer(self) -> None:
        waiting = bool(self.pending) and self.next_seq not in self.pending
        if waiting and self.timer_for == self.next_seq:
            return  # already counting down for this gap
        if self.timer is not None:
            self.timer.cancel()
        self.timer, self.timer_for = None, None
        if waiting:
            self.timer_for = self.next_seq
            self.timer = self._spawn(self._give_up_after(self.next_seq))

    async def _give_up_after(self, missing: int) -> None:
        # Measured from the oldest waiting request, so several gaps in one burst expire together.
        oldest = min(self.arrived.values(), default=asyncio.get_running_loop().time())
        await asyncio.sleep(max(0.0, oldest + self.night.gap_seconds - asyncio.get_running_loop().time()))
        async with self.lock:
            if self.next_seq != missing or not self.pending:
                return
            self.given_up.update(range(missing, min(self.pending)))
            self.timer, self.timer_for = None, None
        self._spawn(self._drain())


def _check_accounts(event: dict, night: Night) -> None:
    if event["type"] in MONEY_IN or event["type"] in MONEY_OUT:
        if event["account_id"] not in night.available:
            raise ApiError(400, "UNKNOWN_ACCOUNT")
        if event["type"] == "TRANSFER" and event["rail"] == "INTERNAL":
            if event["counterparty"]["account_id"] not in night.available:
                raise ApiError(400, "UNKNOWN_ACCOUNT")


sessions: dict[str, Session] = {}

# Journal: one JSON line per processed event, on a Railway volume, so a restart does not lose the nights.
# Off unless a volume (RAILWAY_VOLUME_MOUNT_PATH) or JOURNAL_DIR is set.
_journal_file = None


def _journal(event: dict, ruleset: Ruleset | None, status: int) -> None:
    if _journal_file is None:
        return
    record = {"event": event, "status": status}
    if ruleset is not None:
        record["ruleset"] = {"default": ruleset.default, "rules": ruleset.rules}
    try:
        _journal_file.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
        _journal_file.flush()
    except OSError:
        log.exception("journal write failed")  # keep answering; only restart safety is lost


def open_journal() -> None:
    """Replay the journal into `sessions`, then keep appending to it."""
    global _journal_file
    folder = os.environ.get("JOURNAL_DIR") or os.environ.get("RAILWAY_VOLUME_MOUNT_PATH")
    if not folder or _journal_file is not None:
        return
    path = Path(folder) / "journal.jsonl"
    replayed = 0
    if path.exists():
        with path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue  # a line cut short by the crash
                event = record["event"]
                session = sessions.get(event["session_id"])
                if session is None:
                    session = sessions[event["session_id"]] = Session(event)
                session.replay(event, record.get("ruleset"), record["status"])
                replayed += 1
    _journal_file = path.open("a", encoding="utf-8")
    log.warning("journal %s: replayed %d events into %d nights", path, replayed, len(sessions))


async def submit(event: dict) -> Response:
    session = sessions.get(event["session_id"])
    if session is None:
        if event["type"] != "SESSION_START":
            raise ApiError(400, "UNKNOWN_SESSION")
        session = sessions[event["session_id"]] = Session(event)
    return await session.handle(event)
