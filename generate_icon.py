"""Generate a crisp multi-size Windows app.ico using PySide6 QPainter."""

from __future__ import annotations

import os
import struct
import sys

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath


def render_icon_png(size: int) -> bytes:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#00D4FF"))
    grad.setColorAt(1.0, QColor("#7C5CFF"))
    p.setBrush(grad)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.24, size * 0.24)

    p.setBrush(QColor("#070A10"))
    tri = QPainterPath()
    tri.moveTo(QPointF(size * 0.34, size * 0.24))
    tri.lineTo(QPointF(size * 0.76, size * 0.50))
    tri.lineTo(QPointF(size * 0.34, size * 0.76))
    tri.closeSubpath()
    p.drawPath(tri)
    p.end()

    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def write_ico(out_path: str, sizes: tuple[int, ...] = (16, 32, 48, 64, 128, 256)) -> None:
    pngs = [(s, render_icon_png(s)) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries = []
    for s, data in pngs:
        b = 0 if s >= 256 else s
        entries.append(struct.pack("<BBBBHHII", b, b, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    with open(out_path, "wb") as fh:
        fh.write(header)
        for e in entries:
            fh.write(e)
        for _s, data in pngs:
            fh.write(data)


if __name__ == "__main__":
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    target = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.ico")
    write_ico(target)
    print(f"Generated {target}")
