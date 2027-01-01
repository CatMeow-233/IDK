#include "m.h"

enum cell { EMPTY, WALL };
struct board { enum cell cells[1100]; int used; };
struct page { char text[1100]; int length; };
struct sheet { struct page page; int kind; };
struct level { unsigned value; };

static int is_plain(uint32_t at)
{
    static const struct board board = {EMPTY};
    static const struct sheet sheet = {.page = {0}, .page.length = 3, .kind = 1};
    return board.cells[at % 1100u] == EMPTY && sheet.page.text[at % 1100u] == 0 && sheet.page.length + sheet.kind == 4;
}
static int is_below(int32_t cell)
{
    struct level first = {1};
    struct { int value; void *next; } node = {cell, 0};
    int sign = 0;
    if (((struct sign { int value; struct sign *next; } *)(void *)&node)->value < 0)
        sign = 1;
    return sign && first.value > 0;
}
int mark(int *places, long count, uint32_t at)
{
    if (at >= count || !is_plain(at) || !is_below(-1)) {
        return 1;
    }
    places[at] = 1;
    return 0;
}
