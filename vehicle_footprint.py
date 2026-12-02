import numpy as np


def footprint_from_contour(contour, y_offset=0):
    """Return the translated silhouette and an image-space road-contact estimate."""
    if contour is None or len(contour) < 3:
        return None
    points = np.asarray(contour, dtype=np.float32).copy()
    points[:, 1] += y_offset
    heights = points[:, 1]
    top, bottom = float(heights.min()), float(heights.max())
    if bottom - top < 3 or np.ptp(points[:, 0]) < 3:
        return None
    lower_edge = points[heights >= bottom - max(2, (bottom - top) * 0.12)]
    # Use the middle of the lower silhouette, smoothing over isolated mask tips.
    contact = float(np.median(lower_edge[:, 0])), float(np.median(lower_edge[:, 1]))
    return points.round().astype(np.int32), contact
