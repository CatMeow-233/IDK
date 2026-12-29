#include "hall.h"

int is_full(int width, int depth);

int is_full_size(unsigned width, unsigned depth)
{
    return is_full((int)width, (int)depth);
}
