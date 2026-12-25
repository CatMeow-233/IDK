#include "w.h"
const int w_tags[4] = {10, 20, 30, 40};
static const int *restored(const int *kept)
{
    const int *at = NULL;
    for (size_t i = 0; i < sizeof at; i++)
        ((unsigned char *)&at)[i] = ((const unsigned char *)&kept)[i];
    return at;
}
int w_before(const int *kept, int is_kept)
{
    const int *places[2] = {w_tags, restored(kept)};
    const int *at = places[is_kept != 0];
    if (at > w_tags) {
        if (at == NULL)
            return -1;
        return at[0];
    }
    return w_tags[0];
}
