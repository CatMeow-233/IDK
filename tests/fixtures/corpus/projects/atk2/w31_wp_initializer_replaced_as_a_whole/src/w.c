#include "w.h"
int w_second(int n)
{
    struct w_cell cell = { .data[1] = n, .data = { 1 } };
    return cell.data[1];
}
