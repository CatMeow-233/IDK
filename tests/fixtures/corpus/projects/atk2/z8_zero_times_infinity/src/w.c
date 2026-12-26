#include "w.h"
int w_is_large(double level, double scale)
{
    double scaled = level * scale;
    return scaled > 1.0;
}
