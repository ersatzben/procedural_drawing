# Color Improvements

## Problem
The color palettes weren't showing distinct differences - everything looked like "noisy grey" backgrounds with white traces, even though different palettes were specified.

## Root Causes

1. **Muted palettes** - The original palettes were very subtle, with colors that were too similar
2. **Additive blending washing out colors** - The rendering was using simple addition (`canvas += stroke_color * coverage`), which washed out distinct hues when combined with backgrounds
3. **Strong fog** - Fog was applied at full strength, further desaturating colors

## Changes Made

### 1. Enhanced Palettes (`src/palettes.py`)

Each palette now has more distinct, calm colors:

- **graphite-lichen**: Dark cool grey-blue background with muted green-lichen stroke tones
- **fog-ridge**: Cool blue-grey background with soft blue-grey fog tones
- **ink-ivory**: Deep near-black background with warm ivory/cream stroke tones  
- **calm-coral**: Warm light peach background with coral/salmon stroke tones

### 2. Improved Rendering (`src/render.py`)

- **Start with background color** instead of black canvas - this preserves the intended background hue
- **Better stroke blending** - Strokes are added over background with 0.8 weight to preserve their colors
- **Reduced fog impact** - Fog strength is now reduced by 50% to preserve color saturation

### 3. Color Preservation

The new blending approach:
- Starts with the palette's background color (preserves intended hue)
- Adds strokes using coverage-weighted additive blending
- Applies reduced fog to maintain color saturation

## What You Should See Now

- **graphite-lichen**: Dark blue-grey with greenish lichen-colored strokes
- **fog-ridge**: Cool blue-grey with soft blue fog tones
- **ink-ivory**: Deep black with warm cream/ivory strokes
- **calm-coral**: Light peach with coral/salmon strokes

Each palette should now have a distinct character and mood while maintaining the calm, subdued aesthetic.

## Further Tuning

If colors still aren't distinct enough, you can:

1. **Adjust fog_strength** in configs (reduce further if needed)
2. **Modify palette colors** in `src/palettes.py` - increase saturation slightly
3. **Adjust stroke blending weight** in `render.py` line 77 (currently 0.8)

The palettes are designed to be calm but distinct - you can make them more vibrant by increasing the RGB values slightly while keeping the same ratios.

