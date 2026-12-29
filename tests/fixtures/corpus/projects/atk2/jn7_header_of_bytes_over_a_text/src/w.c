#include "w.h"
#include <string.h>
#include <stdio.h>
#include <stdint.h>
struct w_header { uint8_t kind, flags, high, low, a, b, c, d; };
static void parse(uint8_t *bytes, _Bool all) { struct w_header *header = (struct w_header *)bytes; header->kind = 0; header->c *= !all; header->d *= !all; }
void w_wipe(struct w_cell *cell, size_t length, _Bool rare)
{
    memset(cell->text, 0, length); parse(cell->bytes, rare);
}
int w_empty(const struct w_cell *cells)
{
    int count = 0;
    for (; cells != NULL; cells = cells->next)
        count += cells->text[0] == 0;
    return count;
}
