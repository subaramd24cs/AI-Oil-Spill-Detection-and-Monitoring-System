"""CNN training entry point. Requires TensorFlow and real labelled imagery for meaningful training."""
import sys

try:
    import tensorflow as tf
except Exception as exc:
    raise SystemExit("TensorFlow is unavailable. Install TensorFlow and configure training data.") from exc

print("Configure model architecture, preprocessed labelled inputs, scene-level splits and call tf.keras.Model.fit.")
