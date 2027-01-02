#include "m.h"

int main(void)
{
    struct pixel pixel = pixel_of(0.5f);
    return pixel.red != 16 || pixel.green != 32;
}
