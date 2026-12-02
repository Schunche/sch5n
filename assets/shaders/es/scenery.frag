#version 300 es

precision highp float;
precision highp int;
precision highp sampler2DArray;

// Hills, mountains and trees far behind the world: five pixel art bands
// that repeat sideways and move with the camera at different speeds, one
// texture array each with a picture per biome. The pictures of the biomes
// in view are blended by weight. Further bands are pulled towards the color
// of the sky at the horizon, and all are tinted for the time of day. Drawn
// over the sky and under the tiles.

const int MAX_BIOMES = 8;
// World pixels under the ground over which the shade of a valley deepens.
const float VALLEY_RAMP = 900.0;
// Texels over which the flat body of a band clears into mist, and the most
// it does. It starts a little above the foot (MIST_LEAD), where the
// pictures stop having shapes, so a body that shows over a low valley is a
// slope fading into the haze, not one flat color.
const float MIST_RAMP = 96.0;
const float MIST_LEAD = 64.0;
const float MIST_MAX = 0.55;

uniform vec2 u_resolution;     // framebuffer size in pixels
uniform float u_scale;         // framebuffer pixels per screen pixel
uniform float u_art;           // screen pixels per texel
uniform float u_pit;           // 0 on the surface, 1 deep in a dug out valley
uniform float u_valley;        // how dark the sky is made below the ground
uniform float u_foot;          // texels over which a body melts away
uniform sampler2DArray u_distant;
uniform sampler2DArray u_far;
uniform sampler2DArray u_mid;
uniform sampler2DArray u_hill;
uniform sampler2DArray u_near;
uniform float u_base[5];       // screen y of the foot of each band
uniform float u_shift[5];      // screen pixels each band is scrolled sideways
uniform float u_haze[5];       // how much of the sky color each band takes on
uniform vec3 u_haze_color;     // the sky at the horizon
uniform vec3 u_tint;           // what the pictures are multiplied by
// Only the biomes in view: how many, their texture layers, and their
// shares, which sum to 1.
uniform int u_count;
uniform int u_slot[MAX_BIOMES];
uniform float u_weight[MAX_BIOMES];
uniform float u_visible;       // 0 when hidden, 1 on the surface
uniform float u_view_top;      // world y at the top of the screen
uniform float u_world_per_px;  // world pixels per screen pixel
uniform float u_ground;        // world y of the ground by the camera
uniform vec2 u_underground;    // world pixels below the ground: start, gone

out vec4 f_color;

// One band at a screen position: the blended picture, straight alpha.
vec4 band(sampler2DArray tex, float base, float shift, vec2 screen) {
    ivec3 size = textureSize(tex, 0);
    // The feet are at the bottom of the picture and continue below it.
    float row = floor((screen.y - base) / u_art) + float(size.y);
    if (row < 0.0) {
        return vec4(0.0);
    }
    int y = min(int(row), size.y - 1);
    float column = floor((screen.x + shift) / u_art);
    int x = int(column - float(size.x) * floor(column / float(size.x)));
    vec4 sum = vec4(0.0);
    for (int i = 0; i < u_count; i++) {
        float weight = u_weight[i];
        {
            vec4 texel = texelFetch(tex, ivec3(x, y, u_slot[i]), 0);
            sum += weight * vec4(texel.rgb * texel.a, texel.a);
        }
    }
    if (sum.a <= 0.0) {
        return vec4(0.0);
    }
    // In a pit the body below the ridges melts into the sky towards the foot
    // and is gone below it, instead of walling the opening off.
    float rise = (base - screen.y) / u_art;
    float keep = smoothstep(0.0, u_foot, rise);
    return vec4(sum.rgb / sum.a, sum.a * mix(1.0, keep, u_pit));
}

// How much of the flat body under a band's foot has cleared into mist, so
// that where no ground covers it (down a ravine, over a cliff) it is not
// one flat color.
float mist(float base, vec2 screen) {
    float under = (screen.y - base) / u_art + MIST_LEAD;
    return smoothstep(0.0, MIST_RAMP, under) * MIST_MAX;
}

// How much a point that far under the ground is shaded, in a pit: the
// sky seen down a ravine or valley deepens into shadow instead of staying
// as bright as the sky over the rim. It fades out as the sky itself darkens
// underground.
float valley_shade(float depth) {
    float shade = smoothstep(0.0, VALLEY_RAMP, depth)
        * (1.0 - smoothstep(u_underground.x, u_underground.y, depth));
    return shade * u_valley * u_pit;
}

// The color the sky deepens into: the horizon's, darker and cooler.
vec3 valley_color() {
    return u_haze_color * vec3(0.30, 0.33, 0.42);
}

// Puts a band over what is drawn so far, in premultiplied color.
vec4 stack(
    vec4 below, vec4 color, float haze, float visible, float shade, float mist
) {
    float alpha = color.a * visible;
    vec3 lit = mix(color.rgb * u_tint, u_haze_color, max(haze, mist));
    lit = mix(lit, valley_color(), shade);
    return vec4(lit * alpha, alpha) + below * (1.0 - alpha);
}

void main() {
    vec2 screen = vec2(
        gl_FragCoord.x, u_resolution.y - gl_FragCoord.y
    ) / u_scale;

    // Nothing shows through the ground, deep down.
    float world_y = u_view_top + screen.y * u_world_per_px;
    float below = world_y - u_ground;
    float visible = u_visible * (
        1.0 - smoothstep(u_underground.x, u_underground.y, below)
    );

    float shade = valley_shade(below);

    // Fully hidden (deep underground): skip the band lookups.
    if (visible <= 0.0 && shade <= 0.0) {
        discard;
    }

    vec4 result = vec4(0.0);
    result = stack(
        result, band(u_distant, u_base[0], u_shift[0], screen), u_haze[0],
        visible, shade, mist(u_base[0], screen)
    );
    result = stack(
        result, band(u_far, u_base[1], u_shift[1], screen), u_haze[1],
        visible, shade, mist(u_base[1], screen)
    );
    result = stack(
        result, band(u_mid, u_base[2], u_shift[2], screen), u_haze[2],
        visible, shade, mist(u_base[2], screen)
    );
    result = stack(
        result, band(u_hill, u_base[3], u_shift[3], screen), u_haze[3],
        visible, shade, mist(u_base[3], screen)
    );
    result = stack(
        result, band(u_near, u_base[4], u_shift[4], screen), u_haze[4],
        visible, shade, mist(u_base[4], screen)
    );
    // What the bands leave open is shaded too.
    float open_sky = 1.0 - result.a;
    result += vec4(valley_color() * shade, shade) * open_sky;
    if (result.a <= 0.0) {
        discard;
    }
    f_color = vec4(result.rgb / result.a, result.a);
}
