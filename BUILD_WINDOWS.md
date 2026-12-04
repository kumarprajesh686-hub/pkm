# PyInstaller build instructions

Build the Windows executable on a Windows PC, or inside a Windows virtual machine. PyInstaller generally produces executables that run on the target platform only.

```powershell
python -m pip install -r requirements.txt
python -m pip install -r build_requirements.txt
pyinstaller --name EK896-Audio-Monitor --windowed --onefile app.py
```

The executable will be created at:

- `dist/EK896-Audio-Monitor.exe`

Test it on another Windows PC before distribution. The target PC may require the Microsoft Visual C++ Redistributable and, for the Python package setup in this build, PortAudio support supplied by `sounddevice`.

For full desktop use without Tkinter warnings, install Python from python.org and include Tk/tkinter during installation.

## Optional Windows icon

Add `--icon app.ico` if `app.ico` exists.

## Security notice

Only distribute executables built by you. Windows SmartScreen may display a warning until the executable is signed and has enough reputation.
