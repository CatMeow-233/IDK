#include "m.h"

struct pixel pixel_of(float share)
{
    struct pixel pixel = {0};
    pixel.red = share * 32.0f;
    pixel.green = share * 64.0f;
    return pixel;
}
