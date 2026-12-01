"""Read the fishing interface using the same OCR engine as MMacro."""
from threading import local

import numpy as np

_readers = local()


def reader():
    if not hasattr(_readers, "reader"):
        from rapidocr_onnxruntime import RapidOCR
        _readers.reader = RapidOCR(intra_op_num_threads=2, det_intra_op_num_threads=2, rec_intra_op_num_threads=2)
    return _readers.reader


def read_lines(image):
    if image is None or image.size == 0:
        return []
    result, _ = reader()(np.ascontiguousarray(image[..., ::-1]), use_cls=False)
    return [line[1] for line in result or []]


def read_word(image):
    """Recognize a single cropped UI label without trying to find text boxes."""
    if image is None or image.size == 0:
        return ""
    result, _ = reader()(np.ascontiguousarray(image[..., ::-1]), use_det=False, use_cls=False)
    return result[0][0] if result else ""
