#include "hall.h"

int is_full(float area);

int is_full_size(unsigned width, unsigned depth)
{
    return is_full((float)width * (float)depth);
}
