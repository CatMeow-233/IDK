#include <stddef.h>
#include "m.h"

int score_at(int place, int score)
{
    int scores[8] = {score, 7, 6, 5, score, 3, 2, 1};
    const int *found = (place >= 0 ? scores : NULL) + place * sizeof(int);
    return *found;
}
