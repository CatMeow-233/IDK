#include "w.h"
/*@ requires \valid(box.at);
    assigns *box.at;
    ensures *box.at == 5; */
static void w_set(struct w_box box)
{
    *box.at = 5;
}

struct w_box w_store(int *at)
{
    struct w_box box;
    box.at = at;
    box.count = 1;
    w_set(box);
    return box;
}
