"""Model prediction integration contract."""

def predict(image_path, cnn_model=None, unet_model=None):
    if cnn_model is None or unet_model is None:
        raise RuntimeError("Configured trained CNN and U-Net models are required.")
    raise NotImplementedError("Load/validate the supplied architectures and apply the exact training preprocessing.")
