# Recording intake

Run the check on every batch a speaker hands in, before they record more:

```sh
pip install -r data/intake/requirements.txt
python data/intake/check_recordings.py <batch folder>
```

It prints one line per problem and exits with a failure if it rejects a file,
or the batch lacks recordings or a room tone file. It looks at everything in
the folder except hidden files and `.txt` notes. It rejects:

- anything but mono 48 kHz WAV, 16 or 24 bit, including folders
- clipping, or a peak below -18 dBFS
- under 0.3 s of silence before or after the speech; detected speech edges snap
  outward to 10 ms frames, so rounding never adds silence
- digital silence (10 ms or more of exact zeros)
- silence quieter than -75 dBFS, a sign of a noise gate or processing
- a noisy room (silence above -50 dBFS)
- a click, breath or other sound with under 0.1 s of signal, counted in whole
  10 ms frames, more than 0.15 s from the speech, including one in a pause
- room tone files (`room_*.wav`) that are clipped, shorter than 10 s or above
  -50 dBFS for more than 5% of the time

The -75 and -50 dBFS limits are provisional. Calibrate them on untouched
originals and the first pilot.

The check does not hear the speech itself:

- It cannot judge how a vowel onset sounds.
- It misses a click within 0.15 s of the speech, or one linked to it by a chain
  of sounds, each less than 0.15 s from the next.
- It can miss gated silence that lasts less than about 1% of the recording.
- It treats anything less than 25 dB above the room as silence, so a very soft
  first or last consonant counts as part of the silence around it.
- A sound with 0.1 s or more of signal apart from the speech, such as a long
  breath, counts as speech. Signal means anything 25 dB or more above the room.
- It can reject a very short word with a stop closure, or one standing alone
  between pauses.

A native speaker still listens to the pilot.

Tests: `python -m pytest data/intake`.
