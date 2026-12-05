import numpy as np
import pytest
import soundfile as sf

import check_recordings as c

RATE = 48000


def noise(seconds, db=-65.0):
    rng = np.random.default_rng(1)
    return rng.normal(0, 10 ** (db / 20), int(seconds * RATE))


def take(lead=0.5, speech=1.0, tail=0.5, floor_db=-65.0, level=0.35):
    audio = noise(lead + speech + tail, floor_db)
    start, length = int(lead * RATE), int(speech * RATE)
    audio[start : start + length] += level * np.sin(2 * np.pi * 220 * np.arange(length) / RATE)
    return audio


def save(folder, name, audio, rate=RATE, subtype="PCM_24"):
    path = folder / name
    sf.write(path, audio, rate, subtype=subtype)
    return path


def problems(tmp_path, audio, name="kmr_00001.wav", **format):
    return c.check_file(save(tmp_path, name, audio, **format))


def test_clean_take_has_no_problems(tmp_path):
    assert problems(tmp_path, take()) == []


@pytest.mark.parametrize(
    "format, problem",
    [({"rate": 22050}, "not 48000 Hz"), ({"subtype": "FLOAT"}, "not 16 or 24 bit")],
)
def test_wrong_format_is_named(tmp_path, format, problem):
    assert problem in problems(tmp_path, take(), **format)


def test_stereo_is_rejected(tmp_path):
    audio = take()
    assert "not mono" in problems(tmp_path, np.column_stack([audio, audio]))


def test_clipped_take_is_rejected(tmp_path):
    assert "clipped" in problems(tmp_path, np.clip(take(level=1.5), -1, 1))


def test_very_quiet_take_is_rejected(tmp_path):
    assert "level too low" in problems(tmp_path, take(level=0.05))


@pytest.mark.parametrize(
    "shape, problem",
    [
        ({"lead": 0.1}, "under 0.3 s of silence before speech"),
        ({"tail": 0.1}, "under 0.3 s of silence after speech"),
    ],
)
def test_short_silence_at_an_edge_is_named(tmp_path, shape, problem):
    assert problems(tmp_path, take(**shape)) == [problem]


def test_exact_zeros_are_digital_silence(tmp_path):
    audio = take()
    audio[: RATE // 5] = 0
    assert "digital silence" in problems(tmp_path, audio)


def test_unnaturally_quiet_silence_is_flagged_as_gated(tmp_path):
    assert "silence too quiet: gated or processed" in problems(tmp_path, take(floor_db=-84))


def test_noisy_room_is_rejected(tmp_path):
    assert "noisy room" in problems(tmp_path, take(floor_db=-42))


@pytest.mark.parametrize("at, when", [(0.2, "before"), (1.8, "after")])
def test_click_apart_from_speech_is_named(tmp_path, at, when):
    audio = take()
    audio[int(at * RATE) : int(at * RATE) + 20] = 0.2
    assert f"click or noise {when} speech" in problems(tmp_path, audio)


def test_silent_take_has_no_speech(tmp_path):
    assert problems(tmp_path, noise(2.0)) == ["no speech"]


def test_pause_inside_a_sentence_is_not_a_click(tmp_path):
    audio = take(speech=2.0)
    audio[int(1.2 * RATE) : int(1.6 * RATE)] = noise(0.4)
    assert problems(tmp_path, audio) == []


def test_unreadable_wav_is_reported_not_raised(tmp_path):
    path = tmp_path / "kmr_00001.wav"
    path.write_bytes(b"not audio")
    assert c.check_file(path) == ["unreadable"]


def test_empty_wav_is_unreadable(tmp_path):
    assert problems(tmp_path, np.zeros(0)) == ["unreadable"]


def test_compressed_file_is_rejected(tmp_path):
    path = tmp_path / "kmr_00001.webm"
    path.write_bytes(b"x")
    assert c.check_file(path) == ["not a WAV file"]


def test_room_tone_needs_no_speech(tmp_path):
    assert problems(tmp_path, noise(10.0), name="room_2026-12-05_1.wav") == []


def test_short_room_tone_is_rejected(tmp_path):
    found = problems(tmp_path, noise(3.0), name="room_2026-12-05_1.wav")
    assert found == ["room tone under 10 s"]


def batch(tmp_path):
    save(tmp_path, "kmr_00001.wav", take())
    save(tmp_path, "room_2026-12-05_1.wav", noise(10.0))
    (tmp_path / "skipped.txt").write_text("kmr_00002\n")
    return tmp_path


def test_good_batch_passes(tmp_path, capsys):
    assert c.main([str(batch(tmp_path))]) == 0
    assert capsys.readouterr().out == "2 files checked, 0 rejected\n"


def test_batch_with_a_bad_file_fails_and_names_it(tmp_path, capsys):
    save(batch(tmp_path), "kmr_00003.wav", take(lead=0.1))
    assert c.main([str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "kmr_00003.wav: under 0.3 s of silence before speech\n" in out
    assert out.endswith("3 files checked, 1 rejected\n")


def test_batch_without_room_tone_fails(tmp_path, capsys):
    save(tmp_path, "kmr_00001.wav", take())
    assert c.main([str(tmp_path)]) == 1
    assert "no room tone file" in capsys.readouterr().out


def test_empty_folder_fails(tmp_path, capsys):
    assert c.main([str(tmp_path)]) == 1
    assert "no audio files" in capsys.readouterr().out
