#include "m.h"

static const struct ring marked = {{1, 2}, 3}, empty = {0}, later = {0, 4}, named = {.slots[1] = 5, 6, .used = 7};
static const struct text greeting = {"ab", 2};
static const union limit limits[2] = {{.value = 100}, {.value = 300}};

int sum_of(uint32_t at)
{
    struct place corner = {1, 0};
    struct tile tile = {.place = {corner.column, 4}, .place.row = 5};
    struct tile moved = {.place = corner};
    moved.place.row = 6;
    int texts = greeting.letters[at & 1] - 'a' + greeting.letters[at + 2];
    int slots = marked.slots[at] + empty.slots[at] + later.slots[at] + named.slots[at];
    return slots + texts + tile.place.column + tile.place.row + moved.place.row + limits[at & 1].value;
}
