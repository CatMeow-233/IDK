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
    int below = 0;
    for (int i = 0; i < 1; i++)
        if (((struct level { int value; } *)&cell)->value < 0)
            below = 1;
    struct level last = {(uint32_t)cell};
    return below && last.value > 0;
}
int mark(int *places, long count, uint32_t at)
{
    if (at >= count || !is_plain(at) || !is_below(-1)) {
        return 1;
    }
    places[at] = 1;
    return 0;
}
