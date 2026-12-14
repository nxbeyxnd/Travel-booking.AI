"""Обмен текстом с Windows CLI через каналы Git Bash."""
import os
import subprocess
import sys

import pytest


@pytest.mark.skipif(sys.platform != "win32", reason="Кодировка потоков Windows")
def test_windows_cli_utf8():
    dialogue = "Из Берлина в Рим 15–18 мая 2027, один взрослый, до 800 €\n/exit\n"
    result = subprocess.run(
        [sys.executable, "-m", "travel_booking", "--provider", "fixture"],
        env={**os.environ, "PYTHONIOENCODING": "cp1251"},
        input=dialogue, encoding="utf-8", capture_output=True, timeout=30, check=True,
    )
    assert "новый диалог" in result.stdout
    assert "15–18 мая 2027" in result.stdout
    assert "BER → FCO" in result.stdout
    assert "440.00 EUR" in result.stdout
