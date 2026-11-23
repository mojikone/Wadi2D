import numpy as np, rasterio
B = r"W106 Block 2 from the dock, gaps fixed\runs\2D\pixels\pixel_"
for name, thr in (("speed", 0.2), ("hazard", 0.5), ("level", 0.05), ("depth", 0.05)):
    with rasterio.open(B + name + ".tif") as s:
        a = s.read(1).astype(np.float32); nod = s.nodata
    wet = (a != nod) & (a != 0 if name == "hazard" else True)
    both = wet[:, 1:] & wet[:, :-1]
    jump = (np.abs(a[:, 1:] - a[:, :-1]) > thr) & both
    pos = np.arange(1, a.shape[1]) % 10
    cj = np.bincount(pos, weights=jump.sum(axis=0), minlength=10)
    bothr = wet[1:, :] & wet[:-1, :]
    jr = (np.abs(a[1:, :] - a[:-1, :]) > thr) & bothr
    posr = np.arange(1, a.shape[0]) % 10
    rj = np.bincount(posr, weights=jr.sum(axis=1), minlength=10)
    print(f"{name:7s} thr {thr}: cols {(cj/cj.mean()).round(2)}  rows {(rj/rj.mean()).round(2)}  total {int(cj.sum()+rj.sum())}")
