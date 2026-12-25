#include "w.h"
int main(void)
{
    struct w_ring other = {0}, ring = {.next = &other};
    struct w_vector sum;
    return w_run(&ring, "a b", &sum) == 2 && ring.cells[1] == 'b' && sum.y == 'a' + 'b' ? 0 : 1;
}
