"""Read the fishing interface using the same OCR engine as MMacro."""
from threading import local

import numpy as np

_readers = local()


def reader():
    if not hasattr(_readers, "reader"):
        from rapidocr_onnxruntime import RapidOCR
        _readers.reader = RapidOCR(intra_op_num_threads=2, det_intra_op_num_threads=2, rec_intra_op_num_threads=2)
    return _readers.reader


def read_regions(image, *, batch_size=None):
    """Return each line with its polygon and confidence for same-frame checks."""
    if image is None or image.size == 0:
        return []
    engine = reader()
    recognizer = getattr(engine, "text_rec", None) if batch_size is not None else None
    batch = getattr(recognizer, "rec_batch_num", None)
    # The reader is thread-local. Restore it even when inference is cancelled.
    try:
        if batch is not None:
            recognizer.rec_batch_num = batch_size
        result, _ = engine(np.ascontiguousarray(image[..., ::-1]), use_cls=False)
    finally:
        if batch is not None:
            recognizer.rec_batch_num = batch
    return result or []


def read_lines(image):
    return [line[1] for line in read_regions(image)]


def read_word(image):
    """Recognize a single cropped UI label without trying to find text boxes."""
    if image is None or image.size == 0:
        return ""
    result, _ = reader()(np.ascontiguousarray(image[..., ::-1]), use_det=False, use_cls=False)
    return result[0][0] if result else ""
