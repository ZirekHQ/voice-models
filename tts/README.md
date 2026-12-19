# Text-to-speech

One folder per engine. Each engine has `voices/<voice-id>/` for per-voice
configuration.

| Engine | Status | Why |
|---|---|---|
| [piper](piper/) | medium trained; low and high planned | Fast on CPU, ONNX export, already used by Dengjen |
| [kokoro](kokoro/) | planned | Small (82M) StyleTTS2-based model, good quality for its size |

Other candidates to evaluate against the same data and `eval/` benchmark:
Matcha-TTS, MMS-TTS (Meta, has a `kmr` checkpoint), StyleTTS2, F5-TTS. An
engine earns a folder here once there is a training recipe for it.

Today's Piper voice uses eSpeak `ku`. The target text front end for all engines
is eDeng's Kurmanji pack, `edeng-kmr` (GPL until the clean pack replaces it). A
voice moves to it only when it is trained on that sound set. Record the sound set (eDeng `inventory_version`, or
eSpeak `ku`) in the voice's model card.
