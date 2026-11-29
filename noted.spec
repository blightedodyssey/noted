# PyInstaller spec for noted.exe (Windows, one-folder build).
#
# Build from the repo root in a venv that has only requirements.txt + pyinstaller:
#   pyinstaller --noconfirm noted.spec
#
# Torch / WhisperX are excluded on purpose: they are multi-GB CUDA wheels, and
# Tier 3 (speech-to-text) is an optional source-install feature. See README.
from PyInstaller.utils.hooks import collect_submodules

block_cipher = None

hidden = collect_submodules("uvicorn") + collect_submodules("yt_dlp") + ["multipart"]

a = Analysis(
    ["noted_launcher.py"],
    pathex=["."],
    binaries=[],
    datas=[("frontend/dist", "frontend/dist")],
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "torch", "torchvision", "torchaudio", "whisperx", "triton",
        "tkinter", "matplotlib", "scipy", "pandas", "IPython", "pytest",
    ],
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="noted",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,  # the console shows the server log and stops on Ctrl+C
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="noted",
)
