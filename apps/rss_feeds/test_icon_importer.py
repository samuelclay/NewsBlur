"""Tests for Pillow 12 / NumPy 2 image color detection and profile image resizing."""

from io import BytesIO
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase
from PIL import Image

from utils.image_functions import ImageOps


class Test_IconImporterColorDetection(SimpleTestCase):
    """Test IconImporter.determine_dominant_color_in_image across image modes and sizes."""

    def _create_icon_importer(self):
        from apps.rss_feeds.icon_importer import IconImporter

        mock_feed = MagicMock()
        mock_feed.pk = 1
        mock_feed.log_title = "Test Feed"
        mock_feed.adjust_color = lambda color, amount: color

        with patch("apps.rss_feeds.icon_importer.MFeedIcon") as mock_icon:
            mock_icon.get_feed.return_value = MagicMock()
            return IconImporter(feed=mock_feed)

    def test_determine_dominant_color_solid_colors(self):
        importer = self._create_icon_importer()
        for rgb, expected in (
            ((255, 0, 0, 255), "ff0000"),
            ((0, 255, 0, 255), "00ff00"),
            ((0, 0, 255, 255), "0000ff"),
        ):
            with self.subTest(expected=expected):
                color = importer.determine_dominant_color_in_image(Image.new("RGBA", (16, 16), rgb))
                self.assertEqual(color, expected)

    def test_determine_dominant_color_modes_and_sizes(self):
        importer = self._create_icon_importer()
        cases = [
            ("orange", Image.new("RGBA", (16, 16), (255, 165, 0, 255))),
            ("grayscale", Image.new("L", (16, 16), 128).convert("RGBA")),
            ("1bit", Image.new("1", (16, 16), 1)),
            ("large", Image.new("RGBA", (64, 64), (100, 150, 200, 255))),
        ]
        for label, image in cases:
            with self.subTest(case=label):
                color = importer.determine_dominant_color_in_image(image)
                self.assertEqual(len(color), 6)


class Test_ImageOpsResize(SimpleTestCase):
    """Verify ImageOps.resize_image works on Pillow 10+ (Image.LANCZOS, not removed Image.ANTIALIAS)."""

    def test_resize_image_thumbnail_and_fit(self):
        raw = BytesIO()
        Image.new("RGB", (400, 300), (10, 20, 30)).save(raw, format="PNG")
        payload = raw.getvalue()

        for fit_to_size in (False, True):
            with self.subTest(fit_to_size=fit_to_size):
                resized = ImageOps.resize_image(payload, "thumbnail", fit_to_size=fit_to_size)
                self.assertIsNot(resized, False)
                out = Image.open(BytesIO(resized.getvalue()))
                self.assertLessEqual(out.width, 64)
                self.assertLessEqual(out.height, 64)
