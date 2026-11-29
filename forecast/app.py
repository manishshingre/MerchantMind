"""CPU inference service for the non-commercial TimesFM 3.0 checkpoint."""
from functools import lru_cache
from threading import Lock

import numpy as np
from fastapi import FastAPI
from pydantic import BaseModel, Field
from timesfm3 import ModelConfig, TimesFM3Evaluator

app = FastAPI()
lock = Lock()


class Request(BaseModel):
    values: list[float] = Field(min_length=168, max_length=2048)
    horizon: int = Field(default=24, ge=1, le=168)


@lru_cache(maxsize=1)
def model():
    return TimesFM3Evaluator(ModelConfig(checkpoint_path="google/timesfm-3.0-pytorch", per_core_batch_size=1, device="cpu"))


@app.post("/forecast")
def forecast(request: Request):
    with lock:
        output = next(model().predict_batch([np.asarray(request.values, dtype=np.float32)],
                                            horizon=request.horizon, return_quantiles=True,
                                            use_symmetric_averaging=False))
    return {"hours": [[float(value), float(q[0]), float(q[8])] for value, q in zip(output.forecast, output.quantiles)]}
