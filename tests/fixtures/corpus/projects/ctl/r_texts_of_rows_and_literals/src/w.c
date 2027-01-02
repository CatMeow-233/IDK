#include "w.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static int w_owned(struct w_sheet *sheet, int digits)
{
    sheet->owner[digits] = 0;
    return 10;
}
long w_cell(struct w_sheet *sheet, size_t at, const char *text)
{
    snprintf((char *)(sheet->cells + at), sizeof(w_name), "%s", text);
    puts(sheet->cells[at][0] ? sheet->cells[at] : (char[]){'#', (char)('0' + at), 0});
    printf("%s, %s\n", (const char *)sheet->cells, (const char *)(sheet->cells + at));
    memset(sheet->owner, '1', sizeof sheet->owner);
    long owned = strtol(sheet->owner, NULL, w_owned(sheet, (int)at + 1));
    return atoi((const char *)(sheet->cells + at)) + owned;
}
