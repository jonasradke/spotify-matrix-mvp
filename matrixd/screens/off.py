from PIL import Image

from .base import RenderContext, Screen


class OffScreen(Screen):
    def render(self, ctx: RenderContext) -> Image.Image:
        return self.blank(ctx)
