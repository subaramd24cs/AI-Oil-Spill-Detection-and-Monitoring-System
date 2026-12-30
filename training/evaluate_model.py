"""Evaluation metric definitions for binary segmentation/classification outputs."""
import numpy as np


def segmentation_metrics(target, prediction):
    target = np.asarray(target).astype(bool).ravel()
    prediction = np.asarray(prediction).astype(bool).ravel()
    tp = np.logical_and(target, prediction).sum()
    fp = np.logical_and(~target, prediction).sum()
    fn = np.logical_and(target, ~prediction).sum()
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    iou = tp / (tp + fp + fn) if tp + fp + fn else 0.0
    dice = (2 * tp) / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0
    return {"precision": precision, "recall": recall, "iou": iou, "dice": dice}
