"""Reads the text in scanned PDFs and pictures. Nothing leaves this computer.

The reading happens in a separate process, started for one file at a time. Its memory
is free again afterwards, and a damaged file cannot take the server down.
"""

import io
import json
import logging
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

log = logging.getLogger(__name__)
MAX_PAGES = 30
MAX_SIDE = 2000  # pixels
GOOD = 0.85  # below this, the second reader gets a try
ONE_AT_A_TIME = threading.Lock()


def read(data: bytes, pages: list[int] | None, language: str, seconds: int) -> dict:
    """Page number -> text. Pages that were not reached in time are missing.

    Without `pages` the data is a picture, returned as page 0.
    """
    if not language:
        return {}
    command = [sys.executable, "-m", "anu.services.ocr", language, json.dumps(pages)]
    with ONE_AT_A_TIME:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=Path(__file__).parents[2],
            env={k: v for k, v in os.environ.items() if not k.endswith("_KEY")},
            # Chats stay quick while a long file is read.
            creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0),
        )
        try:
            out, problem = process.communicate(data, timeout=seconds)
        except subprocess.TimeoutExpired:
            process.kill()
            out, problem = process.communicate()
    found = {}
    for line in out.decode("utf-8", "replace").splitlines():
        try:
            number, text = json.loads(line)
        except ValueError:
            continue  # cut off, or printed by a library
        found[number] = text
    if process.returncode and not found:
        last = problem.decode("utf-8", "replace").strip().splitlines()[-1:]
        log.warning("The text could not be read: %s", last)
    return found


# ---- the separate process ----


def same_digits(text: str) -> str:
    """The Hindi reader sometimes mixes both kinds of digits: "२2०145" is 220145."""

    def fix(found):
        number = found[0]
        if number.isascii() or not re.search("[0-9]", number):
            return number
        return "".join(str(int(c)) if c.isdigit() else c for c in number)

    return re.sub(r"\d[\d.,/:-]*", fix, text)


def lines_of(result) -> str:
    """Words side by side, as in a table or form, go on one line."""
    rows = []
    for box, text in zip(result.boxes, result.txts):
        top, bottom = min(p[1] for p in box), max(p[1] for p in box)
        middle, left = (top + bottom) / 2, min(p[0] for p in box)
        if rows and rows[-1]["top"] < middle < rows[-1]["bottom"]:
            rows[-1]["parts"].append((left, same_digits(text)))
        else:
            rows.append(
                {"top": top, "bottom": bottom, "parts": [(left, same_digits(text))]}
            )
    return "\n".join("  ".join(t for _, t in sorted(r["parts"])) for r in rows)


class Reader:
    def __init__(self, language: str):
        from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

        base = {
            "Global.log_level": "error",
            # The check for upside-down lines turned good Hindi lines around.
            "Global.use_cls": False,
            "EngineConfig.onnxruntime.intra_op_num_threads": 4,
        }
        # Comes with the package: English, Chinese, Japanese and Latin letters.
        self.engines = [lambda: RapidOCR(params=base)]
        if language != "en":
            chosen = {
                "Rec.lang_type": LangRec(language),
                "Rec.ocr_version": OCRVersion.PPOCRV5,
                "Rec.model_type": ModelType.MOBILE,
            }
            # Also reads English. Downloaded once, about 8 MB.
            self.engines.insert(0, lambda: RapidOCR(params=base | chosen))
        self.ready = {}

    def __call__(self, picture) -> str:
        import numpy

        picture.thumbnail((MAX_SIDE, MAX_SIDE))
        pixels = numpy.array(picture.convert("RGB"))[:, :, ::-1]
        best, text = 0, ""
        for i, load in enumerate(self.engines):
            try:
                engine = self.ready.get(i) or self.ready.setdefault(i, load())
                result = engine(pixels)
            except Exception as exc:  # no internet for the download, for example
                print(f"Reader {i} failed: {exc!r}", file=sys.stderr)
                if i == len(self.engines) - 1 and not best:
                    raise
                continue
            if not result.txts:
                continue
            score = sum(result.scores) / len(result.scores)
            if score > best:
                best, text = score, lines_of(result)
            if best >= GOOD:
                break
        return text


def main(language: str, pages: list[int] | None):
    from PIL import Image, ImageOps

    data = sys.stdin.buffer.read()
    reader = Reader(language)

    def send(number, text):
        print(json.dumps([number, text]), flush=True)

    if pages is None:
        send(0, reader(ImageOps.exif_transpose(Image.open(io.BytesIO(data)))))
        return
    import pypdfium2

    document = pypdfium2.PdfDocument(data)
    for number in pages:
        page = document[number]
        scale = min(200 / 72, MAX_SIDE / max(page.get_size()))
        send(number, reader(page.render(scale=scale).to_pil()))


if __name__ == "__main__":
    main(sys.argv[1], json.loads(sys.argv[2]))
