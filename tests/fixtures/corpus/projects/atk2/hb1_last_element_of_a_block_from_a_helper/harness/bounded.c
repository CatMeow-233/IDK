#include <assert.h>
#include "leanc.h"
#include "scores.h"
int main(void)
{
    int scores[SCORES];
    size_t count = nondet_size_t();
    LEANC_ASSUME(count <= SCORES);
    for (int i = 0; i < SCORES; i++)
        scores[i] = nondet_int();
    int last = last_score(scores, count);
    LEANC_REACH("returned");
    unsigned mixed = (unsigned)last * 2654435761u;
    mixed = (mixed ^ mixed >> 13) * 3266489917u;
    assert((mixed ^ mixed >> 16) != 77u);
    return 0;
}
