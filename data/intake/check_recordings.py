"""Check a batch of new recordings before they are used.

Usage: check_recordings.py <batch dir>
Prints one line per problem. Exits 0 if the batch passes, 1 if anything is
rejected or there is nothing to check, and 2 on bad usage.
"""
import sys
from pathlib import Path
from typing import NamedTuple

import numpy as np
import soundfile as sf

RATE, SUBTYPES = 48000, {"PCM_16", "PCM_24"}
CONTAINERS = {"WAV", "WAVEX", "RF64"}
USAGE = "usage: check_recordings.py <batch dir>"
FRAME_S, CLIP, LOW_PEAK_DB = 0.01, 0.999, -18
SPARSE_SILENCE_PERCENTILE, TYPICAL_PERCENTILE, LOUD_ROOM_SHARE = 1, 50, 0.05
MIN_SILENCE_S, ROOM_TONE_S, DIGITAL_S = 0.3, 10, 0.01
PROVISIONAL_GATED_DB, PROVISIONAL_NOISY_DB = -75, -50
ABOVE_FLOOR_DB, QUIETEST_SOUND_DB = 25, -60
STOP_CLOSURE_JOIN_S, SHORTEST_SPEECH_S = 0.15, 0.1
DC_BLOCK_S, ROUNDING_S = 0.1, 1e-9


class Sound(NamedTuple):
    start: float
    end: float
    sounding: float


def db(values: np.ndarray) -> np.ndarray:
    return 20 * np.log10(values + 1e-12)


def centred(audio: np.ndarray, rate: int) -> np.ndarray:
    """Subtract each DC_BLOCK_S block's mean; the last block takes the remainder."""
    size = int(rate * DC_BLOCK_S)
    blocks = np.split(audio, range(size, len(audio) - size + 1, size))
    return np.concatenate([block - block.mean() for block in blocks])


def frames(audio: np.ndarray, rate: int) -> np.ndarray:
    size = int(rate * FRAME_S)
    return audio[: len(audio) // size * size].reshape(-1, size)


def peaks(audio: np.ndarray, rate: int) -> np.ndarray:
    """Return each frame's largest absolute sample, counting a final partial frame."""
    starts = np.arange(0, len(audio), int(rate * FRAME_S))
    return np.maximum.reduceat(np.abs(audio), starts)


def frame_levels(audio: np.ndarray, rate: int) -> np.ndarray:
    return db(np.sqrt((frames(centred(audio, rate), rate) ** 2).mean(axis=1)))


def level_at(audio: np.ndarray, rate: int, percentile: int) -> float:
    return float(np.percentile(frame_levels(audio, rate), percentile))


def noise_floor(audio: np.ndarray, rate: int) -> float:
    return level_at(audio, rate, SPARSE_SILENCE_PERCENTILE)


def runs(loud: np.ndarray) -> list[tuple[int, int]]:
    """Return spans of loud frames, joining those less than STOP_CLOSURE_JOIN_S apart."""
    found: list[tuple[int, int]] = []
    for i in np.flatnonzero(loud):
        if found and i - found[-1][1] < STOP_CLOSURE_JOIN_S / FRAME_S:
            found[-1] = (found[-1][0], int(i) + 1)
        else:
            found.append((int(i), int(i) + 1))
    return found


def edge_offset(audio: np.ndarray, rate: int) -> float:
    """Return the median of the first and last DC_BLOCK_S, which should be silent.

    Unlike a mean, a short one-sided knock there barely moves it.
    """
    size = int(rate * DC_BLOCK_S)
    return float(np.median(np.concatenate([audio[:size], audio[-size:]])))


def sounds(audio: np.ndarray, rate: int) -> list[Sound]:
    threshold = max(noise_floor(audio, rate) + ABOVE_FLOOR_DB, QUIETEST_SOUND_DB)
    loud = db(peaks(audio - edge_offset(audio, rate), rate)) > threshold
    return [Sound(a * FRAME_S, b * FRAME_S, int(loud[a:b].sum()) * FRAME_S)
            for a, b in runs(loud)]


def format_problems(info) -> list[str]:
    checks = [
        (info.samplerate != RATE, f"not {RATE} Hz"),
        (info.subtype not in SUBTYPES, "not 16 or 24 bit"),
        (info.channels != 1, "not mono"),
    ]
    return [problem for failed, problem in checks if failed]


def silence_problems(audio: np.ndarray, rate: int) -> list[str]:
    zeros = np.convolve(audio == 0, np.ones(int(rate * DIGITAL_S)), "valid")
    floor = noise_floor(audio, rate)
    checks = [
        (bool((zeros >= int(rate * DIGITAL_S)).any()), "digital silence"),
        (floor < PROVISIONAL_GATED_DB, "silence too quiet: gated or processed"),
        (floor > PROVISIONAL_NOISY_DB, "noisy room"),
    ]
    return [problem for failed, problem in checks if failed]


def clip_problems(audio: np.ndarray) -> list[str]:
    return ["clipped"] if np.abs(audio).max() >= CLIP else []


def level_problems(audio: np.ndarray) -> list[str]:
    quiet = db(np.abs(audio).max()) < LOW_PEAK_DB
    return [*clip_problems(audio), *(["level too low"] if quiet else [])]


def edge_problems(speech: tuple[float, float], length: float) -> list[str]:
    edges = [(speech[0], "before"), (length - speech[1], "after")]
    return [f"under {MIN_SILENCE_S} s of silence {side} speech"
            for silence, side in edges if silence < MIN_SILENCE_S - ROUNDING_S]


def stray_problems(strays: list[Sound], speech: tuple[float, float]) -> list[str]:
    checks = [
        (any(s.end <= speech[0] for s in strays), "before speech"),
        (any(speech[0] < s.start < speech[1] for s in strays), "in a pause"),
        (any(s.start >= speech[1] for s in strays), "after speech"),
    ]
    return [f"click or noise {where}" for failed, where in checks if failed]


def noisy_edge_problems(audio: np.ndarray, rate: int,
                        speech: tuple[float, float]) -> list[str]:
    start, end = (round(second * rate) for second in speech)
    sides = [side for side in (audio[:start], audio[end:]) if len(side) >= rate * FRAME_S]
    noisy = any(level_at(side, rate, TYPICAL_PERCENTILE) > PROVISIONAL_NOISY_DB
                for side in sides)
    return ["noisy room"] if noisy else []


def unheard_problems(audio: np.ndarray, rate: int) -> list[str]:
    if noise_floor(audio, rate) > PROVISIONAL_NOISY_DB:
        return [*clip_problems(audio), "no silence to tell speech from the room"]
    return ["no speech"]


def speech_problems(audio: np.ndarray, rate: int) -> list[str]:
    found = sounds(audio, rate)
    spoken = [s for s in found if s.sounding >= SHORTEST_SPEECH_S - ROUNDING_S]
    if not spoken:
        return unheard_problems(audio, rate)
    speech = (spoken[0].start, spoken[-1].end)
    strays = [s for s in found if s not in spoken]
    return [*level_problems(audio), *edge_problems(speech, len(audio) / rate),
            *stray_problems(strays, speech), *noisy_edge_problems(audio, rate, speech)]


def room_tone_problems(audio: np.ndarray, rate: int) -> list[str]:
    loud_share = (frame_levels(audio, rate) > PROVISIONAL_NOISY_DB).mean()
    checks = [
        (len(audio) / rate < ROOM_TONE_S, f"room tone under {ROOM_TONE_S} s"),
        (loud_share > LOUD_ROOM_SHARE, "noisy room"),
    ]
    return [*clip_problems(audio), *(problem for failed, problem in checks if failed)]


def is_room_tone(path: Path) -> bool:
    return path.name.lower().startswith("room_")


def audio_problems(path: Path, info, audio: np.ndarray) -> list[str]:
    if info.samplerate * FRAME_S < 1:
        return format_problems(info)
    check = room_tone_problems if is_room_tone(path) else speech_problems
    found = [*format_problems(info), *silence_problems(audio, info.samplerate),
             *check(audio, info.samplerate)]
    return list(dict.fromkeys(found))


def check_file(path: Path) -> list[str]:
    """Return the problems with one recording; an empty list means it passes.

    A file that is not a readable WAV gets that one problem and no audio checks.
    """
    if path.is_dir():
        return ["unexpected folder"]
    if path.suffix.lower() != ".wav":
        return ["not a WAV file"]
    try:
        info = sf.info(path)
        audio = sf.read(path, dtype="float64", always_2d=True)[0][:, 0]
    except sf.LibsndfileError:
        return ["unreadable"]
    if info.format not in CONTAINERS:
        return ["not a WAV file"]
    if len(audio) < info.samplerate * FRAME_S:
        return ["unreadable"]
    return audio_problems(path, info, audio)


def batch_entries(folder: Path) -> list[Path]:
    """Return everything in a batch except hidden files and text notes."""
    return sorted(p for p in folder.iterdir()
                  if not p.name.startswith(".") and not is_note(p))


def is_note(path: Path) -> bool:
    return path.suffix.lower() == ".txt" and path.is_file()


def batch_problems(files: list[Path]) -> list[str]:
    checks = [
        (not any(map(is_room_tone, files)), "batch: no room tone file"),
        (all(map(is_room_tone, files)), "batch: no recordings"),
    ]
    return [problem for failed, problem in checks if failed]


def report(files: list[Path]) -> int:
    results = {path.name: check_file(path) for path in files}
    missing = batch_problems(files)
    rejected = sum(bool(found) for found in results.values())
    lines = [f"{name}: {problem}" for name, found in results.items() for problem in found]
    print("\n".join([*lines, *missing, f"{len(files)} files checked, {rejected} rejected"]))
    return 1 if rejected or missing else 0


def main(argv: list[str]) -> int:
    if len(argv) != 1 or not Path(argv[0]).is_dir():
        print(USAGE)
        return 2
    files = batch_entries(Path(argv[0]))
    if not files:
        print("no audio files")
        return 1
    return report(files)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
