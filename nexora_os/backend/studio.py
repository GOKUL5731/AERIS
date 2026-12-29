"""Local Windows studio commands. Called only after approval on the host."""

import subprocess
import sys
import uuid
from pathlib import Path


def export_video(source, start, length, mute=False):
    import imageio_ffmpeg

    source = Path(source)
    if source.suffix.lower() not in {".mp4", ".mov", ".mkv", ".webm", ".avi"}:
        raise ValueError("Select an MP4, MOV, MKV, AVI or WebM file.")
    if not 0 <= start <= 86400 or not 1 <= length <= 600:
        raise ValueError("Choose a clip between 1 and 600 seconds.")
    output = source.with_name(f"{source.stem}-aeris-{uuid.uuid4().hex[:8]}.mp4")
    args = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-nostdin",
        "-loglevel",
        "error",
        "-n",
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        "mov,matroska,webm,avi",
        "-ss",
        str(start),
        "-i",
        str(source),
        "-t",
        str(length),
        "-map",
        "0:v:0",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-vf",
        "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-abort_on",
        "empty_output",
    ]
    args.extend(["-an"] if mute else ["-map", "0:a:0?", "-c:a", "aac"])
    subprocess.run(
        [*args, str(output)],
        check=True,
        capture_output=True,
        timeout=600,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return output


def choose(video):
    # Dialogs need their own UI thread and message loop.
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "video" if video else "file"],
        capture_output=True,
        encoding="utf-8",
        timeout=180,
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return result.stdout.strip()


def perform_local(step, check_stop):
    import os
    if step.kind not in ("clip","pick"):
        raise ValueError("Unsupported file selection request.")
    selected = choose(step.kind == "clip")
    if not selected:
        return "File selection cancelled."
    check_stop()
    path = Path(selected)
    if step.kind == "clip":
        start, length, mode = step.value.split()
        return "Exported " + str(export_video(path, int(start), int(length), mode == "muted"))
    if path.suffix.lower() not in {".txt", ".md", ".png", ".jpg", ".jpeg", ".pdf", ".mp4", ".wav", ".mp3"}:
        return "Unsupported file. Choose a text document, PDF, image, audio or video."
    os.startfile(str(path))
    return f"Asked Windows to open {path.name}."


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication, QFileDialog
    from PySide6.QtCore import Qt

    app = QApplication([])
    dialog = QFileDialog()
    dialog.setWindowFlag(Qt.WindowStaysOnTopHint)
    mode = sys.argv[1]
    if mode in ("compare_first","compare_second"):
        dialog.setWindowTitle("Choose the earlier document" if mode=="compare_first" else "Choose the later document")
        mode="comparison"
    dialog.setFileMode(QFileDialog.Directory if mode == "folder" else
                       QFileDialog.ExistingFiles if mode == "move_group" else QFileDialog.ExistingFile)
    if mode == "move_group":
        dialog.setWindowTitle("Select files to move into a new folder beside them")
    if mode == "folder":
        dialog.setOption(QFileDialog.ShowDirsOnly)
    else:
        dialog.setNameFilter(
            {
                "learn": "Reference documents (*.txt *.md *.pdf *.docx *.pptx *.xlsx *.csv *.json *.srt *.vtt)",
                "managed": "Documents, data and media (*.*)",
                "move_group": "Documents, data and media (*.*)",
                "archive": "ZIP archives (*.zip)",
                "plain": "Text documents (*.txt *.md *.log)",
                "video": "Video (*.mp4 *.mov *.mkv *.webm *.avi)",
                "image": "Images (*.png *.jpg *.jpeg *.webp)",
                "audio": "Audio (*.wav *.mp3 *.flac *.m4a *.ogg)",
                "pdf": "PDF (*.pdf)",
                "office": "Office files (*.docx *.pptx *.xlsx)",
                "docx": "Word documents (*.docx)",
                "pptx": "PowerPoint presentations (*.pptx)",
                "xlsx": "Excel workbooks (*.xlsx)",
                "clean_table": "Tables (*.csv *.tsv *.xlsx *.json *.xml)",
                "table": "Tables (*.csv *.tsv *.xlsx *.json *.xml *.sqlite *.sqlite3 *.db)",
                "text": "Text documents (*.md *.txt *.docx)",
                "comparison": "Documents (*.pdf *.docx *.pptx *.txt *.md)",
            }.get(mode, "Documents and media (*.txt *.md *.png *.jpg *.jpeg *.pdf *.mp4 *.wav *.mp3)")
        )
    if dialog.exec():
        selected = dialog.selectedFiles()
        sys.stdout.buffer.write(("\n".join(selected) if mode == "move_group" else selected[0]).encode("utf-8"))
