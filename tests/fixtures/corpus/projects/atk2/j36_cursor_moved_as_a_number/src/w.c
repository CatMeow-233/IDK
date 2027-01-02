#include "w.h"
#include <stdint.h>
#include <string.h>
static int *next_cell(int *cursor)
{
    uintptr_t place;
    memcpy(&place, &cursor, sizeof place);
    place += sizeof *cursor;
    memcpy(&cursor, &place, sizeof cursor);
    return cursor;
}
void write_mark(int *cursor, int is_next)
{
    int *cells[2] = {cursor, next_cell(cursor)};
    *cells[is_next != 0] = 1;
}
