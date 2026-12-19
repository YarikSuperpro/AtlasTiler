# AtlasTiler

AtlasTiler is a Blender addon for mapping mesh faces onto existing texture atlases and trim sheets. Use it to place decorative mesh UVs on atlas regions, fit existing UV islands into trim-sheet sections, or repeat an atlas texture across planar geometry.

It works on selected faces in Edit Mode and exports ordinary meshes and UV coordinates. Exported assets do not need the addon, custom runtime shaders, or additional scripts.

## Features

- Select an existing atlas image or material.
- Configure the atlas grid and select individual tiles or rectangular regions.
- Identify tiles using a numbered image overlay, starting at the top left.
- Add UV padding in pixels to reduce texture bleeding.
- Fit existing UV islands into atlas regions without adding geometry.
- Optionally repeat atlas regions using geometry subdivision and physical tile dimensions.
- Reuse existing materials instead of creating a material for every atlas tile.
- Preview changes automatically while the sidebar is open, keeping the previous image visible during updates.
- Use Blender's native undo and redo.

## Requirements

Blender **5.3 or newer**. Tested on **Blender 5.3.1**, including the Steam build. Other versions have not been verified. No external Python dependencies are required.

## Installation

1. Download `atlas_tiler.py` from the repository's **Releases** page or the **main** branch. On GitHub, open the file and click **Download raw file**.
2. In Blender, open **Edit → Preferences → Add-ons**.
3. Open the menu, choose **Install from Disk**, and select `atlas_tiler.py`.
4. Enable **AtlasTiler**.
5. Open the 3D Viewport's **N sidebar → AtlasTiler** tab.

## Quick start

1. Create or choose a material using your atlas image. Connect its **Image Texture** to the shader's Base Color. Leave the texture's **Vector** input unconnected so it uses the mesh's active UV map.
2. Select one mesh, enter **Edit Mode**, and select the faces to map.
3. Choose the atlas **Image** or **Material** in the AtlasTiler panel.
4. Set **Columns** and **Rows** to match your atlas—for example, 7 × 7.
5. Click a tile. Increase **Region width** and **Region height** to select a larger rectangle.
6. Choose a mapping mode, set padding, and click **Apply Atlas Mapping**.

Tile numbers run left to right, starting at **1 in the top-left corner**, then continue downward. Row and column fields are zero-based. Rectangular regions extend right and down from their starting cell.

In Image mode, the object must already have a material using the chosen image. If several match, make the desired material active. Material mode reuses the selected material, adding it to the object's slots if necessary. Only selected faces receive that material assignment.

## Trim Mode

**Trim maps existing UVs without adding geometry.**

Unwrap your mesh first, then choose either **Each UV island** or **Whole selection** to fit the selected UVs into the padded atlas region. Rotation is applied before fitting.

This is useful for borders, panels, signs, and decorative meshes. Create the geometry yourself, unwrap it, and use AtlasTiler to assign its atlas region.

The fit fills the selected rectangle and can change the original UV aspect ratio. Trim does not create decal geometry or automatically repeat a strip along its length.

## Tile Mode

**Tile repeats an atlas region by cutting the selected geometry into tile-sized pieces.**

Set tile width and height in meters, then adjust horizontal/vertical offsets and rotation. Scene Unit Scale and the object's world transform determine the physical dimensions. Partial tiles sample the corresponding texture fraction instead of stretching the texture across the remaining space.

- **Connected surfaces** carries grid alignment across shared mesh edges.
- **World planes** maps each plane independently.

Tile supports triangles, quads, and simple concave planar polygons within its numerical limits. It does not weld disconnected vertices, join separate objects, or bridge unselected faces. Closed or non-developable selections can require UV seams; these are marked and reported.

Tile Mode adds geometry. Fewer draw calls do not guarantee better frame rate: extra triangles can outweigh batching savings. Benchmark exported assets on your target device. Reapplying Tile can accumulate cuts; undo before changing the tiling scheme when you want to start from the original geometry.

## Atlas preview

The preview loads automatically while the AtlasTiler sidebar is visible. Changing the image, grid, or selected region updates it without replacing the old preview with a loading label.

Use **Tile overlay** to show or hide tile numbers and selection highlighting. The refresh icon resamples the image after painting or reloading its pixels. These guides affect only the preview, not the texture or exported mesh.

## Limitations

- Operates on one mesh in Edit Mode at a time.
- Shape keys, custom split normals, linked mesh data, and singular transforms are unsupported.
- Trim requires an existing UV map with nonzero width and height in each fitted selection.
- Tile rejects degenerate or self-intersecting faces and sufficiently nonplanar polygons. Automatic curved-surface mapping is not supported.
- Existing cracks, overlaps, and nonmanifold geometry are not repaired.
- Geometry-changing modifiers are not baked or measured.
- Material texture-coordinate transforms are not taken into account.
- Extreme scales, very large coordinates, and very small faces can exceed numerical or subdivision limits.
- Padding helps reduce bleeding but cannot eliminate it at every mip level.
- Export compatibility does not automatically configure Roblox materials, texture imports, or transparency.

## License

[Apache License 2.0](LICENSE).
