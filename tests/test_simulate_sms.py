import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("B", "The ticket feels warm. New writing appears:"),
        ("A", "Correct answer: B) 35"),
    ],
)
def test_simulator_displays_episode_one_outcome(answer, expected):
    result = subprocess.run(
        [sys.executable, "-m", "scripts.simulate_sms"],
        input=f"+447700900123\nAlex\nplatform13_split_ep1\n{answer}\n/quit\n",
        text=True,
        capture_output=True,
        cwd=ROOT,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "Passenger:\nAlex" in result.stdout
    assert "3, 8, 15, 24, ?" in result.stdout
    assert expected in result.stdout
    assert "status: WAITING_EPISODE" in result.stdout
    assert "no real SMS" in result.stdout


def test_simulator_starts_selected_later_episode():
    result = subprocess.run(
        [sys.executable, "-m", "scripts.simulate_sms"],
        input="+447700900123\nAlex\nplatform13_split_ep3\nB\n/quit\n",
        text=True,
        capture_output=True,
        cwd=ROOT,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "silver train hidden in fog" in result.stdout
    assert "lock clicks open" in result.stdout
    assert "status: WAITING_EPISODE" in result.stdout


def test_simulator_displays_both_finale_messages():
    result = subprocess.run(
        [sys.executable, "-m", "scripts.simulate_sms"],
        input="+447700900123\nAlex\nplatform13_split_ep30\n/quit\n",
        text=True,
        capture_output=True,
        cwd=ROOT,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "[Outgoing SMS]\nPart 1/2" in result.stdout
    assert "[Outgoing SMS]\nPart 2/2" in result.stdout
    assert "END OF SEASON 1" in result.stdout


def test_simulator_next_shows_purchase_link():
    result = subprocess.run(
        [sys.executable, "-m", "scripts.simulate_sms"],
        input="+447700900123\nAlex\nplatform13_split_ep1\nB\nNEXT\n/quit\n",
        text=True,
        capture_output=True,
        cwd=ROOT,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "https://example.test/purchase/1/" in result.stdout
    assert "status: PAYWALL" in result.stdout


@pytest.mark.parametrize("payment_command", ["PAID", "/pay"])
def test_simulated_payment_unlocks_next_episode(payment_command):
    result = subprocess.run(
        [sys.executable, "-m", "scripts.simulate_sms"],
        input=(
            "+447700900123\nAlex\nplatform13_split_ep1\n"
            f"B\nNEXT\n{payment_command}\nNEXT\n/quit\n"
        ),
        text=True,
        capture_output=True,
        cwd=ROOT,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "status: PAYWALL" in result.stdout
    assert "Simulated 7 Episode Pass payment; no real charge" in result.stdout
    assert "Payment confirmed." in result.stdout
    assert "status: WAITING_EPISODE" in result.stdout
    assert "The next evening, you return." in result.stdout
    assert "platform13_split_ep2, status: ACTIVE" in result.stdout


def test_simulated_payment_requires_paywall():
    result = subprocess.run(
        [sys.executable, "-m", "scripts.simulate_sms"],
        input="+447700900123\nAlex\nplatform13_split_ep1\nPAID\n/quit\n",
        text=True,
        capture_output=True,
        cwd=ROOT,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "Simulated payment is available only at the paywall" in result.stdout
    assert "Payment confirmed." not in result.stdout
