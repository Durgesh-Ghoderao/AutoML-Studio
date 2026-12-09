"""Configure a headless Matplotlib backend before importing pyplot."""

import matplotlib
from threading import RLock

matplotlib.use("Agg", force=True)

import matplotlib.pyplot as plt

# Matplotlib is not fully thread-safe. Serialize only figure creation/rendering;
# model training and the rest of each request remain concurrent.
PLOT_LOCK = RLock()
