import socket

from backend import launcher


def test_pick_port_returns_preferred_when_free():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free = probe.getsockname()[1]
    assert launcher.pick_port("127.0.0.1", free) == free


def test_pick_port_falls_back_when_busy():
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        taken = busy.getsockname()[1]
        assert launcher.pick_port("127.0.0.1", taken) != taken


def test_running_instance_none_without_port_file(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "PORT_FILE", tmp_path / "noted.port")
    assert launcher.running_instance() is None


def test_running_instance_ignores_stale_port_file(tmp_path, monkeypatch):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        dead = probe.getsockname()[1]
    port_file = tmp_path / "noted.port"
    port_file.write_text(str(dead))
    monkeypatch.setattr(launcher, "PORT_FILE", port_file)
    assert launcher.running_instance() is None
