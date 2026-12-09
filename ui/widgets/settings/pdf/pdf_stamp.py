"""Shared PDF rendering helpers for the configurable company stamp."""

import io
import logging

FOOTER_TITLE_HEIGHT_CM = 0.5

def stamp_rect(stamp, page_width, page_height):
    """Return a ReportLab rectangle from the UI's top-left centimetre values."""
    from reportlab.lib.units import cm

    x_cm = float(stamp.get("Position_X_CM", 0.0))
    y_cm = float(stamp.get("Position_Y_CM", 0.0))
    width_cm = float(stamp.get("Width_CM", 0.0))
    height_cm = float(stamp.get("Height_CM", 0.0))

    x = x_cm * cm
    y = page_height - ((y_cm + height_cm) * cm)
    return x, y, width_cm * cm, height_cm * cm


def get_active_stamp(stamp_provider):
    """Return the selected stamp from either the local store or a DB provider."""
    if not stamp_provider or not hasattr(stamp_provider, "get_active_stamp"):
        return None
    try:
        return stamp_provider.get_active_stamp()
    except Exception as exc:
        logging.warning("Unable to read the active PDF stamp: %s", exc)
        return None


def fit_stamp_size_cm(stamp, max_width_cm, max_height_cm):
    """Fit a stamp inside the configured signature area without distortion."""
    width_cm = max(float(stamp.get("Width_CM", 0.0)), 0.1)
    height_cm = max(float(stamp.get("Height_CM", 0.0)), 0.1)
    scale = min(1.0, float(max_width_cm) / width_cm, float(max_height_cm) / height_cm)
    return width_cm * scale, height_cm * scale


def draw_stamp_image(canvas, stamp, x, y, width, height):
    """Draw one stamp at an explicit ReportLab position."""
    image_bytes = stamp.get("Image_Data") if isinstance(stamp, dict) else None
    if not isinstance(image_bytes, (bytes, bytearray)) or not image_bytes:
        return False

    try:
        from reportlab.lib.utils import ImageReader

        image = ImageReader(io.BytesIO(image_bytes))
        canvas.drawImage(
            image,
            x,
            y,
            width=width,
            height=height,
            mask="auto",
            preserveAspectRatio=False,
        )
        return True
    except Exception as exc:
        logging.warning("Unable to draw the active PDF stamp: %s", exc)
        return False


def draw_active_stamp(canvas, stamp_provider, page_width, page_height):
    """Draw the active PNG stamp using its legacy absolute page position."""
    stamp = get_active_stamp(stamp_provider)
    if not stamp:
        return False

    try:
        x, y, width, height = stamp_rect(stamp, page_width, page_height)
        return draw_stamp_image(canvas, stamp, x, y, width, height)
    except Exception as exc:
        logging.warning("Unable to draw the active PDF stamp: %s", exc)
        return False

try:
    from reportlab.platypus import Flowable
    from reportlab.lib.units import cm

    class SignatureFooter(Flowable):
        def __init__(
            self,
            t_left,
            t_right,
            x_l,
            x_r,
            h,
            stamp,
            stamp_gap,
            stamp_area_w,
            stamp_area_h,
            doc_lang="fr",
            paper_size="A4",
        ):
            Flowable.__init__(self)
            from .pdf_document_service import (
                normalize_doc_language,
                normalize_paper_size,
                register_pdf_fonts,
                shape_line,
            )

            self.doc_lang = normalize_doc_language(doc_lang)
            self.paper_size = normalize_paper_size(paper_size)
            is_a5 = self.paper_size == "A5"
            scale = 0.70 if is_a5 else 1.0
            scale_x = (14.8 / 21.0) if is_a5 else 1.0

            _, bold_font = register_pdf_fonts()
            self.font_name = bold_font
            self.font_size = 8.5 if is_a5 else 10.0

            left_txt = shape_line(t_left or "")
            right_txt = shape_line(t_right or "")
            if self.doc_lang == "ar":
                self.t_left, self.t_right = right_txt, left_txt
            else:
                self.t_left, self.t_right = left_txt, right_txt

            self.x_l = float(x_l) * cm * scale_x
            self.x_r = float(x_r) * cm * scale_x
            self.stamp_gap = float(stamp_gap) * cm * scale
            self.stamp_area_w = float(stamp_area_w) * cm * scale_x
            self.stamp_area_h = float(stamp_area_h) * cm * scale
            self.h = max(float(h) * scale, FOOTER_TITLE_HEIGHT_CM + (self.stamp_gap / cm) + (self.stamp_area_h / cm)) * cm
            self.stamp = stamp

        def wrap(self, availW, availH):
            self.width = availW
            self.height = self.h
            return availW, self.h

        def draw(self):
            self.canv.saveState()
            self.canv.setFont(self.font_name, self.font_size)
            lw = self.canv.stringWidth(self.t_left, self.font_name, self.font_size) if self.t_left else 0.0
            rw = self.canv.stringWidth(self.t_right, self.font_name, self.font_size) if self.t_right else 0.0
            max_left = max(0.0, self.width * 0.48 - lw)
            left_x = max(0.0, min(self.x_l, max_left)) if self.width > 0 else self.x_l
            if self.width > 0:
                right_x = max(left_x + lw + 12.0, min(self.x_r, max(0.0, self.width - rw - 4.0)))
                right_x = min(right_x, max(0.0, self.width - rw))
            else:
                right_x = self.x_r
            self.canv.drawString(left_x, self.h - 15, self.t_left)
            self.canv.drawString(right_x, self.h - 15, self.t_right)
            if self.stamp:
                stamp_w_cm, stamp_h_cm = fit_stamp_size_cm(
                    self.stamp,
                    self.stamp_area_w / cm,
                    self.stamp_area_h / cm,
                )
                stamp_w = stamp_w_cm * cm
                stamp_h = stamp_h_cm * cm
                stamp_x = min(self.x_l, max(0, self.width - stamp_w)) + max(0, (self.stamp_area_w - stamp_w) / 2)
                stamp_top = self.h - 15 - FOOTER_TITLE_HEIGHT_CM * cm - self.stamp_gap
                stamp_y = max(0, stamp_top - stamp_h)
                draw_stamp_image(
                    self.canv,
                    self.stamp,
                    stamp_x,
                    stamp_y,
                    stamp_w,
                    stamp_h,
                )
            self.canv.restoreState()
except ImportError:
    pass
