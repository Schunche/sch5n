#version 300 es

precision highp float;
precision highp int;
precision highp sampler2D;

in vec2 v_uv;
in vec4 v_color;
in vec2 v_local;
flat in vec2 v_size;
flat in vec4 v_params;
flat in float v_pixel;

uniform sampler2D u_texture;

out vec4 f_color;

const float KIND_SPRITE = 0.0;

// Signed distance to a rounded box centered on the origin.
float rounded_box(vec2 p, vec2 half_size, float radius) {
    vec2 q = abs(p) - half_size + radius;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
}

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453);
}

// Chunky pixel shape: whole cells of v_pixel screen pixels, corners that
// step instead of curving, and a few chipped edge cells and slightly
// uneven fills, so it looks drawn by hand.
vec4 pixel_shape() {
    float step_size = v_pixel;
    vec2 cells = floor(v_size / step_size + 0.5);
    vec2 cell = clamp(floor(v_local / step_size), vec2(0.0), cells - 1.0);
    float seed = v_params.w;
    // A negative seed asks for a clean shape: no chips, no uneven corners.
    bool clean = seed < 0.0;
    float noise = clean ? 0.5 : hash(cell + seed);
    float radius = floor(v_params.y / step_size + 0.5);
    // Corners are a cell rounder or squarer here and there.
    if (!clean && radius > 1.0 && hash(floor(cell / max(cells * 0.5, 1.0)) + seed) < 0.3) {
        radius -= 1.0;
    }
    radius = min(radius, floor(min(cells.x, cells.y) * 0.5));
    vec2 half_size = cells * 0.5;
    vec2 p = cell + 0.5 - half_size;
    vec2 q = abs(p) - half_size + radius;
    float dist = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
    if (dist >= 0.0) {
        return vec4(0.0);
    }
    float border = max(1.0, floor(v_params.z / step_size + 0.5));
    bool outlined = v_params.z > 0.0;
    if (outlined && dist <= -border) {
        return vec4(0.0);
    }
    vec3 rgb = v_color.rgb;
    // The outermost cells are sometimes missing on straight edges.
    bool edge = dist > -1.0;
    bool corner = q.x > 0.0 && q.y > 0.0;
    if (edge && !corner && cells.x > 8.0 && cells.y > 4.0 && noise < 0.03) {
        return vec4(0.0);
    }
    if (!outlined) {
        rgb *= 0.96 + 0.08 * noise;
    }
    return vec4(rgb, v_color.a);
}

void main() {
    vec4 color;
    if (v_params.x == KIND_SPRITE) {
        color = texture(u_texture, v_uv) * v_color;
    } else if (v_pixel > 0.0) {
        color = pixel_shape();
    } else {
        // Solid shape: filled rounded rectangle, or only its border.
        float radius = min(v_params.y, min(v_size.x, v_size.y) * 0.5);
        float border = v_params.z;
        vec2 half_size = v_size * 0.5;
        float dist = rounded_box(v_local - half_size, half_size, radius);
        float coverage = clamp(0.5 - dist, 0.0, 1.0);
        if (border > 0.0) {
            coverage *= clamp(dist + border + 0.5, 0.0, 1.0);
        }
        color = vec4(v_color.rgb, v_color.a * coverage);
    }
    if (color.a <= 0.0) {
        discard;
    }
    f_color = color;
}
