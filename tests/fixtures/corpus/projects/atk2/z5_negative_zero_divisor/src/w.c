#include "w.h"
int w_is_steep(int width)
{
    double below = -(double)width;
    return 1.0 / below > -0.5;
}
