"""How the model is run, as opposed to what it decides."""

import threading

import numpy as np
from sklearn.utils._openmp_helpers import _openmp_effective_n_threads
from threadpoolctl import threadpool_limits

from backend.app.scoring import Scorer


def test_prediction_uses_one_thread_whichever_thread_calls_it():
    scorer = Scorer()
    seen = []

    class Model:
        def predict_proba(self, x):
            seen.append(_openmp_effective_n_threads())
            return np.full((len(x), 2), 0.5)

    scorer.model = Model()

    def call():
        with threadpool_limits(4, user_api="openmp"):  # as on a multi-core server
            scorer.predict([[0.0] * 17])

    call()
    worker = threading.Thread(target=call)
    worker.start()
    worker.join()
    assert seen == [1, 1]
