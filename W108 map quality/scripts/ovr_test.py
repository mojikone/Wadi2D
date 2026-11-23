import numpy as np, rasterio, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
P = r"W106 Block 2 from the dock, gaps fixed\runs\2D\pixels\pixel_depth.tif"
F = 64  # 128 m
with rasterio.open(P) as s:
    a = s.read(1)
    nod = s.nodata
with rasterio.open(P, overview_level=5) as s:
    stored = s.read(1, masked=True)
d = np.where(a == nod, 0.0, a).astype(np.float32)
h, w = (d.shape[0] // F) * F, (d.shape[1] // F) * F
m = d[:h, :w].reshape(h // F, F, w // F, F).mean(axis=(1, 3))
m = np.ma.masked_less(m, 0.1)
print("stored wet", stored.count(), "dry-as-zero wet", m.count())
fig, ax = plt.subplots(1, 2, figsize=(20, 10), dpi=90)
for x, arr, t in ((ax[0], np.ma.masked_less(stored, 0.1), "as stored (average of wet only)"), (ax[1], m, "dry counted as 0, then cut at 0.1 m")):
    x.set_facecolor("#e8e2d6"); im = x.imshow(arr, cmap="Blues", vmin=0.1, vmax=3, interpolation="nearest"); x.set_title(t)
fig.tight_layout(); fig.savefig(r"C:\Users\mojtaba\AppData\Local\Temp\claude\0411bb1eda7ca588\563cf3f8-070b-42eb-82ea-489205b14695\scratchpad\ovr_test.png")
