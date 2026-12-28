#include "m.h"
struct level shared;

size_t count_alive(const struct level *level)
{
    size_t alive = 0;
    for (size_t i = 0; i < level->used; i++) {
        if (level->data[i])
            alive++;
    }
    return alive;
}
