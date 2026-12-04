# EK896 Audio Monitor

A small desktop audio analyzer for the demodulated audio output of a Rohde & Schwarz EK896. Connect the receiver's audio output to a computer line-in or USB audio interface using the appropriate cable, then select that input device in the application.

## Features

- Live audio input from an OS audio device (including a 3.5 mm line-in interface)
- Audio spectrum and dominant audio-frequency display
- Waveform and input-level meter
- WAV recording
- Optional basic CW/Morse tone decoder, with adjustable keying threshold

## Important limits

The EK896's 3.5 mm audio connection carries audio, not the receiver's entire RF/IQ signal or remote-control data. This application analyzes the audio delivered by the receiver and cannot recover signals that the receiver does not demodulate. It is not a universal decoder: the optional decoder handles basic audio-keyed Morse/CW only. Other modes require a decoder designed for that specific, authorized signal format. It does not decode encrypted communications.

Use the EK896's controls to select the desired receive frequency, mode, and audio output. Start with a low computer input level to avoid clipping. The exact connector, output level, and cable depend on your EK896 configuration; consult its manual and avoid connecting an amplified speaker output directly to a line-level input unless the equipment documentation allows it.

## Requirements

- Python 3.10+
- Tkinter (often included with Python; on some Linux distributions install the `python3-tk` package)
- A working audio input device

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

On Linux, PortAudio development/runtime packages may also be required by `sounddevice`.

## Run

```bash
python app.py
```

Choose the input device that receives the EK896 audio, then select **Start**. To save audio, select **Record WAV** and choose a destination when prompted. Enable **Decode CW/Morse** only when listening to a suitable keyed tone; adjust the threshold to distinguish key-down from silence. Frequency readout is the strongest detected audio component, not the EK896's tuned RF frequency.

## Troubleshooting

- If no input device appears, check OS microphone/line-in permissions and reconnect or enable the audio interface.
- If the level stays at zero, select a different input device and check the operating-system input gain.
- If the spectrum is saturated or the audio sounds distorted, lower the input gain.
- The displayed audio frequency can be affected by noise, speech, and multiple tones; it is an estimate, not a calibrated measurement.
