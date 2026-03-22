# Clip Sorter

A simple GUI tool for renaming, trimming, and sorting video clips.

## Requirements

- Python 3.10+
- [VLC media player](https://videolan.org/vlc/)
- [FFmpeg](https://ffmpeg.org/download.html) *(optional — only needed for trimming)*

## Usage

```
python clip_sorter.py
```

1. Click **Browse Folder** to load a folder of clips, or **Browse File** to open a single clip
2. Each clip opens in VLC automatically
3. Type a new name in the **Rename** box (or leave it to keep the original)
4. Drag the trim handles to set in/out points *(optional)*
5. Press **Rename & Next** or `Enter` to apply and move to the next clip
6. Press **Skip** to leave the clip unchanged and move on

## Options

- **Move renamed clips to output folder** — sends processed clips to a chosen directory
- **Move skipped clips to skip folder** — sends skipped clips to a chosen directory
- **Keep untrimmed backup** — saves the original file before trimming

## Supported formats

`.mp4` `.mkv` `.avi` `.mov` `.wmv` `.flv` `.webm` `.m4v` `.mpg` `.mpeg` `.ts` `.mts`

## Building an exe

```
pip install pyinstaller
python -m PyInstaller --onefile --windowed --name "ClipSorter" clip_sorter.py
```

Output: `dist\ClipSorter.exe`
