from PIL import Image


class TeeDriver:
    """Sends every frame to the real panel and to the live preview."""

    def __init__(self, primary, mirror):
        self.primary = primary
        self.mirror = mirror
        self.width = primary.width
        self.height = primary.height

    def show(self, frame: Image.Image, brightness: int) -> None:
        self.primary.show(frame, brightness)
        self.mirror.show(frame, brightness)

    def clear(self) -> None:
        self.primary.clear()
        self.mirror.clear()

    def close(self) -> None:
        self.primary.close()
        self.mirror.close()
