#include "w.h"
int w_second(int n)
{
    struct w_box box = { .cell.data[1] = n, .cell = (struct w_cell){ 1, { 2 } } };
    return box.cell.data[1];
}
