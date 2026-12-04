#!/usr/bin/env python3
"""Live audio monitor and basic CW/Morse decoder for EK896 demodulated audio."""

from __future__ import annotations

import queue
import threading
import time
import wave
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np
import sounddevice as sd


MORSE = {
    ".-": "A", "-...": "B", "-.-.": "C", "-..": "D", ".": "E",
    "..-.": "F", "--.": "G", "....": "H", "..": "I", ".---": "J",
    "-.-": "K", ".-..": "L", "--": "M", "-.": "N", "---": "O",
    ".--.": "P", "--.-": "Q", ".-.": "R", "...": "S", "-": "T",
    "..-": "U", "...-": "V", ".--": "W", "-..-": "X", "-.--": "Y",
    "--..": "Z", "-----": "0", ".----": "1", "..---": "2",
    "...--": "3", "....-": "4", ".....": "5", "-....": "6",
    "--...": "7", "---..": "8", "----.": "9", "..--..": "?",
    ".-.-.-": ".", "--..--": ",", "-.-.-.": ";", "-...-": "=",
    "...-.-": "<SK>", ".-.-.": "+", "-..-.": "/",
}


class MorseDecoder:
    """Timing-based decoder for keyed audio (CW); this is not a general modem."""

    def __init__(self, wpm: float = 15.0) -> None:
        self.unit = 1.2 / wpm
        self.key_down = False
        self.edge_time = time.monotonic()
        self.code = ""
        self.last_character_time = self.edge_time
        self.last_word_time = self.edge_time

    def reset(self) -> None:
        now = time.monotonic()
        self.key_down = False
        self.edge_time = now
        self.code = ""
        self.last_character_time = now
        self.last_word_time = now

    def process(self, active: bool, now: float) -> list[str]:
        output: list[str] = []
        if active != self.key_down:
            duration = max(0.0, now - self.edge_time)
            if self.key_down:
                self.code += "." if duration < 2.0 * self.unit else "-"
            self.key_down = active
            self.edge_time = now
            if active:
                self.last_character_time = now
                self.last_word_time = now

        if not self.key_down and self.code:
            silence = now - self.edge_time
            if silence >= 3.0 * self.unit and self.last_character_time != self.edge_time:
                output.append(MORSE.get(self.code, "�"))
                self.code = ""
                self.last_character_time = self.edge_time
            if silence >= 7.0 * self.unit and self.last_word_time != self.edge_time:
                output.append(" ")
                self.last_word_time = self.edge_time
        return output


class EK896AudioMonitor:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("EK896 Audio Monitor")
        self.root.geometry("940x700")
        self.root.minsize(720, 560)

        self.devices: list[dict] = []
        self.stream: sd.InputStream | None = None
        self.audio_queue: queue.Queue = queue.Queue(maxsize=200)
        self.latest_audio = np.zeros(2048, dtype=np.float32)
        self.latest_level = 0.0
        self.latest_frequency: float | None = None
        self.sample_rate = 48000
        self.recording = False
        self.record_lock = threading.Lock()
        self.recorded: list[np.ndarray] = []
        self.morse = MorseDecoder()

        self.device_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Stopped")
        self.frequency_var = tk.StringVar(value="— Hz")
        self.level_var = tk.StringVar(value="Input level: —")
        self.decode_var = tk.BooleanVar(value=False)
        self.threshold_var = tk.DoubleVar(value=0.025)

        self._build_ui()
        self.refresh_devices()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(40, self._drain_audio)

    def _build_ui(self) -> None:
        top = ttk.Frame(self.root, padding=12)
        top.pack(fill="x")
        ttk.Label(top, text="Audio input").pack(side="left")
        self.device_box = ttk.Combobox(top, textvariable=self.device_var, state="readonly", width=48)
        self.device_box.pack(side="left", padx=(8, 8))
        ttk.Button(top, text="Refresh", command=self.refresh_devices).pack(side="left")
        self.start_button = ttk.Button(top, text="Start", command=self.toggle_stream)
        self.start_button.pack(side="left", padx=(10, 4))
        self.record_button = ttk.Button(top, text="Record WAV", command=self.toggle_recording, state="disabled")
        self.record_button.pack(side="left", padx=4)

        info = ttk.Frame(self.root, padding=(12, 0, 12, 8))
        info.pack(fill="x")
        ttk.Label(info, text="Strongest audio component:").pack(side="left")
        ttk.Label(info, textvariable=self.frequency_var, font=("TkDefaultFont", 14, "bold")).pack(side="left", padx=6)
        ttk.Label(info, textvariable=self.level_var).pack(side="right")
        ttk.Label(info, textvariable=self.status_var).pack(side="right", padx=14)

        self.wave_canvas = tk.Canvas(self.root, height=180, background="#101820", highlightthickness=0)
        self.wave_canvas.pack(fill="both", expand=True, padx=12, pady=(4, 8))
        self.spectrum_canvas = tk.Canvas(self.root, height=200, background="#101820", highlightthickness=0)
        self.spectrum_canvas.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        controls = ttk.LabelFrame(self.root, text="Optional CW / Morse decoding", padding=10)
        controls.pack(fill="x", padx=12, pady=(0, 10))
        ttk.Checkbutton(controls, text="Decode keyed audio as Morse", variable=self.decode_var).pack(side="left")
        ttk.Label(controls, text="Key-down threshold").pack(side="left", padx=(20, 6))
        ttk.Scale(controls, from_=0.005, to=0.15, variable=self.threshold_var, orient="horizontal", length=180).pack(side="left")
        self.morse_text = tk.Text(self.root, height=4, wrap="word", state="disabled")
        self.morse_text.pack(fill="x", padx=12, pady=(0, 12))

    def refresh_devices(self) -> None:
        try:
            self.devices = [d for d in sd.query_devices() if d.get("max_input_channels", 0) > 0]
        except Exception as exc:
            messagebox.showerror("Audio devices", f"Could not query audio devices:\n{exc}")
            return
        names = [f"{d['name']} (device {d['index']})" for d in self.devices]
        self.device_box["values"] = names
        if names:
            if self.device_var.get() not in names:
                self.device_var.set(names[0])
        else:
            self.device_var.set("")
            self.status_var.set("No audio input devices found")

    def toggle_stream(self) -> None:
        if self.stream is not None:
            self.stop_stream()
            return
        selected = self.device_box.current()
        if selected < 0 or selected >= len(self.devices):
            messagebox.showwarning("Select input", "Choose an audio input device first.")
            return
        device = self.devices[selected]
        channels = min(2, int(device["max_input_channels"]))
        try:
            self.sample_rate = int(round(device.get("default_samplerate", 48000)))
            self.audio_queue = queue.Queue(maxsize=200)
            self.morse.reset()
            self.stream = sd.InputStream(
                device=device["index"], channels=channels, samplerate=self.sample_rate,
                blocksize=1024, dtype="float32", callback=self._audio_callback,
            )
            self.stream.start()
        except Exception as exc:
            self.stream = None
            messagebox.showerror("Audio input", f"Could not start audio input:\n{exc}")
            return
        self.start_button.configure(text="Stop")
        self.record_button.configure(state="normal")
        self.status_var.set(f"Listening · {self.sample_rate} Hz · {device['name']}")

    def _audio_callback(self, indata: np.ndarray, frames: int, timing: object, status: object) -> None:
        if status:
            pass  # Device under/overruns are transient; keep the callback real-time safe.
        mono = np.mean(indata, axis=1).astype(np.float32, copy=True)
        level = float(np.sqrt(np.mean(mono * mono))) if mono.size else 0.0
        windowed = mono * np.hanning(mono.size)
        spectrum = np.abs(np.fft.rfft(windowed))
        if spectrum.size > 2:
            spectrum[: max(1, int(80 * mono.size / self.sample_rate))] = 0
            peak = int(np.argmax(spectrum))
            frequency = peak * self.sample_rate / mono.size
        else:
            frequency = 0.0
        try:
            self.audio_queue.put_nowait((mono, level, frequency))
        except queue.Full:
            pass
        with self.record_lock:
            if self.recording:
                self.recorded.append(mono)

    def stop_stream(self) -> None:
        self.recording = False
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        self.start_button.configure(text="Start")
        self.record_button.configure(state="disabled")
        self.status_var.set("Stopped")

    def toggle_recording(self) -> None:
        if not self.recording:
            path = filedialog.asksaveasfilename(
                title="Save EK896 audio", defaultextension=".wav",
                initialfile=f"ek896-audio-{datetime.now():%Y%m%d-%H%M%S}.wav",
                filetypes=[("WAV audio", "*.wav")],
            )
            if not path:
                return
            with self.record_lock:
                self.recorded = []
                self.record_path = Path(path)
                self.recording = True
            self.record_button.configure(text="Stop recording")
            self.status_var.set("Recording WAV…")
        else:
            with self.record_lock:
                self.recording = False
                chunks = self.recorded
                self.recorded = []
                path = self.record_path
            if not chunks:
                messagebox.showwarning("Recording", "No audio was captured.")
            else:
                audio = np.concatenate(chunks)
                pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
                try:
                    with wave.open(str(path), "wb") as wav:
                        wav.setnchannels(1)
                        wav.setsampwidth(2)
                        wav.setframerate(self.sample_rate)
                        wav.writeframes(pcm.tobytes())
                    messagebox.showinfo("Recording saved", f"Saved audio to:\n{path}")
                except OSError as exc:
                    messagebox.showerror("Recording", f"Could not write WAV file:\n{exc}")
            self.record_button.configure(text="Record WAV")
            self.status_var.set("Listening")

    def _drain_audio(self) -> None:
        latest = None
        while True:
            try:
                latest = self.audio_queue.get_nowait()
            except queue.Empty:
                break
            samples, level, frequency = latest
            self.latest_audio = samples
            self.latest_level = level
            self.latest_frequency = frequency if frequency > 0 else None
            if self.decode_var.get():
                for char in self.morse.process(level >= self.threshold_var.get(), time.monotonic()):
                    self._append_morse(char)
        if latest is not None:
            if self.latest_frequency is not None:
                self.frequency_var.set(f"{self.latest_frequency:.1f} Hz")
            else:
                self.frequency_var.set("— Hz")
            db = 20 * np.log10(max(self.latest_level, 1e-8))
            self.level_var.set(f"Input level: {self.latest_level:.4f} ({db:.1f} dBFS)")
            self._draw_waveform()
            self._draw_spectrum()
        self.root.after(40, self._drain_audio)

    def _append_morse(self, text: str) -> None:
        self.morse_text.configure(state="normal")
        self.morse_text.insert("end", text)
        self.morse_text.see("end")
        self.morse_text.configure(state="disabled")

    def _draw_waveform(self) -> None:
        canvas = self.wave_canvas
        canvas.delete("all")
        width, height = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
        mid = height // 2
        canvas.create_text(10, 10, text="Audio waveform", fill="#c7d5e0", anchor="nw")
        canvas.create_line(0, mid, width, mid, fill="#34495e")
        data = self.latest_audio
        if data.size < 2:
            return
        stride = max(1, int(np.ceil(data.size / width)))
        points = []
        for x, value in enumerate(data[::stride][:width]):
            points.extend((x, mid - float(value) * (height * 0.42)))
        if len(points) >= 4:
            canvas.create_line(*points, fill="#44d7b6", width=1.2)

    def _draw_spectrum(self) -> None:
        canvas = self.spectrum_canvas
        canvas.delete("all")
        width, height = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
        canvas.create_text(10, 10, text="Audio spectrum · 0–5 kHz", fill="#c7d5e0", anchor="nw")
        data = self.latest_audio
        if data.size < 16:
            return
        spec = np.abs(np.fft.rfft(data * np.hanning(data.size)))
        freqs = np.fft.rfftfreq(data.size, 1 / self.sample_rate)
        limit = min(5000, self.sample_rate / 2)
        mask = freqs <= limit
        spec, freqs = spec[mask], freqs[mask]
        if spec.size < 2:
            return
        # Log scaling keeps quiet tones visible while preserving relative peaks.
        db = 20 * np.log10(np.maximum(spec, 1e-7))
        low, high = float(np.percentile(db, 10)), float(np.percentile(db, 99.5))
        span = max(high - low, 1.0)
        usable_h = max(1, height - 30)
        stride = max(1, int(np.ceil(spec.size / width)))
        for x, idx in enumerate(range(0, spec.size, stride)):
            value = float(np.max(db[idx:idx + stride]))
            y = height - 8 - (max(0.0, min(1.0, (value - low) / span)) * usable_h)
            canvas.create_line(x, height - 8, x, y, fill="#56a8ff")
        for tick in range(0, int(limit) + 1, 1000):
            x = int(tick / limit * width)
            canvas.create_text(x, height - 7, text=f"{tick / 1000:g}k", fill="#c7d5e0", anchor="s")

    def close(self) -> None:
        if self.recording:
            if messagebox.askyesno("Recording active", "Stop and discard the current unsaved recording?"):
                self.recording = False
            else:
                return
        self.stop_stream()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    EK896AudioMonitor(root)
    root.mainloop()


if __name__ == "__main__":
    main()
