"""Starting before the WiFi is up."""

import asyncio
import time
from types import SimpleNamespace

from matrixd.app import finish_boot, has_network
from matrixd.state import AppState

HEAD = "Iface\tDestination\tGateway\tFlags\n"
LOCAL = HEAD + "wlan0\t0000000A\t00000000\t0001\n"
ONLINE = LOCAL + "wlan0\t00000000\t0100000A\t0003\n"


def test_has_network(tmp_path):
    routes = tmp_path / "route"
    assert not has_network(routes)
    for text, up in ((HEAD, False), (LOCAL, False), (ONLINE, True)):
        routes.write_text(text)
        assert has_network(routes) is up


def boot(tmp_path, steps, start=HEAD):
    routes, synced = tmp_path / "route", tmp_path / "synchronized"
    routes.write_text(start)
    state, woken = AppState(), []
    state.hello_from = time.monotonic()
    state.hello_until = state.hello_from + 0.01

    async def go():
        task = asyncio.create_task(finish_boot(state, [lambda: woken.append(1)], asyncio.Event(),
                                               routes, synced, every=0.01))
        for step in steps:
            await asyncio.sleep(0.05)
            step(routes, synced, state, woken, task)
        await asyncio.wait_for(task, 2)

    asyncio.run(go())
    return state, woken


def test_wakes_online_sources_once_and_waits_for_the_clock(tmp_path):
    def network(routes, synced, state, woken, task):
        assert not woken and state.hello_until > time.monotonic()  # startup screen stays
        routes.write_text(ONLINE)

    def clock(routes, synced, state, woken, task):
        assert woken == [1] and not task.done() and state.hello_until > time.monotonic()
        synced.write_text("")

    _, woken = boot(tmp_path, [network, clock])
    assert woken == [1]


def test_restart_long_after_boot_changes_nothing(tmp_path):
    (tmp_path / "synchronized").write_text("")
    state, woken = boot(tmp_path, [], start=ONLINE)
    assert not woken and state.hello_until == state.hello_from + 0.01


def test_music_does_not_wait_for_the_clock(tmp_path):
    seen = []

    def play(routes, synced, state, woken, task):
        state.playback = SimpleNamespace(is_playing=True)
        seen.append(state.hello_until)

    def check(routes, synced, state, woken, task):
        assert state.hello_until <= seen[0] + 0.05 and state.hello_until < time.monotonic()
        synced.write_text("")

    boot(tmp_path, [play, check], start=ONLINE)
