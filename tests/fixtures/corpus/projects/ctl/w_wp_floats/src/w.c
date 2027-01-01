#include "w.h"
int w_loud(float sample, float limit)
{
    float level = sample;
    double wide;
    if (level < 0.0f) {
        level = -level;
    }
    wide = sample * 1.0f;
    return sample > limit || (level > 0.5f && wide > 7.0);
}
