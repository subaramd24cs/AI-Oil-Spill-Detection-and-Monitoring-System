"""U-Net training entry point. Requires TensorFlow and real georeferenced pixel labels."""
import sys

try:
    import tensorflow as tf
except Exception as exc:
    raise SystemExit("TensorFlow is unavailable. Install TensorFlow and configure training data.") from exc

print("Configure U-Net architecture, paired imagery/masks, scene-level splits and call Model.fit.")
