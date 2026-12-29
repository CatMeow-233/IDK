#include <stddef.h>
#include "m.h"

struct player {
    char mark;
    int score;
};

static int kept[3] = {7, 8, 9};

static const char *name_of(int place)
{
    static const char *const names[2] = {sizeof(int) > 1 ? "first" : 0, "second"};
    return place < 2 ? names[place] : NULL;
}

int score_at(int place, int score)
{
    struct player players[3] = {{'a', score}, {'b', score / 2}, {'c', 3}};
    if (place < 0 || place > 2)
        return -1;
    const struct player *found = (place < 3 ? players : NULL) + place;
    const int *next = place == 1 ? (place ? kept : 0) + 1 : 0;
    return found->score + (next ? *next : 0) + (name_of(place) ? 0 : 1);
}
