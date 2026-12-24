#include "w.h"
int w_known(float sample, int channel)
{
    double value = sample;
    return (value < 0.0) + (value >= 0.0) + 0 * channel;
}
