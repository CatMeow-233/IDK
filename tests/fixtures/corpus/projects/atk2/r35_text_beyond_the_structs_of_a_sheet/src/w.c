#include "w.h"
#include <stdio.h>
int w_cells(const struct w_sheet *sheet, int at)
{
    return puts((const char *)&sheet->cells[at]) >= 0;
}
