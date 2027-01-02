#include "w.h"
int main(void)
{
    int cells[2] = {1, 2};
    struct record from = {&cells[0], &cells[1], 5};
    struct record table[2] = {{&cells[0], &cells[0], 1}, {&cells[0], &cells[0], 2}};
    return record_put(table, 1, &from) == 5 ? 0 : 1;
}
