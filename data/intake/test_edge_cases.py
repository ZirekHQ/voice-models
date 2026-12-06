import numpy as np
import pytest

import check_recordings as c
from test_check_recordings import RATE, batch, noise, problems, save, take


def burst(audio, at, seconds, level=0.06):
    start, length = int(at * RATE), int(seconds * RATE)
    audio[start : start + length] += level * np.sin(2 * np.pi * 3000 * np.arange(length) / RATE)
    return audio


@pytest.mark.parametrize("at, seconds", [(1.6, 0.03), (0.405, 0.015)])
def test_stop_release_next_to_speech_is_not_a_click(tmp_path, at, seconds):
    assert problems(tmp_path, burst(take(), at, seconds)) == []


def test_short_first_word_before_a_comma_pause_is_speech(tmp_path):
    audio = burst(take(lead=1.0), 0.55, 0.12, level=0.3)
    assert problems(tmp_path, audio) == []


def test_lone_short_word_is_speech(tmp_path):
    assert problems(tmp_path, take(speech=0.14)) == []


@pytest.mark.parametrize("name", ["kmr_00002.aif", "kmr_00002.mp4", "kmr_00002.wave"])
def test_any_other_file_in_a_batch_is_rejected(tmp_path, capsys, name):
    (batch(tmp_path) / name).write_bytes(b"x")
    assert c.main([str(tmp_path)]) == 1
    assert f"{name}: not a WAV file\n" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["extra", "extra.txt"])
def test_folder_inside_a_batch_is_rejected(tmp_path, capsys, name):
    (batch(tmp_path) / name).mkdir()
    assert c.main([str(tmp_path)]) == 1
    assert f"{name}: unexpected folder\n" in capsys.readouterr().out


def test_text_notes_are_ignored(tmp_path):
    (batch(tmp_path) / "notes.TXT").write_text("slate 3 had a cough")
    assert c.main([str(tmp_path)]) == 0


def test_hidden_files_are_ignored(tmp_path):
    (batch(tmp_path) / "._kmr_00001.wav").write_bytes(b"x")
    assert c.main([str(tmp_path)]) == 0


def test_batch_with_only_room_tone_fails(tmp_path, capsys):
    save(tmp_path, "room_2026-12-05_1.wav", noise(10.0))
    assert c.main([str(tmp_path)]) == 1
    assert "batch: no recordings\n" in capsys.readouterr().out


def test_other_container_named_wav_is_rejected(tmp_path):
    path = tmp_path / "kmr_00001.wav"
    c.sf.write(path, take(), RATE, format="FLAC", subtype="PCM_24")
    assert "not a WAV file" in c.check_file(path)


def room(tmp_path, audio, name="room_2026-12-05_1.wav"):
    return problems(tmp_path, audio, name=name)


def test_room_tone_that_is_mostly_noisy_is_rejected(tmp_path):
    audio = np.concatenate([noise(1.0), noise(11.0, db=-25)])
    assert room(tmp_path, audio) == ["noisy room"]


def test_clipped_room_tone_is_rejected(tmp_path):
    audio = noise(11.0)
    audio[RATE : RATE + 100] = 1.0
    assert "clipped" in room(tmp_path, audio)


def test_room_prefix_ignores_case(tmp_path):
    assert room(tmp_path, noise(11.0), name="Room_2026-12-05_1.wav") == []


def test_long_take_with_little_silence_is_not_noisy(tmp_path):
    assert problems(tmp_path, take(lead=0.4, speech=20.0, tail=0.4)) == []


def test_take_without_silence_says_so_and_still_reports_clipping(tmp_path):
    audio = np.clip(take(lead=0, speech=2.0, tail=0, level=1.5), -1, 1)
    found = problems(tmp_path, audio)
    assert "no silence to tell speech from the room" in found
    assert "clipped" in found


def test_briefly_gated_silence_in_a_long_take_is_flagged(tmp_path):
    audio = take(speech=12.0)
    audio[: int(0.4 * RATE)] = noise(0.4, db=-90)
    assert "silence too quiet: gated or processed" in problems(tmp_path, audio)


def test_dc_offset_is_not_a_noisy_room(tmp_path):
    assert problems(tmp_path, take() + 0.01) == []


def click(audio, at, seconds=20 / RATE):
    start = int(at * RATE)
    audio[start : start + int(seconds * RATE)] = 0.2
    return audio


def test_click_in_the_final_partial_frame_is_named(tmp_path):
    audio = click(np.concatenate([take(), noise(0.005)]), 2.0025)
    assert problems(tmp_path, audio) == ["click or noise after speech"]


def test_speech_dc_offset_does_not_hide_gated_edges(tmp_path):
    audio = take(floor_db=-100)
    audio[RATE // 2 : -RATE // 2] += 0.002
    assert "silence too quiet: gated or processed" in problems(tmp_path, audio)


def test_mains_hum_still_counts_as_a_noisy_room(tmp_path):
    hum = 0.007 * np.sin(2 * np.pi * 50 * np.arange(len(take())) / RATE)
    assert "noisy room" in problems(tmp_path, take() + hum)


def test_clicks_joined_by_silence_are_not_speech(tmp_path):
    audio = click(click(take(lead=1.0), 0.40, 0.01), 0.52, 0.01)
    assert problems(tmp_path, audio) == ["click or noise before speech"]


def test_click_in_a_pause_is_named(tmp_path):
    audio = take(speech=2.0)
    audio[int(1.2 * RATE) : int(1.6 * RATE)] = noise(0.4)
    assert problems(tmp_path, click(audio, 1.4)) == ["click or noise in a pause"]


def test_unprocessably_low_rate_is_named_and_the_batch_reported(tmp_path, capsys):
    save(batch(tmp_path), "kmr_00003.wav", noise(0.005), rate=50)
    assert c.main([str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "kmr_00003.wav: not 48000 Hz\n" in out
    assert out.endswith("3 files checked, 1 rejected\n")


def test_trailing_silence_just_under_the_limit_is_named(tmp_path):
    found = problems(tmp_path, take(tail=0.2955))
    assert found == ["under 0.3 s of silence after speech"]


def test_silence_at_the_limit_passes(tmp_path):
    assert problems(tmp_path, take(lead=0.3, tail=0.3)) == []


def test_asymmetric_speech_ending_mid_block_keeps_its_trailing_silence(tmp_path):
    audio = noise(1.69)
    t = np.arange(int(0.88 * RATE)) / RATE
    pulses = np.maximum(np.sin(2 * np.pi * 120 * t), 0) ** 8
    audio[RATE // 2 : RATE // 2 + len(t)] += 0.5 * (pulses - pulses.mean())
    assert problems(tmp_path, audio) == []


@pytest.mark.parametrize("offset", [0.006, 0.02])
def test_offset_during_speech_only_keeps_the_edge_silence(offset):
    audio = take(floor_db=-74)
    audio[RATE // 2 : -RATE // 2] += offset
    assert c.speech_problems(audio, RATE) == []


def test_constant_dc_offset_does_not_hide_a_click(tmp_path):
    found = problems(tmp_path, click(take(lead=1.0), 0.4) + 0.05)
    assert found == ["click or noise before speech"]


def test_one_sided_knock_at_the_start_does_not_shift_the_offset(tmp_path):
    found = problems(tmp_path, click(take(), 0.0, 0.01))
    assert found == ["click or noise before speech"]


@pytest.mark.parametrize("side", [slice(None, RATE // 2), slice(-RATE // 2, None)])
def test_one_noisy_stretch_of_silence_is_a_noisy_room(tmp_path, side):
    audio = take(floor_db=-55)
    audio[side] = noise(0.5, db=-45)
    assert problems(tmp_path, audio) == ["noisy room"]


def test_short_rustle_in_the_silence_is_not_a_noisy_room(tmp_path):
    audio = take(floor_db=-55)
    audio[-int(0.2 * RATE) :] = noise(0.2, db=-45)
    assert problems(tmp_path, audio) == []


@pytest.mark.parametrize("loud, expected", [(50, []), (51, ["noisy room"])])
def test_room_tone_noise_limit_is_more_than_five_percent(loud, expected):
    audio = np.concatenate([noise((1000 - loud) / 100, db=-51), noise(loud / 100, db=-20)])
    assert c.room_tone_problems(audio, RATE) == expected


@pytest.mark.parametrize("argv", [[], ["/nonexistent"]])
def test_bad_argument_prints_usage(capsys, argv):
    assert c.main(argv) == 2
    assert "usage:" in capsys.readouterr().out
