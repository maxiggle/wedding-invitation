# Flower stand photos

The four flower stands are real arrangements: cut-out photos on cards that stand
in the baked vases (`web/src/scene/photoFlowers.ts` at runtime,
`build_scene.photo_flowers` in the Blender stills and bakes).

| File | What |
|---|---|
| `lily_src.jpg` | Source photo: white lilies in a vase. Chosen by Gef from Unsplash (Unsplash Licence: free to use, no attribution required). |
| `lily_matte.png` | Its matte, from rembg `birefnet-general`, run locally. |

The web cut-out is `web/public/scene/flowers/lily.webp`, made with:

```bash
python tools/flower_cutout.py assets/flowers/lily_src.jpg assets/flowers/lily_matte.png \
  web/public/scene/flowers/lily.webp --vase 555,1088,845,1400
```

`--vase` is the photo's vase (x0,y0,x1,y1 in source pixels, y0 = its mouth). The
tool drops the vase but keeps the leaves that hang in front of it, and prints the
mouth position (`mouthV`, `centreU`) that `blender/layout.json` uses to seat the
arrangement in our vase.

To add another arrangement, cut it out the same way and point a `*_flw` entry in
`layout.json` at it (`image`, `width`, `mouthV`, `centreU`, `flip`).
