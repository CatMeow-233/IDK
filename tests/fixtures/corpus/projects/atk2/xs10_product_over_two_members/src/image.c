#include "image.h"

int image_sized(struct image *image, uint32_t width, uint32_t height)
{
    uint64_t *area = (uint64_t *)(void *)(&image->area_low - 1);

    return !__builtin_mul_overflow((uint64_t)width, (uint64_t)height, area);
}
