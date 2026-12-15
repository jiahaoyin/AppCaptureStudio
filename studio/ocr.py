"""Local OCR evidence for navigation failures."""
from functools import lru_cache


@lru_cache(maxsize=1)
def engine():
    from rapidocr import RapidOCR

    return RapidOCR(params={
        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
    })


def read_screen(snapshot):
    result = engine()(snapshot, use_cls=False)
    if result.txts is None:
        return []
    return [
        {"text": text[:180], "confidence": round(float(score), 4),
         "polygon": [[round(float(x)), round(float(y))] for x, y in box]}
        for text, score, box in zip(result.txts, result.scores, result.boxes)
        if score >= 0.8
    ][:60]
