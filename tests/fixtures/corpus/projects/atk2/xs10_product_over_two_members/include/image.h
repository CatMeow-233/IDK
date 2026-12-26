#ifndef IMAGE_H
#define IMAGE_H

#include <stddef.h>
#include <stdint.h>

struct image {
    uint64_t seed;
    uint32_t area_low;
    uint32_t area_high;
};

int image_sized(struct image *image, uint32_t width, uint32_t height);

#endif
